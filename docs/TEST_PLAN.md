# Test Plan

Use the actual supplied sample invoice PDFs and original `Product_Master_Data.xlsx`. Do not replace them with invented examples.

## Sample suppliers named in project brief
Krishna Enterprises; Shree Vari Enterprises; Raj Engineers & Suppliers; Ganesh Enterprises; Wood India Trading Company; Shreenathji Apex.

## Functional scenarios
- [ ] Single-page PDF upload.
- [ ] Multipage PDF upload.
- [ ] Multiple PDFs in one batch.
- [ ] Different supplier layouts and multiple product rows.
- [ ] CGST + SGST, IGST, and direct GST rate.
- [ ] Discounted line and effective unit purchase price.
- [ ] Missing/unclear HSN or GST rate.
- [ ] Poor-quality scan and OCR failure.
- [ ] Genuine retry without duplicate rows.
- [ ] Edit extracted field.
- [ ] Manual Brand, Group, Sale Price.
- [ ] Add/remove product row.
- [ ] Block unapproved row from export.
- [ ] Combine multiple invoices in one workbook.
- [ ] Exactly 29 columns and correct header order.
- [ ] Numeric fields are numeric cells.
- [ ] Workbook opens in Excel or compatible software.

## Data integrity
- [ ] Original PDF persists after refresh.
- [ ] PDF remains linked to correct invoice.
- [ ] Raw OCR output retained.
- [ ] Corrections and approvals persist.
- [ ] OCR failure does not create fake rows.
- [ ] Invoice metadata is not added to export.
- [ ] Export contains approved rows only.

## Evidence
For every test record date, input file, expected result, actual result, pass/fail, logs/screenshots/test reference, and limitation. Do not claim accuracy without comparison to manually verified ground truth.
