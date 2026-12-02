import uuid
from datetime import datetime, timezone
from backend.app.database import Base
from backend.app.orm_compat import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    relationship,
)


def generate_uuid() -> str:
    return uuid.uuid4().hex


class ProductRow(Base):
    """Product Row representing a single line item mapped to the 29-column Excel schema."""
    __tablename__ = "product_rows"

    id = Column(String(36), primary_key=True, default=generate_uuid, index=True)
    invoice_id = Column(String(36), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number = Column(Integer, default=1, nullable=False)
    line_number = Column(Integer, default=1, nullable=False)

    # ==========================================
    # 29-COLUMN EXCEL TEMPLATE FIELDS
    # ==========================================
    # Col 1 (A): Type* (Product / Service)
    type = Column(String(50), default="Product", nullable=False)

    # Col 2 (B): Group* (Max. 50 Chars) - Mandatory manual entry
    group_name = Column(String(50), nullable=True)

    # Col 3 (C): Brand* (Max. 50 Chars) - Mandatory manual entry
    brand = Column(String(50), nullable=True)

    # Col 4 (D): Item Code (Max. 50 Chars)
    item_code = Column(String(50), nullable=True)

    # Col 5 (E): Product Name* (Max. 50 Chars) - Extracted description
    product_name = Column(String(100), nullable=True)

    # Col 6 (F): Print Name (Max. 50 Chars)
    print_name = Column(String(100), nullable=True)

    # Col 7 (G): Unit (Max. 10 Chars)
    unit = Column(String(10), nullable=True)

    # Col 8 (H): Opening Stock (Numeric)
    opening_stock = Column(Float, nullable=True)

    # Col 9 (I): Opening Stock Value (Numeric)
    opening_stock_value = Column(Float, nullable=True)

    # Col 10 (J): Purchase Price* (Numeric) - GST-inclusive unit purchase cost
    purchase_price = Column(Float, nullable=True)

    # Col 11 (K): Sale Price* (Numeric) - Purchase Price * 1.20 or manual override
    sale_price = Column(Float, nullable=True)

    # Col 12 (L): Min. Sale Price (Numeric)
    min_sale_price = Column(Float, nullable=True)

    # Col 13 (M): M.R.P. (Numeric)
    mrp = Column(Float, nullable=True)

    # Col 14 (N): HSN/SAC (Max. 8 Chars) (Numeric)
    hsn_sac = Column(String(20), nullable=True)

    # Col 15 (O): GST Rate (%)* (Numeric) - Combined GST rate (e.g. 18.0)
    gst_rate = Column(Float, nullable=True)

    # Col 16 (P): Sale Discount (%) (Numeric)
    sale_discount_pct = Column(Float, nullable=True)

    # Col 17 (Q): Reorder Level (Numeric)
    reorder_level = Column(Float, nullable=True)

    # Col 18 (R): Description (Max. 250 Chars)
    description = Column(String(250), nullable=True)

    # Col 19 (S): Print Description (Y/N)
    print_description = Column(String(5), default="N", nullable=True)

    # Col 20 (T): One Click Sale (Y/N)
    one_click_sale = Column(String(5), default="N", nullable=True)

    # Col 21 (U): Enable Tracking (Y/N)
    enable_tracking = Column(String(5), default="N", nullable=True)

    # Col 22 (V): Print Serial (Y/N)
    print_serial = Column(String(5), default="N", nullable=True)

    # Col 23 (W): Not For Sale (Y/N)
    not_for_sale = Column(String(5), default="N", nullable=True)

    # Col 24 (X): Product Type (General/Apparel/Footwear)
    product_type_category = Column(String(50), default="General", nullable=True)

    # Col 25 (Y): Cess Rate (Numeric)
    cess_rate = Column(Float, nullable=True)

    # Col 26 (Z): Print Expiry Date (Y/N)
    print_expiry_date = Column(String(5), default="N", nullable=True)

    # Col 27 (AA): Sale Price 2 (Numeric)
    sale_price_2 = Column(Float, nullable=True)

    # Col 28 (AB): Sale Price 3 (Numeric)
    sale_price_3 = Column(Float, nullable=True)

    # Col 29 (AC): Serial No / Barcode (Max. 20 Chars)
    barcode = Column(String(50), nullable=True)

    # ==========================================
    # AUDIT & RECONCILIATION FIELDS (Internal)
    # ==========================================
    raw_quantity = Column(Float, nullable=True)
    raw_list_price = Column(Float, nullable=True)
    raw_discount_percent = Column(Float, nullable=True)
    raw_discount_amount = Column(Float, nullable=True)
    raw_taxable_amount = Column(Float, nullable=True)
    raw_net_amount = Column(Float, nullable=True)
    raw_gst_rate = Column(Float, nullable=True)
    tax_treatment = Column(String(40), nullable=True)  # taxable_excl_gst | net_incl_gst | ambiguous
    gst_included_in_amount = Column(Boolean, default=False, nullable=False)
    purchase_price_source = Column(String(30), default="auto_calculated", nullable=False)
    sale_price_source = Column(String(30), default="auto_calculated", nullable=False)
    pricing_confidence = Column(String(20), default="uncertain", nullable=False)
    pricing_breakdown = Column(JSON(none_as_null=True), nullable=True)

    # Review, validation and human approval
    # Status: 'pending', 'needs_review', 'verified', 'rejected'
    review_status = Column(String(50), default="pending", nullable=False)
    is_approved = Column(Boolean, default=False, nullable=False)  # Mandatory before export
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approved_by = Column(String(100), nullable=True)
    validation_warnings = Column(JSON, nullable=True)  # List of issues e.g. ["Missing Brand", "Missing Sale Price"]
    is_manually_edited = Column(Boolean, default=False, nullable=False)

    # Timestamps
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationship back to Invoice
    invoice = relationship("Invoice", back_populates="products")

    def __repr__(self) -> str:
        return f"<ProductRow id={self.id} invoice={self.invoice_id} name={self.product_name} approved={self.is_approved}>"

