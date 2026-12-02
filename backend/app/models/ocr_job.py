"""OCR background job tracking model for Zoho Catalyst Job Scheduling."""
import uuid
from datetime import datetime, timezone

from backend.app.database import Base
from backend.app.orm_compat import Column, DateTime, ForeignKey, Integer, String, Text


def _uuid() -> str:
    return uuid.uuid4().hex


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OcrJob(Base):
    """Tracks asynchronous OCR job execution and Catalyst Job Scheduling correlation."""

    __tablename__ = "ocr_jobs"

    id = Column(String(36), primary_key=True, default=_uuid, index=True)
    invoice_id = Column(
        String(36),
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    catalyst_job_id = Column(String(64), nullable=True, index=True)
    job_name = Column(String(32), nullable=False)
    job_status = Column(String(30), nullable=False, default="PENDING", index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)
