# Client Handover Guide — Tax Invoice Automation System

**Client:** Sri Jain Plywoods & Glasses  
**Application:** Supplier Tax Invoice Automation & ERP Import Preparation  
**Version:** 1.0.0 (Production-Ready)  
**Date:** 2026-11-25  

---

## 1. System Overview & Dual-Track Architecture

This application automates data extraction from supplier tax invoices received by **Sri Jain Plywoods & Glasses** (GSTIN: `33AAEFJ6707B1ZU`).

When you upload an invoice PDF, the system runs an offline, high-accuracy OCR pipeline that simultaneously feeds two **independent business workflows**:

```
                          ┌──────────────────────────┐
                          │   Supplier Invoice PDF   │
                          └────────────┬─────────────┘
                                       │
                               Offline Hybrid OCR
                                       │
                    ┌──────────────────┴──────────────────┐
                    ▼                                     ▼
        ┌───────────────────────┐             ┌───────────────────────┐
        │ Track 1: Product Rows │             │ Track 2: Store Master │
        └───────────┬───────────┘             └───────────┬───────────┘
                    │                                     │
          Operator Review &                     Operator Review &
          Mandatory Enrichment                  Review / Optional Mobile
          (Brand, Group, Sale)                  (Country, Mobile if available)
                    │                                     │
             Human Approval                        Human Approval
                    │                                     │
           29-Column Export                      18-Column Export
      (Product_Master_Data.xlsx)                   (cust.xlsx)
```

1. **Track 1: Product Details Extraction**: Extracts line-item product data (description, HSN/SAC, quantity, unit, taxable value, GST rate, purchase price). Enriches with mandatory pricing fields, and exports into the exact 29-column format (`Product_Master_Data.xlsx`, sheet `Item Import`).
2. **Track 2: Store Details Extraction**: Extracts issuing supplier master data (legal name, address, GSTIN, PAN, phone, mobile). Resolves unique suppliers across multiple invoices, enriches missing fields, and exports into the exact 18-column format (`cust.xlsx`, sheet `Client Import`).

Both tracks reuse the same uploaded invoice file and OCR text. An invoice is uploaded **only once**.

---

## 2. Technical Setup & How to Start the Application

### 2.1 System Prerequisites
- **Operating System**: macOS, Linux, or Windows 10/11.
- **Python**: Version 3.11, 3.12, or 3.13.
- **Node.js**: Version 18 LTS or higher.
- **Tesseract OCR**: Native Tesseract binary installed (`brew install tesseract` on macOS, `apt install tesseract-ocr` on Ubuntu).

### 2.2 Starting the Backend Server
Open a terminal in the project directory:
```bash
# 1. Activate virtual environment
source .venv/bin/activate    # On Windows: .venv\Scripts\activate

# 2. Start FastAPI REST server
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --reload
```
The backend API and interactive documentation will be available at:
- API Base: `http://localhost:8000`
- Interactive API Docs: `http://localhost:8000/docs`

### 2.3 Starting the Frontend User Interface
Open a second terminal in the `frontend` folder:
```bash
cd frontend

# 1. Install dependencies (first time only)
npm install

# 2. Start Vite development server
npm run dev
```
Open your browser and navigate to:
**`http://localhost:5173`**

---

## 3. Daily Operating Guide for Staff

### 3.1 Uploading Supplier Invoices
1. In the application header, click on the **Upload Zone**.
2. Drag and drop one or more supplier invoice PDF files (single-page or multipage).
3. The system validates the file structure and checks for duplicate files using a SHA-256 binary hash.
   - **New File**: Automatically stored and queued for OCR processing.
   - **Duplicate File**: If an identical PDF was previously uploaded, the system displays a yellow warning with the existing invoice date and reference, allowing you to either cancel or explicitly proceed.
4. The system executes OCR extraction immediately and populates both the Product and Store workspaces.

---

### 3.2 Reviewing Product Details (Track 1)
1. Select the **Product Details** tab in the top navigation bar.
2. In the left panel, select the invoice you wish to review.
3. In the main table, examine each extracted line item:
   - **Product Name**: Verify description.
   - **HSN/SAC**: 6 to 8 digit classification code.
   - **Quantity & Unit**: E.g., `10 PCS`, `50 MTR`, `100 NOS`.
   - **Taxable Value & Purchase Price**: Effective purchase price is calculated as $\text{taxable} / \text{qty}$.
   - **GST Rate**: Combined CGST + SGST or direct IGST (e.g., `18%`, `12%`, `28%`).
4. **Mandatory Manual Enrichment**:
   - The ERP requires three fields that do not appear on supplier tax invoices:
     1. **Brand\***: E.g., `CenturyPly`, `Astral`, `Greenply`.
     2. **Group\***: Category grouping, e.g., `Plywood`, `Fittings`, `Hardware`.
     3. **Sale Price\***: Sri Jain Plywoods' selling price to retail customers.
   - Click directly into the input cells or click **Edit** to enter these three mandatory fields.
5. **Audit OCR**: Expand the "Raw OCR Snippet" drawer at the bottom of the screen to cross-check extracted lines against the raw invoice text.

---

### 3.3 Reviewing Store / Supplier Details (Track 2)
1. Select the **Store Details** tab in the top navigation bar.
2. The left panel lists all unique supplier entities identified by the system.
3. Select a supplier card to open their profile.
4. Verify the supplier's identity:
   - **Full Name\***: Registered trade name of the supplier (Sri Jain Plywoods & Glasses is **never** extracted as supplier).
   - **Address\***: Complete physical address.
   - **State\***: State name (e.g., `Tamil Nadu`, `Kerala`).
   - **Country\***: Defaults to `India` when not printed on the invoice. Check its provenance: extracted countries are marked as invoice-extracted; defaults are marked as auto-defaulted and are not represented as OCR text. You may edit the value.
   - **Mobile No**: Optional. The supplier number is extracted only from the supplier portion of the invoice. Leave it blank if unavailable; if entered, it must be exactly 10 numeric digits.
   - **GSTIN & PAN**: Displays 15-digit GSTIN and 10-digit PAN. Notice the provenance badge:
     - `Extracted on Invoice`: PAN was explicitly printed on the physical bill.
     - `Derived from GSTIN (chars 3–12)`: PAN was derived from the validated GSTIN.
5. **Associated Invoices**:
   - The "Linked Invoices" panel shows every invoice received from this supplier.
   - Use the radio button to select which invoice provides the **Document No.** (invoice number) for the store export.

---

### 3.4 Resolving Supplier Duplicates & Conflicts
The system monitors for possible supplier duplicates:
- **Green Badge (`Unique`)**: Definite unique supplier confirmed by GSTIN.
- **Yellow Warning (`Suspected Duplicate`)**: The system detected high name/address similarity with an existing supplier, but without matching GSTIN.
  - Action 1: Click **Confirm as Distinct Supplier** to keep them separate.
  - Action 2: Select the target supplier from the dropdown and click **Merge Into Target** to combine them and move all invoice links to the master supplier.
- **Red Alert (`Conflicting GSTIN`)**: An existing supplier name was found with a different GSTIN. The system blocks export until an operator reviews and resolves the conflict.

---

### 3.5 Approving Records Before Export
To guarantee data quality in your business software, **no unapproved record can be exported**:

1. **Approving a Product Row**:
   - Click the green checkmark button on a product row.
   - *If Brand, Group, or Sale Price is missing, approval is blocked with a clear notice.*
2. **Approving a Store Profile**:
   - Click **Approve Store Profile**.
   - *Direct Export Policy*: Mandatory-field approval blocking has been removed for Address, State, Country, Mobile No, and Full Name. Incomplete supplier records can be approved and exported directly into `cust.xlsx` so operators can complete or correct missing details directly inside Excel. If a Mobile No is entered, it must contain exactly 10 numeric digits. Conflicting GSTINs must be resolved before export.
3. **Reopening for Edits**:
   - If an approved profile requires corrections, click **Reopen Store for Editing**, modify the values, save, and re-approve. Alternatively, you can edit values directly inside Excel after export.
   - Re-exporting creates a new batch and file. Earlier export files and history entries are retained unchanged; the existing supplier record and invoice associations are reused.

---

### 3.6 Generating and Downloading Excel Exports

#### Exporting Product Master Data (`Product_Master_Data.xlsx`)
1. In the **Product Details** workspace, click **Export to Excel**.
2. The Preview window displays the count of eligible approved rows and blocked rows.
3. Click **Generate Export Workbook**.
4. The system creates an exact clone of `reference/Product_Master_Data.xlsx` (sheet `Item Import`, 29 columns), inserts the approved product rows, and triggers an immediate download:
   - Filename: `Export_MasterData_<timestamp>_<id>.xlsx`
5. Historical exports remain downloadable anytime from the **Export History** table.

#### Exporting Store / Customer Master Data (`cust.xlsx`)
1. In the **Store Details** workspace, switch to the **Excel Export (cust.xlsx)** sub-tab.
2. Select the approved suppliers you wish to export (or click **Select All Eligible**).
3. (Optional) In the preview table, change the selected source invoice if you wish to reference a different bill number.
4. Click **View Mapped Values** on any row to verify the exact 18 Excel columns before generating.
5. Click **Generate Client Import (.xlsx)**.
6. The system creates an exact clone of `reference/cust.xlsx` (sheet `Client Import`, 18 columns) and downloads:
   - Filename: `Export_ClientImport_<timestamp>_<id>.xlsx`
7. Previous batches remain downloadable anytime from the **Historical Export Batches** list.

---

## 4. Excel Template Specifications & Field Formatting

### 4.1 Product Details Template (`Product_Master_Data.xlsx`)
- **Worksheet Name**: `Item Import` (29 columns, A through AC)
- **Numeric Fields**: Purchase Price (Col J), Sale Price (Col K), GST Rate (Col O) are numeric cells.
- **Constraints**: Row 1 multi-line header constraints and column widths are 100% preserved.

### 4.2 Store Master Template (`cust.xlsx`)
- **Worksheet Name**: `Client Import` (18 columns, A through R)
- **Columns**:
  - Col 1 (A): `Full Name*` (Max 50 chars)
  - Col 2 (B): `Address*` (Max 200 chars)
  - Col 3 (C): `City` (Max 50 chars)
  - Col 4 (D): `State*` (Max 50 chars)
  - Col 5 (E): `Country*` (Max 50 chars — extracted if printed; otherwise defaults to `India`; provenance is retained internally)
  - Col 6 (F): `PIN` (Max 6 digits — stored as Text `@` to preserve leading zeros)
  - Col 7 (G): `Email ID` (Max 50 chars)
  - Col 8 (H): `Phone No` (Max 12 digits — stored as Text `@` to preserve leading zeros like `044...`)
  - Col 9 (I): `Mobile No*` (the supplied template header is preserved; optional in the Store workflow, exactly 10 digits when present, blank when unavailable, stored as Text `@`)
  - Col 10 (J): `PAN No.` (Max 10 alphanumeric)
  - Col 11 (K): `GSTIN` (Max 15 alphanumeric)
  - Col 12 (L): `Document Type` (Max 50 chars)
  - Col 13 (M): `Document No.` (Max 20 chars — stored as Text `@` to preserve leading zeros like `002`)
  - Col 14 (N): `Date of Birth` (Blank for commercial suppliers)
  - Col 15 (O): `Anniversary Date` (Blank for commercial suppliers)
  - Col 16 (P): `Opening Balance` (Numeric float, e.g., `100.0`)
  - Col 17 (Q): `Credit Allowed` (`Y` or `N`)
  - Col 18 (R): `Credit Limit` (Numeric float, e.g., `50000.0`)
- **Leading-Zero Guarantee**: PIN, Phone No, Mobile No, and Document No are stored as Excel Text (`@`), ensuring that numbers like `0442345678` or `002` never lose their leading zeros when opened in Microsoft Excel or imported into ERPs.

---

## 5. Common Validation Errors & Resolutions

| Issue / Alert | Root Cause | Operator Action to Resolve |
| :--- | :--- | :--- |
| **"Missing mandatory field: Brand\*, Sale price\*"** | Product rows extracted from invoice lack retail selling price and brand name. | Click into the product row and enter the Brand, Group, and Sale Price before clicking Approve. |
| **"Missing mandatory field: Country\*"** | Country is blank, for example on a legacy record not yet migrated. | Refresh/reopen the Store workflow so the blank-country default migration can run; verify the defaulted `India` value or edit it to the correct country. |
| **"Mobile No must contain exactly 10 numeric digits"** | An optional mobile number contains a non-digit or is not exactly 10 digits. | Clear it if unavailable, or enter exactly 10 digits (e.g., `9876543210`). |
| **"Unresolved conflicting GSTIN"** | A supplier with this trade name was previously registered with a different GSTIN. | Review both GSTINs against the physical tax invoices. Use "Confirm as Distinct Supplier" if they are separate branches/entities. |
| **"Duplicate File Warning"** | An identical PDF file was uploaded earlier. | Check the existing invoice list. If this is a separate billing event, check "Allow duplicate upload" to proceed. |
| **"No eligible approved store records to export"** | Operator attempted export generation with only pending or unapproved stores selected. | Ensure you approve store profiles first. Use the "Select All Eligible" shortcut in the export dashboard. |

---

## 6. Known Limitations & Best Practices

1. **Handwritten Invoices**: The OCR engine is optimized for printed, computer-generated tax invoices. Handwritten bills may have lower confidence scores and require manual review of items and amounts.
2. **Skewed or Low-Resolution Scans**: For best extraction accuracy, ensure scanned invoices are at least 200–300 DPI, right-side up, and reasonably flat.
3. **Manual Entry Fields Are Essential**: Brand, Group, and Sale Price (Product Details) always require human entry. Store Mobile No is optional; add it only when available and verified.
4. **Data Backups**:
   - The database file is located at `data/app.db`.
   - Uploaded PDF copies are archived in `data/storage/pdfs/`.
   - Exported Excel workbooks are stored in `data/storage/exports/` and `data/storage/store_exports/`.
   - Regularly back up the `data/` directory to an external drive or cloud backup.


---

## 10. Deleting Invoices & Historical Export Preservation
- Deleting an invoice from the **Invoice Queue** permanently removes its extracted **Product Details** rows and its **Store Details** invoice association.
- If a supplier still has other uploaded invoices, the supplier profile remains active with its remaining invoices (and automatically promotes another invoice as the export reference if the primary invoice was deleted).
- If the deleted invoice was the supplier's last remaining invoice, the supplier is automatically removed from the active **Store Details** workspace and status counters.
- **Export History**: Previously generated Product and Store Excel workbooks under **Export History** are never deleted or modified when a source invoice is deleted, and remain downloadable for audit purposes.


---

## 11. Synthetic Mobile Number Configuration (`cust.xlsx`)
- **Why**: The ERP `Client Import` (`cust.xlsx`) format requires a unique 10-digit Mobile No per supplier.
- **How to Enable**: Set the approved 10-digit sequential range in `.env` (starting only with digits `1`, `2`, `3`, `4`, or `5`):
  ```env
  SYNTHETIC_MOBILE_PREFIXES=1,2,3,4,5
  SYNTHETIC_MOBILE_START=1000000001
  SYNTHETIC_MOBILE_END=1000099999
  ```
- **Behaviour**:
  - Suppliers with OCR-extracted or manually entered mobile numbers always keep their real numbers.
  - Suppliers missing a mobile number are assigned a persistent sequential synthetic identifier during Excel export only when the range above is configured; otherwise export is blocked with a configuration error.
  - In **Store Details**, synthetic identifiers are clearly labelled as `Synthetic Placeholder` and can be replaced with an actual 10-digit mobile number at any time (retiring the old placeholder permanently).
  - **Limitation**: Synthetic identifiers are non-real placeholder IDs for ERP import uniqueness only and must not be used for SMS/WhatsApp/phone outreach.
