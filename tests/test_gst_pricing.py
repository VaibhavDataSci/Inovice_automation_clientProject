"""Comprehensive tests for GST-inclusive Purchase Price and 20% Sale Price calculation.

Covers:
1. All 4 supplied invoice examples (Krishna Woodlam, Krishna Enterprises,
   Shree Vari Enterprises, Shreenathji Apex).
2. Mixed GST rates across lines in the same invoice (0%, 5%, 12%, 18%, 28%).
3. GST-inclusive Net Amount detection vs Taxable Amount excluding GST.
4. Conflicting/ambiguous/missing tax evidence (never defaults to 18%).
5. Zero/negative/missing quantity safety.
6. Currency rounding precision (ROUND_HALF_UP to 2 decimal places).
7. Automatic 20% Sale Price markup from GST-inclusive Purchase Price.
8. Manual override preservation across PATCH edits and OCR re-extraction retries.
9. End-to-end 29-column Excel export and Store Details regression protection.
"""
import io
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.services.ocr import InvoiceParser
from backend.app.services.pricing_service import (
    calculate_sale_price,
    compute_line_pricing,
    round_currency,
)

SAMPLE_PDF_PATH = Path("reference/IMG_20261104_0002_NEW.pdf")


class TestPricingServiceCore:
    """Unit tests for decimal precision, formulas, and tax safety guards."""

    def test_case1_taxable_excl_gst_krishna_woodlam(self):
        # ₹3,150 taxable, 18% GST, qty 9 -> (3150 * 1.18) / 9 = 413.00; Sale = 495.60
        res = compute_line_pricing(
            quantity=9.0,
            taxable_amount=3150.0,
            gst_rate=18.0,
            tax_treatment="taxable_excl_gst",
            gst_confidence="confident",
        )
        assert res.pricing_confidence == "confident"
        assert res.gst_included_in_amount is False
        assert res.purchase_price == 413.00
        assert res.sale_price == 495.60

    def test_case3_net_amount_incl_gst_no_double_tax(self):
        # Shree Vari line 1: taxable=4063.08, gst=18%, net=4794.44, qty=10 -> 479.44; Sale = 575.33
        res = compute_line_pricing(
            quantity=10.0,
            taxable_amount=4063.08,
            net_amount=4794.44,
            gst_rate=18.0,
            tax_treatment="net_incl_gst",
            gst_included_in_amount=True,
            gst_confidence="confident",
        )
        assert res.pricing_confidence == "confident"
        assert res.tax_treatment == "net_incl_gst"
        assert res.gst_included_in_amount is True
        assert res.purchase_price == 479.44  # NOT 479.44 * 1.18!
        assert res.sale_price == 575.33

    def test_case4_five_percent_gst_never_hardcodes_18(self):
        # Shreenathji Apex Inv 40: taxable=5512.50, 5% GST, qty=5 -> 1157.625 -> 1157.63; Sale = 1389.16
        res = compute_line_pricing(
            quantity=5.0,
            taxable_amount=5512.50,
            gst_rate=5.0,
            tax_treatment="taxable_excl_gst",
            gst_confidence="confident",
        )
        assert res.pricing_confidence == "confident"
        assert res.purchase_price == 1157.63
        assert res.sale_price == 1389.16

    def test_zero_percent_gst_supported(self):
        res = compute_line_pricing(
            quantity=4.0,
            taxable_amount=1000.0,
            gst_rate=0.0,
            tax_treatment="taxable_excl_gst",
            gst_confidence="confident",
        )
        assert res.pricing_confidence == "confident"
        assert res.purchase_price == 250.00
        assert res.sale_price == 300.00

    def test_missing_gst_never_assumes_18_and_flags_uncertain(self):
        res = compute_line_pricing(
            quantity=5.0,
            taxable_amount=1000.0,
            gst_rate=None,
            tax_treatment="taxable_excl_gst",
            gst_confidence="missing",
        )
        assert res.purchase_price is None
        assert res.sale_price is None
        assert res.pricing_confidence == "uncertain"
        assert len(res.warnings) > 0

    def test_conflicting_net_vs_taxable_gst_flagged_ambiguous(self):
        # Net=6000 does not reconcile with taxable=1000 + 18% GST (=1180)
        res = compute_line_pricing(
            quantity=2.0,
            taxable_amount=1000.0,
            net_amount=6000.0,
            gst_rate=18.0,
            tax_treatment="net_incl_gst",
            gst_included_in_amount=True,
            gst_confidence="confident",
        )
        assert res.purchase_price is None
        assert res.sale_price is None
        assert res.tax_treatment == "ambiguous"
        assert res.pricing_confidence == "uncertain"

    @pytest.mark.parametrize("bad_qty", [0.0, -3.0, None])
    def test_zero_or_invalid_quantity(self, bad_qty):
        res = compute_line_pricing(
            quantity=bad_qty,
            taxable_amount=1000.0,
            gst_rate=18.0,
            gst_confidence="confident",
        )
        assert res.purchase_price is None
        assert res.sale_price is None
        assert res.pricing_confidence in ("missing", "uncertain")

    def test_decimal_precision_half_up(self):
        assert round_currency(1157.625) == 1157.63
        assert round_currency(2.675) == 2.68
        assert calculate_sale_price(413.00) == 495.60
        assert calculate_sale_price(1157.63) == 1389.16


class TestSuppliedInvoiceExamples:
    """Verify all 4 named supplier invoice examples and multi-rate parser behaviour."""

    def test_krishna_woodlam_parser(self):
        text = """
KRISHNA WOODLAM
GSTIN/UIN: 33GLBPK2092G1ZA
Sl Description of Goods HSN/SAC Quantity Rate (Incl. of Tax) Rate per Amount
1/802 GL PBDL 48239019 9NO 413.00 350.00 NO 3,150.00
CGST 283.50
SGST 283.50
HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total
48239019 3,150.00 9% 283.50 9% 283.50 567.00
"""
        res = InvoiceParser().parse_document([{"page_number": 1, "text": text, "mupdf_text": ""}])
        assert len(res.items) == 1
        item = res.items[0]
        assert item.quantity == 9.0
        assert item.taxable_amount == 3150.0
        assert item.gst_rate == 18.0
        assert item.tax_treatment == "taxable_excl_gst"
        assert item.gst_included_in_amount is False
        assert item.purchase_price == 413.00
        assert item.sale_price == 495.60

    def test_krishna_enterprises_multiple_products_independent_lines(self):
        text = """
KRISHNA ENTERPRISES
GSTIN : 33ALLPD1123F1ZT
S.N. Description of Goods HSN/SAC Qty. Unit List Price Discount Price Amount
1. 7" SS C CUT HANDLE 8302 48.00 Pcs. 24.00 0.00 % 24.00 1,152.00
2. 7" D CUT HANDLE SS 8302 60.00 Pcs. 24.00 0.00 % 24.00 1,440.00
3. S S LONG BRACKET 3"X1" 83021010 60.00 Pcs. 38.00 0.00 % 38.00 2,280.00
4. S S GATE HOOKS 2 1/2" 8302 10.00 DOZ 95.00 0.00 % 95.00 950.00
5. S S GATE HOOKS 5" 83021010 4.00 DOZ 110.00 0.00 % 110.00 440.00
6. SS GATE HOOK 2" 8302 6.00 DOZ 80.00 0.00 % 80.00 480.00
7. SLEEK O METIK D/C 8302 3.00 Pcs. 110.00 0.00 % 110.00 330.00
Tax Rate Taxable Amt. CGST Amt. SGST Amt. Total Tax
18% 7,072.00 636.48 636.48 1,272.96
Grand Total 8,345.00
"""
        res = InvoiceParser().parse_document([{"page_number": 1, "text": text, "mupdf_text": ""}])
        assert len(res.items) == 7
        expected_pp = [28.32, 28.32, 44.84, 112.10, 129.80, 94.40, 129.80]
        expected_sp = [33.98, 33.98, 53.81, 134.52, 155.76, 113.28, 155.76]
        for idx, item in enumerate(res.items):
            assert item.gst_rate == 18.0
            assert item.tax_treatment == "taxable_excl_gst"
            assert item.purchase_price == expected_pp[idx]
            assert item.sale_price == expected_sp[idx]

    def test_shree_vari_enterprises_net_incl_gst_no_double_tax(self):
        text = """
SHREE VARI ENTERPRISES
Firm GSTIN No. 33AABFS8390L1ZS
Sr. No. Product Description HSN Disc Amt CD% Taxable Amt CGST % CGST Amt SGST % SGST Amt Net Amt
1] FEVICOL HEATX NF [ 1LT X 10] 35061000 0.00 2.00 4063.08 9.00 365.68 9.00 365.68 4794.44
2] FEVICOL HEATX NF[2X5LT] 35069190 0.00 2.00 7587.16 9.00 682.84 9.00 682.84 8952.84
3] FEVICOL HEATX NF [ 20 X 500 ML] 35061000 0.00 2.00 4190.48 9.00 377.14 9.00 377.14 4944.76
4] FEVICOL HEATX NF [6X 2LT] 35069190 0.00 2.00 4716.94 9.00 424.52 9.00 424.52 5565.98
5] FEVICOL SH CONT[2 X 5KG ] 35069110 30.00 2.00 1915.51 9.00 172.40 9.00 172.40 2260.31
6] FEVICOL SH [NEW CONTAINER] [10 KG] 35069110 60.00 2.00 3652.66 9.00 328.74 9.00 328.74 4310.14
"""
        res = InvoiceParser().parse_document([{"page_number": 1, "text": text, "mupdf_text": ""}])
        assert len(res.items) == 6
        expected_net = [4794.44, 8952.84, 4944.76, 5565.98, 2260.31, 4310.14]
        expected_pp = [479.44, 4476.42, 247.24, 927.66, 1130.16, 2155.07]
        expected_sp = [575.33, 5371.70, 296.69, 1113.19, 1356.19, 2586.08]
        for idx, item in enumerate(res.items):
            assert item.net_amount == expected_net[idx]
            assert item.gst_rate == 18.0
            assert item.tax_treatment == "net_incl_gst"
            assert item.gst_included_in_amount is True
            assert item.purchase_price == expected_pp[idx]
            assert item.sale_price == expected_sp[idx]

    def test_shreenathji_apex_5_percent_gst(self):
        text = """
SHREENATHJI APEX PVT LTD
GSTIN/UIN: 33AAYCS0664B2ZA
Sl Description of Goods HSN/SAC Quantity Rate per Disc. % Amount
1 R15X20X4 SHEET 73239490 5PCS 2,450.00 PCS 55 % 5,512.50
2 15X20X8 PLAIN 73239490 3PCS 1,590.00 PCS 55 % 2,146.50
HSN/SAC Taxable Value CGST Rate Amount SGST Rate Amount Total Tax Amount
73239490 20,084.40 2.50% 502.11 2.50% 502.11 1,004.22
"""
        res = InvoiceParser().parse_document([{"page_number": 1, "text": text, "mupdf_text": ""}])
        assert len(res.items) == 2
        assert res.items[0].gst_rate == 5.0
        assert res.items[0].purchase_price == 1157.63  # (5512.50 * 1.05) / 5
        assert res.items[0].sale_price == 1389.16
        assert res.items[1].gst_rate == 5.0
        assert res.items[1].purchase_price == 751.28   # (2146.50 * 1.05) / 3
        assert res.items[1].sale_price == 901.54

    def test_mixed_gst_rates_across_product_lines_in_one_invoice(self):
        text = """
Sl Description HSN/SAC Qty Unit Rate Amount
1. Hinge SS 83021010 10 PCS 100.00 1000.00
2. Steel Sheet 73239490 4 PCS 500.00 2000.00
3. Adhesive 35069190 5 NOS 200.00 1000.00
HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total
83021010 1000.00 6.00% 60.00 6.00% 60.00 120.00
73239490 2000.00 2.50% 50.00 2.50% 50.00 100.00
35069190 1000.00 9.00% 90.00 9.00% 90.00 180.00
"""
        res = InvoiceParser().parse_document([{"page_number": 1, "text": text, "mupdf_text": ""}])
        assert len(res.items) == 3
        # Line 1: 12% GST -> (1000 * 1.12) / 10 = 112.00; Sale = 134.40
        assert res.items[0].gst_rate == 12.0
        assert res.items[0].purchase_price == 112.00
        assert res.items[0].sale_price == 134.40
        # Line 2: 5% GST -> (2000 * 1.05) / 4 = 525.00; Sale = 630.00
        assert res.items[1].gst_rate == 5.0
        assert res.items[1].purchase_price == 525.00
        assert res.items[1].sale_price == 630.00
        # Line 3: 18% GST -> (1000 * 1.18) / 5 = 236.00; Sale = 283.20
        assert res.items[2].gst_rate == 18.0
        assert res.items[2].purchase_price == 236.00
        assert res.items[2].sale_price == 283.20

    def test_generic_gst_inclusive_column_detection(self):
        text = """
Sl Description HSN/SAC Qty Unit Rate Amount (Incl. of Tax)
1. Door Closer 83026000 5 PCS 400.00 2360.00
"""
        res = InvoiceParser().parse_document([{"page_number": 1, "text": text, "mupdf_text": ""}])
        assert len(res.items) == 1
        item = res.items[0]
        assert item.tax_treatment == "net_incl_gst"
        assert item.gst_included_in_amount is True
        assert item.net_amount == 2360.00
        assert item.purchase_price == 472.00
        assert item.sale_price == 566.40

    def test_missing_tax_info_flagged_without_inventing_price(self):
        text = """
Sl Description HSN/SAC Qty Unit Rate Amount
1. Mystery Hardware 83029999 4 PCS 250.00 1000.00
"""
        res = InvoiceParser().parse_document([{"page_number": 1, "text": text, "mupdf_text": ""}])
        assert len(res.items) == 1
        item = res.items[0]
        assert item.gst_rate is None
        assert item.purchase_price is None
        assert item.sale_price is None
        assert item.pricing_confidence == "uncertain"


class TestAPIOverridePreservationAndExport:
    """Verify PATCH overrides, provenance preservation on retry, approval, and 29-col export."""

    def test_manual_price_override_preserved_on_input_edit_and_reset(self, client: TestClient, test_db_session):
        inv = Invoice(
            id="inv_gst_01",
            filename="gst_test.pdf",
            file_path="pdfs/gst_test.pdf",
            processing_status="extracted",
        )
        test_db_session.add(inv)
        test_db_session.commit()

        # 1. Create row -> auto computes PP = (3150 * 1.18) / 9 = 413.00, SP = 495.60
        r = client.post(
            f"/api/invoices/{inv.id}/products",
            json={
                "product_name": "802 GL PBDL",
                "hsn_sac": "48239019",
                "raw_quantity": 9.0,
                "unit": "NO",
                "raw_taxable_amount": 3150.0,
                "gst_rate": 18.0,
            },
        )
        assert r.status_code == 201
        row = r.json()
        row_id = row["id"]
        assert row["purchase_price"] == 413.00
        assert row["sale_price"] == 495.60
        assert row["purchase_price_source"] == "auto_calculated"
        assert row["sale_price_source"] == "auto_calculated"
        assert row["pricing_breakdown"]["tax_treatment"] == "taxable_excl_gst"

        # 2. Operator manually overrides Sale Price to 525.00
        r_sp = client.patch(
            f"/api/invoices/{inv.id}/products/{row_id}",
            json={"sale_price": 525.00},
        )
        assert r_sp.status_code == 200
        assert r_sp.json()["sale_price"] == 525.00
        assert r_sp.json()["sale_price_source"] == "manual"
        assert r_sp.json()["purchase_price_source"] == "auto_calculated"

        # 3. Change GST rate to 5% -> Purchase Price recalculates, manual Sale Price MUST be preserved!
        r_gst = client.patch(
            f"/api/invoices/{inv.id}/products/{row_id}",
            json={"gst_rate": 5.0},
        )
        assert r_gst.status_code == 200
        # (3150 * 1.05) / 9 = 367.50
        assert r_gst.json()["purchase_price"] == 367.50
        assert r_gst.json()["purchase_price_source"] == "auto_calculated"
        assert r_gst.json()["sale_price"] == 525.00
        assert r_gst.json()["sale_price_source"] == "manual"

        # 4. Operator manually resets to auto calculation
        r_reset = client.patch(
            f"/api/invoices/{inv.id}/products/{row_id}",
            json={"recalculate_prices": True, "gst_rate": 18.0},
        )
        assert r_reset.status_code == 200
        assert r_reset.json()["purchase_price"] == 413.00
        assert r_reset.json()["sale_price"] == 495.60
        assert r_reset.json()["purchase_price_source"] == "auto_calculated"
        assert r_reset.json()["sale_price_source"] == "auto_calculated"

        # 5. Enrich mandatory Brand & Group -> Approve -> Export to 29-col Item Import
        client.patch(
            f"/api/invoices/{inv.id}/products/{row_id}",
            json={"brand": "GREENLAM", "group_name": "Laminates"},
        )
        r_app = client.post(f"/api/invoices/{inv.id}/products/{row_id}/approve")
        assert r_app.status_code == 200

        r_exp = client.post("/api/export/generate", json={"invoice_ids": [inv.id]})
        assert r_exp.status_code == 201
        dl = client.get(r_exp.json()["download_url"])
        wb = openpyxl.load_workbook(io.BytesIO(dl.content))
        ws = wb["Item Import"]
        assert ws.max_column == 29
        assert ws.cell(2, 10).value == 413.00  # Col J: GST-inclusive Purchase Price
        assert ws.cell(2, 11).value == 495.60  # Col K: +20% Sale Price
        assert ws.cell(2, 15).value == 18.0    # Col O: GST Rate

    def test_ambiguous_missing_gst_blocks_approval_until_resolved(self, client: TestClient, test_db_session):
        inv = Invoice(
            id="inv_ambig_01",
            filename="ambig.pdf",
            file_path="pdfs/ambig.pdf",
            processing_status="extracted",
        )
        test_db_session.add(inv)
        test_db_session.commit()

        r = client.post(
            f"/api/invoices/{inv.id}/products",
            json={
                "product_name": "Unrated Product",
                "hsn_sac": "83021010",
                "raw_quantity": 5.0,
                "unit": "PCS",
                "raw_taxable_amount": 500.0,
                "brand": "TEST",
                "group_name": "Hardware",
            },
        )
        assert r.status_code == 201
        row = r.json()
        assert row["purchase_price"] is None
        assert row["sale_price"] is None
        assert row["pricing_confidence"] == "uncertain"

        # Approval must block missing GST / Purchase Price / Sale Price
        r_app = client.post(f"/api/invoices/{inv.id}/products/{row['id']}/approve")
        assert r_app.status_code == 422
        blocked = r_app.json()["detail"]["blocked_fields"]
        assert "gst_rate" in blocked
        assert "purchase_price" in blocked
        assert "sale_price" in blocked

    def test_reference_pdf_four_suppliers_api_end_to_end(self, client: TestClient, test_db_session):
        if not SAMPLE_PDF_PATH.exists():
            pytest.skip("Reference PDF not found")

        pdf_bytes = SAMPLE_PDF_PATH.read_bytes()
        up = client.post(
            "/api/invoices/upload",
            files={"files": ("ref.pdf", pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 200
        inv_id = up.json()["items"][0]["invoice"]["id"]

        ext = client.post(f"/api/invoices/{inv_id}/extract")
        assert ext.status_code == 200
        items = ext.json()["items"]

        # 1. Krishna Woodlam (Page 1) -> ₹413.00 purchase, ₹495.60 sale
        kw = next(i for i in items if i["page_number"] == 1)
        assert kw["purchase_price"] == 413.00
        assert kw["sale_price"] == 495.60
        assert kw["gst_rate"] == 18.0
        assert kw["gst_included_in_amount"] is False

        # 2. Krishna Enterprises (Page 3) -> 7 items independent 18% GST
        ke_items = [i for i in items if i["page_number"] == 3]
        assert len(ke_items) == 7
        assert [i["purchase_price"] for i in ke_items] == [28.32, 28.32, 44.84, 112.10, 129.80, 94.40, 129.80]
        assert [i["sale_price"] for i in ke_items] == [33.98, 33.98, 53.81, 134.52, 155.76, 113.28, 155.76]

        # 3. Shree Vari Enterprises (Page 4) -> Net Amt incl. GST / Qty, no double tax
        sv_items = [i for i in items if i["page_number"] == 4]
        assert len(sv_items) == 6
        assert all(i["tax_treatment"] == "net_incl_gst" and i["gst_included_in_amount"] is True for i in sv_items)
        assert [i["purchase_price"] for i in sv_items] == [479.44, 4476.42, 247.24, 927.66, 1130.16, 2155.07]
        assert [i["sale_price"] for i in sv_items] == [575.33, 5371.70, 296.69, 1113.19, 1356.19, 2586.08]

        # 4. Shreenathji Apex (Page 9) -> 5% GST, NOT 18%
        sa_p9 = [i for i in items if i["page_number"] == 9]
        assert len(sa_p9) == 10
        assert all(i["gst_rate"] == 5.0 for i in sa_p9)
        assert sa_p9[0]["purchase_price"] == 1157.63
        assert sa_p9[0]["sale_price"] == 1389.16

        # 5. Manual price override survives OCR re-extraction retry
        client.patch(
            f"/api/invoices/{inv_id}/products/{kw['id']}",
            json={"sale_price": 510.00},
        )
        ext2 = client.post(f"/api/invoices/{inv_id}/extract")
        assert ext2.status_code == 200
        kw_retry = next(i for i in ext2.json()["items"] if i["page_number"] == 1)
        assert kw_retry["sale_price"] == 510.00
        assert kw_retry["sale_price_source"] == "manual"

    def test_reference_pdf_all_59_rows_auto_populated_and_brand_group_only_export(
        self, client: TestClient, test_db_session
    ):
        """All 59 rows auto-populate Purchase Price & +20% Sale Price; Brand+Group only needed for approval & export."""
        if not SAMPLE_PDF_PATH.exists():
            pytest.skip("Reference PDF not found")

        up = client.post(
            "/api/invoices/upload",
            files={"files": ("ref59.pdf", SAMPLE_PDF_PATH.read_bytes(), "application/pdf")},
        )
        assert up.status_code == 200
        inv_id = up.json()["items"][0]["invoice"]["id"]

        ext = client.post(f"/api/invoices/{inv_id}/extract")
        assert ext.status_code == 200
        items = ext.json()["items"]
        assert len(items) == 59

        # Every single extracted product line must have GST-inclusive purchase_price and +20% sale_price
        for item in items:
            assert item["purchase_price"] is not None, f"Row {item['line_number']} missing purchase_price"
            assert item["sale_price"] is not None, f"Row {item['line_number']} missing sale_price"
            assert item["pricing_confidence"] == "confident", f"Row {item['line_number']} uncertain"
            assert item["sale_price"] == calculate_sale_price(item["purchase_price"])

        # Krishna Woodlam Product 2 of 59 (Page 2): (3150 * 1.18) / 9 = 413.00 -> Sale = 495.60
        kw_p2 = next(i for i in items if i["page_number"] == 2)
        assert kw_p2["purchase_price"] == 413.00
        assert kw_p2["sale_price"] == 495.60

        # Operator ONLY enters Brand and Group — NO manual price entry required
        r_patch = client.patch(
            f"/api/invoices/{inv_id}/products/{kw_p2['id']}",
            json={"brand": "Greenlam", "group_name": "Laminates"},
        )
        assert r_patch.status_code == 200
        patched = r_patch.json()
        assert patched["purchase_price"] == 413.00
        assert patched["sale_price"] == 495.60
        assert patched["purchase_price_source"] == "auto_calculated"
        assert patched["sale_price_source"] == "auto_calculated"

        r_app = client.post(f"/api/invoices/{inv_id}/products/{kw_p2['id']}/approve")
        assert r_app.status_code == 200

        r_exp = client.post("/api/export/generate", json={"invoice_ids": [inv_id]})
        assert r_exp.status_code == 201
        dl = client.get(r_exp.json()["download_url"])
        assert dl.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(dl.content), data_only=True)
        ws = wb["Item Import"]
        assert ws.max_column == 29
        # Row 2 Col 10 (J) = Purchase Price, Col 11 (K) = Sale Price, Col 15 (O) = GST Rate
        assert ws.cell(row=2, column=10).value == 413.00
        assert ws.cell(row=2, column=11).value == 495.60
        assert ws.cell(row=2, column=15).value == 18.0

    def test_legacy_unmigrated_product_rows_backfilled_automatically(self, test_db_session):
        """Legacy rows with pre-tax purchase_price & missing sale_price auto-upgrade idempotently."""
        from backend.app.database import backfill_legacy_product_pricing

        inv = Invoice(filename="legacy.pdf", file_path="legacy.pdf", page_count=1, processing_status="extracted")
        test_db_session.add(inv)
        test_db_session.flush()

        # Simulates pre-fix DB row (like screenshot: Qty 9, Taxable 3150, GST 18%, PP 350, SP None, pricing_breakdown NULL)
        legacy_row = ProductRow(
            invoice_id=inv.id,
            page_number=2,
            line_number=2,
            product_name="802 GL PBDL",
            hsn_sac="4823",
            raw_quantity=9.0,
            unit="PCS",
            raw_taxable_amount=3150.0,
            gst_rate=18.0,
            purchase_price=350.0,
            sale_price=None,
            purchase_price_source="auto_calculated",
            sale_price_source="auto_calculated",
            pricing_confidence="uncertain",
            pricing_breakdown=None,
            is_manually_edited=True,  # e.g., Brand edited earlier without touching prices
            brand="Greenlam",
            group_name="Laminates",
        )
        # Approved row must NOT be modified by backfill
        approved_row = ProductRow(
            invoice_id=inv.id,
            page_number=1,
            line_number=1,
            product_name="APPROVED ITEM",
            hsn_sac="4823",
            raw_quantity=10.0,
            unit="PCS",
            raw_taxable_amount=1000.0,
            gst_rate=18.0,
            purchase_price=100.0,
            sale_price=125.0,
            pricing_breakdown=None,
            is_approved=True,
            brand="Brand",
            group_name="Group",
        )
        test_db_session.add_all([legacy_row, approved_row])
        test_db_session.commit()

        count1 = backfill_legacy_product_pricing(test_db_session.get_bind())
        assert count1 == 1

        # Idempotent: second run processes 0 rows
        count2 = backfill_legacy_product_pricing(test_db_session.get_bind())
        assert count2 == 0

        test_db_session.expire_all()
        upgraded = test_db_session.query(ProductRow).filter_by(id=legacy_row.id).one()
        assert upgraded.purchase_price == 413.00
        assert upgraded.sale_price == 495.60
        assert upgraded.pricing_confidence == "confident"
        assert upgraded.purchase_price_source == "auto_calculated"
        assert upgraded.sale_price_source == "auto_calculated"
        assert upgraded.pricing_breakdown is not None

        untouched = test_db_session.query(ProductRow).filter_by(id=approved_row.id).one()
        assert untouched.purchase_price == 100.0
        assert untouched.sale_price == 125.0

    def test_patch_manual_purchase_price_updates_confidence_and_breakdown(
        self, client: TestClient, test_db_session
    ):
        inv = Invoice(filename="manual_pp.pdf", file_path="m.pdf", page_count=1, processing_status="extracted")
        test_db_session.add(inv)
        test_db_session.flush()
        row = ProductRow(
            invoice_id=inv.id,
            page_number=1,
            line_number=1,
            product_name="Manual Price Item",
            hsn_sac="4412",
            raw_quantity=5.0,
            unit="PCS",
            gst_rate=18.0,
            pricing_confidence="uncertain",
        )
        test_db_session.add(row)
        test_db_session.commit()

        r = client.patch(
            f"/api/invoices/{inv.id}/products/{row.id}",
            json={"purchase_price": 250.00},
        )
        assert r.status_code == 200
        data = r.json()
        assert data["purchase_price"] == 250.00
        assert data["purchase_price_source"] == "manual"
        assert data["sale_price"] == 300.00
        assert data["sale_price_source"] == "auto_calculated"
        assert data["pricing_confidence"] == "confident"
        assert data["pricing_breakdown"]["formula"] == "Manual Purchase Price"
