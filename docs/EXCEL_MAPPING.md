# Excel Mapping Contract

## Authoritative template
`Product_Master_Data.xlsx` is the source of truth. Verified during Phase 0 audit:
- Sheet name: `Item Import` (must be named `Item Import`, not `Sheet1`).
- Total columns: Exactly 29 columns (A to AC).
- Header row: Row 1 contains 29 cells with specific multi-line headers, parenthesized constraints, and trailing whitespace/newlines.
- Sample dataset: 992 rows (A2:AC993), used strictly for schema verification and not for matching.

## Verified 29-Column Header Reference & Complete Mapping Table (from Product_Master_Data.xlsx)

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
| 10 | **Col J** | `Purchase Price*\n(Max. 10 Chars)\n(Numeric)` | `row.purchase_price` | Float numeric cell: $\text{taxable} / \text{qty}$, 2 decimals | Reviewed | **Yes** |
| 11 | **Col K** | `Sale Price*\n(Max. 10 Chars)\n(Numeric)` | `row.sale_price` | Float numeric cell; manual operator entry, 2 decimals | **Yes (Manual)** | **Yes** |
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

## Comparison Note
The exact workbook header strings include newline characters (`\n`) and exact character limit notes (e.g., `\n(Max. 50 Chars)`). The generator must clone the exact template workbook headers and sheet name (`Item Import`) rather than generating headers from memory.

## Known field rules
- Product Name: invoice product description.
- Unit: invoice unit.
- Purchase Price: effective per-unit purchase price before GST, per `EXTRACTION_RULES.md`.
- HSN/SAC: extract when present.
- GST Rate (%): normalized combined percentage per line.
- Cess Rate: extract when explicitly available.
- Brand, Group, Sale Price: manual entry.

## Unknown fields
Do not invent Item Code, stock values, Min. Sale Price, M.R.P., Sale Discount, Reorder Level, descriptions, Y/N flags, Product Type, alternate sale prices, serial number, or barcode. Determine optional/mandatory status from the actual workbook/application contract. Leave optional unsupported values blank; flag mandatory unsupported values for manual entry. Do not assume defaults for Type, flags, or Product Type without an explicit client decision.

## Export validation
Before download, verify exactly 29 columns, exact headers/order, one row per approved product line, numeric cell types, accepted Y/N values, mandatory fields completed, no invoice metadata columns, multiple invoices combined, and unapproved rows excluded. Confirm the workbook opens successfully.
