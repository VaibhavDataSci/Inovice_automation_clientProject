# OCR and Extraction Rules — Product & Store Pipelines

## 1. General Principles
- **Layout Robustness**: Supplier invoice layouts vary widely across suppliers. Use text labels, layout structure, and document zones rather than hard-coded coordinates.
- **Traceability**: Retain raw OCR text, confidence scores, and page provenance for all extracted data.
- **Evidence-Based Extraction**: Never guess, invent, or default unverified data. Missing fields remain blank and are flagged for human review.

---

## 2. Track 1: Product Extraction Rules

### Line Item Detection
- Extract product description, HSN/SAC code, quantity, unit, taxable amount, and evidence-based GST rate.
- Map line items across multiple pages and handle multi-line descriptions.

### Effective Purchase Price Formula
$$\text{effective unit purchase price} = \frac{\text{taxable line amount}}{\text{quantity}}$$
- Enforced on all extracted rows where `quantity > 0` and `taxable_amount` is present.
- If quantity is absent or 1, list price or taxable amount is used directly.
- **Never** map supplier purchase discount percentage to the client's Sale Discount field (Col 16).

### Evidence-Based GST Extraction
- Extract GST rates only from explicit line-level tax labels or clearly identified invoice/HSN tax summaries.
- CGST + SGST components are combined (e.g. 9% + 9% $\rightarrow$ 18.0%; 2.5% + 2.5% $\rightarrow$ 5.0%).
- IGST is used directly (e.g. 18.0%).
- If the GST rate is ambiguous or cannot be mapped to evidence, leave it empty and flag it for human review.

### Strict Manual Entry Enforcement
- `Brand`, `Group`, and `Sale Price` must **never** be auto-generated, guessed, or fabricated.
- Extracted rows initialize with `brand = None`, `group_name = None`, `sale_price = None`.
- Human approval is mandatory before any product Excel export.

---

## 3. Track 2: Store Details Extraction Rules

### Supplier vs. Buyer Identification
- **Supplier (Consignor / Issuer)**: The external business issuing the tax invoice. All store details must be extracted from this entity.
- **Buyer (Consignee / Client)**: **Sri Jain Plywoods & Glasses** (GSTIN `33AAEFJ6707B1ZU`).
  - **Rule**: Sri Jain Plywoods & Glasses details must **NEVER** be extracted as the store or supplier.
  - Exclude any address, GSTIN, PAN, or contact information belonging to the client entity.

### Field-Level Extraction Heuristics for Store Details

1. **Full Name (Max 50 Chars)**:
   - Extract from the invoice header, top logo/title area, or consignor block.
   - Clean common suffixes if exceeding length, but preserve registered trade name. Truncate strictly to 50 chars.
2. **Address (Max 200 Chars)**:
   - Extract multi-line physical address from the supplier header area.
   - Strip phone numbers, emails, and GSTIN strings from the address text. Truncate to 200 chars.
3. **City (Max 50 Chars)**:
   - Parse city name from the address block (e.g., `Chennai`, `Thiruvallur`).
   - If not directly segmented, extract via PIN code directory or trailing city pattern.
4. **State (Max 50 Chars)**:
   - Standard Indian GST state code mapping: First 2 digits of the 15-digit GSTIN represent the state:
     - `33` $\rightarrow$ `Tamil Nadu`
     - `29` $\rightarrow$ `Karnataka`
     - `32` $\rightarrow$ `Kerala`
     - `37` $\rightarrow$ `Andhra Pradesh`
     - `36` $\rightarrow$ `Telangana`
     - `27` $\rightarrow$ `Maharashtra`
   - If GSTIN is absent, extract state name from the address line.
5. **Country (Max 50 Chars)**:
   - Default to `"India"` for domestic tax invoices bearing Indian GSTIN or Indian addresses.
6. **PIN Code (Max 6 Chars, Numeric)**:
   - Extract 6-digit numeric pattern `\b[1-9][0-9]{5}\b` located adjacent to city/state in supplier header.
7. **Email ID (Max 50 Chars)**:
   - Extract email address matching `\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b`.
   - Leave blank (`None`) if absent.
8. **Phone No (Max 12 Chars, Numeric)**:
   - Extract landline telephone numbers labeled `Ph:`, `Tel:`, `Phone:`, `Landline:`.
   - Format: Numeric digits only (max 12 digits, strip hyphens, spaces, and leading `+91`).
   - Leave blank (`None`) if absent.
9. **Mobile No (Max 10 Chars, Numeric)**:
   - Extract 10-digit mobile number labeled `Mob:`, `Cell:`, `Mobile:` starting with digits 6–9: `\b[6-9][0-9]{9}\b`.
   - Format: Exactly 10 numeric digits.
   - **Crucial Rule**: If missing from the invoice, leave blank (`None`) in extraction and flag as pending during review. The operator must manually enter it before approval/export. **NEVER fabricate a phone number.**
10. **PAN No. (Max 10 Chars)**:
    - In India, a business entity's 10-character PAN is embedded inside its 15-character GSTIN:
      $$\text{PAN} = \text{GSTIN}[2:12]$$
      (e.g., GSTIN `33ALLPD1123F1ZT` $\rightarrow$ PAN `ALLPD1123F`).
    - If GSTIN is present, automatically derive PAN; otherwise extract from explicit `PAN:` label.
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

## 4. Ground Truth Reference Supplier Entities (from `IMG_20261104_0002_NEW.pdf`)

| Supplier Entity | GSTIN | Derived PAN | State | City & Address | Document Type | Document No |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Krishna Woodlam** (Pages 1 & 2) | `33GLBPK2092G1ZA` | `GLBPK2092G` | Tamil Nadu | Choolai, Chennai (No 53 T.K. Mudali Street, PIN: 600112) | Tax Invoice | `002` |
| **Krishna Enterprises** (Page 3) | `33ALLPD1123F1ZT` | `ALLPD1123F` | Tamil Nadu | Park Town, Chennai (11, Venkatachala Mudali Street, PIN: 600003) | Tax Invoice | `3/26-27` |
| **Shree Vari Enterprises** (Page 4) | `33AABFS8390L1ZS` | `AABFS8390L` | Tamil Nadu | Thiruvallur (New No. 82, Old No. 36 Sathyamoorthy Street, PIN: 602001) | Tax Invoice | `31` |
| **Raj Engineers & Suppliers** (Page 5) | `33AAOPY5921E1ZG` | `AAOPY5921E` | Tamil Nadu | Broadway, Chennai (Old No:198/2, New No:60 Broadway, PIN: 600108) | Tax Invoice | `012` |
| **Ganesh Enterprises** (Page 6) | `33CALPS4371R1Z1` | `CALPS4371R` | Tamil Nadu | Chennai | Tax Invoice | `019` |
| **Wood India Trading Company** (Page 7) | `33AADFW4373K1ZX` | `AADFW4373K` | Tamil Nadu | Grandlyon, Chennai (Maharaja Nagar, PIN: 600052) | Tax Invoice | `WITCO/008/26-27` |
| **Shreenathji Apex Pvt Ltd** (Pages 8, 9, 10) | `33AAYCS0664B2ZA` | `AAYCS0664B` | Tamil Nadu | Choolai, Chennai (Old No-5, New No-9 Arani Muthu Mudali Street, PIN: 600112) | Tax Invoice | `43/26-27`, `44/26-27`, `45/26-27` |

---

## 5. Unique Store Deduplication & Entity Resolution Logic

```
Incoming Supplier Invoice
         │
         ▼
Extract Supplier GSTIN, PAN, Name
         │
         ▼
Does Store exist with this GSTIN? ─── YES ───► Link Invoice to existing Store (No Duplicate)
         │ NO
         ▼
Does Store exist with this PAN?   ─── YES ───► Link Invoice to existing Store (No Duplicate)
         │ NO
         ▼
Does Store match Normalized Name? ─── YES ───► Link Invoice to existing Store (No Duplicate)
         │ NO
         ▼
Create NEW Store Entity Record
```

### Deduplication Rules:
1. **Per-Invoice Deduplication**: Regardless of how many product line items appear on an invoice (e.g. 19 line items on Page 5 for Raj Engineers & Suppliers), exactly **one** store record is identified.
2. **Multi-Page Invoice Deduplication**: When an invoice spans multiple pages (e.g. Pages 1 & 2 for Krishna Woodlam), the supplier is extracted once.
3. **Multi-Invoice Deduplication**: When multiple invoices from the same supplier are uploaded (e.g. Pages 8, 9, 10 for Shreenathji Apex Pvt Ltd), they resolve to the **same single Store profile**.
4. **Resolution Hierarchy**:
   - GSTIN (15 chars) is the authoritative primary deduplication key.
   - If GSTIN is absent, PAN (10 chars) is used.
   - If both are absent, normalized legal name (stripped of punctuation, spaces, and case) is used.
