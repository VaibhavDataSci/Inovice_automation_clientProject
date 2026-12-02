"""Declarative Zoho Catalyst Data Store schema manifest for Invoice Automation.

Replaces Alembic SQL migrations in Catalyst CloudScale Data Store deployments.
All table names, column definitions, foreign key cascades, and verified Development
table IDs are tracked here so Development and Production schemas stay consistent.
"""
from __future__ import annotations

import json
import sys
from typing import Any, Dict, List

CATALYST_PROJECT_ID = "108399000000013050"
CATALYST_ORG_ID = "60098783677"
CATALYST_DEFAULT_BUCKET = "srijain-invoice-1083990000"
CATALYST_OCR_JOBPOOL_ID = "108399000000017001"

# Verified Development environment table IDs in SrijainInvoice (108399000000013050)
DEV_TABLE_IDS: Dict[str, str] = {
    "Invoices": "108399000000018001",
    "ProductRows": "108399000000019001",
    "ExportBatches": "108399000000020001",
    "Stores": "108399000000021001",
    "StoreInvoiceLinks": "108399000000022001",
    "SyntheticMobileAllocations": "108399000000018360",
    "StoreExportBatches": "108399000000023001",
    "StoreExportItems": "108399000000024001",
    "Users": "108399000000019360",
    "UserSessions": "108399000000022360",
    "PasswordResetTokens": "108399000000025001",
    "OcrJobs": "108399000000026001",
}

CATALYST_TABLES: Dict[str, Dict[str, Any]] = {
    "Invoices": {
        "scope": "GLOBAL",
        "columns": [
            {"name": "id", "type": "varchar", "max_length": 36, "mandatory": True, "unique": True, "indexed": True},
            {"name": "filename", "type": "varchar", "max_length": 255, "mandatory": True},
            {"name": "file_path", "type": "text", "mandatory": True},
            {"name": "file_hash", "type": "varchar", "max_length": 64, "indexed": True},
            {"name": "file_size_bytes", "type": "int"},
            {"name": "page_count", "type": "int", "default": "1"},
            {"name": "batch_id", "type": "varchar", "max_length": 36, "indexed": True},
            {"name": "supplier_name", "type": "varchar", "max_length": 255},
            {"name": "supplier_gstin", "type": "varchar", "max_length": 20, "indexed": True},
            {"name": "invoice_number", "type": "varchar", "max_length": 100, "indexed": True},
            {"name": "invoice_date", "type": "varchar", "max_length": 50},
            {"name": "buyer_name", "type": "varchar", "max_length": 255},
            {"name": "buyer_gstin", "type": "varchar", "max_length": 20},
            {"name": "total_taxable_amount", "type": "double", "decimal_digits": 4},
            {"name": "total_tax_amount", "type": "double", "decimal_digits": 4},
            {"name": "total_invoice_amount", "type": "double", "decimal_digits": 4},
            {"name": "processing_status", "type": "varchar", "max_length": 50, "mandatory": True, "default": "uploaded", "indexed": True},
            {"name": "error_message", "type": "text"},
            {"name": "raw_ocr_summary", "type": "text"},
            {"name": "raw_ocr_stratus_key", "type": "varchar", "max_length": 255},
            {"name": "created_at", "type": "varchar", "max_length": 40, "mandatory": True},
            {"name": "updated_at", "type": "varchar", "max_length": 40, "mandatory": True},
        ],
    },
    "ProductRows": {
        "scope": "GLOBAL",
        "note": "Uses row_type instead of reserved 'type'; >20 cols so queries use get_paged_rows or batched ZCQL column lists.",
        "columns": [
            {"name": "id", "type": "varchar", "max_length": 36, "mandatory": True, "unique": True, "indexed": True},
            {"name": "invoice_id", "type": "varchar", "max_length": 36, "mandatory": True, "indexed": True},
            {"name": "invoice_rowid", "type": "foreign key", "parent": "Invoices.ROWID", "constraint": "ON-DELETE-CASCADE", "mandatory": True},
            {"name": "page_number", "type": "int", "mandatory": True, "default": "1"},
            {"name": "line_number", "type": "int", "mandatory": True, "default": "1"},
            {"name": "row_type", "type": "varchar", "max_length": 50, "mandatory": True, "default": "Product"},
            {"name": "group_name", "type": "varchar", "max_length": 50},
            {"name": "brand", "type": "varchar", "max_length": 50},
            {"name": "item_code", "type": "varchar", "max_length": 50},
            {"name": "product_name", "type": "varchar", "max_length": 100},
            {"name": "print_name", "type": "varchar", "max_length": 100},
            {"name": "unit", "type": "varchar", "max_length": 10},
            {"name": "opening_stock", "type": "double", "decimal_digits": 4},
            {"name": "opening_stock_value", "type": "double", "decimal_digits": 4},
            {"name": "purchase_price", "type": "double", "decimal_digits": 2},
            {"name": "sale_price", "type": "double", "decimal_digits": 2},
            {"name": "min_sale_price", "type": "double", "decimal_digits": 2},
            {"name": "mrp", "type": "double", "decimal_digits": 2},
            {"name": "hsn_sac", "type": "varchar", "max_length": 20},
            {"name": "gst_rate", "type": "double", "decimal_digits": 2},
            {"name": "sale_discount_pct", "type": "double", "decimal_digits": 2},
            {"name": "reorder_level", "type": "double", "decimal_digits": 2},
            {"name": "description", "type": "varchar", "max_length": 250},
            {"name": "print_description", "type": "varchar", "max_length": 5, "default": "N"},
            {"name": "one_click_sale", "type": "varchar", "max_length": 5, "default": "N"},
            {"name": "enable_tracking", "type": "varchar", "max_length": 5, "default": "N"},
            {"name": "print_serial", "type": "varchar", "max_length": 5, "default": "N"},
            {"name": "not_for_sale", "type": "varchar", "max_length": 5, "default": "N"},
            {"name": "product_type_category", "type": "varchar", "max_length": 50, "default": "General"},
            {"name": "cess_rate", "type": "double", "decimal_digits": 2},
            {"name": "print_expiry_date", "type": "varchar", "max_length": 5, "default": "N"},
            {"name": "sale_price_2", "type": "double", "decimal_digits": 2},
            {"name": "sale_price_3", "type": "double", "decimal_digits": 2},
            {"name": "barcode", "type": "varchar", "max_length": 50},
            {"name": "raw_quantity", "type": "double", "decimal_digits": 4},
            {"name": "raw_list_price", "type": "double", "decimal_digits": 4},
            {"name": "raw_discount_percent", "type": "double", "decimal_digits": 4},
            {"name": "raw_discount_amount", "type": "double", "decimal_digits": 4},
            {"name": "raw_taxable_amount", "type": "double", "decimal_digits": 4},
            {"name": "raw_net_amount", "type": "double", "decimal_digits": 4},
            {"name": "raw_gst_rate", "type": "double", "decimal_digits": 2},
            {"name": "tax_treatment", "type": "varchar", "max_length": 40},
            {"name": "gst_included_in_amount", "type": "boolean", "mandatory": True, "default": "false"},
            {"name": "purchase_price_source", "type": "varchar", "max_length": 30, "mandatory": True, "default": "auto_calculated"},
            {"name": "sale_price_source", "type": "varchar", "max_length": 30, "mandatory": True, "default": "auto_calculated"},
            {"name": "pricing_confidence", "type": "varchar", "max_length": 20, "mandatory": True, "default": "uncertain"},
            {"name": "pricing_breakdown", "type": "text"},
            {"name": "review_status", "type": "varchar", "max_length": 50, "mandatory": True, "default": "pending", "indexed": True},
            {"name": "is_approved", "type": "boolean", "mandatory": True, "default": "false", "indexed": True},
            {"name": "approved_at", "type": "varchar", "max_length": 40},
            {"name": "approved_by", "type": "varchar", "max_length": 100},
            {"name": "validation_warnings", "type": "text"},
            {"name": "is_manually_edited", "type": "boolean", "mandatory": True, "default": "false"},
            {"name": "created_at", "type": "varchar", "max_length": 40, "mandatory": True},
            {"name": "updated_at", "type": "varchar", "max_length": 40, "mandatory": True},
        ],
    },
    "ExportBatches": {"scope": "GLOBAL"},
    "Stores": {"scope": "GLOBAL"},
    "StoreInvoiceLinks": {"scope": "GLOBAL"},
    "SyntheticMobileAllocations": {"scope": "GLOBAL"},
    "StoreExportBatches": {"scope": "GLOBAL"},
    "StoreExportItems": {"scope": "GLOBAL"},
    "Users": {"scope": "GLOBAL"},
    "UserSessions": {"scope": "GLOBAL"},
    "PasswordResetTokens": {"scope": "GLOBAL"},
    "OcrJobs": {"scope": "GLOBAL"},
}


def validate_manifest() -> List[str]:
    errors: List[str] = []
    for name in CATALYST_TABLES:
        if name not in DEV_TABLE_IDS:
            errors.append(f"Missing Development table ID for {name}")
    return errors


if __name__ == "__main__":
    issues = validate_manifest()
    if issues:
        print(json.dumps({"status": "error", "issues": issues}, indent=2))
        sys.exit(1)
    print(
        json.dumps(
            {
                "status": "ok",
                "project_id": CATALYST_PROJECT_ID,
                "org_id": CATALYST_ORG_ID,
                "tables": len(CATALYST_TABLES),
                "bucket": CATALYST_DEFAULT_BUCKET,
                "jobpool_id": CATALYST_OCR_JOBPOOL_ID,
            },
            indent=2,
        )
    )
