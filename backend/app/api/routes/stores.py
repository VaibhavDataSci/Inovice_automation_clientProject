"""Store Details API routes — Track 2.

Endpoints:
    GET    /api/stores                       List all stores (optionally filtered by status)
    GET    /api/stores/{store_id}            Get a single store with linked invoices
    PATCH  /api/stores/{store_id}            Update store fields (manual corrections)
    POST   /api/stores/{store_id}/approve    Approve a store record
    POST   /api/stores/{store_id}/reopen     Reopen an approved store for correction
    POST   /api/stores/{store_id}/resolve-duplicate  Resolve duplicate/conflicting status
    DELETE /api/stores/{store_id}            Delete a store record
"""

import logging
from datetime import timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from backend.app.orm_compat import Session

from backend.app.database import get_db
from backend.app.models.store import Store
from backend.app.schemas.store import (
    StoreListResponse,
    StoreResponse,
    StoreUpdate,
    ResolveDuplicateRequest,
)
from backend.app.services.store_repository import (
    StoreRepository,
    compute_validation_statuses,
    validate_store_for_approval,
)
from backend.app.services.synthetic_mobile import (
    SyntheticMobileConfigError,
    validate_synthetic_mobile_config,
)

logger = logging.getLogger("invoice_automation.stores")
router = APIRouter(prefix="/stores", tags=["Store Details"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_store_or_404(store_id: str, db: Session) -> Store:
    store = db.query(Store).filter(Store.id == store_id, Store.is_active.is_(True)).first()
    if not store:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store not found")
    return store


def _build_response(store: Store) -> StoreResponse:
    """Build StoreResponse with computed validation_statuses and blocking_fields."""
    val_statuses = compute_validation_statuses(store)
    blocking = validate_store_for_approval(store)

    mobile_config_warning: Optional[str] = None
    if not store.mobile_no or not str(store.mobile_no).strip():
        try:
            cfg = validate_synthetic_mobile_config()
            if cfg is None:
                mobile_config_warning = (
                    "Automatic synthetic mobile allocation is disabled "
                    "(SYNTHETIC_MOBILE_START / SYNTHETIC_MOBILE_END not configured). "
                    "Configure an approved range or enter a 10-digit mobile number manually."
                )
            else:
                mobile_config_warning = (
                    "Mobile number not assigned. Re-extract invoice or enter a 10-digit mobile number manually."
                )
        except SyntheticMobileConfigError as exc:
            mobile_config_warning = f"Synthetic mobile configuration error: {exc}"

    # Build linked_invoices from ORM relationship
    links = []
    for lnk in (store.invoice_links or []):
        # Guard against orphan links where invoice no longer exists in database
        if lnk.invoice is None:
            continue
        links.append({
            "id": lnk.id,
            "invoice_id": lnk.invoice_id,
            "invoice_number": lnk.invoice_number,
            "invoice_date": lnk.invoice_date,
            "document_type": lnk.document_type,
            "is_primary": lnk.is_primary,
            "filename": lnk.invoice.filename if lnk.invoice else None,
            "file_hash": lnk.invoice.file_hash if lnk.invoice else None,
            "linked_at": lnk.linked_at,
        })

    data = {
        "id": store.id,
        "full_name": store.full_name,
        "address": store.address,
        "city": store.city,
        "state": store.state,
        "country": store.country,
        "pin": store.pin,
        "email_id": store.email_id,
        "phone_no": store.phone_no,
        "mobile_no": store.mobile_no,
        "pan_no": store.pan_no,
        "pan_source": store.pan_source,
        "country_source": getattr(store, "country_source", None),
        "mobile_source": getattr(store, "mobile_source", "none"),
        "gstin": store.gstin,
        "default_document_type": store.default_document_type,
        "default_document_no": store.default_document_no,
        "dob": store.dob,
        "anniversary_date": store.anniversary_date,
        "opening_balance": store.opening_balance,
        "credit_allowed": store.credit_allowed,
        "credit_limit": store.credit_limit,
        "review_status": store.review_status,
        "duplicate_status": store.duplicate_status,
        "duplicate_note": store.duplicate_note,
        "is_manually_edited": store.is_manually_edited,
        "validation_statuses": val_statuses,
        "blocking_fields": blocking,
        "mobile_config_warning": mobile_config_warning,
        "field_confidences": store.field_confidences or {},
        "raw_header_text": store.raw_header_text,
        "linked_invoices": links,
        "created_at": store.created_at,
        "updated_at": store.updated_at,
    }
    return StoreResponse.model_validate(data)


# ---------------------------------------------------------------------------
# GET /api/stores
# ---------------------------------------------------------------------------

@router.get("", response_model=StoreListResponse, summary="List all store/supplier records")
def list_stores(
    status_filter: str = Query("all", alias="status"),
    db: Session = Depends(get_db),
):
    """Return all Store records, optionally filtered by review_status.

    Valid status values: all | pending | needs_review | approved
    """
    repo = StoreRepository(db)
    stores = repo.list_stores(
        status_filter=None if status_filter == "all" else status_filter
    )

    # Status summary counts
    all_stores = repo.list_stores()
    summary = {"all": len(all_stores), "pending": 0, "needs_review": 0, "approved": 0}
    for s in all_stores:
        if s.review_status in summary:
            summary[s.review_status] += 1

    return StoreListResponse(
        total=len(stores),
        items=[_build_response(s) for s in stores],
        status_summary=summary,
    )


# ---------------------------------------------------------------------------
# GET /api/stores/{store_id}
# ---------------------------------------------------------------------------

@router.get("/{store_id}", response_model=StoreResponse, summary="Get a store record")
def get_store(store_id: str, db: Session = Depends(get_db)):
    store = _get_store_or_404(store_id, db)
    return _build_response(store)


# ---------------------------------------------------------------------------
# PATCH /api/stores/{store_id}
# ---------------------------------------------------------------------------

@router.patch(
    "/{store_id}",
    response_model=StoreResponse,
    summary="Update (correct) store fields",
)
def update_store(
    store_id: str,
    payload: StoreUpdate,
    db: Session = Depends(get_db),
):
    """Apply partial corrections to a store record.

    - Marks is_manually_edited = True.
    - Manually-edited stores will not be silently overwritten by future OCR runs.
    - Optimistic concurrency: supply expected_updated_at to guard against conflicts.
    """
    store = _get_store_or_404(store_id, db)

    # Optimistic concurrency check
    if payload.expected_updated_at and store.updated_at:
        store_time = store.updated_at.replace(tzinfo=timezone.utc) if store.updated_at.tzinfo is None else store.updated_at
        exp_time = payload.expected_updated_at.replace(tzinfo=timezone.utc) if payload.expected_updated_at.tzinfo is None else payload.expected_updated_at
        if (store_time - exp_time).total_seconds() > 0.05:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Conflict: this record was modified by another session. Please refresh.",
            )

    updates = payload.model_dump(exclude_unset=True, exclude={"expected_updated_at"})
    repo = StoreRepository(db)
    repo.update_store(store, updates)
    db.commit()
    db.refresh(store)
    return _build_response(store)


# ---------------------------------------------------------------------------
# POST /api/stores/{store_id}/approve
# ---------------------------------------------------------------------------

@router.post(
    "/{store_id}/approve",
    response_model=StoreResponse,
    summary="Approve a store record for export",
)
def approve_store(store_id: str, db: Session = Depends(get_db)):
    """Mark a store as approved.

    No mandatory fields block approval.
    If mobile_no is present, it must be exactly 10 digits.
    """
    store = _get_store_or_404(store_id, db)

    if store.review_status == "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Store is already approved.",
        )

    repo = StoreRepository(db)
    blocking = repo.approve_store(store)
    if blocking:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Cannot approve: mandatory fields missing or invalid.",
                "blocking_fields": blocking,
            },
        )

    db.commit()
    db.refresh(store)
    return _build_response(store)


# ---------------------------------------------------------------------------
# POST /api/stores/{store_id}/reopen
# ---------------------------------------------------------------------------

@router.post(
    "/{store_id}/reopen",
    response_model=StoreResponse,
    summary="Reopen an approved store for correction",
)
def reopen_store(store_id: str, db: Session = Depends(get_db)):
    store = _get_store_or_404(store_id, db)
    if store.review_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Store is not in approved status.",
        )
    repo = StoreRepository(db)
    repo.reopen_store(store)
    db.commit()
    db.refresh(store)
    return _build_response(store)


# ---------------------------------------------------------------------------
# POST /api/stores/{store_id}/resolve-duplicate
# ---------------------------------------------------------------------------

@router.post(
    "/{store_id}/resolve-duplicate",
    response_model=StoreResponse,
    summary="Resolve a suspected or conflicting duplicate supplier",
)
def resolve_duplicate(
    store_id: str,
    payload: ResolveDuplicateRequest,
    db: Session = Depends(get_db),
):
    """Operator resolves a duplicate flag.

    action='keep_separate'  — confirms the two suppliers are distinct. Clears the flag.
    action='merge_into'     — moves all invoice links to target_store_id, deletes this store.
    """
    store = _get_store_or_404(store_id, db)
    repo = StoreRepository(db)

    if payload.action == "keep_separate":
        repo.resolve_keep_separate(store)
        db.commit()
        db.refresh(store)
        return _build_response(store)

    # merge_into
    if not payload.target_store_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="target_store_id is required for action='merge_into'",
        )
    target = (
        db.query(Store)
        .filter(Store.id == payload.target_store_id, Store.is_active.is_(True))
        .first()
    )
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Target store {payload.target_store_id} not found",
        )

    repo.resolve_merge_into(store, target)
    db.commit()
    merged_target = db.query(Store).filter_by(id=payload.target_store_id).first()
    return _build_response(merged_target)


# ---------------------------------------------------------------------------
# DELETE /api/stores/{store_id}
# ---------------------------------------------------------------------------

@router.delete(
    "/{store_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a store record",
)
def delete_store(store_id: str, db: Session = Depends(get_db)):
    store = _get_store_or_404(store_id, db)
    repo = StoreRepository(db)
    repo.delete_store(store)
    db.commit()


# ---------------------------------------------------------------------------
# POST /api/stores/{store_id}/set-primary-invoice/{link_id}
# ---------------------------------------------------------------------------

@router.post(
    "/{store_id}/set-primary-invoice/{link_id}",
    response_model=StoreResponse,
    summary="Set which linked invoice provides the export document reference",
)
def set_primary_invoice(
    store_id: str,
    link_id: str,
    db: Session = Depends(get_db),
):
    """Operator selects which linked invoice provides the default Document No. and Document Type for export."""
    store = _get_store_or_404(store_id, db)
    repo = StoreRepository(db)
    target_link = repo.set_primary_invoice(store, link_id)
    if not target_link:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Linked invoice reference {link_id} not found on store {store_id}",
        )
    db.commit()
    db.refresh(store)
    return _build_response(store)
