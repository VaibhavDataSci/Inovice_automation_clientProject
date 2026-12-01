"""Store export models — Track 2: Store Details Excel Export History.

Tracks generated 18-column Excel workbooks (cust.xlsx / Client Import),
preserving complete traceability of which unique suppliers were included in each batch,
and which source invoice reference was used for Col L (Document Type) and Col M (Document No.).
"""
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship

from backend.app.database import Base


def generate_uuid() -> str:
    return uuid.uuid4().hex


class StoreExportBatch(Base):
    """Tracks generated 18-column cust.xlsx workbooks containing approved Store records."""
    __tablename__ = "store_export_batches"

    id = Column(String(36), primary_key=True, default=generate_uuid, index=True)
    filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    store_count = Column(Integer, nullable=False, default=0)
    store_ids = Column(JSON, nullable=False)  # Array of Store UUIDs included
    invoice_references = Column(JSON, nullable=True)  # Map of store_id -> invoice_number
    exported_by = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    # Line-item relationships for granular traceability
    items = relationship(
        "StoreExportItem",
        back_populates="batch",
        cascade="all, delete-orphan",
        order_by="StoreExportItem.id",
    )

    def __repr__(self) -> str:
        return f"<StoreExportBatch id={self.id} file={self.filename} stores={self.store_count}>"


class StoreExportItem(Base):
    """Traceability link recording the exact invoice reference used for each store in an export batch."""
    __tablename__ = "store_export_items"

    id = Column(String(36), primary_key=True, default=generate_uuid, index=True)
    batch_id = Column(String(36), ForeignKey("store_export_batches.id"), nullable=False, index=True)
    store_id = Column(String(36), ForeignKey("stores.id"), nullable=False, index=True)
    selected_invoice_id = Column(String(36), nullable=True)
    document_no_used = Column(String(50), nullable=True)
    document_type_used = Column(String(50), nullable=True)

    batch = relationship("StoreExportBatch", back_populates="items")
    store = relationship("Store")

    def __repr__(self) -> str:
        return f"<StoreExportItem batch={self.batch_id} store={self.store_id} doc_no={self.document_no_used}>"
