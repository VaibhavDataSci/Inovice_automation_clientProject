"""ORM compatibility shim allowing models to run with SQLAlchemy (local SQLite tests)
OR natively on Zoho Catalyst Data Store without requiring SQLAlchemy at runtime.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple


def _use_sqlalchemy() -> bool:
    backend = (os.getenv("DB_BACKEND") or "").strip().lower()
    if backend == "catalyst_datastore":
        return False
    if backend == "sqlite":
        return True
    if os.getenv("X_ZOHO_CATALYST_RESOURCE_ID") or os.getenv("X_ZOHO_CATALYST_LISTEN_PORT"):
        return False
    try:
        import sqlalchemy  # noqa: F401
        return True
    except ImportError:
        return False


USE_SQLALCHEMY = _use_sqlalchemy()


# ---------------------------------------------------------------------------
# Lightweight expression objects for Catalyst Data Store queries
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FilterExpr:
    field: str
    op: str
    value: Any

    def __and__(self, other: "FilterNode") -> "BoolExpr":
        return BoolExpr("AND", [self, other])

    def __or__(self, other: "FilterNode") -> "BoolExpr":
        return BoolExpr("OR", [self, other])

    def __invert__(self) -> "NotExpr":
        return NotExpr(self)


@dataclass(frozen=True)
class BoolExpr:
    op: str  # "AND" | "OR"
    clauses: List[Any]

    def __and__(self, other: Any) -> "BoolExpr":
        return BoolExpr("AND", [self, other])

    def __or__(self, other: Any) -> "BoolExpr":
        return BoolExpr("OR", [self, other])

    def __invert__(self) -> "NotExpr":
        return NotExpr(self)


@dataclass(frozen=True)
class NotExpr:
    clause: Any

    def __and__(self, other: Any) -> "BoolExpr":
        return BoolExpr("AND", [self, other])

    def __or__(self, other: Any) -> "BoolExpr":
        return BoolExpr("OR", [self, other])


@dataclass(frozen=True)
class OrderExpr:
    field: str
    descending: bool = False


@dataclass(frozen=True)
class FuncExpr:
    name: str
    target: Any


FilterNode = FilterExpr | BoolExpr | NotExpr


class _FuncNamespace:
    @staticmethod
    def count(target: Any) -> FuncExpr:
        return FuncExpr("count", target)

    @staticmethod
    def max(target: Any) -> FuncExpr:
        return FuncExpr("max", target)


class CatalystIntegrityError(Exception):
    """Database integrity / unique constraint error raised by Data Store."""


if USE_SQLALCHEMY:
    from sqlalchemy import (
        Boolean,
        Column,
        DateTime,
        Float,
        ForeignKey,
        Index,
        Integer,
        JSON,
        String,
        Text,
        UniqueConstraint,
        func,
        text,
        true,
    )
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session, declarative_base, relationship
else:
    IntegrityError = CatalystIntegrityError  # type: ignore[misc,assignment]
    func = _FuncNamespace()  # type: ignore[assignment]

    def text(sql: str) -> str:  # type: ignore[misc]
        return sql

    def true() -> bool:  # type: ignore[misc]
        return True

    class _TypeStub:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

    String = Integer = Float = Text = Boolean = DateTime = JSON = _TypeStub  # type: ignore[misc,assignment]

    def ForeignKey(*args: Any, **kwargs: Any) -> Any:  # type: ignore[misc]
        return None

    def UniqueConstraint(*args: Any, **kwargs: Any) -> Any:  # type: ignore[misc]
        return None

    def Index(*args: Any, **kwargs: Any) -> Any:  # type: ignore[misc]
        return None

    class Column:  # type: ignore[no-redef]
        """Descriptor supporting both instance attributes and query filter expressions."""

        def __init__(
            self,
            *args: Any,
            primary_key: bool = False,
            default: Any = None,
            server_default: Any = None,
            onupdate: Any = None,
            nullable: bool = True,
            unique: bool = False,
            index: bool = False,
            **kwargs: Any,
        ) -> None:
            self.name: str = ""
            self.primary_key = primary_key
            self.default = default
            self.server_default = server_default
            self.onupdate = onupdate
            self.nullable = nullable
            self.unique = unique
            self.index = index

        def __set_name__(self, owner: type, name: str) -> None:
            self.name = name

        def __get__(self, instance: Any, owner: Any = None) -> Any:
            if instance is None:
                return self
            return instance.__dict__.get(self.name)

        def __set__(self, instance: Any, value: Any) -> None:
            instance.__dict__[self.name] = value

        def __eq__(self, other: Any) -> FilterExpr:  # type: ignore[override]
            return FilterExpr(self.name, "==", other)

        def __ne__(self, other: Any) -> FilterExpr:  # type: ignore[override]
            return FilterExpr(self.name, "!=", other)

        def __lt__(self, other: Any) -> FilterExpr:
            return FilterExpr(self.name, "<", other)

        def __le__(self, other: Any) -> FilterExpr:
            return FilterExpr(self.name, "<=", other)

        def __gt__(self, other: Any) -> FilterExpr:
            return FilterExpr(self.name, ">", other)

        def __ge__(self, other: Any) -> FilterExpr:
            return FilterExpr(self.name, ">=", other)

        def is_(self, other: Any) -> FilterExpr:
            return FilterExpr(self.name, "is", other)

        def is_not(self, other: Any) -> FilterExpr:
            return FilterExpr(self.name, "is_not", other)

        def isnot(self, other: Any) -> FilterExpr:
            return FilterExpr(self.name, "is_not", other)

        def in_(self, values: Iterable[Any]) -> FilterExpr:
            return FilterExpr(self.name, "in", list(values))

        def asc(self) -> OrderExpr:
            return OrderExpr(self.name, descending=False)

        def desc(self) -> OrderExpr:
            return OrderExpr(self.name, descending=True)

    class _RelationshipDescriptor:
        def __init__(self, default_factory: Optional[Callable[[], Any]] = None) -> None:
            self.name = ""
            self.default_factory = default_factory

        def __set_name__(self, owner: type, name: str) -> None:
            self.name = name

        def __get__(self, instance: Any, owner: Any = None) -> Any:
            if instance is None:
                return self
            if self.name not in instance.__dict__:
                instance.__dict__[self.name] = self.default_factory() if self.default_factory else None
            return instance.__dict__[self.name]

        def __set__(self, instance: Any, value: Any) -> None:
            instance.__dict__[self.name] = value

    def relationship(target: str, **kwargs: Any) -> Any:  # type: ignore[no-redef]
        list_rels = {"products", "invoice_links", "items", "sessions", "reset_tokens"}
        return _RelationshipDescriptor(default_factory=list if target in {"ProductRow", "StoreInvoiceLink", "StoreExportItem", "UserSession", "PasswordResetToken"} else None)

    class _BaseModel:
        _columns_meta: Dict[str, Column] = {}

        def __init_subclass__(cls, **kwargs: Any) -> None:
            super().__init_subclass__(**kwargs)
            cols: Dict[str, Column] = {}
            for base in reversed(cls.__mro__):
                for attr_name, attr_val in base.__dict__.items():
                    if isinstance(attr_val, Column):
                        cols[attr_name] = attr_val
            cls._columns_meta = cols

        def __init__(self, **kwargs: Any) -> None:
            for col_name, col in self._columns_meta.items():
                if col_name in kwargs:
                    setattr(self, col_name, kwargs[col_name])
                elif col.default is not None:
                    val = col.default() if callable(col.default) else col.default
                    setattr(self, col_name, val)
                else:
                    setattr(self, col_name, None)
            for k, v in kwargs.items():
                if k not in self._columns_meta:
                    setattr(self, k, v)

    def declarative_base() -> type:  # type: ignore[no-redef]
        return _BaseModel

    Session = Any  # type: ignore[misc,assignment]
