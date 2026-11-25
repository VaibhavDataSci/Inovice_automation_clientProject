# OCR and Extraction Rules

## General
Supplier invoice layouts vary across suppliers. Use document content, labels, table structure, and page context rather than fixed coordinates tied to one supplier. Support scanned PDFs, single/multipage files, multiple line items, and batch uploads.

## Invoice-level fields
Extract and retain internally:
- `supplier_name`: Detected via entity catalog and legal name matching.
- `supplier_gstin`: Extracted via regex `[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}[Zz][0-9A-Z]{1}`.
- `invoice_number`: Extracted from invoice header fields.
- `invoice_date`: Extracted and normalized.
- `buyer_name`: Verified against client entity (`SRI JAIN PLYWOODS & GLASSES`).
- `buyer_gstin`: Client GSTIN `33AAEFJ6707B1ZU`.
- `total_taxable_amount`, `total_tax_amount`, `total_invoice_amount`: Stored internally for audit reconciliation.

*Rule: Keep each product row linked to its source invoice and page number. Do not add these metadata fields as columns in the 29-column Excel export.*

---

## Verified Reference Supplier Layouts (7 Entities Across 10 Pages)

### 1. Krishna Woodlam (Pages 1 & 2)
- **GSTIN**: `33GLBPK2092G1ZA`
- **Address**: No 53 T.K. Mudali Street, Choolai, Chennai-600112.
- **Invoice No**: `002`, Dated: `1-Apr-26`.
- **Line Items**: 1 item (`802 GL PBDL`, HSN `48239019`, Qty `9.0 NO`, List Rate `350.00`, Taxable `3,150.00`, GST `18%`).
- **Effective Unit Purchase Price**: $\text{taxable} / \text{qty} = 3150.00 / 9 = 350.00$.

### 2. Krishna Enterprises (Page 3)
- **GSTIN**: `33ALLPD1123F1ZT`
- **Address**: 11, Venkatachala Mudali Street, 1st Floor, Park Town, Chennai-600003.
- **Invoice No**: `3/26-27` (or `650`), Dated: `01-04-2026`.
- **Line Items**: 7 items (`7" SS C CUT HANDLE`, `7" D CUT HANDLE SS`, `S S LONG BRACKET 3"X1"`, `S S GATE HOOKS 2 1/2"`, `S S GATE HOOKS 5"`, `SS GATE HOOK 2"`, `SLEEK O METIK D/C`).
- **HSNs**: `8302`, `83021010`. Units: `Pcs`, `DOZ`.
- **Effective Unit Purchase Price**: List rate equals taxable / qty (0% trade discount).

### 3. Shree Vari Enterprises (Page 4)
- **GSTIN**: `33AABFS8390L1ZS`
- **Address**: New No. 82, Old No. 36 Sathyamoorthy Street, Thiruvallur-602001.
- **Invoice No**: `31`, Dated: `03/04/2026`.
- **Line Items**: 6 items (`FEVICOL HEATX NF [ 1LT X 10]`, `FEVICOL HEATX NF [2X5LT]`, `FEVICOL HEATX NF [ 20 X 500 ML]`, `FEVICOL HEATX NF [6X 2LT]`, `FEVICOL SH CONT [2 X 5KG]`, `FEVICOL SH [NEW CONTAINER] [10 KG]`).
- **HSNs**: `35061000`, `35069190`, `35069110`.
- **Discounts**: 2% Cash Discount (CD) + Scheme discounts deducted before taxable line amounts.

### 4. Raj Engineers & Suppliers (Page 5)
- **GSTIN**: `33AAOPY5921E1ZG`
- **Address**: Old No:198/2, New No:60 Broadway (Prakasam Salai) 1st Floor, Chennai-600108.
- **Invoice No**: `012` (or `22381`), Dated: `03-Apr-2026`.
- **Line Items**: 19 items (Caulking guns, Wood chisels 19/25/32/38mm, Flat bits, Hole saw set, Half round & Flat bastard files, Drill chuck keys, Jigsaw blades, SDS drills, Core drill bits, Nut runners, Star bits).
- **HSNs**: `82055900`, `82075000`, `82032000`, `8459`, `82023100`, `82079090`.
- **Discounts**: Items 1–15 carry 39% trade discount; items 16–19 carry 15.25% discount.
- **Effective Unit Purchase Price**: $\text{purchase\_price} = \text{taxable\_amount} / \text{quantity}$. (e.g. Item 1 list rate ₹271.00 - 39% = ₹165.31 effective unit price).

### 5. Ganesh Enterprises (Page 6)
- **GSTIN**: `33CALPS4371R1Z1`
- **Address**: Chennai.
- **Invoice No**: `019`, Dated: `03-Apr-2026`.
- **Line Items**: 7 items (`5X14 FBB MATT`, `12" TABLE BKT HY`, `16" TABLE BKT HY`, `18" TABLE BKT HY`, `20" TABLE BKT HY`, `10" IMAX S.S. CAG`, `12" IMAX S.S CAG`).
- **HSNs**: `83021020`, `83021010`, `83024110`. Units: `PCS`, `SET`.

### 6. Wood India Trading Company (WITCO) (Page 7)
- **GSTIN**: `33AADFW4373K1ZX`
- **Address**: Maharaja Nagar, Grandlyon, Chennai-600052.
- **Invoice No**: `WITCO/008/26-27`, Dated: `3-Apr-26`.
- **Line Items**: 1 item (`4352 SUD - MIKASA SUPERLINER 0.7MM`, HSN `48239019`, Qty `20.0 NOS`, Rate `444.91`, Taxable `8,898.20`, GST `18%`).

### 7. Shreenathji Apex Pvt Ltd (Pages 8, 9, 10)
- **GSTIN**: `33AAYCS0664B2ZA`
- **Address**: Old No-5, New No-9 Arani Muthu Mudali Street, Choolai, Chennai-600112.
- **Distinct Invoices**:
  - Page 8: Invoice No `43/26-27`, Dated `3-Apr-26`. 6 hardware items (`RP 606 H ADJ`, `RC 9054 19mm`, `RG 1016 GLASS TO GLASS`, `10" ZICE CHENNAL`, `RF 822 DOOR STOP 5"`). Trade discount: 56%. GST: 18%.
  - Page 9: Invoice No `44/26-27`, Dated `3-Apr-26`. 10 stainless steel sheet/basket items (`R 15X20X4 SHEET`, `15X20X8 PLAIN`, `R 15X20X8 THALI`, `R 17X20X8 THALI`, `R 17X20X6 PLAIN`, `R 8X20X21 TP`, `R 6X20X21 TP`, `R 6X20X17 DP`, `R 19X20x4 PLAIN`, `R 19X20X8 THALI`). HSN: `73239490`. Trade discount: 55%. GST: 5% (CGST 2.5% + SGST 2.5%).
  - Page 10: Invoice No `45/26-27`, Dated `3-Apr-26`. 1 item (`RG 1015 WALL TO GLASS`, HSN `83024110`, Qty `1 SET`, Rate `441.00`, Taxable `441.00`, GST `18%`).

---

## Calculation Rules

### Purchase Price Formula
Target `purchase_price` is the effective per-unit purchase price before GST:
$$\text{effective unit purchase price} = \frac{\text{taxable line amount}}{\text{quantity}}$$
- Enforced on all extracted rows where `quantity > 0` and `taxable_amount` is present.
- If quantity is absent or 1, list price or taxable amount is used directly.
- **Never** map supplier purchase discount percentage to the client's Sale Discount field (Col 16).

### GST Percentage Aggregation
- CGST 9% + SGST 9% $\rightarrow$ GST Rate = 18.0%
- CGST 2.5% + SGST 2.5% $\rightarrow$ GST Rate = 5.0%
- IGST 18% $\rightarrow$ GST Rate = 18.0%
- IGST 12% $\rightarrow$ GST Rate = 12.0%
- Never add currency tax amounts to percentages.

### Evidence-Based GST Extraction and Review
- Extract a GST rate only from explicit line-level tax labels or a clearly identified invoice/HSN tax summary. Do not use a supplier default, an HSN-derived assumed rate, or a universal fallback.
- For CGST+SGST, add the two explicitly identified percentage rates. For IGST, use its explicitly identified percentage directly.
- Summary rates may appear without a `%` character when the OCR text identifies the column as a rate (for example `CGST%` or `SGST%`). Do not treat adjacent tax amounts in rupees as rates.
- Map HSN summary rates to product lines by HSN. If multiple summary entries share an HSN, use taxable amount only when it uniquely identifies the applicable entry. If the mapping is ambiguous, leave GST empty and flag it for review.
- An invoice-level rate can be applied to product lines only when the summary explicitly identifies one unambiguous applicable rate. Otherwise leave GST empty and flag it as missing or uncertain.
- Preserve page OCR text, GST evidence, and extracted tax components (CGST/SGST or IGST) in the invoice audit data. Keep the original OCR rate separate from the editable product GST value.
- On re-extraction, preserve a user's corrected GST value when it differs from the original OCR rate for the same page and line. Do not replace manual corrections with new OCR output.
- GST remains mandatory for approval and export; the reviewer can correct the editable rate before approving the row.

#### Reference-PDF GST verification
- `reference/IMG_20261104_0002_NEW.pdf` was exercised through the OCR/API test across all 10 pages and seven supplier entities (59 product rows).
- The test verified all 59 extracted line rates against the invoice evidence: pages 1–8 and 10 at 18%; page 9 at 5% (CGST 2.5% + SGST 2.5%). Page 9's tax components and evidence are retained in the audit data.
- This reference PDF does not contain an IGST example. IGST and mixed-rate summary mapping are covered by focused synthetic parser regressions, not by the reference-PDF measurement.


### Strict Manual Entry Enforcement (`AGENTS.md`)
- `Brand`, `Group`, and `Sale Price` must **never** be auto-generated, guessed, or fabricated.
- Extracted rows initialize with `brand = None`, `group_name = None`, `sale_price = None`.
- Rows are flagged with warning `["Manual entry required: Brand, Group, Sale Price"]`.
- Human approval is mandatory before any Excel export.
