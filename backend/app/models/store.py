"""Store and StoreInvoiceLink database models — Track 2: Store Details.

Business rules enforced here:
- One Store record per unique supplier (deduplicated by GSTIN primary, PAN secondary).
- Multiple invoices may link to one Store via StoreInvoiceLink (many-to-one).
- Linking an additional invoice NEVER overwrites the store's extracted data.
- Pan provenance (extracted vs derived_from_gstin) is preserved in a dedicated column.
- Country defaults to India when not found on invoice; provenance tracked via country_source.
- Approval requires: full_name, address, state, country to be non-empty.
- Mobile No is optional; if present it must be exactly 10 digits.
"""

import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    String,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    JSON,
    UniqueConstraint,
    Index,
    true,
)
from sqlalchemy.orm import relationship
from backend.app.database import Base


def _uuid() -> str:
    return uuid.uuid4().hex


class Store(Base):
    """Unique supplier/store entity, deduplicated across invoices."""

    __tablename__ = "stores"

    id = Column(String(36), primary_key=True, default=_uuid, index=True)

    # -----------------------------------------------------------------------
    # 18-Column cust.xlsx fields
    # -----------------------------------------------------------------------
    # Col 1 (A): Full Name* (Max 50) — mandatory for approval
    full_name = Column(String(50), nullable=True)

    # Col 2 (B): Address* (Max 200) — mandatory for approval
    address = Column(String(200), nullable=True)

    # Col 3 (C): City (Max 50)
    city = Column(String(50), nullable=True)

    # Col 4 (D): State* (Max 50) — mandatory for approval
    state = Column(String(50), nullable=True)

    # Col 5 (E): Country* (Max 50) — mandatory for approval; defaults to India when not on invoice
    country = Column(String(50), nullable=True)

    # Col 6 (F): PIN (Max 6, numeric)
    pin = Column(String(6), nullable=True)

    # Col 7 (G): Email ID (Max 50)
    email_id = Column(String(50), nullable=True)

    # Col 8 (H): Phone No (Max 12, numeric digits)
    phone_no = Column(String(12), nullable=True)

    # Col 9 (I): Mobile No (Max 10, exactly 10 digits) — optional; validated if present
    mobile_no = Column(String(10), nullable=True)

    # Col 10 (J): PAN No (Max 10)
    pan_no = Column(String(10), nullable=True)

    # Col 11 (K): GSTIN (Max 15) — primary deduplication key
    gstin = Column(String(15), nullable=True, index=True)

    # Col 12 (L): Document Type (default "Tax Invoice")
    default_document_type = Column(String(50), nullable=True, default="Tax Invoice")

    # Col 13 (M): Document No — operator selects source invoice on export
    default_document_no = Column(String(50), nullable=True)

    # Col 14 (N): Date of Birth — blank for commercial entities
    dob = Column(String(50), nullable=True)

    # Col 15 (O): Anniversary Date — blank unless operator enters
    anniversary_date = Column(String(50), nullable=True)

    # Col 16 (P): Opening Balance — blank unless operator enters
    opening_balance = Column(Float, nullable=True)

    # Col 17 (Q): Credit Allowed (Y/N)
    credit_allowed = Column(String(1), nullable=True)

    # Col 18 (R): Credit Limit — blank unless operator enters
    credit_limit = Column(Float, nullable=True)

    # -----------------------------------------------------------------------
    # Extraction provenance fields (internal — not exported to cust.xlsx)
    # -----------------------------------------------------------------------
    # "extracted" | "derived_from_gstin" | "manual" | "none"
    pan_source = Column(String(30), nullable=False, default="none")

    # Country provenance: "extracted" | "defaulted" | "manual" | "none"
    country_source = Column(String(20), nullable=True, default="none")

    # Mobile provenance: "ocr_extracted" | "manual" | "synthetic_placeholder" | "none"
    mobile_source = Column(String(30), nullable=False, default="none", server_default="none")

    # Normalised name for similarity matching (uppercase, stripped)
    normalized_name = Column(String(50), nullable=True, index=True)

    # Field-level extraction confidence map (JSON)
    field_confidences = Column(JSON, nullable=True)

    # Raw OCR header text snapshot for operator review
    raw_header_text = Column(String(1000), nullable=True)

    # -----------------------------------------------------------------------
    # Review lifecycle
    # -----------------------------------------------------------------------
    # "pending" | "needs_review" | "approved"
    review_status = Column(String(20), nullable=False, default="pending", index=True)

    # "unique" | "suspected_duplicate" | "conflicting_gstin"
    duplicate_status = Column(String(30), nullable=False, default="unique")
    duplicate_note = Column(String(500), nullable=True)

    # True once the operator has manually edited any field
    is_manually_edited = Column(Boolean, nullable=False, default=False)

    # Active lifecycle flag: False when archived after its last source invoice is deleted
    # (preserved only for historical StoreExportItem foreign-key integrity)
    is_active = Column(Boolean, nullable=False, default=True, server_default=true(), index=True)

    # Optimistic concurrency: set to updated_at on every write
    expected_updated_at = Column(DateTime(timezone=True), nullable=True)

    # Timestamps
    created_at = Column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # -----------------------------------------------------------------------
    # Relationships
    # -----------------------------------------------------------------------
    invoice_links = relationship(
        "StoreInvoiceLink",
        back_populates="store",
        cascade="all, delete-orphan",
        order_by="StoreInvoiceLink.linked_at",
    )

    __table_args__ = (
        Index("ix_stores_gstin_unique", "gstin", unique=False),  # Queried frequently
    )

    def __repr__(self) -> str:
        return f"<Store id={self.id} name={self.full_name} gstin={self.gstin} status={self.review_status}>"


class StoreInvoiceLink(Base):
    """Junction table linking one Store to one Invoice.

    Preserves every invoice-to-store association without overwriting store data.
    """

    __tablename__ = "store_invoice_links"

    id = Column(String(36), primary_key=True, default=_uuid)
    store_id = Column(
        String(36),
        ForeignKey("stores.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    invoice_id = Column(
        String(36),
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Invoice number extracted from this specific invoice page
    invoice_number = Column(String(50), nullable=True)
    invoice_date = Column(String(50), nullable=True)
    document_type = Column(String(50), nullable=True)
    # Marks the invoice that provides the default Document No for export
    is_primary = Column(Boolean, nullable=False, default=False)
    linked_at = Column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    # -----------------------------------------------------------------------
    # Relationships
    # -----------------------------------------------------------------------
    store = relationship("Store", back_populates="invoice_links")
    invoice = relationship("Invoice")

    __table_args__ = (
        # Prevent duplicate links for the same (store, invoice) pair
        UniqueConstraint("store_id", "invoice_id", name="uq_store_invoice_link"),
    )

    def __repr__(self) -> str:
        return (
            f"<StoreInvoiceLink store={self.store_id} invoice={self.invoice_id} "
            f"no={self.invoice_number}>"
        )


class SyntheticMobileAllocation(Base):
    """Permanent registry of allocated and retired 10-digit synthetic mobile identifiers.

    - Enforces database-level uniqueness via PRIMARY KEY on mobile_no.
    - Tracks active vs. retired status so a replaced synthetic identifier is never reused.
    """

    __tablename__ = "synthetic_mobile_allocations"

    mobile_no = Column(String(10), primary_key=True)
    store_id = Column(String(36), ForeignKey("stores.id", ondelete="SET NULL"), nullable=True, index=True)
    # "active" | "retired"
    status = Column(String(20), nullable=False, default="active", index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    retired_at = Column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return f"<SyntheticMobileAllocation mobile={self.mobile_no} store={self.store_id} status={self.status}>"
