import uuid
from datetime import datetime, timezone
from backend.app.database import Base
from backend.app.orm_compat import Column, DateTime, Integer, JSON, String


def generate_uuid() -> str:
    return uuid.uuid4().hex


class ExportBatch(Base):
    """Tracks generated Excel workbooks, containing approved product rows from one or multiple invoices."""
    __tablename__ = "export_batches"

    id = Column(String(36), primary_key=True, default=generate_uuid, index=True)
    filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    row_count = Column(Integer, nullable=False, default=0)
    source_invoice_count = Column(Integer, nullable=False, default=0)
    source_invoice_ids = Column(JSON, nullable=False)  # Array of invoice UUIDs included

    exported_by = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    def __repr__(self) -> str:
        return f"<ExportBatch id={self.id} file={self.filename} rows={self.row_count}>"

