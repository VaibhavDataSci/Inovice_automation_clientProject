import hashlib
from typing import Tuple, Dict, Any
import pymupdf
from backend.app.config import get_settings


class PDFValidationError(Exception):
    """Custom exception raised when PDF validation fails."""
    def __init__(self, message: str, code: str = "INVALID_PDF"):
        super().__init__(message)
        self.message = message
        self.code = code


def validate_pdf_content(content: bytes, original_filename: str) -> Dict[str, Any]:
    """Validates the uploaded file bytes for:
    - Non-empty content
    - Maximum size constraints
    - Actual PDF binary signature (%PDF-)
    - Structural integrity via PyMuPDF
    - Page count and encryption status

    Returns a dictionary of metadata:
    {
        "sha256": hex_str,
        "file_size": int,
        "page_count": int,
        "is_encrypted": bool,
    }
    """
    settings = get_settings()

    # 1. Size constraints
    file_size = len(content)
    if file_size == 0:
        raise PDFValidationError("The uploaded file is empty (0 bytes).", code="EMPTY_FILE")

    if file_size > settings.max_upload_size_bytes:
        max_mb = settings.max_upload_size_bytes / (1024 * 1024)
        actual_mb = file_size / (1024 * 1024)
        raise PDFValidationError(
            f"File size ({actual_mb:.2f} MB) exceeds maximum allowed limit of {max_mb:.0f} MB.",
            code="FILE_TOO_LARGE"
        )

    # 2. Magic bytes signature check
    # Standard PDFs must contain '%PDF-' in their initial byte header
    header_snippet = content[:1024]
    if b"%PDF-" not in header_snippet:
        raise PDFValidationError(
            "Invalid file format: File does not have a valid PDF header signature.",
            code="INVALID_SIGNATURE"
        )

    # 3. Calculate SHA-256 hash
    sha256_hash = hashlib.sha256(content).hexdigest()

    # 4. Structural integrity & page count using PyMuPDF
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as e:
        raise PDFValidationError(
            f"Corrupt or unreadable PDF structure: {str(e)}",
            code="CORRUPT_PDF"
        )

    try:
        if doc.is_encrypted:
            raise PDFValidationError(
                "Encrypted or password-protected PDFs are not supported. Please upload an unprotected file.",
                code="ENCRYPTED_PDF"
            )

        page_count = doc.page_count
        if page_count < 1:
            raise PDFValidationError(
                "PDF contains no pages.",
                code="ZERO_PAGES"
            )

        return {
            "sha256": sha256_hash,
            "file_size": file_size,
            "page_count": page_count,
            "is_encrypted": False,
        }
    finally:
        doc.close()

