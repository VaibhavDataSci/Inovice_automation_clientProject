# OCR and Extraction Rules — Product & Store Pipelines

## 1. General Principles
- **Layout Robustness**: Supplier invoice layouts vary widely across suppliers. Use text labels, layout structure, and document zones rather than hard-coded coordinates.
- **Traceability**: Retain raw OCR text, confidence scores, field-level provenance, and page provenance for all extracted data.
- **Evidence-Based Extraction**: Never guess or invent values. Missing fields remain blank, except Country which defaults to `India` with explicit `defaulted` provenance.

---

## 2. Track 1: Product Extraction Rules

### Line Item Detection
- Extract product description, HSN/SAC code, quantity, unit, taxable amount, and evidence-based GST rate.
- Map line items across multiple pages and handle multi-line descriptions.

### Effective GST-Inclusive Purchase Price & Automatic Sale Price Formulas
- **Case 1 / 2 / 4 — Taxable Amount Excludes GST** (`tax_treatment = "taxable_excl_gst"`):
  $$\text{Purchase Price} = \text{round\_half\_up}\left(\frac{\text{taxable line amount} \times \left(1 + \frac{\text{GST rate}}{100}\right)}{\text{quantity}}, 2\right)$$
  - Calculated **independently** per product line using that line's own taxable amount, applicable GST rate, and quantity (never derived from invoice grand total or averaged across lines).
  - Never assumes 18% GST when the rate is missing.
- **Case 3 — Explicit GST-Inclusive Net Amount** (`tax_treatment = "net_incl_gst"`):
  $$\text{Purchase Price} = \text{round\_half\_up}\left(\frac{\text{net line amount (incl. GST)}}{\text{quantity}}, 2\right)$$
  - When an invoice provides an explicit GST-inclusive Net Amount column (e.g., Shree Vari Enterprises `Net Amt`) or `(Incl. of Tax)` amount column, divide directly by quantity **without adding GST again**.
  - When both `taxable_amount` and `net_amount` are present, reconcile `net_amount ≈ taxable_amount × (1 + gst_rate / 100)`; significant conflicts flag `pricing_confidence = "uncertain"` for human verification without fabricating a price.
- **Automatic Sale Price (20% Markup)**:
  $$\text{Sale Price} = \text{round\_half\_up}(\text{Purchase Price} \times 1.20, 2)$$
  - Auto-populated whenever a reliable GST-inclusive Purchase Price is calculated (never computed from pre-tax cost).
- **Missing / Ambiguous Tax Evidence**:
  - If tax treatment, amount basis, applicable GST rate, or quantity (`<= 0`) cannot be established confidently, leave `purchase_price = None` and `sale_price = None`, set `pricing_confidence = "uncertain"` (or `"missing"`), and flag `review_status = "needs_review"` for human verification.
- **Never** map supplier purchase discount percentage to the client's Sale Discount field (Col 16).

### Evidence-Based GST Extraction
- Extract GST rates only from explicit line-level tax labels or clearly identified invoice/HSN tax summaries.
- CGST + SGST components are combined (e.g. 9% + 9% $\rightarrow$ 18.0%; 2.5% + 2.5% $\rightarrow$ 5.0%).
- IGST is used directly (e.g. 18.0%).
- If the GST rate is ambiguous or cannot be mapped to evidence, leave it empty and flag it for human review.

### Manual Enrichment & Override Preservation
- `Brand` and `Group` remain strictly manual-entry fields (`brand = None`, `group_name = None` on extraction).
- `Purchase Price` and `Sale Price` are auto-populated with explicit provenance (`auto_calculated` vs `manual`).
- Operators may edit either price in the review workspace; manual overrides (`purchase_price_source = "manual"`, `sale_price_source = "manual"`) are never overwritten silently by input edits or OCR retries.
- Human approval is mandatory before any product Excel export.

---

## 3. Track 2: Store Details Extraction Rules

### Supplier vs. Buyer Identification
- **Supplier (Consignor / Issuer)**: The external business issuing the tax invoice. All store details must be extracted from this entity.
- **Buyer (Consignee / Client)**: **Sri Jain Plywoods & Glasses** (GSTIN `33AAEFJ6707B1ZU`).
  - **Rule**: Sri Jain Plywoods & Glasses details must **NEVER** be extracted as the store or supplier.
  - Exclude any address, GSTIN, PAN, or contact information belonging to the client entity.

### Field-Level Extraction Heuristics & Provenance

1. **Full Name (Max 50 Chars)**:
   - Extract from the invoice header, top logo/title area, or consignor block.
   - Clean common suffixes if exceeding length, but preserve registered trade name. Truncate strictly to 50 chars.
2. **Address (Max 200 Chars)**:
   - Extract multi-line physical address from the supplier header area.
   - Strip phone numbers, emails, and GSTIN strings from the address text. Truncate to 200 chars.
3. **City (Max 50 Chars)**:
   - Parse city name from the address block (e.g., `Chennai`, `Thiruvallur`).
   - Leave blank (`None`) if absent.
4. **State (Max 50 Chars)**:
   - Standard Indian GST state code mapping: First 2 digits of the 15-digit GSTIN represent the state:
     - `33` $\rightarrow$ `Tamil Nadu`, `29` $\rightarrow$ `Karnataka`, `32` $\rightarrow$ `Kerala`, `37` $\rightarrow$ `Andhra Pradesh`, `36` $\rightarrow$ `Telangana`, `27` $\rightarrow$ `Maharashtra`.
   - If GSTIN is absent, extract state name from the address line.
5. **Country (Max 50 Chars)**:
   - Extract a supplier-side `Country:` / `Country Name:` value, or explicitly printed `India`, and mark it `country_source = "extracted"`.
   - If no supplier country is printed, set Country to `India` and mark it `country_source = "defaulted"`. Do not put an auto-default into OCR confidence/provenance as extracted text.
   - An operator edit sets `country_source = "manual"`; later OCR must not overwrite it. Apply `India` to existing database records with blank Country, preserving every populated value.
6. **PIN Code (Max 6 Chars, Numeric)**:
   - Extract 6-digit numeric pattern `\b[1-9][0-9]{5}\b` located adjacent to city/state in supplier header.
   - Leave blank (`None`) if absent.
7. **Email ID (Max 50 Chars)**:
   - Extract email address matching `\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b`.
   - Leave blank (`None`) if absent.
8. **Phone No (Max 12 Chars, Numeric)**:
   - Extract landline telephone numbers labeled `Ph:`, `Tel:`, `Phone:`, `Landline:`.
   - Format: Numeric digits only (max 12 digits, strip hyphens, spaces, leading zeros/country code).
   - Leave blank (`None`) if absent.
9. **Mobile No (Max 10 Chars, Numeric)**:
   - Extract a 10-digit number from a supplier-side `Mob:`, `Cell:`, or `Mobile:` label. Use only the supplier header block; never use a number from the buyer block.
   - If missing from the physical invoice, leave blank (`None`). Mobile No is optional for review, approval, and export.
   - When supplied by OCR or operator, require exactly 10 ASCII numeric digits. Do not strip punctuation or other characters to make an invalid value pass.
10. **PAN No. (Max 10 Chars) & Provenance Tracking**:
    - **Rule 1 — Direct Extraction**: If explicitly printed on the invoice (e.g. `PAN: ALLPD1123F`), extract directly and tag provenance:
      $$\text{pan\_source} = \text{"extracted"}$$
    - **Rule 2 — Derived from GSTIN**: If not printed, derive from characters 3–12 of a validated 15-character GSTIN (`GSTIN[2:12]`) and tag provenance:
      $$\text{pan\_source} = \text{"derived_from_gstin"}$$
    - **Rule 3 — Provenance Preservation**: The application database and API must explicitly record and display whether the PAN was directly extracted or derived. Never silently treat derived data as directly extracted information.
11. **GSTIN (Max 15 Chars)**:
    - Extract 15-character alphanumeric regex `[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}[Zz][0-9A-Z]{1}` associated with the supplier header (excluding the buyer's GSTIN `33AAEFJ6707B1ZU`).
12. **Document Type (Max 50 Chars)**:
    - Extract invoice document heading (e.g. `"Tax Invoice"`).
13. **Document No. (Max 20 Chars)**:
    - Extract invoice document number from invoice header.
14. **Date of Birth / Anniversary Date**:
    - Blank for commercial entities.
15. **Opening Balance / Credit Allowed / Credit Limit**:
    - Blank unless manually entered by operator.

---

## 4. Ground Truth Reference Supplier Entities — Phase 2 Benchmark Results

> [!NOTE]
> Extracted from `reference/IMG_20261104_0002_NEW.pdf` (10 pages) using `StoreExtractor` prototype.
> Benchmarked on 2026-11-25. All 10 tests pass.

| Page | Supplier Entity | GSTIN | PAN (Provenance) | City | PIN | Mobile | Phone | Email | Invoice No | Invoice Date |
|-----:|:---|:---|:---|:---|:---|:---|:---|:---|:---|:---|
| 1 | Krishna Woodlam | 33GLBPK2092G1ZA | GLBPK2092G (derived) | Chennai | 600112 | 9856776543 | — | krishnawoodlam@gmail.com | 002 | — |
| 2 | Krishna Woodlam | 33GLBPK2092G1ZA | GLBPK2092G (derived) | Chennai | 600112 | 9856776543 | — | — | 002 | 1-Apr-26 |
| 3 | Krishna Enterprises | 33ALLPD1123F1ZT | ALLPD1123F (derived) | Chennai | — | 9551496663 | — | — | 3/26-27 | 01-04-2026 |
| 4 | Shree Vari Enterprises | 33AABFS8390L1ZS | AABFS8390L (**extracted**) | Thiruvallur | 602001 | 9789137137 | — | — | 31 | 03/04/2026 |
| 5 | Raj Engineers & Suppliers | 33AAOPY5921E1ZG | AAOPY5921E (derived) | Chennai | 600001 | — | 04425258137 | rajengrs128@yahoo.co.in | 22381 | 2-Apr-26 |
| 6 | Ganesh Enterprises | 33CAUPS4374R1Z1 | CAUPS4374R (derived) | Chennai | 600003 | 9381884107 | 04425343039 | ganpat.uthman@gmail.com | CAG-26/27-16 | 1-Apr-26 |
| 7 | Wood India Trading Company | 33AADFW4373K1ZX | AADFW4373K (derived) | Chennai | 602002 | — | — | witco.chennai@yahoo.com | WITCO/008/26-27 | 3-Apr-26 |
| 8 | Shreenathji Apex Pvt Ltd | 33AAYCS0664B2ZA | AAYCS0664B (derived) | Choolai | 600112 | — | — | aumakbari20@gmail.com | 43/26-27 | 3-Apr-26 |
| 9 | Shreenathji Apex Pvt Ltd | 33AAYCS0664B2ZA | AAYCS0664B (derived) | Choolai | 600112 | — | — | aumakbari20@gmail.com | 40/26-27 | 3-Apr-26 |
| 10 | Shreenathji Apex Pvt Ltd | 33AAYCS0664B2ZA | AAYCS0664B (derived) | Choolai | 600112 | — | — | aumakbari20@gmail.com | 45/26-27 | 3-Apr-26 |

**Deduplication**: 10 pages → 7 unique suppliers (100% correct).  
- Krishna Woodlam P1+P2 → 1 store, 1 invoice link.  
- Shreenathji Apex P8+P9+P10 → 1 store, 3 invoice links.  
- Country: Page 7 has explicitly printed `India` (`extracted`); all other pages default to `India` (`defaulted`).

---

## 5. Unique Store Resolution & Duplicate Review Logic

```
Incoming Supplier Invoice
         │
         ▼
Extract Supplier GSTIN, PAN, Name, Address
         │
         ├─────────────────────────────────────────┐
         │ 1. Definite Match: GSTIN                │
         ▼                                         ▼
GSTIN matches existing Store?              Existing GSTIN?
   ├── YES ──► Associate invoice to Store    (Link invoice, DO NOT auto-overwrite Doc No)
   └── NO
         │
         ├─────────────────────────────────────────┐
         │ 2. Secondary Match: PAN                 │
         ▼                                         ▼
PAN matches existing Store? (GSTIN missing/same)
   ├── YES ──► Associate invoice to Store
   └── NO
         │
         ├─────────────────────────────────────────┐
         │ 3. Suspected Match: Name / Address      │
         ▼                                         ▼
Similar Name & Address? (Missing GSTIN)
   ├── YES ──► FLAG as "Suspected Duplicate" (HUMAN REVIEW REQUIRED - NO AUTO-MERGE)
   └── NO
         │
         ├─────────────────────────────────────────┐
         │ 4. Conflicting GSTINs Check             │
         ▼                                         ▼
Same Name but Conflicting GSTINs?
   ├── YES ──► FLAG as "Conflicting GSTINs" (MANDATORY HUMAN REVIEW)
   └── NO
         │
         ▼
Create NEW Store Entity Record
```

### Exact Resolution Policies:
1. **Definite Matches**:
   - Matching GSTIN: Invoices definitely belong to the same store. Link invoice to the store.
   - Matching PAN (with missing or matching GSTIN): Link invoice to the store.
2. **Preservation of Document References**:
   - Linking an invoice to an existing store **does not overwrite** `store.document_no` or `store.document_type`.
   - The link is recorded in `StoreInvoiceLink` (storing `invoice_id`, `invoice_number`, `invoice_date`, `document_type`).
   - The operator selects which source invoice document reference to export into `cust.xlsx`.
3. **Suspected Matches Require Human Review**:
   - Name and address similarity creates a "Suspected Duplicate" flag.
   - The system **never merges uncertain records automatically**. The operator is prompted during review: *"Merge with existing store [Name] or keep as separate supplier?"*
4. **Conflicting GSTINs Require Human Review**:
   - If two invoices have identical business names but different GSTINs (e.g. distinct branch offices or state entities), the system must **never merge** them automatically. It flags them for explicit operator confirmation.
