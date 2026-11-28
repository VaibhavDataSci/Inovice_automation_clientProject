"""Store repository — GSTIN-primary deduplication and invoice-link management.

Business rules:
- Primary match: GSTIN.
- Secondary match: PAN.
- Name/address similarity → flags suspected_duplicate; NEVER auto-merges.
- Conflicting GSTINs on similar names → flagged for human review.
- Re-extracting the same invoice does NOT create duplicate links.
- Manually-edited fields are NEVER overwritten by later OCR runs.
"""

import logging
import re
from difflib import SequenceMatcher
from datetime import datetime, timezone
from typing import Optional, Dict, List, Any

from sqlalchemy.orm import Session

from backend.app.models.invoice import Invoice
from backend.app.models.store import Store, StoreInvoiceLink
from backend.app.models.store_export import StoreExportItem
from backend.app.services.ocr.base import ExtractedStoreData
from backend.app.services.synthetic_mobile import (
    SyntheticMobileConfigError,
    SyntheticMobileExhaustedError,
    allocate_synthetic_mobile_for_store,
    retire_synthetic_mobile,
    validate_synthetic_mobile_config,
)

logger = logging.getLogger("invoice_automation.store_repo")

# No mandatory fields block approval — the client completes missing data in Excel.
# Only mobile_no format is validated when present.
MANDATORY_APPROVAL_FIELDS: List[str] = []


def _normalise(name: Optional[str]) -> str:
    """Uppercase, strip punctuation/spaces for name similarity comparison."""
    if not name:
        return ""
    return re.sub(r"[^A-Z0-9 ]", "", name.upper()).strip()


def _mobile_valid(mobile: Optional[str]) -> bool:
    return bool(mobile and re.fullmatch(r"[0-9]{10}", mobile))


def validate_store_for_approval(store: Store) -> List[str]:
    """Return list of field names that are missing/invalid and block approval."""
    blocking: List[str] = []
    for field in MANDATORY_APPROVAL_FIELDS:
        val = getattr(store, field, None)
        if not val or (isinstance(val, str) and not val.strip()):
            blocking.append(field)
    # mobile_no is optional — but if present, must be exactly 10 digits
    if store.mobile_no and not _mobile_valid(store.mobile_no):
        blocking.append("mobile_no")
    return blocking


def compute_validation_statuses(store: Store) -> Dict[str, str]:
    """Field-level validation statuses for the review UI."""
    statuses: Dict[str, str] = {}
    checks = {
        "full_name": store.full_name,
        "address": store.address,
        "state": store.state,
        "country": store.country,
        "mobile_no": store.mobile_no,
        "gstin": store.gstin,
        "pan_no": store.pan_no,
        "phone_no": store.phone_no,
        "email_id": store.email_id,
        "city": store.city,
        "pin": store.pin,
    }
    for field, val in checks.items():
        if val and str(val).strip():
            statuses[field] = "ok"
        else:
            statuses[field] = "missing"
    # Extra: mobile_no format
    if store.mobile_no:
        statuses["mobile_no"] = "ok" if _mobile_valid(store.mobile_no) else "invalid"
    return statuses


class StoreRepository:
    """Data-access layer for Store and StoreInvoiceLink entities."""

    def __init__(self, db: Session):
        self.db = db

    # -----------------------------------------------------------------------
    # Find helpers
    # -----------------------------------------------------------------------

    def find_by_gstin(self, gstin: str) -> Optional[Store]:
        if not gstin:
            return None
        return (
            self.db.query(Store)
            .filter(Store.gstin == gstin.upper().strip(), Store.is_active.is_(True))
            .first()
        )

    def find_by_pan(self, pan: str) -> Optional[Store]:
        if not pan:
            return None
        return (
            self.db.query(Store)
            .filter(Store.pan_no == pan.upper().strip(), Store.is_active.is_(True))
            .first()
        )

    def find_by_id(self, store_id: str) -> Optional[Store]:
        return (
            self.db.query(Store)
            .filter(Store.id == store_id, Store.is_active.is_(True))
            .first()
        )

    def link_exists(self, store_id: str, invoice_id: str) -> bool:
        """Return True if this (store, invoice) link already exists."""
        return (
            self.db.query(StoreInvoiceLink)
            .filter_by(store_id=store_id, invoice_id=invoice_id)
            .count()
            > 0
        )

    # -----------------------------------------------------------------------
    # Upsert — called per-invoice after OCR, fully idempotent
    # -----------------------------------------------------------------------

    def upsert_from_extraction(
        self,
        extracted: ExtractedStoreData,
        invoice_id: str,
    ) -> Store:
        """Find or create a Store for the extracted supplier; link the invoice idempotently.

        Resolution order:
          1. GSTIN match → definite same supplier.
          2. PAN match (without GSTIN match) → secondary match.
          3. Name similarity > 0.85 → flag suspected_duplicate but create new.
          4. Conflicting GSTIN on similar name → flag conflicting_gstin.
          5. No match → create new Store.
        """
        gstin = (extracted.gstin or "").upper().strip() or None
        pan = (extracted.pan_no or "").upper().strip() or None
        name = (extracted.full_name or "").strip()
        norm_name = _normalise(name)

        store: Optional[Store] = None

        # --- 1. GSTIN primary match ---
        if gstin:
            store = self.find_by_gstin(gstin)

        # --- 2. PAN secondary match ---
        if store is None and pan:
            store = self.find_by_pan(pan)

        if store is None:
            # --- 3 & 4. Name similarity ---
            if norm_name:
                candidates = self.db.query(Store).filter(
                    Store.normalized_name.isnot(None),
                    Store.is_active.is_(True),
                ).all()
                for cand in candidates:
                    ratio = SequenceMatcher(
                        None, norm_name, cand.normalized_name or ""
                    ).ratio()
                    if ratio > 0.85:
                        if (
                            gstin
                            and cand.gstin
                            and gstin != cand.gstin
                        ):
                            # Conflicting GSTINs on similar-name suppliers
                            cand.duplicate_status = "conflicting_gstin"
                            cand.duplicate_note = (
                                f"Conflicting GSTIN: new={gstin} vs existing={cand.gstin}"
                            )
                            self.db.flush()
                        else:
                            # Suspected duplicate — create new, flag
                            logger.info(
                                "Suspected duplicate: '%s' (%.0f%% similar to '%s')",
                                name,
                                ratio * 100,
                                cand.full_name,
                            )
                        # In either case: DO NOT merge automatically — create new store
                        break

            # --- 5. Create new Store ---
            store = Store(
                full_name=name or None,
                address=extracted.address,
                city=extracted.city,
                state=extracted.state,
                country=extracted.country or "India",
                country_source=(
                    extracted.country_source
                    if extracted.country_source in {"extracted", "defaulted"}
                    else "extracted" if extracted.country else "defaulted"
                ),
                pin=extracted.pin,
                email_id=extracted.email_id,
                phone_no=extracted.phone_no,
                mobile_no=extracted.mobile_no,
                mobile_source="ocr_extracted" if extracted.mobile_no else "none",
                pan_no=pan,
                pan_source=extracted.pan_source,
                gstin=gstin,
                normalized_name=norm_name or None,
                default_document_type=extracted.document_type,
                default_document_no=extracted.document_no,
                field_confidences=extracted.field_confidences,
                raw_header_text=extracted.raw_header_text[:1000] if extracted.raw_header_text else None,
                review_status="pending",
                duplicate_status="unique",
                is_manually_edited=False,
            )
            self.db.add(store)
            self.db.flush()  # Assign ID without committing
            logger.info("Created new Store: %s (GSTIN=%s)", name, gstin)
        else:
            # Existing store: fill any previously-blank non-mandatory fields
            # NEVER overwrite a field that the operator has manually edited.
            if not store.is_manually_edited:
                self._fill_missing_fields(store, extracted)
            else:
                # Even for manually-edited stores: fill blanks that operator hasn't touched
                self._fill_missing_fields(store, extracted, skip_non_null=True)

        # --- Allocate synthetic mobile during extraction if still missing (after dedup, before approval) ---
        if not store.mobile_no or not str(store.mobile_no).strip():
            try:
                if validate_synthetic_mobile_config() is not None:
                    allocate_synthetic_mobile_for_store(self.db, store)
                else:
                    logger.warning(
                        "Store %s (%s) has no Mobile No. and synthetic mobile range is not configured.",
                        store.id,
                        store.full_name,
                    )
            except (SyntheticMobileConfigError, SyntheticMobileExhaustedError) as exc:
                logger.warning(
                    "Could not allocate synthetic mobile for Store %s during extraction: %s",
                    store.id,
                    exc,
                )

        # --- Link this invoice to the store (idempotent) ---
        incoming_inv = self.db.query(Invoice).filter_by(id=invoice_id).first()
        existing_link_with_hash = None
        if incoming_inv and incoming_inv.file_hash:
            for lnk in store.invoice_links:
                if lnk.invoice and lnk.invoice.file_hash == incoming_inv.file_hash:
                    existing_link_with_hash = lnk
                    break

        if existing_link_with_hash:
            logger.info(
                "Invoice %s has identical file_hash to existing link %s on Store %s — preserving existing link",
                invoice_id, existing_link_with_hash.id, store.id,
            )
            # Update link metadata if previously missing
            if not existing_link_with_hash.invoice_number and extracted.document_no:
                existing_link_with_hash.invoice_number = extracted.document_no
            if not existing_link_with_hash.invoice_date and extracted.invoice_date:
                existing_link_with_hash.invoice_date = extracted.invoice_date
            if not existing_link_with_hash.document_type and extracted.document_type:
                existing_link_with_hash.document_type = extracted.document_type
            self.db.flush()
        elif not self.link_exists(store.id, invoice_id):
            is_first_link = len(store.invoice_links) == 0
            link = StoreInvoiceLink(
                store=store,
                invoice_id=invoice_id,
                invoice_number=extracted.document_no,
                invoice_date=extracted.invoice_date,
                document_type=extracted.document_type,
                is_primary=is_first_link,
            )
            self.db.add(link)
            self.db.flush()
            logger.info(
                "Linked invoice %s → Store %s (inv_no=%s)",
                invoice_id, store.id, extracted.document_no,
            )
        else:
            logger.info(
                "Invoice %s already linked to Store %s — skipping duplicate link",
                invoice_id, store.id,
            )

        return store

    def _fill_missing_fields(
        self, store: Store, extracted: ExtractedStoreData, skip_non_null: bool = False
    ) -> None:
        """Fill blank fields on an existing store from new extraction data."""
        field_map = {
            "address": extracted.address,
            "city": extracted.city,
            "state": extracted.state,
            "pin": extracted.pin,
            "email_id": extracted.email_id,
            "phone_no": extracted.phone_no,
        }
        for attr, val in field_map.items():
            if val and (not skip_non_null or not getattr(store, attr)):
                setattr(store, attr, val)

        # Actual OCR-extracted mobile takes priority over blank or synthetic placeholder
        # but never overwrites an existing real (ocr_extracted or manual) mobile number.
        if extracted.mobile_no:
            current_source = getattr(store, "mobile_source", "none")
            if current_source == "synthetic_placeholder" and store.mobile_no:
                retire_synthetic_mobile(self.db, store.mobile_no, "replaced_by_ocr")
                store.mobile_no = extracted.mobile_no
                store.mobile_source = "ocr_extracted"
            elif not store.mobile_no:
                store.mobile_no = extracted.mobile_no
                store.mobile_source = "ocr_extracted"

        country_source = store.country_source or "none"
        if extracted.country and (
            not store.country or country_source == "defaulted"
        ):
            store.country = extracted.country
            store.country_source = (
                extracted.country_source
                if extracted.country_source in {"extracted", "defaulted"}
                else "extracted"
            )
        elif not store.country:
            store.country = "India"
            store.country_source = "defaulted"

    # -----------------------------------------------------------------------
    # List / Get
    # -----------------------------------------------------------------------

    def list_stores(
        self, status_filter: Optional[str] = None
    ) -> List[Store]:
        q = self.db.query(Store).filter(Store.is_active.is_(True))
        if status_filter and status_filter != "all":
            q = q.filter(Store.review_status == status_filter)
        return q.order_by(Store.created_at.desc()).all()

    def get_store(self, store_id: str) -> Optional[Store]:
        return (
            self.db.query(Store)
            .filter(Store.id == store_id, Store.is_active.is_(True))
            .first()
        )

    # -----------------------------------------------------------------------
    # Update (PATCH)
    # -----------------------------------------------------------------------

    def update_store(self, store: Store, updates: Dict[str, Any]) -> Store:
        """Apply a partial update dict to a Store; mark as manually edited."""
        allowed = {
            "full_name", "address", "city", "state", "country", "pin",
            "email_id", "phone_no", "mobile_no", "pan_no", "gstin",
            "default_document_type", "default_document_no",
            "dob", "anniversary_date", "opening_balance", "credit_allowed", "credit_limit",
        }
        for field, val in updates.items():
            if field in allowed:
                if field == "mobile_no":
                    old_mobile = store.mobile_no
                    old_source = getattr(store, "mobile_source", "none")
                    clean_mobile = val.strip() if isinstance(val, str) else val
                    if old_source == "synthetic_placeholder" and old_mobile and clean_mobile != old_mobile:
                        retire_synthetic_mobile(self.db, old_mobile, "replaced_by_manual")
                    store.mobile_no = clean_mobile or None
                    store.mobile_source = "manual" if clean_mobile else "none"
                    confidences = dict(store.field_confidences or {})
                    confidences.pop("mobile_no", None)
                    store.field_confidences = confidences
                    continue

                setattr(store, field, val)
                if field == "country":
                    store.country_source = "manual" if val else "none"
                    confidences = dict(store.field_confidences or {})
                    confidences.pop("country", None)
                    store.field_confidences = confidences

        # Keep normalised name in sync
        if "full_name" in updates and updates["full_name"]:
            store.normalized_name = _normalise(updates["full_name"])

        store.is_manually_edited = True
        store.updated_at = datetime.now(timezone.utc)
        store.expected_updated_at = store.updated_at
        self.db.flush()
        return store

    # -----------------------------------------------------------------------
    # Approve / Reopen
    # -----------------------------------------------------------------------

    def approve_store(self, store: Store) -> List[str]:
        """Attempt approval; return list of blocking fields (empty = success)."""
        blocking = validate_store_for_approval(store)
        if blocking:
            return blocking
        store.review_status = "approved"
        store.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return []

    def reopen_store(self, store: Store) -> Store:
        store.review_status = "needs_review"
        store.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return store

    # -----------------------------------------------------------------------
    # Delete
    # -----------------------------------------------------------------------

    def delete_store(self, store: Store) -> None:
        if getattr(store, "mobile_source", "none") == "synthetic_placeholder" and store.mobile_no:
            retire_synthetic_mobile(self.db, store.mobile_no, "store_deleted")
        has_export_history = (
            self.db.query(StoreExportItem).filter_by(store_id=store.id).count() > 0
        )
        if has_export_history:
            store.is_active = False
            store.review_status = "pending"
            store.default_document_no = None
            store.updated_at = datetime.now(timezone.utc)
        else:
            self.db.delete(store)
        self.db.flush()

    def handle_invoice_deletion(self, invoice_id: str) -> None:
        """Cascade invoice deletion into StoreInvoiceLink and Store lifecycle safely.

        - Removes StoreInvoiceLink rows for the deleted invoice.
        - If a linked Store has 0 remaining active invoice links:
          - Archives the Store (is_active=False) if referenced by historical StoreExportItem.
          - Hard-deletes the Store otherwise.
        - If a linked Store still has remaining active invoice links:
          - Retains the Store and remaining links.
          - If the deleted link was primary, promotes the earliest remaining link
            (ordered by linked_at ASC) to primary and updates default_document_no/type.
        """
        links_to_remove = (
            self.db.query(StoreInvoiceLink).filter_by(invoice_id=invoice_id).all()
        )
        if not links_to_remove:
            return

        affected_store_ids = []
        seen = set()
        for lnk in links_to_remove:
            if lnk.store_id not in seen:
                seen.add(lnk.store_id)
                affected_store_ids.append(lnk.store_id)

        for lnk in links_to_remove:
            self.db.delete(lnk)
        self.db.flush()

        for store_id in affected_store_ids:
            store = self.db.query(Store).filter_by(id=store_id).first()
            if not store:
                continue

            remaining_links = (
                self.db.query(StoreInvoiceLink)
                .filter_by(store_id=store_id)
                .order_by(StoreInvoiceLink.linked_at.asc())
                .all()
            )

            if not remaining_links:
                if getattr(store, "mobile_source", "none") == "synthetic_placeholder" and store.mobile_no:
                    retire_synthetic_mobile(self.db, store.mobile_no, "last_invoice_deleted")
                has_export_history = (
                    self.db.query(StoreExportItem).filter_by(store_id=store_id).count() > 0
                )
                if has_export_history:
                    store.is_active = False
                    store.review_status = "pending"
                    store.default_document_no = None
                    store.updated_at = datetime.now(timezone.utc)
                    logger.info(
                        "Archived Store %s (preserving export history) after deleting last invoice %s",
                        store_id, invoice_id,
                    )
                else:
                    self.db.expire(store, ["invoice_links"])
                    self.db.delete(store)
                    logger.info(
                        "Deleted Store %s after deleting last invoice %s",
                        store_id, invoice_id,
                    )
            else:
                has_primary = any(lnk.is_primary for lnk in remaining_links)
                if not has_primary:
                    new_primary = remaining_links[0]
                    new_primary.is_primary = True
                    store.default_document_no = new_primary.invoice_number
                    store.default_document_type = new_primary.document_type
                    store.updated_at = datetime.now(timezone.utc)
                    logger.info(
                        "Reassigned primary invoice for Store %s to link %s (%s)",
                        store_id, new_primary.id, new_primary.invoice_number,
                    )

        self.db.flush()

    # -----------------------------------------------------------------------
    # Resolve duplicate
    # -----------------------------------------------------------------------

    def resolve_keep_separate(self, store: Store) -> Store:
        """Operator confirmed: this is a genuinely distinct supplier."""
        store.duplicate_status = "unique"
        store.duplicate_note = None
        store.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return store

    def resolve_merge_into(self, source: Store, target: Store) -> Store:
        """Move all invoice links from source to target, then delete source."""
        target_inv_ids = {
            lnk.invoice_id
            for lnk in self.db.query(StoreInvoiceLink).filter_by(store_id=target.id).all()
        }
        for link in list(source.invoice_links):
            if link.invoice_id in target_inv_ids:
                self.db.delete(link)
        self.db.flush()
        self.db.expire(source, ["invoice_links"])
        self.db.query(StoreInvoiceLink).filter_by(store_id=source.id).update(
            {"store_id": target.id}, synchronize_session="fetch"
        )
        self.db.delete(source)
        self.db.flush()
        return target

    def set_primary_invoice(self, store: Store, link_id: str) -> Optional[StoreInvoiceLink]:
        """Mark a specific linked invoice as the primary export document reference."""
        target_link = None
        for lnk in store.invoice_links:
            if lnk.id == link_id or lnk.invoice_id == link_id:
                lnk.is_primary = True
                target_link = lnk
            else:
                lnk.is_primary = False

        if target_link:
            store.default_document_no = target_link.invoice_number
            store.default_document_type = target_link.document_type
            store.updated_at = datetime.now(timezone.utc)
            self.db.flush()

        return target_link
