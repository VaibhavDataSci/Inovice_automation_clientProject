import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, Float, Text, DateTime, JSON
from sqlalchemy.orm import relationship
from backend.app.database import Base


def generate_uuid() -> str:
    return uuid.uuid4().hex


class Invoice(Base):
    __tablename__ = "invoices"

    id = Column(String(36), primary_key=True, default=generate_uuid, index=True)
    filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_hash = Column(String(64), nullable=True, index=True)
    file_size_bytes = Column(Integer, nullable=True)
    page_count = Column(Integer, default=1)
    batch_id = Column(String(36), nullable=True, index=True)

    # Invoice-level metadata (stored internally; never added as extra columns to product export)
    supplier_name = Column(String(255), nullable=True)
    supplier_gstin = Column(String(20), nullable=True, index=True)
    invoice_number = Column(String(100), nullable=True, index=True)
    invoice_date = Column(String(50), nullable=True)
    buyer_name = Column(String(255), nullable=True)
    buyer_gstin = Column(String(20), nullable=True)

    # Invoice financial totals for reconciliation
    total_taxable_amount = Column(Float, nullable=True)
    total_tax_amount = Column(Float, nullable=True)
    total_invoice_amount = Column(Float, nullable=True)

    # Lifecycle & status tracking
    # States: 'uploaded', 'processing', 'extracted', 'needs_review', 'verified', 'failed'
    processing_status = Column(String(50), default="uploaded", index=True, nullable=False)
    error_message = Column(Text, nullable=True)

    # Raw OCR payload for audit provenance
    raw_ocr_data = Column(JSON, nullable=True)

    # Timestamps
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    products = relationship(
        "ProductRow",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="ProductRow.line_number",
    )

    def __repr__(self) -> str:
        return f"<Invoice id={self.id} file={self.filename} status={self.processing_status}>"

