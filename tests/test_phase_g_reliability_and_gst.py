"""Phase G regression tests: reliable async OCR, single-pass optimization, bulk Data Store, and GST extraction."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import time
from types import SimpleNamespace

import openpyxl
import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.models.invoice import Invoice
from backend.app.models.ocr_job import OcrJob
from backend.app.models.product_row import ProductRow
from backend.app.models.store import Store, StoreInvoiceLink
from backend.app.services.catalyst_datastore import CatalystDataStoreSession
from backend.app.services.extraction_service import ExtractionService
from backend.app.services.ocr import InvoiceParser, TesseractOCRProvider
from backend.app.services.ocr.base import ExtractedDocumentResult, ExtractedInvoiceMetadata, ExtractedLineItem
from backend.app.services.ocr.tesseract_provider import _preprocess_grayscale_image
from backend.app.services.ocr_job_service import recover_stale_ocr_jobs
from backend.app.services.storage import LocalStorageService
from tests.synthetic_invoice_fixture import build_synthetic_ten_page_invoice_bytes
from tests.test_catalyst_persistence import _FakeCatalystApp


def _render_synthetic_scanned_pdf(
    pages_lines: list[list[str]],
    *,
    dpi: int = 180,
    bg_gray: int = 255,
    fg_gray: int = 0,
    width: int = 595,
    height: int = 842,
) -> bytes:
    """Create a multi-page image-based synthetic PDF with configurable contrast/DPI."""
    doc = pymupdf.open()
    for lines in pages_lines:
        tmp = pymupdf.open()
        p = tmp.new_page(width=width, height=height)
        if bg_gray < 255:
            p.draw_rect(p.rect, color=None, fill=(bg_gray / 255.0,) * 3)
        y = 42
        fg = (fg_gray / 255.0,) * 3
        for line in lines:
            p.insert_text((36, y), line, fontsize=10, fontname="helv", color=fg)
            y += 16
        pix = p.get_pixmap(dpi=dpi)
        png = pix.tobytes("png")
        tmp.close()

        out_p = doc.new_page(width=width, height=height)
        out_p.insert_image(out_p.rect, stream=png)
    data = doc.tobytes()
    doc.close()
    return data


class TestReliableAsyncOcrJobs:
    """Verify bounded wait -> HTTP 202 handoff, concurrency deduplication, heartbeats, and restart recovery."""

    def test_slow_ocr_returns_202_and_completes_with_heartbeats(
        self, client: TestClient, test_db_session, test_storage, monkeypatch
    ):
        from backend.app.api.routes import internal_jobs as internal_mod
        from backend.app.api.routes import invoices as inv_mod
        from backend.app.services import ocr_job_service as job_svc

        cfg = Settings(
            _env_file=None,
            environment="development",
            catalyst_ocr_async_enabled=True,
            catalyst_ocr_jobpool_id="108399000000017001",
            catalyst_ocr_appsail_target_id="appsail123",
            catalyst_ocr_job_secret="phase-g-job-secret",
            ocr_callback_wait_seconds=0.05,  # Shorter than simulated OCR duration
            ocr_job_stale_seconds=60,
            ocr_job_max_attempts=3,
        )
        monkeypatch.setattr(inv_mod, "get_settings", lambda: cfg)
        monkeypatch.setattr(internal_mod, "get_settings", lambda: cfg)
        monkeypatch.setattr(internal_mod, "get_storage_service", lambda: test_storage)

        pdf = _render_synthetic_scanned_pdf([["TAX INVOICE", "SLOW TEST"]])
        r_up = client.post("/api/invoices/upload", files=[("files", ("slow.pdf", pdf, "application/pdf"))])
        assert r_up.status_code == 200
        inv_id = r_up.json()["items"][0]["invoice"]["id"]

        ocr_job = OcrJob(
            invoice_id=inv_id,
            job_name="ocr_slow_test_1",
            job_status="PENDING",
            attempt_count=0,
        )
        test_db_session.add(ocr_job)
        test_db_session.commit()

        call_count = {"n": 0}
        heartbeats: list[float] = []

        def _slow_extract(self, invoice_id: str, db, storage, heartbeat_cb=None):
            call_count["n"] += 1
            for _ in range(3):
                time.sleep(0.08)
                if heartbeat_cb:
                    heartbeat_cb()
                    heartbeats.append(time.monotonic())
            inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
            inv.processing_status = "extracted"
            inv.supplier_name = "SYNTHETIC SLOW SUPPLIER"
            db.commit()
            return SimpleNamespace(invoice_id=invoice_id, status="extracted", total_items_extracted=0)

        monkeypatch.setattr(job_svc.ExtractionService, "extract_invoice", _slow_extract)

        # 1. Callback hands off cleanly with 202 instead of blocking until 408 timeout
        t0 = time.perf_counter()
        r_cb = client.post(
            "/api/internal/jobs/ocr-extract",
            params={"invoice_id": inv_id, "ocr_job_id": ocr_job.id},
            headers={"X-Catalyst-Job-Secret": "phase-g-job-secret"},
        )
        elapsed_cb = time.perf_counter() - t0
        assert r_cb.status_code == 202
        assert elapsed_cb < 0.25
        body = r_cb.json()
        assert body["status"] == "RUNNING"
        assert body["accepted"] is True
        assert body["attempt_count"] == 1

        # 2. Concurrent duplicate delivery while RUNNING is deduplicated immediately (no second OCR run)
        r_dup = client.post(
            "/api/internal/jobs/ocr-extract",
            params={"invoice_id": inv_id, "ocr_job_id": ocr_job.id},
            headers={"X-Catalyst-Job-Secret": "phase-g-job-secret"},
        )
        assert r_dup.status_code == 202
        assert r_dup.json().get("deduplicated") is True

        # 3. Wait for background worker to finish and verify status + heartbeats
        deadline = time.monotonic() + 3.0
        final_status = None
        while time.monotonic() < deadline:
            r_st = client.get(f"/api/invoices/{inv_id}/extract/status")
            assert r_st.status_code == 200
            final_status = r_st.json()
            if final_status["job"]["job_status"] == "SUCCESS":
                break
            time.sleep(0.05)

        assert final_status is not None
        assert final_status["processing_status"] == "extracted"
        assert final_status["job"]["job_status"] == "SUCCESS"
        assert final_status["job"]["attempt_count"] == 1
        assert call_count["n"] == 1
        assert len(heartbeats) >= 3

    def test_stale_running_lease_recovered_after_appsail_restart(
        self, client: TestClient, test_db_session, test_storage, monkeypatch
    ):
        from backend.app.api.routes import internal_jobs as internal_mod

        cfg = Settings(
            _env_file=None,
            environment="development",
            catalyst_ocr_async_enabled=True,
            catalyst_ocr_jobpool_id="108399000000017001",
            catalyst_ocr_appsail_target_id="appsail123",
            catalyst_ocr_job_secret="phase-g-job-secret",
            ocr_job_stale_seconds=30,
            ocr_job_max_attempts=3,
        )
        monkeypatch.setattr(internal_mod, "get_settings", lambda: cfg)

        pdf = _render_synthetic_scanned_pdf([["TAX INVOICE", "STALE RECOVERY"]])
        r_up = client.post("/api/invoices/upload", files=[("files", ("stale.pdf", pdf, "application/pdf"))])
        inv_id = r_up.json()["items"][0]["invoice"]["id"]
        inv = test_db_session.query(Invoice).filter_by(id=inv_id).first()
        inv.processing_status = "processing"

        stale_time = datetime.now(timezone.utc) - timedelta(minutes=5)
        recoverable_job = OcrJob(
            invoice_id=inv_id,
            job_name="ocr_stale_rec",
            job_status="RUNNING",
            attempt_count=1,
            created_at=stale_time,
            updated_at=stale_time,
        )
        test_db_session.add(recoverable_job)
        test_db_session.commit()

        submitted = []
        fake_cat_app = SimpleNamespace(
            job_scheduling=lambda: SimpleNamespace(
                job=SimpleNamespace(submit_job=lambda meta: (submitted.append(meta) or {"job_id": "rec_job_1"}))
            )
        )
        import backend.app.services.catalyst_context as ctx_mod

        monkeypatch.setattr(ctx_mod, "get_active_catalyst_app", lambda req=None: fake_cat_app)

        r_rec = client.post(
            "/api/internal/jobs/recover-stale",
            headers={"X-Catalyst-Job-Secret": "phase-g-job-secret"},
        )
        assert r_rec.status_code == 200
        rec_body = r_rec.json()
        assert rec_body["requeued_count"] == 1
        assert recoverable_job.id in rec_body["requeued_job_ids"]
        assert len(submitted) == 1

        test_db_session.expire_all()
        reloaded = test_db_session.query(OcrJob).filter_by(id=recoverable_job.id).first()
        assert reloaded.job_status == "PENDING"
        assert reloaded.catalyst_job_id == "rec_job_1"

        # Exhausted attempts are marked FAILURE cleanly instead of looping forever
        reloaded.job_status = "RUNNING"
        reloaded.attempt_count = 3
        reloaded.updated_at = stale_time
        test_db_session.commit()

        summary2 = recover_stale_ocr_jobs(test_db_session, settings=cfg, catalyst_app=fake_cat_app)
        assert summary2["failed_count"] == 1
        test_db_session.expire_all()
        reloaded2 = test_db_session.query(OcrJob).filter_by(id=recoverable_job.id).first()
        assert reloaded2.job_status == "FAILURE"
        inv_after = test_db_session.query(Invoice).filter_by(id=inv_id).first()
        assert inv_after.processing_status == "failed"

    def test_internal_worker_runs_cleanly_with_non_context_open_db_session(
        self, client: TestClient, test_db_session, test_storage, monkeypatch
    ):
        """Regression test: open_db_session() returns a Session (not a context manager) in Catalyst mode."""
        from backend.app.api.routes import internal_jobs as internal_mod
        from backend.app.database import get_db

        cfg = Settings(
            _env_file=None,
            environment="development",
            catalyst_ocr_job_secret="phase-g-job-secret",
            ocr_callback_wait_seconds=5.0,
        )
        monkeypatch.setattr(internal_mod, "get_settings", lambda: cfg)
        monkeypatch.setattr(internal_mod, "get_storage_service", lambda: test_storage)

        pdf = _render_synthetic_scanned_pdf([[
            "BHARAT SYNTHETIC TIMBERS LLP",
            "Description HSN Qty Unit Rate Taxable",
            "1 Flush Door 4418 2 NOS 3000.00 6000.00",
            "CGST @ 9%: 540.00",
            "SGST @ 9%: 540.00",
        ]])
        r_up = client.post("/api/invoices/upload", files=[("files", ("nonctx.pdf", pdf, "application/pdf"))])
        assert r_up.status_code == 200
        inv_id = r_up.json()["items"][0]["invoice"]["id"]

        ocr_job = OcrJob(
            invoice_id=inv_id,
            job_name="ocr_nonctx_1",
            job_status="PENDING",
            attempt_count=0,
        )
        test_db_session.add(ocr_job)
        test_db_session.commit()

        fake_app = _FakeCatalystApp()
        # Seed equivalent invoice in fake Catalyst Data Store session so worker opens via open_db_session()
        cat_db = CatalystDataStoreSession(fake_app)
        up_inv = test_db_session.query(Invoice).filter_by(id=inv_id).first()
        cat_db.add(Invoice(id=up_inv.id, filename=up_inv.filename, file_path=up_inv.file_path, processing_status="uploaded"))
        cat_db.add(OcrJob(id=ocr_job.id, invoice_id=inv_id, job_name=ocr_job.job_name, job_status="PENDING", attempt_count=0))
        cat_db.commit()

        from backend.app.main import app
        orig_override = app.dependency_overrides.pop(get_db, None)
        monkeypatch.setattr(internal_mod, "open_db_session", lambda catalyst_app=None: CatalystDataStoreSession(fake_app))
        import backend.app.database as db_mod
        monkeypatch.setattr(db_mod, "open_db_session", lambda request=None, catalyst_app=None: CatalystDataStoreSession(fake_app))

        try:
            r_cb = client.post(
                "/api/internal/jobs/ocr-extract",
                params={"invoice_id": inv_id, "ocr_job_id": ocr_job.id},
                headers={"X-Catalyst-Job-Secret": "phase-g-job-secret"},
            )
            assert r_cb.status_code == 200
            assert r_cb.json()["status"] == "SUCCESS"
        finally:
            if orig_override is not None:
                app.dependency_overrides[get_db] = orig_override


class TestSinglePassOcrAndBulkDataStore:
    """Verify single-pass timings, low-contrast scan preprocessing, and bulk Data Store insert_rows."""

    def test_single_pass_ocr_stage_timings_and_accuracy_parity(self):
        pdf_bytes = build_synthetic_ten_page_invoice_bytes()
        provider = TesseractOCRProvider(dpi=200)
        hb_calls: list[int] = []
        res = provider.extract_document(pdf_bytes, heartbeat_cb=lambda: hb_calls.append(1))

        assert len(res.items) == 13
        assert len(res.pages) == 10
        assert len(hb_calls) == 10
        assert res.timings is not None
        for key in (
            "pdf_inspection_ms",
            "page_rendering_ms",
            "image_preprocessing_ms",
            "tesseract_ocr_ms",
            "text_parsing_ms",
            "gst_extraction_ms",
            "supplier_extraction_ms",
            "per_page_ocr",
        ):
            assert key in res.timings

        p1 = next(i for i in res.items if i.page_number == 1)
        assert p1.gst_rate == 18.0
        assert p1.purchase_price == 413.00
        assert p1.sale_price == 495.60

        p9 = next(i for i in res.items if i.page_number == 9)
        assert p9.gst_rate == 5.0
        assert p9.purchase_price == 1157.63

    def test_dim_low_contrast_scan_triggers_adaptive_preprocessing(self):
        # Simulate dim/low-contrast scan (dark gray text on medium-gray background)
        pdf_bytes = _render_synthetic_scanned_pdf(
            [[
                "BHARAT SYNTHETIC TIMBERS LLP",
                "GSTIN/UIN: 33AABCB1234D1Z5",
                "Buyer (Bill to): Sri Jain Plywoods & Glasses",
                "GSTIN/UIN: 33AAEFJ6707B1ZU",
                "Description HSN/SAC Qty Unit Rate Taxable",
                "1 Flush Door 4418 2 NOS 3000.00 6000.00",
                "CGST @ 9%: 540.00",
                "SGST @ 9%: 540.00",
            ]],
            dpi=140,
            bg_gray=175,
            fg_gray=85,
        )
        provider = TesseractOCRProvider(dpi=150)
        res = provider.extract_document(pdf_bytes)
        assert res.timings["per_page_ocr"][0]["preprocessed"] is True
        assert len(res.items) == 1
        assert res.items[0].gst_rate == 18.0
        assert res.items[0].purchase_price == 3540.00

    def test_bulk_datastore_insert_rows_for_55_products_preserves_stores_and_avoids_dups(self, temp_dir):
        fake_app = _FakeCatalystApp()
        bulk_calls: list[tuple[str, int]] = []
        single_calls: list[str] = []

        orig_ds = fake_app.datastore

        def _counting_ds():
            ds = orig_ds()
            orig_table = ds.table

            def _table(name: str):
                tbl = orig_table(name)
                orig_insert = tbl.insert_row
                orig_bulk = tbl.insert_rows

                def _insert(row):
                    single_calls.append(name)
                    return orig_insert(row)

                def _bulk(rows):
                    bulk_calls.append((name, len(rows)))
                    return orig_bulk(rows)

                tbl.insert_row = _insert
                tbl.insert_rows = _bulk
                return tbl

            return SimpleNamespace(table=_table)

        fake_app.datastore = _counting_ds

        storage = LocalStorageService(str(temp_dir / "bulk_storage"))
        db = CatalystDataStoreSession(fake_app)

        # Mock an OCR result with 55 products + 4 distinct suppliers
        class _FiftyFiveRowProvider:
            def extract_document(self, pdf_bytes, heartbeat_cb=None):
                from backend.app.services.ocr.base import ExtractedPageData, ExtractedStoreData

                items = [
                    ExtractedLineItem(
                        page_number=(idx // 6) + 1,
                        line_number=idx + 1,
                        product_name=f"Synthetic Plywood Item {idx + 1}",
                        hsn_sac="4412",
                        quantity=2.0,
                        unit="PCS",
                        taxable_amount=1000.0,
                        gst_rate=18.0,
                        purchase_price=590.0,
                        sale_price=708.0,
                        pricing_confidence="confident",
                        field_confidences={"gst_rate": "confident"},
                    )
                    for idx in range(55)
                ]
                stores = [
                    ExtractedStoreData(
                        page_number=s_idx + 1,
                        full_name=f"SYNTHETIC SUPPLIER {s_idx + 1}",
                        gstin=f"33AABCS123{s_idx}F1Z5",
                        country="India",
                        country_source="defaulted",
                    )
                    for s_idx in range(4)
                ]
                return ExtractedDocumentResult(
                    engine_name="Synthetic55Provider",
                    metadata=ExtractedInvoiceMetadata(supplier_name="SYNTHETIC SUPPLIER 1"),
                    stores=stores,
                    items=items,
                    pages=[ExtractedPageData(page_number=1, text="ok", avg_confidence=95.0, items=items)],
                    timings={"tesseract_ocr_ms": 100.0, "text_parsing_ms": 2.0, "gst_extraction_ms": 1.0},
                )

        pdf_key = storage.save_invoice_pdf(
            invoice_id="inv_bulk_55",
            content=b"%PDF-1.4 mock",
            original_filename="bulk55.pdf",
        )
        inv = Invoice(
            id="inv_bulk_55",
            filename="bulk55.pdf",
            file_path=pdf_key,
            processing_status="uploaded",
        )
        db.add(inv)
        db.commit()
        single_calls.clear()
        bulk_calls.clear()

        service = ExtractionService(ocr_provider=_FiftyFiveRowProvider())
        summary = service.extract_invoice(invoice_id="inv_bulk_55", db=db, storage=storage)
        assert summary.total_items_extracted == 55
        # ProductRows must have used a single bulk insert_rows(55) call, NOT 55 single insert_row calls!
        assert ("ProductRows", 55) in bulk_calls
        assert "ProductRows" not in single_calls

        persisted_rows = db.query(ProductRow).filter(ProductRow.invoice_id == "inv_bulk_55").all()
        assert len(persisted_rows) == 55
        persisted_stores = db.query(Store).all()
        persisted_links = db.query(StoreInvoiceLink).filter(StoreInvoiceLink.invoice_id == "inv_bulk_55").all()
        assert len(persisted_stores) == 4
        assert len(persisted_links) == 4


class TestGstLayoutAccuracyAndIsolation:
    """Comprehensive GST layout and anti-leakage regression tests."""

    def test_tally_ocr_dropped_percent_mathematical_corroboration_preserves_audit_and_requires_approval(self):
        text = "\n".join([
            "SHREENATHJI APEX PVT LTD",
            "GSTIN/UIN: 33AAYCS0664B2ZA",
            "Sl Description of Goods HSN/SAC Quantity Rate per Disc. % Amount",
            "1 RG 1018 WALL TO GLASS 83024110 1 SET 441.00 SET 441.00",
            "HSN/SAC Taxable Value CGST SGST/UTGST Total Tax Amount",
            "Rate Amount Rate Amount",
            "83024110 441.00 9 39.69 9 39.69 79.38",
        ])
        res = InvoiceParser().parse_document([{"page_number": 1, "text": text, "mupdf_text": ""}])
        assert len(res.items) == 1
        item = res.items[0]
        assert item.gst_rate == 18.0
        assert item.field_confidences["gst_rate"] == "confident"
        assert item.gst_corroboration == "mathematically_corroborated"
        assert item.gst_components.get("cgst_amount") == 39.69
        assert item.gst_components.get("sgst_amount") == 39.69
        assert item.gst_components.get("taxable_amount") == 441.0
        assert "mathematically_corroborated" in (item.gst_evidence or "")
        # Purchase Price = 441 * 1.18 = 520.38
        assert item.purchase_price == 520.38
        assert item.sale_price == 624.46

    def test_multi_page_hsn_summary_inline_disc_gst_cgst_sgst_and_igst(self):
        parser = InvoiceParser()

        # Multi-page invoice: Page 1 items, Page 2 HSN summary
        mp_res = parser.parse_document([
            {
                "page_number": 1,
                "mupdf_text": "",
                "text": "\n".join([
                    "BHARAT SYNTHETIC TIMBERS LLP",
                    "GSTIN/UIN: 33AABCB1234D1Z5",
                    "Invoice No. : BST-2026-09",
                    "Description HSN Qty Unit Rate Taxable",
                    "1 Glass Handle 83024110 2 SET 500.00 1000.00",
                ]),
            },
            {
                "page_number": 2,
                "mupdf_text": "",
                "text": "\n".join([
                    "HSN/SAC Taxable Value CGST SGST Total Tax",
                    "Rate Amount Rate Amount",
                    "83024110 1000.00 9% 90.00 9% 90.00 180.00",
                ]),
            },
        ])
        assert mp_res.items[0].gst_rate == 18.0
        assert mp_res.items[0].purchase_price == 590.00

        # Inline Disc% + GST%
        disc_gst = parser.parse_document([{
            "page_number": 1,
            "mupdf_text": "",
            "text": "\n".join([
                "BHARAT SYNTHETIC TIMBERS LLP",
                "Description HSN Qty Unit Rate Disc% GST% Taxable",
                "1 Hinge SS 8302 5 PCS 100.00 10% 18% 450.00",
            ]),
        }])
        assert disc_gst.items[0].discount_percent == 10.0
        assert disc_gst.items[0].gst_rate == 18.0
        assert disc_gst.items[0].purchase_price == 106.20

        # Separate CGST% + SGST% + Net Amt columns
        sep_cols = parser.parse_document([{
            "page_number": 1,
            "mupdf_text": "",
            "text": "\n".join([
                "BHARAT SYNTHETIC TIMBERS LLP",
                "Description HSN Qty Unit Rate Taxable CGST% SGST% Net Amt",
                "1 Flush Door 4418 2 NOS 3000.00 6000.00 9% 9% 7080.00",
            ]),
        }])
        assert sep_cols.items[0].gst_rate == 18.0
        assert sep_cols.items[0].gst_included_in_amount is True
        assert sep_cols.items[0].purchase_price == 3540.00

        # IGST summary
        igst_res = parser.parse_document([{
            "page_number": 1,
            "mupdf_text": "",
            "text": "\n".join([
                "BHARAT SYNTHETIC TIMBERS LLP",
                "Description HSN Qty Unit Rate Taxable",
                "1 Acrylic Sheet 3920 4 PCS 1000.00 4000.00",
                "IGST @ 18%: 720.00",
            ]),
        }])
        assert igst_res.items[0].gst_rate == 18.0
        assert igst_res.items[0].purchase_price == 1180.00

    def test_no_cross_hsn_rate_leakage_when_second_hsn_summary_is_missing_or_uncorroborated(self):
        text = "\n".join([
            "BHARAT SYNTHETIC TIMBERS LLP",
            "GSTIN/UIN: 33AABCB1234D1Z5",
            "Description HSN Qty Unit Rate Taxable",
            "1 Timber Veneer 4408 2 NOS 1000.00 2000.00",
            "2 Door Closers 8302 2 NOS 1000.00 2000.00",
            "HSN/SAC Taxable Value CGST Rate CGST Amt SGST Rate SGST Amt Total",
            "4408 2000.00 6% 120.00 6% 120.00 240.00",
            "8302 2000.00 9 9",  # Percentage AND tax amounts missing -> uncorroborated!
        ])
        res = InvoiceParser().parse_document([{"page_number": 1, "text": text, "mupdf_text": ""}])
        assert len(res.items) == 2
        assert res.items[0].hsn_sac == "4408"
        assert res.items[0].gst_rate == 12.0
        assert res.items[0].purchase_price == 1120.00

        # HSN 8302 MUST NOT borrow 12% from HSN 4408!
        assert res.items[1].hsn_sac == "8302"
        assert res.items[1].gst_rate is None
        assert res.items[1].purchase_price is None
        assert res.items[1].pricing_confidence == "uncertain"

    def test_rasterized_corroborated_invoice_end_to_end_never_auto_approves_and_exports_29_col(
        self, client: TestClient, test_db_session
    ):
        pdf = _render_synthetic_scanned_pdf([[
            "SHREENATHJI APEX PVT LTD",
            "GSTIN/UIN: 33AAYCS0664B2ZA",
            "Invoice No. : SYN-CORR-01",
            "Dated : 01-Dec-2026",
            "Buyer (Bill to): Sri Jain Plywoods & Glasses",
            "GSTIN/UIN: 33AAEFJ6707B1ZU",
            "Sl Description HSN/SAC Qty Rate per Amount",
            "1 RG 1018 WALL TO GLASS 83024110 1 SET 441.00 SET 441.00",
            "HSN/SAC Taxable Value CGST SGST/UTGST Total Tax Amount",
            "Rate Amount Rate Amount",
            "83024110 441.00 9 39.69 9 39.69 79.38",
        ]])
        up = client.post("/api/invoices/upload", files=[("files", ("corr_tally.pdf", pdf, "application/pdf"))])
        assert up.status_code == 200
        inv_id = up.json()["items"][0]["invoice"]["id"]

        ext = client.post(f"/api/invoices/{inv_id}/extract")
        assert ext.status_code == 200
        items = ext.json()["items"]
        assert len(items) == 1
        row = items[0]
        # Must remain unapproved until human operator approves
        assert row["is_approved"] is False
        assert row["gst_rate"] == 18.0
        assert row["purchase_price"] == 520.38
        assert row["sale_price"] == 624.46

        inv = test_db_session.query(Invoice).filter_by(id=inv_id).first()
        assert inv.raw_ocr_data["timings"]["tesseract_ocr_ms"] > 0
        evidence = inv.raw_ocr_data["gst_evidence"][0]
        assert evidence["corroboration"] == "mathematically_corroborated"
        assert evidence["gst_components"]["cgst_amount"] == 39.69
        assert evidence["gst_components"]["sgst_amount"] == 39.69

        # Fill mandatory Brand + Group -> Approve -> Export 29-column template
        client.patch(
            f"/api/invoices/{inv_id}/products/{row['id']}",
            json={"brand": "APEX", "group_name": "Fittings"},
        )
        assert client.post(f"/api/invoices/{inv_id}/products/{row['id']}/approve").status_code == 200

        exp = client.post("/api/export/generate", json={"invoice_ids": [inv_id]})
        assert exp.status_code == 201
        dl = client.get(exp.json()["download_url"])
        wb = openpyxl.load_workbook(io.BytesIO(dl.content))
        ws = wb["Item Import"]
        assert ws.max_column == 29
        assert ws.cell(2, 10).value == 520.38
        assert ws.cell(2, 11).value == 624.46
        assert ws.cell(2, 15).value == 18.0
