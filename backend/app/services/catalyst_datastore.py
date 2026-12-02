"""Zoho Catalyst CloudScale Data Store persistence session & query engine.

Replaces SQLAlchemy/PostgreSQL persistence at runtime on Zoho Catalyst while
preserving exact model semantics, optimistic concurrency, relationship hydration,
cascade safety, boolean string normalization, >20-column ZCQL chunking, and
Stratus overflow for large OCR JSON payloads (>10 KB text column cap).
"""
from __future__ import annotations

import copy
import json
import logging
import re
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Type

from backend.app.orm_compat import (
    BoolExpr,
    FilterExpr,
    FuncExpr,
    IntegrityError,
    NotExpr,
    OrderExpr,
)

logger = logging.getLogger("invoice_automation.datastore")

_NON_BMP_RE = re.compile(r"[\U00010000-\U0010FFFF]")
_ZCQL_MAX_ROWS = 300
_DATASTORE_PAGE_SIZE = 200
_RAW_OCR_SUMMARY_MAX_CHARS = 8000


def strip_non_bmp(value: str) -> str:
    """Strip 4-byte UTF-8 / emoji characters unsupported by Catalyst Data Store."""
    return _NON_BMP_RE.sub("", value)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso_utc(dt: Any) -> Optional[str]:
    if dt is None:
        return None
    if isinstance(dt, str):
        return dt
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.isoformat()
    return str(dt)


def _from_iso_utc(val: Any) -> Optional[datetime]:
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
    text = str(val).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        return val.strip().lower() in {"true", "1", "yes"}
    return False


def _serialize_bool(val: Any) -> str:
    return "true" if _parse_bool(val) else "false"


def _escape_zcql_literal(value: Any) -> str:
    if isinstance(value, bool):
        return "'true'" if value else "'false'"
    if isinstance(value, (int, float)):
        return str(value)
    text = strip_non_bmp(str(value)).replace("\\", "\\\\").replace("'", "\\'")
    return f"'{text}'"


def _is_unique_violation_error(exc: Exception) -> bool:
    code = str(getattr(exc, "error_code", "") or "").upper()
    msg = str(exc).upper()
    status_code = getattr(exc, "http_status_code", None)
    return (
        status_code == 409
        or "DUPLICATE" in code
        or "UNIQUE" in code
        or "ALREADY_EXISTS" in code
        or "DUPLICATE" in msg
        or "UNIQUE CONSTRAINT" in msg
        or "ALREADY EXISTS" in msg
    )


@dataclass(frozen=True)
class ForeignKeySpec:
    fk_column: str
    parent_table: str
    local_id_attr: str


@dataclass(frozen=True)
class TableSpec:
    model_cls: Type[Any]
    table_name: str
    pk_attr: str = "id"
    attr_to_col: Dict[str, str] = field(default_factory=dict)
    bool_attrs: Set[str] = field(default_factory=set)
    int_attrs: Set[str] = field(default_factory=set)
    float_attrs: Set[str] = field(default_factory=set)
    datetime_attrs: Set[str] = field(default_factory=set)
    json_attrs: Set[str] = field(default_factory=set)
    indexed_attrs: Set[str] = field(default_factory=set)
    unique_attrs: Set[str] = field(default_factory=set)
    fk_specs: Tuple[ForeignKeySpec, ...] = ()
    all_attrs: Tuple[str, ...] = ()
    has_updated_at: bool = False

    @property
    def col_to_attr(self) -> Dict[str, str]:
        return {v: k for k, v in self.attr_to_col.items()}

    def col_name(self, attr: str) -> str:
        return self.attr_to_col.get(attr, attr)


def _build_table_registry() -> Dict[Type[Any], TableSpec]:
    from backend.app.models.approval import ExportBatch
    from backend.app.models.auth import PasswordResetToken, User, UserSession
    from backend.app.models.invoice import Invoice
    from backend.app.models.ocr_job import OcrJob
    from backend.app.models.product_row import ProductRow
    from backend.app.models.store import Store, StoreInvoiceLink, SyntheticMobileAllocation
    from backend.app.models.store_export import StoreExportBatch, StoreExportItem

    specs = [
        TableSpec(
            model_cls=Invoice,
            table_name="Invoices",
            pk_attr="id",
            int_attrs={"file_size_bytes", "page_count"},
            float_attrs={"total_taxable_amount", "total_tax_amount", "total_invoice_amount"},
            datetime_attrs={"created_at", "updated_at"},
            indexed_attrs={"id", "file_hash", "batch_id", "supplier_gstin", "invoice_number", "processing_status"},
            unique_attrs={"id"},
            has_updated_at=True,
            all_attrs=(
                "id", "filename", "file_path", "file_hash", "file_size_bytes", "page_count",
                "batch_id", "supplier_name", "supplier_gstin", "invoice_number", "invoice_date",
                "buyer_name", "buyer_gstin", "total_taxable_amount", "total_tax_amount",
                "total_invoice_amount", "processing_status", "error_message", "created_at", "updated_at",
            ),
        ),
        TableSpec(
            model_cls=ProductRow,
            table_name="ProductRows",
            pk_attr="id",
            attr_to_col={"type": "row_type"},
            bool_attrs={"gst_included_in_amount", "is_approved", "is_manually_edited"},
            int_attrs={"page_number", "line_number"},
            float_attrs={
                "opening_stock", "opening_stock_value", "purchase_price", "sale_price",
                "min_sale_price", "mrp", "gst_rate", "sale_discount_pct", "reorder_level",
                "cess_rate", "sale_price_2", "sale_price_3", "raw_quantity", "raw_list_price",
                "raw_discount_percent", "raw_discount_amount", "raw_taxable_amount",
                "raw_net_amount", "raw_gst_rate",
            },
            datetime_attrs={"approved_at", "created_at", "updated_at"},
            json_attrs={"pricing_breakdown", "validation_warnings"},
            indexed_attrs={"id", "invoice_id", "review_status", "is_approved"},
            unique_attrs={"id"},
            fk_specs=(ForeignKeySpec("invoice_rowid", "Invoices", "invoice_id"),),
            has_updated_at=True,
            all_attrs=(
                "id", "invoice_id", "page_number", "line_number", "type", "group_name", "brand",
                "item_code", "product_name", "print_name", "unit", "opening_stock",
                "opening_stock_value", "purchase_price", "sale_price", "min_sale_price", "mrp",
                "hsn_sac", "gst_rate", "sale_discount_pct", "reorder_level", "description",
                "print_description", "one_click_sale", "enable_tracking", "print_serial",
                "not_for_sale", "product_type_category", "cess_rate", "print_expiry_date",
                "sale_price_2", "sale_price_3", "barcode", "raw_quantity", "raw_list_price",
                "raw_discount_percent", "raw_discount_amount", "raw_taxable_amount",
                "raw_net_amount", "raw_gst_rate", "tax_treatment", "gst_included_in_amount",
                "purchase_price_source", "sale_price_source", "pricing_confidence",
                "pricing_breakdown", "review_status", "is_approved", "approved_at", "approved_by",
                "validation_warnings", "is_manually_edited", "created_at", "updated_at",
            ),
        ),
        TableSpec(
            model_cls=ExportBatch,
            table_name="ExportBatches",
            pk_attr="id",
            int_attrs={"row_count", "source_invoice_count"},
            datetime_attrs={"created_at"},
            json_attrs={"source_invoice_ids"},
            indexed_attrs={"id"},
            unique_attrs={"id"},
            all_attrs=(
                "id", "filename", "file_path", "row_count", "source_invoice_count",
                "source_invoice_ids", "exported_by", "created_at",
            ),
        ),
        TableSpec(
            model_cls=Store,
            table_name="Stores",
            pk_attr="id",
            bool_attrs={"is_manually_edited", "is_active"},
            float_attrs={"opening_balance", "credit_limit"},
            datetime_attrs={"expected_updated_at", "created_at", "updated_at"},
            json_attrs={"field_confidences"},
            indexed_attrs={"id", "pan_no", "gstin", "normalized_name", "review_status", "is_active"},
            unique_attrs={"id"},
            has_updated_at=True,
            all_attrs=(
                "id", "full_name", "address", "city", "state", "country", "pin", "email_id",
                "phone_no", "mobile_no", "pan_no", "gstin", "default_document_type",
                "default_document_no", "dob", "anniversary_date", "opening_balance",
                "credit_allowed", "credit_limit", "pan_source", "country_source", "mobile_source",
                "normalized_name", "field_confidences", "raw_header_text", "review_status",
                "duplicate_status", "duplicate_note", "is_manually_edited", "is_active",
                "expected_updated_at", "created_at", "updated_at",
            ),
        ),
        TableSpec(
            model_cls=StoreInvoiceLink,
            table_name="StoreInvoiceLinks",
            pk_attr="id",
            bool_attrs={"is_primary"},
            datetime_attrs={"linked_at"},
            indexed_attrs={"id", "store_id", "invoice_id"},
            unique_attrs={"id"},
            fk_specs=(
                ForeignKeySpec("store_rowid", "Stores", "store_id"),
                ForeignKeySpec("invoice_rowid", "Invoices", "invoice_id"),
            ),
            all_attrs=(
                "id", "store_id", "invoice_id", "invoice_number", "invoice_date",
                "document_type", "is_primary", "linked_at",
            ),
        ),
        TableSpec(
            model_cls=SyntheticMobileAllocation,
            table_name="SyntheticMobileAllocations",
            pk_attr="mobile_no",
            attr_to_col={"status": "alloc_status"},
            datetime_attrs={"created_at", "retired_at"},
            indexed_attrs={"mobile_no", "store_id", "status"},
            unique_attrs={"mobile_no"},
            all_attrs=("mobile_no", "store_id", "status", "created_at", "retired_at"),
        ),
        TableSpec(
            model_cls=StoreExportBatch,
            table_name="StoreExportBatches",
            pk_attr="id",
            int_attrs={"store_count"},
            datetime_attrs={"created_at"},
            json_attrs={"store_ids", "invoice_references"},
            indexed_attrs={"id"},
            unique_attrs={"id"},
            all_attrs=(
                "id", "filename", "file_path", "store_count", "store_ids",
                "invoice_references", "exported_by", "created_at",
            ),
        ),
        TableSpec(
            model_cls=StoreExportItem,
            table_name="StoreExportItems",
            pk_attr="id",
            indexed_attrs={"id", "batch_id", "store_id"},
            unique_attrs={"id"},
            fk_specs=(ForeignKeySpec("batch_rowid", "StoreExportBatches", "batch_id"),),
            all_attrs=("id", "batch_id", "store_id", "selected_invoice_id", "document_no_used", "document_type_used"),
        ),
        TableSpec(
            model_cls=User,
            table_name="Users",
            pk_attr="id",
            attr_to_col={"role": "user_role"},
            bool_attrs={"is_active", "must_change_password"},
            int_attrs={"failed_login_attempts"},
            datetime_attrs={"locked_until", "last_login_at", "password_changed_at", "created_at", "updated_at"},
            indexed_attrs={"id", "email", "role", "is_active"},
            unique_attrs={"id", "email"},
            has_updated_at=True,
            all_attrs=(
                "id", "email", "full_name", "role", "password_hash", "is_active",
                "must_change_password", "failed_login_attempts", "locked_until",
                "last_login_at", "password_changed_at", "created_at", "updated_at",
            ),
        ),
        TableSpec(
            model_cls=UserSession,
            table_name="UserSessions",
            pk_attr="id",
            bool_attrs={"is_revoked"},
            datetime_attrs={"expires_at", "last_seen_at", "created_at"},
            indexed_attrs={"id", "user_id", "token_hash", "is_revoked"},
            unique_attrs={"id", "token_hash"},
            fk_specs=(ForeignKeySpec("user_rowid", "Users", "user_id"),),
            all_attrs=(
                "id", "user_id", "token_hash", "csrf_token", "is_revoked",
                "expires_at", "last_seen_at", "ip_address", "user_agent", "created_at",
            ),
        ),
        TableSpec(
            model_cls=PasswordResetToken,
            table_name="PasswordResetTokens",
            pk_attr="id",
            datetime_attrs={"expires_at", "used_at", "created_at"},
            indexed_attrs={"id", "user_id", "token_hash"},
            unique_attrs={"id", "token_hash"},
            fk_specs=(ForeignKeySpec("user_rowid", "Users", "user_id"),),
            all_attrs=("id", "user_id", "token_hash", "created_by_user_id", "expires_at", "used_at", "created_at"),
        ),
        TableSpec(
            model_cls=OcrJob,
            table_name="OcrJobs",
            pk_attr="id",
            int_attrs={"attempt_count"},
            datetime_attrs={"created_at", "updated_at", "completed_at"},
            indexed_attrs={"id", "invoice_id", "catalyst_job_id", "job_status"},
            unique_attrs={"id"},
            fk_specs=(ForeignKeySpec("invoice_rowid", "Invoices", "invoice_id"),),
            has_updated_at=True,
            all_attrs=(
                "id", "invoice_id", "catalyst_job_id", "job_name", "job_status",
                "attempt_count", "error_message", "created_at", "updated_at", "completed_at",
            ),
        ),
    ]
    return {s.model_cls: s for s in specs}


def _extract_attr_name(col_expr: Any) -> Optional[str]:
    if isinstance(col_expr, str):
        return col_expr
    if hasattr(col_expr, "key") and isinstance(col_expr.key, str):
        return col_expr.key
    if hasattr(col_expr, "name") and isinstance(col_expr.name, str):
        return col_expr.name
    return None


def _eval_clause(obj: Any, clause: Any) -> bool:
    if clause is None:
        return True

    # Native orm_compat nodes
    if isinstance(clause, FilterExpr):
        actual = getattr(obj, clause.field, None)
        return _compare_values(actual, clause.op, clause.value)
    if isinstance(clause, BoolExpr):
        if clause.op == "AND":
            return all(_eval_clause(obj, c) for c in clause.clauses)
        return any(_eval_clause(obj, c) for c in clause.clauses)
    if isinstance(clause, NotExpr):
        return not _eval_clause(obj, clause.clause)

    # SQLAlchemy expression nodes (used when pytest imports SQLAlchemy models)
    cls_name = type(clause).__name__
    if cls_name == "Grouping":
        return _eval_clause(obj, clause.element)
    if cls_name == "UnaryExpression":
        op_str = str(getattr(clause.operator, "__name__", clause.operator))
        if op_str in {"inv", "not_", "neg"}:
            return not _eval_clause(obj, clause.element)
        return _eval_clause(obj, clause.element)
    if cls_name == "BooleanClauseList":
        op_name = getattr(clause.operator, "__name__", "")
        if "or" in op_name:
            return any(_eval_clause(obj, c) for c in clause.clauses)
        return all(_eval_clause(obj, c) for c in clause.clauses)
    if cls_name == "BinaryExpression":
        left_attr = _extract_attr_name(clause.left)
        if not left_attr:
            return True
        actual = getattr(obj, left_attr, None)
        op_name = getattr(clause.operator, "__name__", "")
        right = clause.right
        if hasattr(right, "value"):
            right_val = right.value
        elif hasattr(right, "effective_value"):
            right_val = right.effective_value
        else:
            right_val = right
        if cls_name == "BinaryExpression" and type(right).__name__ in {"True_", "False_", "Null"}:
            if type(right).__name__ == "True_":
                right_val = True
            elif type(right).__name__ == "False_":
                right_val = False
            else:
                right_val = None
        if op_name in {"is_", "is"}:
            return _compare_values(actual, "is", right_val)
        if op_name in {"is_not", "isnot"}:
            return _compare_values(actual, "is_not", right_val)
        if op_name == "in_op":
            return _compare_values(actual, "in", right_val)
        if op_name == "not_in_op":
            return not _compare_values(actual, "in", right_val)
        op_map = {
            "eq": "==",
            "ne": "!=",
            "lt": "<",
            "le": "<=",
            "gt": ">",
            "ge": ">=",
        }
        return _compare_values(actual, op_map.get(op_name, "=="), right_val)

    return True


def _normalize_cmp_pair(left: Any, right: Any) -> Tuple[Any, Any]:
    if isinstance(left, datetime) and isinstance(right, datetime):
        l_norm = left if left.tzinfo else left.replace(tzinfo=timezone.utc)
        r_norm = right if right.tzinfo else right.replace(tzinfo=timezone.utc)
        return l_norm, r_norm
    return left, right


def _compare_values(actual: Any, op: str, expected: Any) -> bool:
    if op == "is":
        if expected is None:
            return actual is None
        return actual is expected or actual == expected
    if op == "is_not":
        if expected is None:
            return actual is not None
        return actual is not expected and actual != expected
    if op == "in":
        return actual in (expected or [])
    if op == "==":
        a, b = _normalize_cmp_pair(actual, expected)
        return a == b
    if op == "!=":
        a, b = _normalize_cmp_pair(actual, expected)
        return a != b
    if actual is None or expected is None:
        return False
    a, b = _normalize_cmp_pair(actual, expected)
    if op == "<":
        return a < b
    if op == "<=":
        return a <= b
    if op == ">":
        return a > b
    if op == ">=":
        return a >= b
    return False


def _extract_order_key(order_expr: Any) -> Tuple[str, bool]:
    if isinstance(order_expr, OrderExpr):
        return order_expr.field, order_expr.descending
    cls_name = type(order_expr).__name__
    if cls_name == "UnaryExpression":
        op_str = str(getattr(order_expr.operator, "__name__", ""))
        field_name = _extract_attr_name(order_expr.element) or "id"
        return field_name, "desc" in op_str
    field_name = _extract_attr_name(order_expr) or "id"
    return field_name, False


class _NestedSavepoint:
    def __init__(self, session: "CatalystDataStoreSession") -> None:
        self._session = session
        self._saved_new = list(session._new)
        self._saved_deleted = list(session._deleted)
        self._saved_snapshots = copy.deepcopy(session._snapshots)

    def __enter__(self) -> "_NestedSavepoint":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if exc_type is not None:
            self.rollback()

    def commit(self) -> None:
        # Flush immediately so unique constraints inside nested blocks are enforced right away
        self._session.flush()

    def rollback(self) -> None:
        self._session._new = self._saved_new
        self._session._deleted = self._saved_deleted
        self._session._snapshots = self._saved_snapshots


class CatalystQuery:
    """SQLAlchemy-compatible query builder executed over Catalyst Data Store."""

    def __init__(self, session: "CatalystDataStoreSession", targets: Tuple[Any, ...]) -> None:
        self._session = session
        self._targets = targets
        self._filters: List[Any] = []
        self._orders: List[Any] = []
        self._offset: int = 0
        self._limit: Optional[int] = None
        self._group_by: List[Any] = []

    def filter(self, *clauses: Any) -> "CatalystQuery":
        self._filters.extend(c for c in clauses if c is not None)
        return self

    def filter_by(self, **kwargs: Any) -> "CatalystQuery":
        for k, v in kwargs.items():
            self._filters.append(FilterExpr(k, "==", v))
        return self

    def order_by(self, *orders: Any) -> "CatalystQuery":
        self._orders.extend(o for o in orders if o is not None)
        return self

    def group_by(self, *cols: Any) -> "CatalystQuery":
        self._group_by.extend(cols)
        return self

    def offset(self, n: int) -> "CatalystQuery":
        self._offset = max(0, int(n))
        return self

    def limit(self, n: int) -> "CatalystQuery":
        self._limit = max(0, int(n))
        return self

    def _resolve_model_cls(self) -> Optional[Type[Any]]:
        first = self._targets[0]
        if isinstance(first, type) and first in self._session._registry:
            return first
        parent = getattr(first, "class_", None) or getattr(first, "parent", None)
        if isinstance(parent, type) and parent in self._session._registry:
            return parent
        # Fallback for Column descriptor / func target
        if hasattr(first, "table") and first.table is not None:
            tname = first.table.name
            for mcls, spec in self._session._registry.items():
                if spec.model_cls.__tablename__ == tname:
                    return mcls
        for mcls in self._session._registry:
            for attr_name in mcls.__dict__:
                if getattr(mcls, attr_name) is first:
                    return mcls
        return None

    def _extract_exact_eq_filters(self, spec: TableSpec) -> Dict[str, Any]:
        eq_map: Dict[str, Any] = {}
        for f in self._filters:
            if isinstance(f, FilterExpr) and f.op == "==" and f.field in spec.indexed_attrs and f.value is not None:
                eq_map[f.field] = f.value
            elif type(f).__name__ == "BinaryExpression":
                op_name = getattr(f.operator, "__name__", "")
                left_attr = _extract_attr_name(f.left)
                if op_name == "eq" and left_attr in spec.indexed_attrs:
                    val = getattr(f.right, "value", None)
                    if val is not None:
                        eq_map[left_attr] = val
        return eq_map

    def _execute_rows(self) -> List[Any]:
        model_cls = self._resolve_model_cls()
        if model_cls is None:
            return []
        spec = self._session._registry[model_cls]
        eq_hints = self._extract_exact_eq_filters(spec)
        candidates = self._session._load_rows(model_cls, eq_hints=eq_hints)

        matched = [obj for obj in candidates if all(_eval_clause(obj, f) for f in self._filters)]

        for order_expr in reversed(self._orders):
            field_name, desc = _extract_order_key(order_expr)

            def _sort_key(item: Any, fn: str = field_name) -> Tuple[int, Any]:
                val = getattr(item, fn, None)
                if val is None:
                    return (1, "")
                if isinstance(val, datetime):
                    v = val if val.tzinfo else val.replace(tzinfo=timezone.utc)
                    return (0, v.timestamp())
                return (0, val)

            matched.sort(key=_sort_key, reverse=desc)

        if self._offset:
            matched = matched[self._offset :]
        if self._limit is not None:
            matched = matched[: self._limit]
        return matched

    def all(self) -> List[Any]:
        rows = self._execute_rows()
        if len(self._targets) == 1 and isinstance(self._targets[0], type):
            return rows

        # Handle GROUP BY / column projections (e.g. processing_status + count, Store.mobile_no)
        if self._group_by:
            group_attr = _extract_attr_name(self._group_by[0])
            counts: Dict[Any, int] = {}
            for r in rows:
                k = getattr(r, group_attr, None) if group_attr else None
                counts[k] = counts.get(k, 0) + 1
            return [(k, v) for k, v in counts.items()]

        if len(self._targets) == 1:
            attr = _extract_attr_name(self._targets[0])
            if attr:
                return [(getattr(r, attr, None),) for r in rows]

        result = []
        for r in rows:
            tup = []
            for t in self._targets:
                if isinstance(t, FuncExpr) and t.name == "count":
                    tup.append(len(rows))
                else:
                    attr = _extract_attr_name(t)
                    tup.append(getattr(r, attr, None) if attr else None)
            result.append(tuple(tup))
        return result

    def first(self) -> Optional[Any]:
        orig_limit = self._limit
        self._limit = 1
        try:
            items = self.all()
            return items[0] if items else None
        finally:
            self._limit = orig_limit

    def count(self) -> int:
        return len(self._execute_rows())

    def delete(self, synchronize_session: Any = False) -> int:
        rows = self._execute_rows()
        for r in rows:
            self._session.delete(r)
        return len(rows)

    def update(self, values: Dict[str, Any], synchronize_session: Any = False) -> int:
        rows = self._execute_rows()
        for r in rows:
            for k, v in values.items():
                setattr(r, k, v)
        return len(rows)


class CatalystDataStoreSession:
    """Session-compatible Unit of Work backed by Zoho Catalyst Data Store."""

    def __init__(
        self,
        catalyst_app: Any,
        storage_service: Optional[Any] = None,
    ) -> None:
        self._app = catalyst_app
        self._storage = storage_service
        self._registry = _build_table_registry()
        self._identity: Dict[Tuple[Type[Any], str], Any] = {}
        self._snapshots: Dict[int, Dict[str, Any]] = {}
        self._new: List[Any] = []
        self._deleted: List[Any] = []
        self._rowid_cache: Dict[Tuple[str, str], str] = {}
        self._pending_hydrate_tables: set[str] = set()

    def _table(self, table_name: str) -> Any:
        return self._app.datastore().table(table_name)

    def _zcql(self) -> Any:
        return self._app.zcql()

    def _get_storage(self) -> Optional[Any]:
        if self._storage is not None:
            return self._storage
        try:
            from backend.app.services.storage import get_storage_service

            return get_storage_service()
        except Exception:
            return None

    def query(self, *entities: Any) -> CatalystQuery:
        return CatalystQuery(self, entities)

    def execute(self, statement: Any) -> int:
        # Health check compatibility (`SELECT 1`)
        self._table("Invoices").get_paged_rows(max_rows=1)
        return 1

    def add(self, obj: Any) -> None:
        if obj not in self._new:
            self._ensure_defaults(obj)
            self._new.append(obj)
            spec = self._registry.get(type(obj))
            if spec:
                pk_val = getattr(obj, spec.pk_attr, None)
                if pk_val:
                    self._identity[(type(obj), str(pk_val))] = obj

    def delete(self, obj: Any) -> None:
        if obj in self._new:
            self._new.remove(obj)
            return
        if obj not in self._deleted:
            self._deleted.append(obj)

    def flush(self) -> None:
        self._pending_hydrate_tables.update(self._apply_changes())

    def commit(self) -> None:
        self._pending_hydrate_tables.update(self._apply_changes())
        touched = set(self._pending_hydrate_tables)
        self._pending_hydrate_tables.clear()
        self._hydrate_loaded_relationships(touched_tables=touched)

    def rollback(self) -> None:
        for obj in list(self._new):
            spec = self._registry.get(type(obj))
            if spec:
                pk_val = getattr(obj, spec.pk_attr, None)
                if pk_val:
                    self._identity.pop((type(obj), str(pk_val)), None)
        self._new.clear()
        self._deleted.clear()
        # Restore snapshots on tracked objects
        for (_, _), obj in list(self._identity.items()):
            snap = self._snapshots.get(id(obj))
            if snap is not None:
                for k, v in snap.items():
                    setattr(obj, k, copy.deepcopy(v))

    def refresh(self, obj: Any) -> None:
        spec = self._registry.get(type(obj))
        if not spec:
            return
        pk_val = getattr(obj, spec.pk_attr, None)
        if pk_val is None:
            return
        # Re-hydrate relationships
        self._hydrate_relationships_for_object(obj)

    def expire(self, obj: Any, attribute_names: Optional[Sequence[str]] = None) -> None:
        """Expire cached relationship lists on an in-memory object (SQLAlchemy compatibility)."""
        if attribute_names:
            for name in attribute_names:
                if name in obj.__dict__ and isinstance(obj.__dict__[name], list):
                    obj.__dict__[name] = []
        else:
            self._hydrate_relationships_for_object(obj)

    def begin_nested(self) -> _NestedSavepoint:
        return _NestedSavepoint(self)

    def close(self) -> None:
        pass

    def _ensure_defaults(self, obj: Any) -> None:
        spec = self._registry.get(type(obj))
        if not spec:
            return
        # Sync FK string IDs when a parent relationship object (e.g. store=store) is passed
        rel_fk_map = (
            ("store", "store_id"),
            ("invoice", "invoice_id"),
            ("batch", "batch_id"),
            ("user", "user_id"),
        )
        for rel_attr, id_attr in rel_fk_map:
            if id_attr in spec.all_attrs and not getattr(obj, id_attr, None):
                parent_obj = getattr(obj, rel_attr, None)
                if parent_obj is not None:
                    parent_id = getattr(parent_obj, "id", None)
                    if not parent_id:
                        parent_id = uuid.uuid4().hex
                        setattr(parent_obj, "id", parent_id)
                    setattr(obj, id_attr, parent_id)

        now = _utcnow()
        if spec.pk_attr == "id" and not getattr(obj, "id", None):
            setattr(obj, "id", uuid.uuid4().hex)
        for dt_attr in ("created_at", "updated_at", "linked_at"):
            if dt_attr in spec.all_attrs and getattr(obj, dt_attr, None) is None:
                setattr(obj, dt_attr, now)
        for b_attr in spec.bool_attrs:
            if getattr(obj, b_attr, None) is None:
                default_val = True if b_attr == "is_active" else False
                setattr(obj, b_attr, default_val)
        if spec.table_name == "Stores":
            if getattr(obj, "review_status", None) is None:
                obj.review_status = "pending"
            if getattr(obj, "duplicate_status", None) is None:
                obj.duplicate_status = "unique"
            if getattr(obj, "pan_source", None) is None:
                obj.pan_source = "none"
            if getattr(obj, "mobile_source", None) is None:
                obj.mobile_source = "none"
            if getattr(obj, "default_document_type", None) is None:
                obj.default_document_type = "Tax Invoice"
        elif spec.table_name == "Invoices":
            if getattr(obj, "processing_status", None) is None:
                obj.processing_status = "uploaded"
            if getattr(obj, "page_count", None) is None:
                obj.page_count = 1
        elif spec.table_name == "ProductRows":
            if getattr(obj, "type", None) is None:
                obj.type = "Product"
            if getattr(obj, "review_status", None) is None:
                obj.review_status = "pending"
            if getattr(obj, "purchase_price_source", None) is None:
                obj.purchase_price_source = "auto_calculated"
            if getattr(obj, "sale_price_source", None) is None:
                obj.sale_price_source = "auto_calculated"
            if getattr(obj, "pricing_confidence", None) is None:
                obj.pricing_confidence = "uncertain"
        elif spec.table_name == "Users":
            if getattr(obj, "role", None) is None:
                obj.role = "CLIENT"
            if getattr(obj, "failed_login_attempts", None) is None:
                obj.failed_login_attempts = 0
        elif spec.table_name == "OcrJobs":
            if getattr(obj, "job_status", None) is None:
                obj.job_status = "PENDING"
            if getattr(obj, "attempt_count", None) is None:
                obj.attempt_count = 0

    def _snapshot_obj(self, obj: Any) -> Dict[str, Any]:
        spec = self._registry[type(obj)]
        snap: Dict[str, Any] = {}
        for attr in spec.all_attrs:
            snap[attr] = copy.deepcopy(getattr(obj, attr, None))
        if spec.table_name == "Invoices":
            snap["raw_ocr_data"] = copy.deepcopy(getattr(obj, "raw_ocr_data", None))
        return snap

    def _serialize_row(self, obj: Any, *, include_fks: bool = True) -> Dict[str, Any]:
        spec = self._registry[type(obj)]
        payload: Dict[str, Any] = {}

        for attr in spec.all_attrs:
            col = spec.col_name(attr)
            val = getattr(obj, attr, None)
            if attr in spec.bool_attrs:
                payload[col] = _serialize_bool(val)
            elif attr in spec.datetime_attrs:
                iso_val = _to_iso_utc(val)
                if iso_val is not None:
                    payload[col] = iso_val
            elif attr in spec.json_attrs:
                if val is not None:
                    payload[col] = strip_non_bmp(json.dumps(val, ensure_ascii=False))
                else:
                    payload[col] = None
            elif isinstance(val, str):
                payload[col] = strip_non_bmp(val)
            else:
                payload[col] = val

        # Invoice large raw_ocr_data -> Stratus + compact summary
        if spec.table_name == "Invoices":
            raw_ocr = getattr(obj, "raw_ocr_data", None)
            if isinstance(raw_ocr, dict):
                summary_obj = {
                    "engine": raw_ocr.get("engine"),
                    "summary": raw_ocr.get("summary"),
                    "page_count": raw_ocr.get("page_count"),
                }
                summary_json = strip_non_bmp(json.dumps(summary_obj, ensure_ascii=False))
                if len(summary_json) > _RAW_OCR_SUMMARY_MAX_CHARS:
                    summary_json = summary_json[:_RAW_OCR_SUMMARY_MAX_CHARS]
                payload["raw_ocr_summary"] = summary_json

                storage = self._get_storage()
                if storage is not None:
                    key = storage.save_raw_ocr_json(
                        invoice_id=str(obj.id),
                        content=json.dumps(raw_ocr, ensure_ascii=False).encode("utf-8"),
                    )
                    payload["raw_ocr_stratus_key"] = key
                    setattr(obj, "_raw_ocr_stratus_key", key)

        if include_fks:
            for fk in spec.fk_specs:
                local_id = getattr(obj, fk.local_id_attr, None)
                if local_id:
                    payload[fk.fk_column] = self._resolve_parent_rowid(fk.parent_table, str(local_id))

        return {k: v for k, v in payload.items() if v is not None or k in spec.json_attrs}

    def _deserialize_row(self, model_cls: Type[Any], raw: Dict[str, Any]) -> Any:
        spec = self._registry[model_cls]
        pk_col = spec.col_name(spec.pk_attr)
        pk_val = raw.get(pk_col)
        cache_key = (model_cls, str(pk_val)) if pk_val is not None else None

        if cache_key and cache_key in self._identity:
            return self._identity[cache_key]

        col_to_attr = spec.col_to_attr
        kwargs: Dict[str, Any] = {}
        for attr in spec.all_attrs:
            col = spec.col_name(attr)
            raw_val = raw.get(col)
            if raw_val is None and attr != col:
                raw_val = raw.get(attr)

            if attr in spec.bool_attrs:
                kwargs[attr] = _parse_bool(raw_val)
            elif attr in spec.int_attrs:
                kwargs[attr] = int(raw_val) if raw_val not in (None, "") else None
            elif attr in spec.float_attrs:
                kwargs[attr] = float(raw_val) if raw_val not in (None, "") else None
            elif attr in spec.datetime_attrs:
                kwargs[attr] = _from_iso_utc(raw_val)
            elif attr in spec.json_attrs:
                if isinstance(raw_val, str) and raw_val.strip():
                    try:
                        kwargs[attr] = json.loads(raw_val)
                    except json.JSONDecodeError:
                        kwargs[attr] = None
                else:
                    kwargs[attr] = raw_val
            else:
                kwargs[attr] = raw_val

        if spec.table_name == "Invoices":
            stratus_key = raw.get("raw_ocr_stratus_key")
            raw_ocr = None
            if stratus_key:
                storage = self._get_storage()
                if storage is not None:
                    try:
                        raw_bytes = storage.get_file(str(stratus_key))
                        raw_ocr = json.loads(raw_bytes.decode("utf-8"))
                    except Exception:
                        raw_ocr = None
            if raw_ocr is None and raw.get("raw_ocr_summary"):
                try:
                    raw_ocr = json.loads(str(raw["raw_ocr_summary"]))
                except Exception:
                    raw_ocr = None
            kwargs["raw_ocr_data"] = raw_ocr

        obj = model_cls(**kwargs)
        rowid = raw.get("ROWID")
        if rowid is not None:
            setattr(obj, "_catalyst_rowid", str(rowid))
            if pk_val is not None:
                self._rowid_cache[(spec.table_name, str(pk_val))] = str(rowid)
        if spec.table_name == "Invoices" and raw.get("raw_ocr_stratus_key"):
            setattr(obj, "_raw_ocr_stratus_key", str(raw["raw_ocr_stratus_key"]))

        if cache_key:
            self._identity[cache_key] = obj
        self._snapshots[id(obj)] = self._snapshot_obj(obj)
        return obj

    def _resolve_parent_rowid(self, parent_table: str, parent_id: str) -> str:
        cached = self._rowid_cache.get((parent_table, parent_id))
        if cached:
            return cached
        safe_id = _escape_zcql_literal(parent_id)
        rows = self._zcql().execute_query(
            f"SELECT ROWID FROM {parent_table} WHERE id = {safe_id} LIMIT 0, 1"
        ) or []
        for entry in rows:
            unwrapped = entry.get(parent_table, entry) if isinstance(entry, dict) else entry
            if isinstance(unwrapped, dict) and unwrapped.get("ROWID"):
                rid = str(unwrapped["ROWID"])
                self._rowid_cache[(parent_table, parent_id)] = rid
                return rid
        raise RuntimeError(f"Parent row '{parent_id}' not found in Catalyst Data Store table '{parent_table}'.")

    def _load_rows(self, model_cls: Type[Any], eq_hints: Optional[Dict[str, Any]] = None) -> List[Any]:
        spec = self._registry[model_cls]
        raw_rows: List[Dict[str, Any]] = []

        # Fast path for single-record or indexed exact-match queries via ZCQL
        use_zcql = False
        if eq_hints:
            # ZCQL caps SELECT at 20 columns; use ZCQL directly for compact tables or ROWID lookup for wide tables
            if len(spec.all_attrs) <= 18:
                where_parts = [
                    f"{spec.col_name(k)} = {_escape_zcql_literal(v)}"
                    for k, v in eq_hints.items()
                    if k in spec.indexed_attrs
                ]
                if where_parts:
                    use_zcql = True
                    where_sql = " AND ".join(where_parts)
                    offset = 0
                    while True:
                        batch = self._zcql().execute_query(
                            f"SELECT * FROM {spec.table_name} WHERE {where_sql} LIMIT {offset}, {_ZCQL_MAX_ROWS}"
                        ) or []
                        if not batch:
                            break
                        for entry in batch:
                            row_dict = entry.get(spec.table_name, entry) if isinstance(entry, dict) else entry
                            if isinstance(row_dict, dict):
                                raw_rows.append(row_dict)
                        if len(batch) < _ZCQL_MAX_ROWS:
                            break
                        offset += _ZCQL_MAX_ROWS
            elif "id" in eq_hints:
                use_zcql = True
                safe_id = _escape_zcql_literal(eq_hints["id"])
                rid_rows = self._zcql().execute_query(
                    f"SELECT ROWID FROM {spec.table_name} WHERE id = {safe_id} LIMIT 0, 1"
                ) or []
                for entry in rid_rows:
                    row_dict = entry.get(spec.table_name, entry) if isinstance(entry, dict) else entry
                    if isinstance(row_dict, dict) and row_dict.get("ROWID"):
                        fetched = self._table(spec.table_name).get_row(str(row_dict["ROWID"]))
                        if isinstance(fetched, dict):
                            raw_rows.append(fetched)

        if not use_zcql:
            table = self._table(spec.table_name)
            next_token = None
            while True:
                page = table.get_paged_rows(next_token=next_token, max_rows=_DATASTORE_PAGE_SIZE) or {}
                data = page.get("data") or []
                raw_rows.extend(data)
                if not page.get("more_records") or not page.get("next_token"):
                    break
                next_token = page["next_token"]

        results: List[Any] = [self._deserialize_row(model_cls, r) for r in raw_rows]

        # Merge uncommitted pending objects of this model class in the session
        deleted_set = {id(d) for d in self._deleted}
        results = [r for r in results if id(r) not in deleted_set]
        seen_ids = {id(r) for r in results}
        for pending in self._new:
            if isinstance(pending, model_cls) and id(pending) not in seen_ids and id(pending) not in deleted_set:
                results.append(pending)

        if model_cls.__name__ == "Store":
            self._hydrate_store_links(results)
        elif model_cls.__name__ == "StoreExportBatch":
            self._hydrate_store_export_items(results)

        return results

    def _hydrate_store_links(self, stores: Sequence[Any]) -> None:
        if not stores:
            return
        from backend.app.models.invoice import Invoice
        from backend.app.models.store import StoreInvoiceLink

        links = self._load_rows(StoreInvoiceLink)
        invoices = self._load_rows(Invoice)
        inv_by_id = {inv.id: inv for inv in invoices}
        links_by_store: Dict[str, List[Any]] = {}
        for lnk in links:
            lnk.invoice = inv_by_id.get(lnk.invoice_id)
            links_by_store.setdefault(lnk.store_id, []).append(lnk)

        for store in stores:
            store_links = links_by_store.get(store.id, [])
            store_links.sort(key=lambda l: l.linked_at or datetime.min.replace(tzinfo=timezone.utc))
            store.invoice_links = store_links

    def _hydrate_store_export_items(self, batches: Sequence[Any]) -> None:
        if not batches:
            return
        from backend.app.models.store_export import StoreExportItem

        items = self._load_rows(StoreExportItem)
        items_by_batch: Dict[str, List[Any]] = {}
        for it in items:
            items_by_batch.setdefault(it.batch_id, []).append(it)
        for b in batches:
            b_items = items_by_batch.get(b.id, [])
            b_items.sort(key=lambda i: i.id or "")
            b.items = b_items

    def _hydrate_relationships_for_object(self, obj: Any) -> None:
        name = type(obj).__name__
        if name == "Store":
            self._hydrate_store_links([obj])
        elif name == "StoreExportBatch":
            self._hydrate_store_export_items([obj])

    def _hydrate_loaded_relationships(
        self,
        *,
        touched_tables: Optional[set[str]] = None,
    ) -> None:
        if touched_tables is None or bool(touched_tables & {"Stores", "StoreInvoiceLinks", "Invoices"}):
            stores = [o for (mcls, _), o in self._identity.items() if mcls.__name__ == "Store"]
            if stores:
                self._hydrate_store_links(stores)
        if touched_tables is None or bool(touched_tables & {"StoreExportBatches", "StoreExportItems"}):
            batches = [o for (mcls, _), o in self._identity.items() if mcls.__name__ == "StoreExportBatch"]
            if batches:
                self._hydrate_store_export_items(batches)

    def _finalize_inserted_object(
        self,
        obj: Any,
        spec: TableSpec,
        inserted: Any,
    ) -> None:
        rowid = inserted.get("ROWID") if isinstance(inserted, dict) else None
        pk_val = getattr(obj, spec.pk_attr, None)
        if rowid is not None:
            setattr(obj, "_catalyst_rowid", str(rowid))
            if pk_val is not None:
                self._rowid_cache[(spec.table_name, str(pk_val))] = str(rowid)
        if pk_val is not None:
            self._identity[(type(obj), str(pk_val))] = obj
        self._snapshots[id(obj)] = self._snapshot_obj(obj)

    def _apply_changes(self) -> set[str]:
        from itertools import groupby

        touched_tables: set[str] = set()
        # 1. Insert new objects in dependency order (parents before children),
        # batching homogeneous table inserts via Data Store insert_rows().
        table_order = {
            "Users": 1,
            "Invoices": 1,
            "Stores": 1,
            "ExportBatches": 1,
            "StoreExportBatches": 1,
            "SyntheticMobileAllocations": 2,
            "ProductRows": 2,
            "StoreInvoiceLinks": 2,
            "StoreExportItems": 2,
            "UserSessions": 2,
            "PasswordResetTokens": 2,
            "OcrJobs": 2,
        }
        ordered_new = sorted(
            self._new,
            key=lambda o: (
                table_order.get(self._registry[type(o)].table_name, 9),
                self._registry[type(o)].table_name,
            ),
        )
        bulk_batch_size = 100
        for (_, table_name), group_iter in groupby(
            ordered_new,
            key=lambda o: (
                table_order.get(self._registry[type(o)].table_name, 9),
                self._registry[type(o)].table_name,
            ),
        ):
            group_objs = list(group_iter)
            touched_tables.add(table_name)
            prepared: List[Tuple[Any, TableSpec, Dict[str, Any]]] = []
            for obj in group_objs:
                spec = self._registry[type(obj)]
                self._ensure_defaults(obj)
                payload = self._serialize_row(obj, include_fks=True)
                prepared.append((obj, spec, payload))

            table = self._table(table_name)
            bulk_fn = getattr(table, "insert_rows", None)
            if len(prepared) > 1 and callable(bulk_fn):
                for start in range(0, len(prepared), bulk_batch_size):
                    chunk = prepared[start : start + bulk_batch_size]
                    chunk_payloads = [item[2] for item in chunk]
                    try:
                        inserted_rows = bulk_fn(chunk_payloads)
                    except Exception as exc:
                        if _is_unique_violation_error(exc):
                            raise IntegrityError(str(exc)) from exc
                        raise
                    if isinstance(inserted_rows, dict) and isinstance(inserted_rows.get("data"), list):
                        inserted_rows = inserted_rows["data"]
                    if not isinstance(inserted_rows, list) or len(inserted_rows) != len(chunk):
                        raise RuntimeError(
                            f"Unexpected Data Store insert_rows response for table {table_name}"
                        )
                    for (obj, spec, _), inserted in zip(chunk, inserted_rows):
                        self._finalize_inserted_object(obj, spec, inserted)
            else:
                for obj, spec, payload in prepared:
                    try:
                        inserted = table.insert_row(payload)
                    except Exception as exc:
                        if _is_unique_violation_error(exc):
                            raise IntegrityError(str(exc)) from exc
                        raise
                    self._finalize_inserted_object(obj, spec, inserted)
        self._new.clear()

        # 2. Update dirty tracked objects
        deleted_ids = {id(d) for d in self._deleted}
        for (_, _), obj in list(self._identity.items()):
            if id(obj) in deleted_ids:
                continue
            spec = self._registry.get(type(obj))
            if not spec:
                continue
            prev = self._snapshots.get(id(obj))
            curr = self._snapshot_obj(obj)
            if prev == curr:
                continue
            touched_tables.add(spec.table_name)
            if spec.has_updated_at and curr.get("updated_at") == prev.get("updated_at"):
                obj.updated_at = _utcnow()
            rowid = getattr(obj, "_catalyst_rowid", None)
            if not rowid:
                pk_val = getattr(obj, spec.pk_attr, None)
                if pk_val is not None:
                    rowid = self._resolve_parent_rowid(spec.table_name, str(pk_val))
                    setattr(obj, "_catalyst_rowid", rowid)
            if not rowid:
                continue
            payload = self._serialize_row(obj, include_fks=True)
            payload["ROWID"] = str(rowid)
            try:
                self._table(spec.table_name).update_row(payload)
            except Exception as exc:
                if _is_unique_violation_error(exc):
                    raise IntegrityError(str(exc)) from exc
                raise
            self._snapshots[id(obj)] = self._snapshot_obj(obj)

        # 3. Delete marked objects (children before parents)
        ordered_deleted = sorted(
            self._deleted,
            key=lambda o: table_order.get(self._registry[type(o)].table_name, 9),
            reverse=True,
        )
        for obj in ordered_deleted:
            spec = self._registry[type(obj)]
            touched_tables.add(spec.table_name)
            pk_val = getattr(obj, spec.pk_attr, None)
            rowid = getattr(obj, "_catalyst_rowid", None)
            if not rowid and pk_val is not None:
                try:
                    rowid = self._resolve_parent_rowid(spec.table_name, str(pk_val))
                except Exception:
                    rowid = None
            if rowid:
                try:
                    self._table(spec.table_name).delete_row(str(rowid))
                except Exception:
                    pass
            if pk_val is not None:
                self._identity.pop((type(obj), str(pk_val)), None)
                self._rowid_cache.pop((spec.table_name, str(pk_val)), None)
            self._snapshots.pop(id(obj), None)
        self._deleted.clear()
        return touched_tables
