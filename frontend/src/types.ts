export interface Invoice {
  id: string;
  filename: string;
  file_path: string;
  file_hash?: string;
  file_size_bytes?: number;
  page_count: number;
  batch_id?: string;
  supplier_name?: string;
  supplier_gstin?: string;
  invoice_number?: string;
  invoice_date?: string;
  buyer_name?: string;
  buyer_gstin?: string;
  total_taxable_amount?: number;
  total_tax_amount?: number;
  total_invoice_amount?: number;
  processing_status: 'uploaded' | 'queued' | 'ready_for_ocr' | 'processing' | 'extracted' | 'needs_review' | 'verified' | 'failed';
  error_message?: string;
  created_at: string;
  updated_at: string;
}

export interface InvoiceListResponse {
  total: number;
  items: Invoice[];
  status_summary: Record<string, number>;
}

export interface UploadItemResult {
  filename: string;
  status: 'uploaded' | 'duplicate_warning' | 'failed';
  invoice?: Invoice;
  existing_invoice_id?: string;
  existing_invoice?: Invoice;
  error?: string;
  sha256?: string;
}

export interface UploadBatchResponse {
  batch_id: string;
  total_files: number;
  uploaded_count: number;
  duplicate_count: number;
  failed_count: number;
  items: UploadItemResult[];
}

export interface HealthStatus {
  status: string;
  database: string;
  storage: {
    backend: string;
    initialized: boolean;
    base_dir?: string;
  };
  version: string;
  timestamp: string;
}

export interface ProductRow {
  id: string;
  invoice_id: string;
  page_number: number;
  line_number: number;
  type: string;
  group_name?: string | null;
  brand?: string | null;
  item_code?: string | null;
  product_name?: string | null;
  print_name?: string | null;
  unit?: string | null;
  opening_stock?: number | null;
  opening_stock_value?: number | null;
  purchase_price?: number | null;
  sale_price?: number | null;
  min_sale_price?: number | null;
  mrp?: number | null;
  hsn_sac?: string | null;
  gst_rate?: number | null;
  sale_discount_pct?: number | null;
  raw_quantity?: number | null;
  raw_list_price?: number | null;
  raw_discount_percent?: number | null;
  raw_taxable_amount?: number | null;
  raw_net_amount?: number | null;
  raw_gst_rate?: number | null;
  tax_treatment?: 'taxable_excl_gst' | 'net_incl_gst' | 'ambiguous' | string | null;
  gst_included_in_amount?: boolean;
  purchase_price_source?: 'auto_calculated' | 'manual' | 'uncertain' | 'missing' | string;
  sale_price_source?: 'auto_calculated' | 'manual' | 'uncertain' | 'missing' | string;
  pricing_confidence?: 'confident' | 'uncertain' | 'missing' | string;
  pricing_breakdown?: {
    formula?: string | null;
    tax_treatment?: string;
    gst_included_in_amount?: boolean;
    taxable_amount?: number | null;
    net_amount?: number | null;
    gst_rate?: number | null;
    quantity?: number | null;
    purchase_price?: number | null;
    sale_markup_percent?: number;
    sale_price?: number | null;
    notes?: string;
  } | null;
  review_status: string;
  is_approved: boolean;
  validation_warnings?: string[] | null;
  is_manually_edited?: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProductRowUpdate {
  product_name?: string | null;
  hsn_sac?: string | null;
  raw_quantity?: number | string | null;
  unit?: string | null;
  purchase_price?: number | null;
  gst_rate?: number | string | null;
  raw_taxable_amount?: number | null;
  raw_net_amount?: number | null;
  tax_treatment?: string | null;
  brand?: string | null;
  group_name?: string | null;
  sale_price?: number | string | null;
  type?: string | null;
  item_code?: string | null;
  print_name?: string | null;
  cess_rate?: number | null;
  description?: string | null;
  recalculate_prices?: boolean | null;
  expected_updated_at?: string | null;
}

export interface ManualProductRowCreate {
  product_name: string;
  hsn_sac?: string | null;
  raw_quantity?: number | null;
  unit?: string | null;
  purchase_price?: number | null;
  gst_rate?: number | null;
  raw_taxable_amount?: number | null;
  raw_net_amount?: number | null;
  tax_treatment?: string | null;
  brand?: string | null;
  group_name?: string | null;
  sale_price?: number | null;
  type?: string;
  page_number?: number;
  line_number?: number;
}

export interface ReviewSummaryResponse {
  invoice_id: string;
  total_rows: number;
  approved_rows: number;
  pending_rows: number;
  needs_review_rows: number;
  missing_mandatory: number;
  all_approved: boolean;
}

export interface ProductRowListResponse {
  total: number;
  invoice_id: string;
  items: ProductRow[];
}

export interface ExtractionSummaryResponse {
  invoice_id: string;
  status: string;
  supplier_name?: string | null;
  supplier_gstin?: string | null;
  invoice_number?: string | null;
  invoice_date?: string | null;
  buyer_name?: string | null;
  buyer_gstin?: string | null;
  total_taxable_amount?: number | null;
  total_tax_amount?: number | null;
  total_invoice_amount?: number | null;
  total_items_extracted: number;
  items: ProductRow[];
}

export interface BlockedRowDetail {
  row_id: string;
  invoice_id: string;
  invoice_filename: string;
  line_number: number;
  product_name?: string | null;
  missing_fields: string[];
}

export interface ExportPreviewResponse {
  total_selected_invoices: number;
  total_product_rows: number;
  approved_rows: number;
  pending_rows: number;
  blocked_rows_count: number;
  blocked_rows: BlockedRowDetail[];
  eligible_rows_count: number;
  can_export: boolean;
}

export interface ExportBatchResponse {
  id: string;
  filename: string;
  row_count: number;
  source_invoice_count: number;
  source_invoice_ids: string[];
  exported_by?: string | null;
  created_at: string;
  download_url: string;
}

export interface ExportHistoryResponse {
  total: number;
  batches: ExportBatchResponse[];
}

// ---------------------------------------------------------------------------
// Store Details (Track 2)
// ---------------------------------------------------------------------------

export interface StoreInvoiceLink {
  id: string;
  invoice_id: string;
  invoice_number?: string | null;
  invoice_date?: string | null;
  document_type?: string | null;
  is_primary: boolean;
  filename?: string | null;
  file_hash?: string | null;
  linked_at: string;
}

export interface Store {
  id: string;
  full_name?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  country?: string | null;
  pin?: string | null;
  email_id?: string | null;
  phone_no?: string | null;
  mobile_no?: string | null;
  pan_no?: string | null;
  pan_source: string;
  country_source?: string | null;
  mobile_source?: string;
  gstin?: string | null;
  default_document_type?: string | null;
  default_document_no?: string | null;
  dob?: string | null;
  anniversary_date?: string | null;
  opening_balance?: number | null;
  credit_allowed?: string | null;
  credit_limit?: number | null;
  review_status: 'pending' | 'needs_review' | 'approved';
  duplicate_status: 'unique' | 'suspected_duplicate' | 'conflicting_gstin';
  duplicate_note?: string | null;
  is_manually_edited: boolean;
  validation_statuses: Record<string, string>;
  blocking_fields: string[];
  mobile_config_warning?: string | null;
  field_confidences?: Record<string, string>;
  raw_header_text?: string | null;
  linked_invoices: StoreInvoiceLink[];
  created_at: string;
  updated_at: string;
}

export interface StoreListResponse {
  total: number;
  items: Store[];
  status_summary: Record<string, number>;
}

export interface StoreUpdate {
  full_name?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  country?: string | null;
  pin?: string | null;
  email_id?: string | null;
  phone_no?: string | null;
  mobile_no?: string | null;
  pan_no?: string | null;
  gstin?: string | null;
  default_document_type?: string | null;
  default_document_no?: string | null;
  dob?: string | null;
  anniversary_date?: string | null;
  opening_balance?: number | null;
  credit_allowed?: string | null;
  credit_limit?: number | null;
  expected_updated_at?: string | null;
}

export interface StoreExportPreviewItem {
  store_id: string;
  full_name: string;
  gstin?: string | null;
  is_eligible: boolean;
  missing_fields: string[];
  selected_invoice_id?: string | null;
  selected_document_no?: string | null;
  selected_document_type?: string | null;
  review_status: string;
  duplicate_status: string;
  duplicate_note?: string | null;
  mapped_values: Record<string, unknown>;
}

export interface StoreExportPreviewResponse {
  total_selected: number;
  eligible_count: number;
  blocked_count: number;
  items: StoreExportPreviewItem[];
  can_export: boolean;
}

export interface StoreExportGenerateRequest {
  store_ids?: string[] | null;
  invoice_selections?: Record<string, string>;
  exported_by?: string | null;
}

export interface StoreExportBatchResponse {
  id: string;
  filename: string;
  store_count: number;
  store_ids: string[];
  invoice_references?: Record<string, string> | null;
  exported_by?: string | null;
  created_at: string;
  download_url: string;
}

export interface StoreExportHistoryResponse {
  total: number;
  batches: StoreExportBatchResponse[];
}

export type UserRole = 'ADMIN' | 'CLIENT';

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  must_change_password: boolean;
  last_login_at?: string | null;
  created_at: string;
}

export interface AuthSessionResponse {
  user: AuthUser;
  csrf_token: string;
  expires_at: string;
}

export interface UserListResponse {
  total: number;
  items: AuthUser[];
}



