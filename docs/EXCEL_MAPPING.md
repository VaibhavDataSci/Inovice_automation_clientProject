# Excel Mapping Contract

## Authoritative template
`Product_Master_Data.xlsx` is the source of truth. Inspect the actual workbook before implementing or changing export. Preserve exactly 29 columns, exact header text (including line breaks), order, data types, and relevant formatting. Do not recreate a simplified template.

## Column order in the project specification
1. Type* (Product / Service)
2. Group* (Max. 50 Chars)
3. Brand* (Max. 50 Chars)
4. Item Code (Max. 50 Chars)
5. Product Name* (Max. 50 Chars)
6. Print Name (Max. 50 Chars)
7. Unit (Max. 10 Chars)
8. Opening Stock (Numeric)
9. Opening Stock Value (Numeric)
10. Purchase Price* (Numeric)
11. Sale Price* (Numeric)
12. Min. Sale Price (Numeric)
13. M.R.P. (Numeric)
14. HSN/SAC (Numeric)
15. GST Rate (%)* (Numeric)
16. Sale Discount (%) (Numeric)
17. Reorder Level (Numeric)
18. Description (Max. 250 Chars)
19. Print Description (Y/N)
20. One Click Sale (Y/N)
21. Enable Tracking (Y/N)
22. Print Serial (Y/N)
23. Not For Sale (Y/N)
24. Product Type (General/Apparel/Footwear)
25. Cess Rate (Numeric)
26. Print Expiry Date (Y/N)
27. Sale Price 2 (Numeric)
28. Sale Price 3 (Numeric)
29. Serial No / Barcode

If the actual workbook differs from this textual list, report the discrepancy and follow the workbook only after owner confirmation.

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
