"""Synthetic, sanitized 10-page multi-supplier GST invoice PDF generator for tests.

Produces a fresh multi-page PyMuPDF document containing completely fictional suppliers
and synthetic GST numbers/amounts so tests exercise real PyMuPDF + Tesseract OCR,
product pricing, store extraction, and deduplication without any real client PDFs.
"""
from __future__ import annotations

from functools import lru_cache
import pymupdf


_BUYER_BLOCK = [
    "Buyer (Bill to)",
    "Sri Jain Plywoods & Glasses",
    "Chennai, Tamil Nadu",
    "GSTIN/UIN: 33AAEFJ6707B1ZU",
    "Mobile: 9000000000",
]


def _render_invoice_page(
    doc: pymupdf.Document,
    *,
    supplier_lines: list[str],
    invoice_no: str,
    invoice_date: str,
    table_header: str,
    item_lines: list[str],
    tax_summary_lines: list[str],
) -> None:
    tmp_doc = pymupdf.open()
    page = tmp_doc.new_page(width=595, height=842)
    y = 42
    line_h = 16

    page.insert_text((40, y), "TAX INVOICE", fontsize=14, fontname="hebo")
    y += 24

    for line in supplier_lines:
        page.insert_text((40, y), line, fontsize=11, fontname="helv")
        y += line_h

    y += 6
    page.insert_text((40, y), f"Invoice No. : {invoice_no}", fontsize=11, fontname="helv")
    y += line_h
    page.insert_text((40, y), f"Dated       : {invoice_date}", fontsize=11, fontname="helv")
    y += 20

    for line in _BUYER_BLOCK:
        page.insert_text((40, y), line, fontsize=11, fontname="helv")
        y += line_h

    y += 16
    page.insert_text((40, y), table_header, fontsize=10, fontname="hebo")
    y += line_h

    for line in item_lines:
        page.insert_text((40, y), line, fontsize=10, fontname="helv")
        y += line_h

    y += 14
    for line in tax_summary_lines:
        page.insert_text((40, y), line, fontsize=10, fontname="helv")
        y += line_h

    # Rasterize into compact scanned-style PDF page (small <1MB total) without duplicate mupdf text
    pix = page.get_pixmap(dpi=150)
    png_bytes = pix.tobytes("png")
    tmp_doc.close()

    scanned_page = doc.new_page(width=595, height=842)
    scanned_page.insert_image(scanned_page.rect, stream=png_bytes)


@lru_cache(maxsize=1)
def build_synthetic_ten_page_invoice_bytes() -> bytes:
    """Build a deterministic 10-page synthetic multi-supplier tax invoice PDF."""
    doc = pymupdf.open()

    # Pages 1 & 2: APEX TIMBER & BOARDS (same invoice SYN-001 across 2 pages; 18% GST)
    apex_header = [
        "APEX TIMBER & BOARDS",
        "10 Industrial Estate, Ambattur, Chennai",
        "GSTIN/UIN: 33ABCDE1234F1Z5",
        "State Name: Tamil Nadu, Code: 33",
    ]
    _render_invoice_page(
        doc,
        supplier_lines=apex_header,
        invoice_no="SYN-001",
        invoice_date="01-Nov-2026",
        table_header="Sl Description HSN/SAC Qty Rate Amount",
        item_lines=[
            "1 Laminate Sheet Gloss 48239019 9 PCS 350.00 3150.00",
        ],
        tax_summary_lines=[
            "HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total",
            "48239019 3150.00 9.00% 283.50 9.00% 283.50 567.00",
        ],
    )
    _render_invoice_page(
        doc,
        supplier_lines=apex_header,
        invoice_no="SYN-001",
        invoice_date="01-Nov-2026",
        table_header="Sl Description HSN/SAC Qty Rate Amount",
        item_lines=[
            "2 Laminate Sheet Matte 48239019 9 PCS 350.00 3150.00",
        ],
        tax_summary_lines=[
            "HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total",
            "48239019 3150.00 9.00% 283.50 9.00% 283.50 567.00",
        ],
    )

    # Page 3: ZENITH PLY SUPPLIES (3 independent lines at 18% GST)
    _render_invoice_page(
        doc,
        supplier_lines=[
            "ZENITH PLY SUPPLIES",
            "22 Timber Yard, Royapettah, Chennai",
            "GSTIN/UIN: 33AABCT2345G1Z2",
            "State Name: Tamil Nadu, Code: 33",
        ],
        invoice_no="SYN-102",
        invoice_date="02-Nov-2026",
        table_header="Sl Description HSN/SAC Qty Rate Amount",
        item_lines=[
            "1 Beading Strip A 44129910 5 PCS 100.00 500.00",
            "2 Edge Band Tape 39209999 4 PCS 150.00 600.00",
            "3 Veneer Backing Sheet 44089090 2 PCS 500.00 1000.00",
        ],
        tax_summary_lines=[
            "HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total",
            "44129910 500.00 9.00% 45.00 9.00% 45.00 90.00",
            "39209999 600.00 9.00% 54.00 9.00% 54.00 108.00",
            "44089090 1000.00 9.00% 90.00 9.00% 90.00 180.00",
        ],
    )

    # Page 4: NOVA HARDWARE ENTERPRISES (printed PAN -> pan_source="extracted"; Net Amt incl GST)
    _render_invoice_page(
        doc,
        supplier_lines=[
            "NOVA HARDWARE ENTERPRISES",
            "45 Foundry Street, Guindy, Chennai",
            "GSTIN/UIN: 33AADCH3456H1Z9",
            "PAN: AADCH3456H",
            "State Name: Tamil Nadu, Code: 33",
        ],
        invoice_no="SYN-203",
        invoice_date="03-Nov-2026",
        table_header="Sl Description HSN/SAC Qty Rate Taxable Net Amt",
        item_lines=[
            "1 Concealed Hinge Pack 83021000 10 PCS 406.31 4063.08 Net Amt 4794.44",
            "2 Drawer Channel Set 83024200 5 SET 200.00 1000.00 Net Amt 1180.00",
        ],
        tax_summary_lines=[
            "HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total",
            "83021000 4063.08 9.00% 365.68 9.00% 365.68 731.36",
            "83024200 1000.00 9.00% 90.00 9.00% 90.00 180.00",
        ],
    )

    # Page 5: SIGMA GLASS WORKS (18% GST)
    _render_invoice_page(
        doc,
        supplier_lines=[
            "SIGMA GLASS WORKS",
            "88 Glass Bazaar, Broadway, Chennai",
            "GSTIN/UIN: 33AAEFM4567J1Z6",
            "State Name: Tamil Nadu, Code: 33",
        ],
        invoice_no="SYN-304",
        invoice_date="04-Nov-2026",
        table_header="Sl Description HSN/SAC Qty Rate Amount",
        item_lines=[
            "1 Toughened Clear Glass 70071900 4 PCS 1000.00 4000.00",
        ],
        tax_summary_lines=[
            "HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total",
            "70071900 4000.00 9.00% 360.00 9.00% 360.00 720.00",
        ],
    )

    # Page 6: ORION ADHESIVES CO (18% GST)
    _render_invoice_page(
        doc,
        supplier_lines=[
            "ORION ADHESIVES CO",
            "14 Chemical Zone, Madhavaram, Chennai",
            "GSTIN/UIN: 33AAGFN5678K1Z3",
            "State Name: Tamil Nadu, Code: 33",
        ],
        invoice_no="SYN-405",
        invoice_date="05-Nov-2026",
        table_header="Sl Description HSN/SAC Qty Rate Amount",
        item_lines=[
            "1 Wood Resin Bond 35069190 6 PCS 500.00 3000.00",
        ],
        tax_summary_lines=[
            "HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total",
            "35069190 3000.00 9.00% 270.00 9.00% 270.00 540.00",
        ],
    )

    # Page 7: MERIDIAN LAMINATES LTD (explicitly prints Country: India -> country_source="extracted")
    _render_invoice_page(
        doc,
        supplier_lines=[
            "MERIDIAN LAMINATES LTD",
            "71 Timber Arcade, Periamet, Chennai",
            "Country: India",
            "GSTIN/UIN: 33AAHGP6789L1Z1",
            "State Name: Tamil Nadu, Code: 33",
        ],
        invoice_no="SYN-506",
        invoice_date="06-Nov-2026",
        table_header="Sl Description HSN/SAC Qty Rate Amount",
        item_lines=[
            "1 Liner Kraft Sheet 48239019 10 PCS 200.00 2000.00",
        ],
        tax_summary_lines=[
            "HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total",
            "48239019 2000.00 9.00% 180.00 9.00% 180.00 360.00",
        ],
    )

    # Pages 8, 9, 10: SUMMIT FITTINGS PVT LTD (3 separate invoices; page 9 uses 5% GST)
    summit_header = [
        "SUMMIT FITTINGS PVT LTD",
        "90 Hardware Hub, Mannady, Chennai",
        "GSTIN/UIN: 33AAJKQ7890M1Z8",
        "State Name: Tamil Nadu, Code: 33",
    ]
    _render_invoice_page(
        doc,
        supplier_lines=summit_header,
        invoice_no="SUM-43/26-27",
        invoice_date="07-Nov-2026",
        table_header="Sl Description HSN/SAC Qty Rate Amount",
        item_lines=[
            "1 Steel Door Closer 83026000 3 PCS 1000.00 3000.00",
        ],
        tax_summary_lines=[
            "HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total",
            "83026000 3000.00 9.00% 270.00 9.00% 270.00 540.00",
        ],
    )
    _render_invoice_page(
        doc,
        supplier_lines=summit_header,
        invoice_no="SUM-44/26-27",
        invoice_date="07-Nov-2026",
        table_header="Sl Description HSN/SAC Qty Rate Amount",
        item_lines=[
            "1 Brass Tower Bolt 83024110 5 PCS 1102.50 5512.50",
        ],
        tax_summary_lines=[
            "HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total",
            "83024110 5512.50 2.50% 137.81 2.50% 137.81 275.62",
        ],
    )
    _render_invoice_page(
        doc,
        supplier_lines=summit_header,
        invoice_no="SUM-45/26-27",
        invoice_date="07-Nov-2026",
        table_header="Sl Description HSN/SAC Qty Rate Amount",
        item_lines=[
            "1 Mortise Lock Handle 83024190 2 SET 800.00 1600.00",
        ],
        tax_summary_lines=[
            "HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total",
            "83024190 1600.00 9.00% 144.00 9.00% 144.00 288.00",
        ],
    )

    pdf_bytes = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return pdf_bytes
