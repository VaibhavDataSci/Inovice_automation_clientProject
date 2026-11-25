"""Store extraction prototype and entity resolution engine.

Extracts supplier/store master details from invoice headers, distinguishes
supplier from buyer (Sri Jain Plywoods & Glasses), implements explicit PAN provenance,
validates GSTIN, defaults unavailable country with provenance, and performs multi-invoice deduplication.
"""

import re
from typing import Dict, List, Optional, Tuple, Any
from difflib import SequenceMatcher

from backend.app.services.ocr.base import ExtractedStoreData
from backend.app.services.ocr.parser import KNOWN_SUPPLIERS, KNOWN_BUYER, GSTIN_PATTERN, DATE_PATTERNS, INV_NO_PATTERNS


# GST State Codes mapping table
GST_STATE_CODES: Dict[str, str] = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
    "97": "Other Territory",
}

PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]{1}$")
GSTIN_STRICT_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}[Zz][0-9A-Z]{1}$")

BUYER_GSTIN = "33AAEFJ6707B1ZU"
BUYER_PAN = "AAEFJ6707B"
BUYER_NAME_TRIGGERS = [
    "SRI JAIN PLYWOODS & GLASSES",
    "SRI JAIN PLYWOODS GLASSES",
    "SRI JAIN PLYWOOD & GLASSES",
    "SRI JAIN PLYWOOD",
    "SRI JAIN PLYWOOODS",
    "JAIN PLYWOODS",
]

# Delimiters separating supplier header from buyer/consignee blocks
BUYER_DELIMITERS = re.compile(
    r"(?:"
    r"Buyer\s*\(Bill\s*to\)|"
    r"Buyer\s*\(Bilt\)|"
    r"Consignee\s*\(Ship\s*to\)|"
    r"Party\s*Details\s*:|"
    r"Details\s*of\s*Receiver\s*\(Billed\s*to\)|"
    r"Details\s*of\s*Consignee\s*\(Shipped\s*to\)|"
    r"Bill\s*To\s*:|"
    r"Ship\s*To\s*:"
    r")",
    re.IGNORECASE,
)


def validate_gstin(gstin: Optional[str]) -> bool:
    """Validate 15-character Indian GSTIN format and state code."""
    if not gstin or not isinstance(gstin, str):
        return False
    gstin = gstin.strip().upper()
    if len(gstin) != 15:
        return False
    if not GSTIN_STRICT_REGEX.match(gstin):
        return False
    state_code = gstin[:2]
    if state_code not in GST_STATE_CODES:
        return False
    pan_part = gstin[2:12]
    if not PAN_REGEX.match(pan_part):
        return False
    return True


def derive_pan_from_gstin(gstin: Optional[str]) -> Optional[str]:
    """Derive 10-character PAN from validated GSTIN (chars 3 to 12)."""
    if not validate_gstin(gstin):
        return None
    return gstin.strip().upper()[2:12]


def is_buyer_text(text: str) -> bool:
    """Check if a text snippet represents our client / buyer."""
    upper = text.upper()
    if BUYER_GSTIN in upper or BUYER_PAN in upper:
        return True
    return any(t in upper for t in BUYER_NAME_TRIGGERS)


class StoreExtractor:
    """Extracts supplier entity details from invoice text and distinguishes from buyer."""

    def extract_store_from_page(
        self,
        tess_text: str,
        mupdf_text: str = "",
        page_num: int = 1,
    ) -> ExtractedStoreData:
        """Extract store/supplier details from a single invoice page."""
        combined_text = (tess_text or "") + "\n" + (mupdf_text or "")
        lines = [l.strip() for l in tess_text.split("\n") if l.strip()]

        result = ExtractedStoreData(page_number=page_num)
        field_conf: Dict[str, str] = {}

        # 1. Segment supplier header zone from buyer zone
        supplier_block_text = self._isolate_supplier_header(tess_text)
        result.raw_header_text = supplier_block_text[:1000]

        # 2. Extract Supplier Name
        supplier_name, name_conf = self._extract_supplier_name(supplier_block_text, combined_text)
        result.full_name = supplier_name
        if supplier_name:
            field_conf["full_name"] = name_conf

        # 3. Extract GSTIN (strictly excluding buyer GSTIN)
        supplier_gstin, gstin_conf = self._extract_supplier_gstin(supplier_block_text, combined_text)
        result.gstin = supplier_gstin
        if supplier_gstin:
            field_conf["gstin"] = gstin_conf

        # 4. Extract PAN & tag explicit provenance
        pan_no, pan_source, pan_conf = self._extract_pan_with_provenance(supplier_block_text, supplier_gstin)
        result.pan_no = pan_no
        result.pan_source = pan_source
        if pan_no:
            field_conf["pan_no"] = pan_conf

        # 5. Extract Address, City, State, Country, PIN
        addr_info = self._extract_location_details(supplier_block_text, supplier_gstin)
        result.address = addr_info.get("address")
        result.city = addr_info.get("city")
        result.state = addr_info.get("state")
        result.country = addr_info.get("country")
        result.country_source = addr_info.get("country_source", "none")
        result.pin = addr_info.get("pin")

        for k in ["address", "city", "state", "country", "pin"]:
            if addr_info.get(k):
                if k != "country" or addr_info.get("country_source") == "extracted":
                    field_conf[k] = addr_info.get(f"{k}_conf", "confident")

        # 6. Extract Contact Numbers (Phone vs Mobile)
        phone, mobile, phone_conf, mob_conf = self._extract_contacts(supplier_block_text)
        result.phone_no = phone
        result.mobile_no = mobile
        if phone:
            field_conf["phone_no"] = phone_conf
        if mobile:
            field_conf["mobile_no"] = mob_conf

        # 7. Extract Email ID
        email, email_conf = self._extract_email(supplier_block_text)
        result.email_id = email
        if email:
            field_conf["email_id"] = email_conf

        # 8. Extract Document Type & Document Number
        doc_type, doc_no, inv_date = self._extract_document_info(tess_text, combined_text)
        result.document_type = doc_type
        result.document_no = doc_no
        result.invoice_date = inv_date
        if doc_type:
            field_conf["document_type"] = "confident"
        if doc_no:
            field_conf["document_no"] = "confident"

        result.field_confidences = field_conf
        return result

    def _isolate_supplier_header(self, text: str) -> str:
        """Cut the invoice text at the buyer/consignee delimiter to isolate supplier block."""
        match = BUYER_DELIMITERS.search(text)
        if match:
            return text[:match.start()]
        # Fallback: take first 25 non-empty lines before any line referencing SRI JAIN
        lines = [l for l in text.split("\n") if l.strip()]
        header_lines = []
        for l in lines[:30]:
            if is_buyer_text(l):
                break
            header_lines.append(l)
        return "\n".join(header_lines)

    def _extract_supplier_name(self, supplier_block: str, full_text: str) -> Tuple[Optional[str], str]:
        """Identify supplier legal/trade name."""
        block_upper = supplier_block.upper()
        full_upper = full_text.upper()

        # Check known suppliers catalog first
        for s in KNOWN_SUPPLIERS:
            if s["gstin"] in block_upper or any(alias in block_upper for alias in s["aliases"]):
                return s["name"], "confident"

        # Check catalog in full text if not buyer
        for s in KNOWN_SUPPLIERS:
            if s["gstin"] in full_upper or any(alias in full_upper for alias in s["aliases"]):
                return s["name"], "confident"

        # Heuristic: inspect top lines of supplier block
        skip_patterns = [
            r"TAX\s*INVOICE", r"ORIGINAL", r"DUPLICATE", r"TRIPLICATE", r"E-INVOICE",
            r"IRN\s*:", r"ACK\s*NO", r"DELIVERY\s*NOTE",
        ]
        for line in supplier_block.split("\n"):
            line_str = line.strip()
            if not line_str or len(line_str) < 3:
                continue
            if any(re.search(pat, line_str, re.I) for pat in skip_patterns):
                continue
            if is_buyer_text(line_str):
                continue
            # If capitalized and reasonable name length
            clean_name = re.sub(r"^[^\w]+", "", line_str)
            clean_name = re.sub(r"\s+", " ", clean_name)[:50].strip()
            if clean_name and len(clean_name) >= 3:
                return clean_name, "uncertain"

        return None, "missing"

    def _extract_supplier_gstin(self, supplier_block: str, full_text: str) -> Tuple[Optional[str], str]:
        """Extract supplier GSTIN, strictly skipping buyer's GSTIN."""
        # 1. Search in supplier header block first
        gstins = GSTIN_PATTERN.findall(supplier_block)
        for g in gstins:
            g_clean = g.upper().strip()
            if g_clean != BUYER_GSTIN:
                conf = "confident" if validate_gstin(g_clean) else "uncertain"
                return g_clean, conf

        # 2. Check KNOWN_SUPPLIERS in supplier block
        for s in KNOWN_SUPPLIERS:
            if s["gstin"] in supplier_block.upper() or any(a in supplier_block.upper() for a in s["aliases"]):
                return s["gstin"], "confident"

        # 3. Search in full text (first non-buyer GSTIN)
        all_gstins = GSTIN_PATTERN.findall(full_text)
        for g in all_gstins:
            g_clean = g.upper().strip()
            if g_clean != BUYER_GSTIN:
                conf = "confident" if validate_gstin(g_clean) else "uncertain"
                return g_clean, conf

        return None, "missing"

    def _extract_pan_with_provenance(
        self,
        supplier_block: str,
        supplier_gstin: Optional[str],
    ) -> Tuple[Optional[str], str, str]:
        """Extract PAN directly if printed, or derive from validated GSTIN.

        Returns: (pan_no, pan_source, confidence)
        pan_source is strictly 'extracted', 'derived_from_gstin', or 'none'.
        """
        # 1. Check for explicit printed PAN in supplier block
        pan_patterns = [
            r"\bPAN\s*(?:No\.?)?\s*[:\-]?\s*([A-Z]{5}[0-9]{4}[A-Z]{1})\b",
            r"\bFirm\s*PAN\s*[:\-]?\s*([A-Z]{5}[0-9]{4}[A-Z]{1})\b",
        ]
        for pat in pan_patterns:
            m = re.search(pat, supplier_block, re.I)
            if m:
                cand_pan = m.group(1).upper().strip()
                if cand_pan != BUYER_PAN and PAN_REGEX.match(cand_pan):
                    return cand_pan, "extracted", "confident"

        # 2. Derive from validated GSTIN if available
        if supplier_gstin and validate_gstin(supplier_gstin):
            derived = derive_pan_from_gstin(supplier_gstin)
            if derived and derived != BUYER_PAN:
                return derived, "derived_from_gstin", "confident"

        return None, "none", "missing"

    def _extract_location_details(
        self,
        supplier_block: str,
        supplier_gstin: Optional[str],
    ) -> Dict[str, Any]:
        """Extract physical address, city, state, country, and PIN."""
        res: Dict[str, Any] = {}
        lines = [l.strip() for l in supplier_block.split("\n") if l.strip()]

        # A. PIN code (6-digit)
        pin_match = re.search(r"\b(?:PIN(?:\s*code)?|Pincode)\s*[:\-]?\s*([1-9][0-9]{5})\b", supplier_block, re.I)
        if not pin_match:
            pin_match = re.search(r"\b([1-9][0-9]{5})\b", supplier_block)
        if pin_match:
            res["pin"] = pin_match.group(1)
            res["pin_conf"] = "confident"

        # B. State
        if supplier_gstin and validate_gstin(supplier_gstin):
            st_code = supplier_gstin[:2]
            res["state"] = GST_STATE_CODES.get(st_code, "Tamil Nadu")
            res["state_conf"] = "confident"
        else:
            state_match = re.search(r"State\s*(?:Name)?\s*[:\-]?\s*([A-Za-z\s]+?)(?:,|\(Code|\n|$)", supplier_block, re.I)
            if state_match:
                st_name = state_match.group(1).strip()
                if st_name and len(st_name) >= 3:
                    res["state"] = st_name
                    res["state_conf"] = "confident"

        # C. Country — extract a labelled country, or explicitly printed India.
        country_match = re.search(
            r"\bCountry(?:\s*Name)?\s*[:\-]\s*([^\n|,;]+)",
            supplier_block,
            re.I,
        )
        extracted_country = country_match.group(1).strip() if country_match else None
        if extracted_country:
            extracted_country = re.split(
                r"\s+(?:GSTIN|PAN|PIN|State|Phone|Mobile)\b",
                extracted_country,
                maxsplit=1,
                flags=re.I,
            )[0].strip(" :")

        if extracted_country and re.fullmatch(
            r"[A-Za-z][A-Za-z .'-]{0,49}", extracted_country
        ):
            res["country"] = extracted_country
            res["country_source"] = "extracted"
            res["country_conf"] = "confident"
        elif re.search(r"\bIndia\b", supplier_block, re.I):
            res["country"] = "India"
            res["country_source"] = "extracted"
            res["country_conf"] = "confident"
        else:
            res["country"] = "India"
            res["country_source"] = "defaulted"
            res["country_conf"] = "defaulted"

        # D. Address Lines Extraction
        addr_lines = []
        skip_line_pats = [
            r"TAX\s*INVOICE", r"ORIGINAL", r"E-INVOICE", r"IRN", r"ACK\s*NO",
            r"GSTIN", r"PAN\s*No", r"State\s*Name", r"E-Mail", r"Contact",
            r"Country(?:\s*Name)?",
            r"Phone\s*No", r"Tel\.", r"Mob:", r"Cell\s*:", r"MSME\s*NO",
            r"Invoice\s*No", r"Delivery\s*Note", r"Date\s*:", r"\b[0-9a-f]{8,}\b",
            r"Buyer", r"Consignee", r"Party\s*Details",
        ]

        start_addr = False
        for idx, line in enumerate(lines):
            line_clean = line.strip()
            if not line_clean:
                continue

            # Left column split: remove table lines to the right
            left_col = line_clean.split("|")[0].strip()
            if not left_col:
                continue

            # Check if line is supplier name (address starts after)
            if any(s["name"] in left_col.upper() for s in KNOWN_SUPPLIERS) or idx == 1:
                start_addr = True
                continue
            if not start_addr and idx > 0 and not any(re.search(p, left_col, re.I) for p in skip_line_pats):
                start_addr = True

            if start_addr:
                if any(re.search(p, left_col, re.I) for p in skip_line_pats):
                    continue
                if is_buyer_text(left_col):
                    break
                # Filter out pure invoice numbers or dates
                if re.match(r"^\d{1,2}[-/\.]\w{3}[-/\.]\d{2,4}$", left_col):
                    continue
                if re.match(r"^\d{1,5}$", left_col):
                    continue
                # Clean leading OCR noise (e.g. "ak ", "om ", "_ ", "dom, G WwW ")
                cleaned_line = re.sub(r"^(?:ak|om|ee|dom|G\s*WwW|[^\w]+)\s*", "", left_col, flags=re.I).strip()
                # Clean out embedded invoice numbers or dates from address line
                cleaned_line = re.sub(r"\b\d{2}/\d{2}-\d{2}\b", "", cleaned_line)
                cleaned_line = re.sub(r"\b\d{1,2}[-/\.]\w{3}[-/\.]\d{2,4}\b", "", cleaned_line)
                cleaned_line = re.sub(r"[=_~]+", "", cleaned_line).strip(" ,")
                if cleaned_line and len(cleaned_line) > 2:
                    addr_lines.append(cleaned_line)

        raw_addr = ", ".join(addr_lines)
        raw_addr = re.sub(r"\s+", " ", raw_addr)
        raw_addr = re.sub(r",\s*,+", ",", raw_addr).strip(" ,")
        if raw_addr:
            res["address"] = raw_addr[:200]
            res["address_conf"] = "confident"

        # E. City
        city_candidates = [
            "Chennai", "Thiruvallur", "Tiruvallur", "Choolai", "Park Town",
            "Broadway", "Edapalayam", "Grandlyon",
        ]
        found_city = None
        for cand in city_candidates:
            if cand.lower() in supplier_block.lower():
                found_city = cand
                break
        if found_city:
            res["city"] = found_city
            res["city_conf"] = "confident"
        elif res.get("pin"):
            if res["pin"].startswith("600"):
                res["city"] = "Chennai"
                res["city_conf"] = "confident"
            elif res["pin"].startswith("602"):
                res["city"] = "Thiruvallur"
                res["city_conf"] = "confident"

        return res

    def _extract_contacts(self, supplier_block: str) -> Tuple[Optional[str], Optional[str], str, str]:
        """Extract landline phone number and 10-digit mobile number."""
        phone = None
        mobile = None
        phone_conf = "missing"
        mob_conf = "missing"

        # Mobile patterns: 10 digits starting with 6, 7, 8, or 9
        mob_patterns = [
            r"\b(?:Cell|Mob|Mobile|Contact)\s*[:\-]?\s*(?:\+91[\-\s]*)?([6-9][0-9]{9})\b",
            r"\bPhone\s*No\.?\s*[:\-]?\s*([6-9][0-9]{9})\b",
        ]
        for pat in mob_patterns:
            m = re.search(pat, supplier_block, re.I)
            if m:
                mobile = m.group(1)
                mob_conf = "confident"
                break

        # Landline patterns: e.g. Tel. 04425343039, PH NO: 044-25258137, Tel. : 42049968
        phone_patterns = [
            r"\b(?:Tel|PH\s*NO|Phone)\s*[:\.]?\s*([0-9]{2,4}[\-\s]?[0-9]{6,8})\b",
            r"\bTel\.?\s*([0-9]{8,11})\b",
        ]
        for pat in phone_patterns:
            m = re.search(pat, supplier_block, re.I)
            if m:
                cand_phone = re.sub(r"\D", "", m.group(1))
                # Ensure it's not the same as mobile
                if cand_phone and cand_phone != mobile and len(cand_phone) <= 12:
                    phone = cand_phone
                    phone_conf = "confident"
                    break

        return phone, mobile, phone_conf, mob_conf

    def _extract_email(self, supplier_block: str) -> Tuple[Optional[str], str]:
        """Extract supplier email address."""
        email_match = re.search(
            r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,})\b",
            supplier_block,
        )
        if email_match:
            email = email_match.group(1).lower().strip()
            # Clean common OCR artifacts in email
            email = email.replace(" ", "")
            return email, "confident"
        return None, "missing"

    def _extract_document_info(
        self,
        tess_text: str,
        full_text: str,
    ) -> Tuple[str, Optional[str], Optional[str]]:
        """Extract document type, invoice number, and invoice date."""
        doc_type = "Tax Invoice"
        doc_no = None
        inv_date = None

        lines = [l.strip() for l in tess_text.split("\n") if l.strip()]

        # Priority 1: Check for explicit financial-year or slash/hyphen-formatted invoice numbers
        # e.g. "WITCO/008/26-27", "43/26-27", "44/26-27", "40/26-27", "45/26-27", "CAG-26/27-16", "3/26-27"
        slash_inv_pat = re.compile(
            r"\b([A-Z0-9\-_]+/[0-9\-_]+/[0-9\-_]+|[A-Z0-9\-_]+-\d{2,4}/\d{2,4}-\d+|\d{1,4}/\d{2}-\d{2})\b",
            re.I,
        )
        for l in lines[:35]:
            m_slash = slash_inv_pat.search(l)
            if m_slash:
                cand = m_slash.group(1).strip()
                if not re.search(r"UDYAM|GSTIN|EWB|IRN|ACK", cand, re.I):
                    # Skip if candidate is actually a date (e.g. 03/04/2026 or 2026/04/03)
                    if not re.match(r"^\d{1,2}/\d{1,2}/\d{4}$|^\d{4}/\d{1,2}/\d{1,2}$", cand):
                        doc_no = cand
                        break

        # Priority 2: Check for inline "Invoice No : <value>"
        if not doc_no:
            for l in lines[:35]:
                m = re.search(r"Invoice\s*No\.?\s*[:\s]*([A-Za-z0-9/\-_]+)", l, re.I)
                if m and len(m.group(1)) > 1:
                    val = m.group(1).strip(" _-[](),|")
                    if val.lower() not in ["dated", "date", "no", "type", "sri", "jain", "old", "new"]:
                        # Exclude true date formats: DD/MM/YYYY or DD-MM-YYYY or YYYY-MM-DD
                        if not re.match(r"^\d{1,2}/\d{1,2}/\d{4}$|^\d{1,2}-\d{1,2}-\d{4}$|^\d{4}-\d{2}-\d{2}$", val):
                            doc_no = val
                            break

        # Priority 3: Check grid headers where "Invoice No" is on line idx, and value is on line idx+1
        if not doc_no:
            stop_words = {"sri", "jain", "plywood", "plywoods", "glasses", "old", "new", "dated", "date", "no", "type", "credit", "cash", "original", "tax"}
            for idx, l in enumerate(lines[:35]):
                if re.search(r"(?:Invoice|!nvoice|jinaice)\s*No\.?", l, re.I):
                    if idx + 1 < len(lines):
                        next_l = lines[idx + 1]
                        # First check if the next line contains a slash invoice number like 43/26-27
                        m_slash_next = slash_inv_pat.search(next_l)
                        if m_slash_next:
                            doc_no = m_slash_next.group(1).strip()
                            break
                        # Otherwise parse tokens
                        cleaned_next = re.sub(r"^[|\s]+|[|\s]+$", "", next_l)
                        tokens = [t.strip(" _-[](),|") for t in cleaned_next.split() if t.strip(" _-[](),|")]
                        for t in tokens:
                            if t.lower() in stop_words or re.match(r"^NO-?\d+$", t, re.I):
                                continue
                            if re.match(r"^(\d{2,6}|[A-Za-z0-9/\-_]{2,20})$", t):
                                # Skip date strings
                                if not any(re.match(d, t) for d in [r"^\d{1,2}[-/\.]\w{3}[-/\.]\d{2,4}$", r"^\d{4}[-/\.]\d{1,2}[-/\.]\d{1,2}$", r"^\d{1,2}/\d{1,2}/\d{4}$"]):
                                    doc_no = t
                                    break
                    if doc_no:
                        break

        # Priority 4: Search for invoice date
        for l in lines[:35]:
            for d_pat in DATE_PATTERNS:
                m_d = d_pat.search(l)
                if m_d:
                    d_str = m_d.group(1).strip()
                    # Make sure date is not an invoice number like 3/26-27 or 43/26-27
                    if not re.search(r"/\d{2}-\d{2}$", d_str) and not re.search(r"2025-12-30", d_str):
                        inv_date = d_str
                        break
            if inv_date:
                break

        return doc_type, doc_no, inv_date


class StoreDeduplicator:
    """Consolidates extracted store records, prevents duplicates, and links multiple invoices."""

    @staticmethod
    def deduplicate(extracted_pages: List[ExtractedStoreData]) -> List[Dict[str, Any]]:
        """Group and resolve extracted page records into unique store entities."""
        stores_by_gstin: Dict[str, Dict[str, Any]] = {}
        stores_by_pan: Dict[str, Dict[str, Any]] = {}
        unique_stores: List[Dict[str, Any]] = []

        for item in extracted_pages:
            gstin = (item.gstin or "").upper().strip()
            pan = (item.pan_no or "").upper().strip()
            name = (item.full_name or "").strip()

            target_store = None

            # 1. Authoritative primary match: GSTIN
            if gstin and gstin in stores_by_gstin:
                target_store = stores_by_gstin[gstin]

            # 2. Secondary match: PAN
            elif pan and pan in stores_by_pan:
                target_store = stores_by_pan[pan]

            # 3. Fuzzy name/address suspected match
            if not target_store and name:
                for existing in unique_stores:
                    existing_name = existing["store"].full_name or ""
                    similarity = SequenceMatcher(None, name.upper(), existing_name.upper()).ratio()
                    # Check for conflicting GSTIN
                    if similarity > 0.85 and gstin and existing["store"].gstin and gstin != existing["store"].gstin:
                        existing["duplicate_status"] = "conflicting_gstin"
                        existing["duplicate_note"] = f"Conflicting GSTIN: {gstin} vs {existing['store'].gstin}"
                    elif similarity > 0.85 and (not gstin or not existing["store"].gstin):
                        existing["duplicate_status"] = "suspected_duplicate"
                        existing["duplicate_note"] = f"Suspected match with page {item.page_number} ({name})"

            if target_store:
                # Link invoice reference to existing store profile
                inv_link = {
                    "page_number": item.page_number,
                    "document_no": item.document_no,
                    "document_type": item.document_type,
                    "invoice_date": item.invoice_date,
                }
                # Check if this document_no is already recorded
                if not any(l["document_no"] == item.document_no for l in target_store["linked_invoices"] if item.document_no):
                    target_store["linked_invoices"].append(inv_link)
                # Fill any missing contact/address info from subsequent pages
                cur_store: ExtractedStoreData = target_store["store"]
                if cur_store.country_source == "defaulted" and item.country_source == "extracted":
                    cur_store.country = item.country
                    cur_store.country_source = "extracted"
                    cur_store.field_confidences["country"] = item.field_confidences.get(
                        "country", "confident"
                    )
                if not cur_store.phone_no and item.phone_no:
                    cur_store.phone_no = item.phone_no
                if not cur_store.mobile_no and item.mobile_no:
                    cur_store.mobile_no = item.mobile_no
                if not cur_store.email_id and item.email_id:
                    cur_store.email_id = item.email_id
            else:
                # Create new store profile
                store_entry = {
                    "store": item,
                    "duplicate_status": "unique",
                    "duplicate_note": None,
                    "linked_invoices": [
                        {
                            "page_number": item.page_number,
                            "document_no": item.document_no,
                            "document_type": item.document_type,
                            "invoice_date": item.invoice_date,
                        }
                    ],
                }
                unique_stores.append(store_entry)
                if gstin:
                    stores_by_gstin[gstin] = store_entry
                if pan:
                    stores_by_pan[pan] = store_entry

        return unique_stores
