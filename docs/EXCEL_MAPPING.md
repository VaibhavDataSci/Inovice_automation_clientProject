# Excel Mapping Contracts — Product & Store Workbooks

This document defines the field-level transformation contracts for the two independent export workbooks. Both workbooks are generated using direct openpyxl template cloning to ensure 100% fidelity with original formatting, column widths, fonts, and cell styling.

---

## 1. Product Master Data Mapping (`Product_Master_Data.xlsx`)

- **Authoritative Template**: `reference/Product_Master_Data.xlsx`
- **Worksheet Name**: `Item Import` (strictly `Item Import`, never `Sheet1`)
- **Total Columns**: Exactly 29 columns (A to AC)
- **Header Row**: Row 1 contains exact multi-line headers, parenthesized constraints, and trailing whitespace/newlines
- **Sample Dataset**: 992 sample rows (A2:AC993) are deleted during export; only approved invoice rows are written

### 29-Column Product Mapping Table

| Pos | Excel Col | Exact Header in Template | Source Field (`ProductRow`) | Transformation & Data Type Rule | Manual Entry? | Mandatory? |
| :---: | :---: | :--- | :--- | :--- | :---: | :---: |
| 1 | **Col A** | `Type* \n(Product / Service)` | `row.type` | String (`"Product"` or `"Service"`), defaults to `"Product"` | Operator Choice | **Yes** |
| 2 | **Col B** | `Group*\n(Max. 50 Chars)` | `row.group_name` | String truncated to max 50 chars; manual input | **Yes (Manual)** | **Yes** |
| 3 | **Col C** | `Brand*\n(Max. 50 Chars)` | `row.brand` | String truncated to max 50 chars; manual input | **Yes (Manual)** | **Yes** |
| 4 | **Col D** | `Item Code\n(Max. 50 Chars)` | `row.item_code` | String max 50 chars if present; `None` (blank cell) if empty | No | Optional |
| 5 | **Col E** | `Product Name*\n(Max. 50 Chars)` | `row.product_name` | String truncated to max 50 chars; extracted description or operator edited | Reviewed | **Yes** |
| 6 | **Col F** | `Print Name\n(Max. 50 Chars)` | `row.print_name` | String max 50 chars; mirrors `product_name` if not specified | Reviewed | Optional |
| 7 | **Col G** | `Unit\n(Max. 10 Chars)` | `row.unit` | String max 10 chars (e.g. `PCS`, `MTR`, `NOS`, `BOX`) | Reviewed | Optional |
| 8 | **Col H** | `Opening Stock\n(Max. 5 Chars)\n(Numeric)` | `row.opening_stock` | Float / Integer numeric cell; `None` (blank cell) if empty | No | Optional |
| 9 | **Col I** | `Opening Stock Value\n(Max. 10 Chars)\n(Numeric)` | `row.opening_stock_value` | Float / Integer numeric cell; `None` (blank cell) if empty | No | Optional |
| 10 | **Col J** | `Purchase Price*\n(Max. 10 Chars)\n(Numeric)` | `row.purchase_price` | Float numeric cell: GST-inclusive unit cost (`(taxable × (1 + gst/100)) ÷ qty` or `net_amount ÷ qty`), 2 decimals | Auto / Reviewed | **Yes** |
| 11 | **Col K** | `Sale Price*\n(Max. 10 Chars)\n(Numeric)` | `row.sale_price` | Float numeric cell: auto-calculated `Purchase Price × 1.20` (or manual override), 2 decimals | Auto / Editable | **Yes** |
| 12 | **Col L** | `Min. Sale Price\n(Max. 10 Chars)\n(Numeric)` | `row.min_sale_price` | Float numeric cell; `None` (blank cell) if empty | No | Optional |
| 13 | **Col M** | `M.R.P.\n(Max. 10 Chars)\n(Numeric)` | `row.mrp` | Float numeric cell; `None` (blank cell) if empty | No | Optional |
| 14 | **Col N** | `HSN/SAC\n(Max. 8 Chars)\n(Numeric)` | `row.hsn_sac` | String max 8 numeric digits (e.g. `39172310`) | Reviewed | Optional |
| 15 | **Col O** | `GST Rate (%)*\n(Max. 5 Chars)\n(Numeric)` | `row.gst_rate` | Float / Integer numeric cell (e.g. `18.0` or `18`); combined GST slab | Reviewed | **Yes** |
| 16 | **Col P** | `Sale Discount (%)\n(Max. 5 Chars)\n(Numeric)` | `row.sale_discount_pct` | Float numeric cell; `None` (blank cell) if empty | No | Optional |
| 17 | **Col Q** | `Reorder Level\n(Max. 5 Chars)\n(Numeric)` | `row.reorder_level` | Float numeric cell; `None` (blank cell) if empty | No | Optional |
| 18 | **Col R** | `Description\n(Max. 250 Chars)` | `row.description` | String max 250 chars; `None` (blank cell) if empty | No | Optional |
| 19 | **Col S** | `Print Description\n(Y/N)` | `row.print_description` | String `"Y"` or `"N"`, defaults to `"N"` | System | Optional |
| 20 | **Col T** | `One Click Sale\n(Y/N)` | `row.one_click_sale` | String `"Y"` or `"N"`, defaults to `"N"` | System | Optional |
| 21 | **Col U** | `Enable Tracking \n(Y/N)` | `row.enable_tracking` | String `"Y"` or `"N"`, defaults to `"N"` | System | Optional |
| 22 | **Col V** | `Print Serial \n(Y/N)` | `row.print_serial` | String `"Y"` or `"N"`, defaults to `"N"` | System | Optional |
| 23 | **Col W** | `Not For Sale \n(Y/N)` | `row.not_for_sale` | String `"Y"` or `"N"`, defaults to `"N"` | System | Optional |
| 24 | **Col X** | `Product Type\n(General/Apparel\n/Footwear)` | `row.product_type_category` | String `"General"`, `"Apparel"`, or `"Footwear"`; defaults to `"General"` | System | Optional |
| 25 | **Col Y** | `Cess Rate\n (Max. 5 Chars)\n(Numeric)` | `row.cess_rate` | Float / Integer numeric cell; defaults to `0` | System | Optional |
| 26 | **Col Z** | `Print Expiry Date \n(Y/N)` | `row.print_expiry_date` | String `"Y"` or `"N"`, defaults to `"N"` | System | Optional |
| 27 | **Col AA** | `Sale Price 2\n(Max. 10 Chars)\n(Numeric)` | `row.sale_price_2` | Float numeric cell; `None` (blank cell) if empty | No | Optional |
| 28 | **Col AB** | `Sale Price 3\n(Max. 10 Chars)\n(Numeric)` | `row.sale_price_3` | Float numeric cell; `None` (blank cell) if empty | No | Optional |
| 29 | **Col AC** | `Serial No / Barcode\n(Max. 20 Chars)\n` | `row.barcode` | String max 20 chars; `None` (blank cell) if empty | No | Optional |

---

## 2. Store Master Data Mapping (`cust.xlsx`)

- **Authoritative Template**: `reference/cust.xlsx`
- **Worksheet Name**: `Client Import` (strictly `Client Import`)
- **Total Columns**: Exactly 18 columns (A to R)
- **Header Row**: Row 1 contains 18 cells with exact multi-line headers, parenthesized constraints, and formatting
- **Deduplication Rule**: One row per unique approved supplier entity (never one per product or invoice)

### 18-Column Store Mapping Table

| Pos | Excel Col | Exact Header in Template | Target Field (`Store`) | Transformation & Data Type Rule | Extraction / Review Rule | Mandatory? |
| :---: | :---: | :--- | :--- | :--- | :--- | :---: |
| 1 | **Col A** | `Full Name* \n(Max. 50 Chars)` | `store.full_name` | String truncated to max 50 chars; `None` if absent | Extracted legal/trade name; operator can enter in Excel if missing | Optional for export |
| 2 | **Col B** | `Address*\n(Max. 200 Chars)` | `store.address` | String truncated to max 200 chars; `None` if absent | Extracted supplier physical address; operator can enter in Excel | Optional for export |
| 3 | **Col C** | `City\n(Max. 50 Chars)` | `store.city` | String max 50 chars; `None` if absent | Extracted city name or parsed from address | Optional |
| 4 | **Col D** | `State*\n(Max. 50 Chars)` | `store.state` | String max 50 chars; `None` if absent | Extracted or mapped from GSTIN state code (e.g. `33` $\rightarrow$ `Tamil Nadu`) | Optional for export |
| 5 | **Col E** | `Country*\n(Max. 50 Chars)` | `store.country` | String max 50 chars | Extracted Country is preserved; otherwise default to `India` with `country_source = "defaulted"`. Operator may edit it in UI or Excel. | Optional for export (defaults to India) |
| 6 | **Col F** | `PIN\n(Max. 6 Chars)\n(Numeric)` | `store.pin` | String max 6 numeric digits; `None` if absent | Extracted 6-digit postal PIN from address | Optional |
| 7 | **Col G** | `Email ID\n(Max. 50 Chars)` | `store.email_id` | String max 50 chars; `None` if absent | Extracted email address regex; blank if missing | Optional |
| 8 | **Col H** | `Phone No\n(Max. 12 Chars)\n(Numeric)` | `store.phone_no` | String max 12 numeric digits; `None` if absent | Extracted landline/telephone number; blank if missing | Optional |
| 9 | **Col I** | `Mobile No*\n(Max. 10 Chars)\n(Numeric)` | `store.mobile_no` | Optional string of exactly 10 numeric digits when present; Excel text cell, including leading zeros | Extract supplier mobile only. Leave blank when absent; operator may enter or edit it at any time. | Optional |
| 10 | **Col J** | `PAN No.\n(Max. 10 Chars)\n` | `store.pan_no` | String max 10 alphanumeric chars | Extracted directly or derived from `GSTIN[2:12]` (provenance explicitly tracked) | Optional |
| 11 | **Col K** | `GSTIN\n(Max. 15 Chars)\n` | `store.gstin` | String max 15 alphanumeric chars | Extracted 15-char supplier GSTIN regex | Optional |
| 12 | **Col L** | `Document Type\n(Max. 50 Chars)` | `selected_doc_type` | String max 50 chars (e.g. `"Tax Invoice"`) | Represents selected source invoice document type | Optional |
| 13 | **Col M** | `Document No.\n(Max. 20 Chars)` | `selected_doc_no` | String max 20 chars | Represents selected source invoice number (operator can select among linked invoices) | Optional |
| 14 | **Col N** | `Date of Birth\n(dd/mm/yyyy)` | `store.dob` | Date formatted string or `None` | Leave blank for commercial supplier entities | Optional |
| 15 | **Col O** | `Anniversary Date\n(dd/mm/yyyy)` | `store.anniversary_date` | Date formatted string or `None` | Leave blank for commercial supplier entities | Optional |
| 16 | **Col P** | `Opening Balance\n(Max. 10 Chars)\n(Numeric)` | `store.opening_balance` | Float / Numeric cell; `None` if absent | Leave blank unless manually entered | Optional |
| 17 | **Col Q** | `Credit Allowed\n(Y/N)\n` | `store.credit_allowed` | String `"Y"` or `"N"`; `None` if absent | Leave blank unless manually entered | Optional |
| 18 | **Col R** | `Credit Limit\n(Max. 10 Chars)\n(Numeric)` | `store.credit_limit` | Float / Numeric cell; `None` if absent | Leave blank unless manually entered | Optional |

---

## Template Verification & Integrity Rules
1. **Never alter reference template workbooks**: `Product_Master_Data.xlsx` and `cust.xlsx` in `reference/` are read-only gold masters.
2. **Cloning architecture**:
   - Product exporter clones `Product_Master_Data.xlsx`, verifies sheet `Item Import` and 29 columns, clears sample rows, and appends approved product rows.
   - Store exporter clones `cust.xlsx`, verifies sheet `Client Import` and 18 columns, and appends approved unique store rows.
3. **No Cross-Contamination**:
   - Product workbook never contains store metadata columns.
   - Store workbook never contains product line items.
   - Each workbook strictly follows its respective 29-column or 18-column specification.
4. **Phase 5 Implementation Status**:
   - The 18-column `cust.xlsx` mapping is **Fully Implemented and Verified** in Phase 5 via `StoreExcelExporter` (`backend/app/services/store_excel_exporter.py`).
   - Verified by Store export tests confirming column headers, sheet name `Client Import`, cell types, blank optional Mobile No, and absence of string `"None"`.


---

## Synthetic Mobile Identifier Mapping (`cust.xlsx`, Column I / `Mobile No*`)
- When `Store.mobile_no` is populated (`ocr_extracted`, `manual`, or persisted `synthetic_placeholder`), its exact 10-digit string is written to Column I (`Mobile No*`) with Excel text formatting (`number_format = "@"`), preserving any leading zeros.
- When `Store.mobile_no` is blank during Store Excel export, `StoreExcelExporter` invokes `allocate_synthetic_mobile_for_store()` (sequentially allocating from `SYNTHETIC_MOBILE_START`..`SYNTHETIC_MOBILE_END`, starting only with `1–5`) before writing Column I. If no range is configured, export is blocked with HTTP 422.
