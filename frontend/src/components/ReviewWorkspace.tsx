import React, { useState, useEffect, useCallback } from 'react';
import {
  ArrowLeft,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Save,
  Plus,
  Trash2,
  Undo2,
  ExternalLink,
  ChevronLeft,
  ChevronRight,
  Sparkles,
  Check,
  FileText,
  Info,
  Maximize2,
} from 'lucide-react';
import { Invoice, ProductRow, ProductRowUpdate, ReviewSummaryResponse } from '../types';
import ExpandedProductEditor from './ExpandedProductEditor';
import { computeWorkingPricing } from '../utils/pricing';
import { apiFetch, fetchAuthenticatedBlobUrl, openAuthenticatedPdfInNewTab } from '../utils/api';

interface ReviewWorkspaceProps {
  invoice: Invoice;
  onBack: () => void;
  onInvoiceUpdated: () => void;
}

export default function ReviewWorkspace({
  invoice,
  onBack,
  onInvoiceUpdated,
}: ReviewWorkspaceProps) {
  const [rows, setRows] = useState<ProductRow[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [savingRowId, setSavingRowId] = useState<string | null>(null);
  const [approvingRowId, setApprovingRowId] = useState<string | null>(null);
  const [summary, setSummary] = useState<ReviewSummaryResponse | null>(null);

  // PDF Viewer State
  const [currentPage, setCurrentPage] = useState<number>(1);
  const totalPages = invoice.page_count || 1;
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);
  const [pdfLoading, setPdfLoading] = useState<boolean>(true);
  const [pdfError, setPdfError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let activeBlobUrl: string | null = null;
    setPdfLoading(true);
    setPdfError(null);
    setPdfBlobUrl(null);

    fetchAuthenticatedBlobUrl(`/api/invoices/${invoice.id}/file`, { signal: controller.signal })
      .then(({ blobUrl }) => {
        if (controller.signal.aborted) {
          URL.revokeObjectURL(blobUrl);
          return;
        }
        activeBlobUrl = blobUrl;
        setPdfBlobUrl(blobUrl);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setPdfError(err instanceof Error ? err.message : 'Unable to load invoice PDF.');
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setPdfLoading(false);
        }
      });

    return () => {
      controller.abort();
      if (activeBlobUrl) {
        URL.revokeObjectURL(activeBlobUrl);
      }
    };
  }, [invoice.id]);

  // Row edit state (rowId -> partial edit values)
  const [editStates, setEditStates] = useState<Record<string, ProductRowUpdate>>({});
  // Track dirty rows to show save button
  const [dirtyRows, setDirtyRows] = useState<Set<string>>(new Set());

  // Error/Success banner
  const [bannerMessage, setBannerMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  // Add Manual Row Modal
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [newRowData, setNewRowData] = useState({
    product_name: '',
    hsn_sac: '',
    raw_quantity: '',
    unit: 'PCS',
    raw_taxable_amount: '',
    purchase_price: '',
    gst_rate: '',
    brand: '',
    group_name: '',
    sale_price: '',
    page_number: 1,
  });

  // Bulk fill modal for Brand & Group
  const [isBulkModalOpen, setIsBulkModalOpen] = useState(false);
  const [bulkBrand, setBulkBrand] = useState('');
  const [bulkGroup, setBulkGroup] = useState('');

  // Expanded Product Editor Modal State
  const [isExpandedEditorOpen, setIsExpandedEditorOpen] = useState<boolean>(false);
  const [expandedRowIndex, setExpandedRowIndex] = useState<number>(0);

  const handleOpenExpandedEditor = (rowId?: string) => {
    if (rowId) {
      const idx = rows.findIndex((r) => r.id === rowId);
      setExpandedRowIndex(idx >= 0 ? idx : 0);
    } else {
      setExpandedRowIndex(0);
    }
    setIsExpandedEditorOpen(true);
  };

  const handleDiscardRowEdits = (rowId: string) => {
    setDirtyRows((prev) => {
      const next = new Set(prev);
      next.delete(rowId);
      return next;
    });
    setEditStates((prev) => {
      const next = { ...prev };
      delete next[rowId];
      return next;
    });
  };

  // Fetch product rows
  const fetchRows = useCallback(async () => {
    try {
      const res = await apiFetch(`/api/invoices/${invoice.id}/products`);
      if (res.ok) {
        const data = await res.json();
        setRows(data.items);
      }
    } catch (err) {
      console.error('Failed to fetch product rows:', err);
    }
  }, [invoice.id]);

  // Fetch review summary
  const fetchSummary = useCallback(async () => {
    try {
      const res = await apiFetch(`/api/invoices/${invoice.id}/review-summary`);
      if (res.ok) {
        const data: ReviewSummaryResponse = await res.json();
        setSummary(data);
      }
    } catch (err) {
      console.error('Failed to fetch summary:', err);
    }
  }, [invoice.id]);

  useEffect(() => {
    setLoading(true);
    Promise.all([fetchRows(), fetchSummary()]).finally(() => setLoading(false));
  }, [fetchRows, fetchSummary]);

  // Get current working values for a row (edited overrides, or live auto-calculated pricing preview)
  const getRowValue = (row: ProductRow, field: keyof ProductRowUpdate) => {
    const edits = editStates[row.id];
    if (edits && edits[field] !== undefined) {
      return edits[field];
    }
    if (field === 'purchase_price') {
      return computeWorkingPricing(row, edits).purchasePrice;
    }
    if (field === 'sale_price') {
      return computeWorkingPricing(row, edits).salePrice;
    }
    return (row as any)[field];
  };

  const handleFieldChange = (rowId: string, field: keyof ProductRowUpdate, value: any) => {
    setEditStates((prev) => {
      const rowEdits = { ...(prev[rowId] || {}) };
      if (field === 'recalculate_prices' && value === true) {
        delete rowEdits.purchase_price;
        delete rowEdits.sale_price;
        rowEdits.recalculate_prices = true;
      } else {
        (rowEdits as any)[field] = value;
        if (field === 'purchase_price' || field === 'sale_price') {
          delete rowEdits.recalculate_prices;
        }
      }
      return { ...prev, [rowId]: rowEdits };
    });

    setDirtyRows((prev) => new Set(prev).add(rowId));
  };

  const isDecimalInput = (value: string) => /^\d*\.?\d*$/.test(value);

  const normalizeOptionalNumber = (val: unknown): number | null => {
    if (val === null || val === undefined) return null;
    if (typeof val === 'string') {
      const trimmed = val.trim();
      return trimmed ? Number(trimmed) : null;
    }
    return Number(val);
  };

  // Save changes to backend
  const handleSaveRow = async (rowId: string) => {
    const rawEdits = editStates[rowId];
    if (!rawEdits) return;

    const origRow = rows.find((r) => r.id === rowId);
    const edits: ProductRowUpdate = {
      ...rawEdits,
      expected_updated_at: origRow?.updated_at || undefined,
    };
    if (edits.raw_quantity !== undefined) edits.raw_quantity = normalizeOptionalNumber(edits.raw_quantity);
    if (edits.raw_taxable_amount !== undefined) edits.raw_taxable_amount = normalizeOptionalNumber(edits.raw_taxable_amount);
    if (edits.raw_net_amount !== undefined) edits.raw_net_amount = normalizeOptionalNumber(edits.raw_net_amount);
    if (edits.purchase_price !== undefined) edits.purchase_price = normalizeOptionalNumber(edits.purchase_price);
    if (edits.sale_price !== undefined) edits.sale_price = normalizeOptionalNumber(edits.sale_price);
    if (edits.gst_rate !== undefined) edits.gst_rate = normalizeOptionalNumber(edits.gst_rate);

    setSavingRowId(rowId);
    try {
      const res = await apiFetch(`/api/invoices/${invoice.id}/products/${rowId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(edits),
      });

      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Failed to update row');
      }

      const updatedRow: ProductRow = await res.json();
      setRows((prev) => prev.map((r) => (r.id === rowId ? updatedRow : r)));

      // Clean dirty state
      setDirtyRows((prev) => {
        const next = new Set(prev);
        next.delete(rowId);
        return next;
      });
      setEditStates((prev) => {
        const next = { ...prev };
        delete next[rowId];
        return next;
      });

      setBannerMessage({ type: 'success', text: `Row #${updatedRow.line_number} saved successfully.` });
      fetchSummary();
      onInvoiceUpdated();
      return true;
    } catch (err: any) {
      setBannerMessage({ type: 'error', text: err.message || 'Error saving row' });
      throw err;
    } finally {
      setSavingRowId(null);
    }
  };

  // Approve a row
  const handleApproveRow = async (rowId: string) => {
    // If dirty, save first
    if (dirtyRows.has(rowId)) {
      await handleSaveRow(rowId);
    }

    setApprovingRowId(rowId);
    try {
      const res = await apiFetch(`/api/invoices/${invoice.id}/products/${rowId}/approve`, {
        method: 'POST',
      });

      if (!res.ok) {
        const err = await res.json();
        const detail = err.detail;
        const msg = typeof detail === 'string' ? detail : (detail?.message || 'Cannot approve row');
        const blocked = detail?.blocked_fields ? Object.keys(detail.blocked_fields).join(', ') : '';
        throw new Error(`${msg}${blocked ? `: Missing ${blocked}` : ''}`);
      }

      const approvedRow: ProductRow = await res.json();
      setRows((prev) => prev.map((r) => (r.id === rowId ? approvedRow : r)));
      setBannerMessage({ type: 'success', text: `Row #${approvedRow.line_number} approved.` });
      fetchSummary();
      onInvoiceUpdated();
    } catch (err: any) {
      setBannerMessage({ type: 'error', text: err.message });
    } finally {
      setApprovingRowId(null);
    }
  };

  // Reopen an approved row
  const handleReopenRow = async (rowId: string) => {
    try {
      const res = await apiFetch(`/api/invoices/${invoice.id}/products/${rowId}/reopen`, {
        method: 'POST',
      });
      if (res.ok) {
        const reopened: ProductRow = await res.json();
        setRows((prev) => prev.map((r) => (r.id === rowId ? reopened : r)));
        fetchSummary();
        onInvoiceUpdated();
        setBannerMessage({ type: 'success', text: `Row #${reopened.line_number} reopened for editing.` });
      }
    } catch (err) {
      console.error(err);
    }
  };

  // Delete a row
  const handleDeleteRow = async (rowId: string, lineNum: number) => {
    if (!window.confirm(`Are you sure you want to remove item #${lineNum}?`)) return;

    try {
      const res = await apiFetch(`/api/invoices/${invoice.id}/products/${rowId}`, {
        method: 'DELETE',
      });
      if (res.ok) {
        setRows((prev) => prev.filter((r) => r.id !== rowId));
        fetchSummary();
        onInvoiceUpdated();
        setBannerMessage({ type: 'success', text: `Item #${lineNum} removed.` });
      }
    } catch (err) {
      console.error(err);
    }
  };

  // Add Manual Row
  const handleAddManualRow = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const payload = {
        product_name: newRowData.product_name,
        hsn_sac: newRowData.hsn_sac || null,
        raw_quantity: newRowData.raw_quantity ? parseFloat(newRowData.raw_quantity) : null,
        unit: newRowData.unit || 'PCS',
        raw_taxable_amount: newRowData.raw_taxable_amount ? parseFloat(newRowData.raw_taxable_amount) : null,
        purchase_price: newRowData.purchase_price ? parseFloat(newRowData.purchase_price) : null,
        gst_rate: newRowData.gst_rate.trim() ? parseFloat(newRowData.gst_rate) : null,
        brand: newRowData.brand || null,
        group_name: newRowData.group_name || null,
        sale_price: newRowData.sale_price ? parseFloat(newRowData.sale_price) : null,
        page_number: newRowData.page_number,
      };

      const res = await apiFetch(`/api/invoices/${invoice.id}/products`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Failed to add item');
      }

      const created: ProductRow = await res.json();
      setRows((prev) => [...prev, created]);
      setIsAddModalOpen(false);
      setNewRowData({
        product_name: '',
        hsn_sac: '',
        raw_quantity: '',
        unit: 'PCS',
        raw_taxable_amount: '',
        purchase_price: '',
        gst_rate: '',
        brand: '',
        group_name: '',
        sale_price: '',
        page_number: currentPage,
      });
      fetchSummary();
      onInvoiceUpdated();
      setBannerMessage({ type: 'success', text: `Manual item #${created.line_number} added.` });
    } catch (err: any) {
      alert(err.message);
    }
  };

  // Bulk Apply Brand & Group
  const handleBulkApply = async () => {
    if (!bulkBrand && !bulkGroup) return;

    try {
      for (const row of rows) {
        const updates: ProductRowUpdate = {};
        if (bulkBrand) updates.brand = bulkBrand;
        if (bulkGroup) updates.group_name = bulkGroup;

        await apiFetch(`/api/invoices/${invoice.id}/products/${row.id}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(updates),
        });
      }

      setIsBulkModalOpen(false);
      setBulkBrand('');
      setBulkGroup('');
      await fetchRows();
      await fetchSummary();
      onInvoiceUpdated();
      setBannerMessage({ type: 'success', text: 'Brand/Group applied across all rows.' });
    } catch (err) {
      console.error('Bulk apply failed:', err);
    }
  };

  // Mark invoice reviewed
  const handleMarkInvoiceReviewed = async () => {
    try {
      const res = await apiFetch(`/api/invoices/${invoice.id}/mark-reviewed`, { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        setBannerMessage({
          type: 'success',
          text: `Invoice status updated to '${data.processing_status}'. (${data.approved_rows}/${data.total_rows} approved)`,
        });
        onInvoiceUpdated();
      }
    } catch (err) {
      console.error(err);
    }
  };

  // Color helper for validation status
  const getFieldIndicator = (val: any, isMandatoryManual = false) => {
    if (val === null || val === undefined || val === '') {
      return isMandatoryManual
        ? 'border-amber-300 bg-amber-50 text-amber-900 focus:border-amber-500' // YELLOW for required manual
        : 'border-red-300 bg-red-50 text-red-900 focus:border-red-500'; // RED for missing mandatory extracted
    }
    return 'border-emerald-300 bg-emerald-50/30 text-slate-900 focus:border-emerald-500'; // GREEN
  };

  const getGstIndicator = (val: string | number | null | undefined) => {
    if (val === null || val === undefined || val === '') {
      return 'border-red-300 bg-red-50 text-red-900 focus:border-red-500';
    }
    const rate = Number(val);
    return [0, 5, 12, 18, 28].includes(rate)
      ? 'border-emerald-300 bg-emerald-50/30 text-slate-900 focus:border-emerald-500'
      : 'border-red-300 bg-red-50 text-red-900 focus:border-red-500';
  };

  return (
    <div className="flex flex-col h-[calc(100vh-64px)] bg-slate-100 overflow-hidden">
      {/* Top Navigation & Status Bar */}
      <header className="bg-white border-b border-slate-200 px-6 py-3 shrink-0 flex items-center justify-between shadow-xs z-10">
        <div className="flex items-center space-x-4">
          <button
            onClick={onBack}
            className="inline-flex items-center text-sm font-medium text-slate-600 hover:text-slate-900 bg-slate-50 hover:bg-slate-100 px-3 py-1.5 rounded-lg border border-slate-200 transition"
          >
            <ArrowLeft className="w-4 h-4 mr-1.5" />
            Back to Queue
          </button>

          <div className="h-5 w-px bg-slate-200" />

          <div>
            <div className="flex items-center space-x-2">
              <h2 className="text-base font-bold text-slate-900">
                {invoice.supplier_name || invoice.filename}
              </h2>
              {invoice.invoice_number && (
                <span className="text-xs px-2 py-0.5 font-semibold bg-slate-100 text-slate-700 rounded-md border border-slate-200">
                  Inv: {invoice.invoice_number}
                </span>
              )}
              {invoice.invoice_date && (
                <span className="text-xs text-slate-500">Date: {invoice.invoice_date}</span>
              )}
            </div>
            <p className="text-xs text-slate-500">
              GSTIN: {invoice.supplier_gstin || '—'} • Total Items: {rows.length} • Multipage PDF ({invoice.page_count} pages)
            </p>
          </div>
        </div>

        {/* Review Summary Counters & Action Button */}
        <div className="flex items-center space-x-4">
          {summary && (
            <div className="flex items-center space-x-2 text-xs">
              <span className="px-2.5 py-1 rounded-md bg-emerald-50 text-emerald-700 border border-emerald-200 font-semibold flex items-center">
                <CheckCircle2 className="w-3.5 h-3.5 mr-1" />
                Approved: {summary.approved_rows}/{summary.total_rows}
              </span>

              {summary.missing_mandatory > 0 && (
                <span className="px-2.5 py-1 rounded-md bg-amber-50 text-amber-700 border border-amber-200 font-semibold flex items-center">
                  <AlertTriangle className="w-3.5 h-3.5 mr-1" />
                  Pending Details: {summary.missing_mandatory}
                </span>
              )}
            </div>
          )}

          <div className="flex items-center space-x-2">
            <button
              onClick={() => setIsBulkModalOpen(true)}
              className="inline-flex items-center px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition shadow-2xs"
              title="Apply same Brand & Group to all items in this invoice"
            >
              <Sparkles className="w-3.5 h-3.5 mr-1 text-indigo-600" />
              Bulk Brand/Group
            </button>

            <button
              onClick={handleMarkInvoiceReviewed}
              className={`inline-flex items-center px-3.5 py-1.5 text-xs font-semibold rounded-lg shadow-xs transition ${summary?.all_approved
                ? 'bg-emerald-600 hover:bg-emerald-700 text-white'
                : 'bg-indigo-600 hover:bg-indigo-700 text-white'
                }`}
            >
              <Check className="w-3.5 h-3.5 mr-1.5" />
              {summary?.all_approved ? 'Mark Verified' : 'Mark Reviewed'}
            </button>
          </div>
        </div>
      </header>

      {/* Review Guidance Banner */}
      <div className="bg-blue-50/70 border-b border-blue-100 px-6 py-2 flex items-center justify-between text-xs text-blue-900 shrink-0">
        <div className="flex items-center space-x-2">
          <Info className="w-4 h-4 text-blue-600 shrink-0" />
          <span>Please review the extracted product information and complete any missing details before approving the items.</span>
        </div>
      </div>

      {/* Banner Message */}
      {bannerMessage && (
        <div
          className={`px-6 py-2 text-xs flex items-center justify-between border-b ${bannerMessage.type === 'success'
            ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
            : 'bg-rose-50 border-rose-200 text-rose-800'
            }`}
        >
          <span>{bannerMessage.text}</span>
          <button
            onClick={() => setBannerMessage(null)}
            className="text-slate-400 hover:text-slate-600"
          >
            <XCircle className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Workspace Split View (Left: PDF, Right: Editable Table) */}
      <div className="flex-1 flex overflow-hidden">
        {/* ======================================================== */}
        {/* LEFT PANEL: Original PDF Preview with Page Nav & Zoom     */}
        {/* ======================================================== */}
        <div className="w-1/2 flex flex-col border-r border-slate-300 bg-slate-200 shrink-0">
          {/* PDF Toolbar */}
          <div className="bg-slate-800 text-white px-4 py-2 flex items-center justify-between shrink-0">
            <div className="flex items-center space-x-2 text-xs">
              <span className="font-semibold text-slate-300">Original Invoice</span>
              <span className="text-slate-400">•</span>
              <span className="bg-slate-700 px-2 py-0.5 rounded text-slate-200">
                Page {currentPage} of {totalPages}
              </span>
            </div>

            <div className="flex items-center space-x-2">
              <button
                onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                disabled={currentPage <= 1}
                className="p-1 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-40 text-white transition"
                title="Previous Page"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                disabled={currentPage >= totalPages}
                className="p-1 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-40 text-white transition"
                title="Next Page"
              >
                <ChevronRight className="w-4 h-4" />
              </button>

              <div className="h-4 w-px bg-slate-600 mx-1" />

              <button
                type="button"
                onClick={async () => {
                  try {
                    await openAuthenticatedPdfInNewTab(`/api/invoices/${invoice.id}/file`);
                  } catch (err: unknown) {
                    setBannerMessage({
                      type: 'error',
                      text: err instanceof Error ? err.message : 'Failed to open invoice PDF.',
                    });
                  }
                }}
                className="inline-flex items-center px-2 py-1 text-2xs bg-slate-700 hover:bg-slate-600 rounded text-slate-200 transition"
              >
                <ExternalLink className="w-3 h-3 mr-1" />
                Pop Out
              </button>
            </div>
          </div>

          {/* Embedded PDF iframe via authenticated Blob URL */}
          <div className="flex-1 bg-slate-900 relative flex items-center justify-center">
            {pdfLoading ? (
              <div className="flex flex-col items-center space-y-2 text-slate-300 text-xs">
                <div className="w-6 h-6 border-2 border-indigo-400 border-t-transparent rounded-full animate-spin" />
                <span>Loading authenticated PDF preview...</span>
              </div>
            ) : pdfError || !pdfBlobUrl ? (
              <div className="p-6 text-center text-xs text-rose-300 max-w-xs space-y-2">
                <p className="font-semibold">Unable to display PDF preview</p>
                <p>{pdfError || 'PDF stream unavailable.'}</p>
              </div>
            ) : (
              <iframe
                key={`pdf-frame-${currentPage}`}
                src={`${pdfBlobUrl}#page=${currentPage}&toolbar=0&navpanes=0`}
                className="w-full h-full border-0"
                title="Original Supplier PDF"
              />
            )}
          </div>
        </div>

        {/* ======================================================== */}
        {/* RIGHT PANEL: Extracted Items Table with Validation & Edits */}
        {/* ======================================================== */}
        <div className="w-1/2 flex flex-col bg-white overflow-hidden">
          {/* Right Header & Legend */}
          <div className="p-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between shrink-0">
            <div className="flex items-center space-x-3 text-2xs">
              <span className="font-semibold text-slate-600 uppercase tracking-wider">Field Legend:</span>
              <span className="inline-flex items-center text-emerald-700">
                <span className="w-2 h-2 rounded-full bg-emerald-500 mr-1" /> Valid
              </span>
              <span className="inline-flex items-center text-amber-700">
                <span className="w-2 h-2 rounded-full bg-amber-500 mr-1" /> Needs Entry
              </span>
              <span className="inline-flex items-center text-rose-700">
                <span className="w-2 h-2 rounded-full bg-rose-500 mr-1" /> Missing Required
              </span>
            </div>

            <div className="flex items-center space-x-2">
              <button
                onClick={() => handleOpenExpandedEditor()}
                className="inline-flex items-center px-3 py-1.5 text-xs font-semibold bg-indigo-600 hover:bg-indigo-700 text-white rounded-md shadow-2xs transition"
                title="Open expanded editing workspace with comfortable large inputs"
              >
                <Maximize2 className="w-3.5 h-3.5 mr-1.5" />
                Expand Editor
              </button>

              <button
                onClick={() => setIsAddModalOpen(true)}
                className="inline-flex items-center px-2.5 py-1 text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white rounded-md shadow-2xs transition"
              >
                <Plus className="w-3.5 h-3.5 mr-1" />
                Add Item
              </button>
            </div>
          </div>

          {/* Table Container */}
          <div className="flex-1 overflow-auto">
            {loading ? (
              <div className="flex items-center justify-center h-64 text-slate-400 text-sm">
                Loading extracted items...
              </div>
            ) : rows.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-64 text-slate-400 text-sm">
                <FileText className="w-10 h-10 text-slate-300 mb-2" />
                <p>No items found.</p>
                <p className="text-xs text-slate-400">Extract invoice data or add manual items.</p>
              </div>
            ) : (
              <table className="w-full border-collapse text-xs text-left">
                <thead className="bg-slate-100 sticky top-0 z-10 border-b border-slate-300 text-slate-600 font-semibold shadow-2xs">
                  <tr>
                    <th className="py-2 px-2 w-12 text-center">#</th>
                    <th className="py-2 px-2 w-20">Type*</th>
                    <th className="py-2 px-2 min-w-[180px]">Product Description*</th>
                    <th className="py-2 px-2 w-20">HSN/SAC</th>
                    <th className="py-2 px-2 w-16">Qty*</th>
                    <th className="py-2 px-2 w-16">Unit</th>
                    <th className="py-2 px-2 w-24">Taxable / Net</th>
                    <th className="py-2 px-2 w-28" title="GST-inclusive unit purchase price">Purchase Price*</th>
                    <th className="py-2 px-2 w-16">GST %*</th>
                    <th className="py-2 px-2 w-24 text-indigo-700 font-bold" title="Enter the product brand">Brand*</th>
                    <th className="py-2 px-2 w-24 text-indigo-700 font-bold" title="Assign the appropriate product category">Group*</th>
                    <th className="py-2 px-2 w-28 text-indigo-700 font-bold" title="Auto-calculated at 20% markup over GST-inclusive Purchase Price (editable)">Sale Price* (+20%)</th>
                    <th className="py-2 px-2 w-28 text-center">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {rows.map((row) => {
                    const isDirty = dirtyRows.has(row.id);
                    const isApproved = row.is_approved;

                    const curType = getRowValue(row, 'type') || 'Product';
                    const curName = getRowValue(row, 'product_name') || '';
                    const curHsn = getRowValue(row, 'hsn_sac') || '';
                    const curQty = getRowValue(row, 'raw_quantity');
                    const curUnit = getRowValue(row, 'unit') || '';
                    const curTaxable = getRowValue(row, 'raw_taxable_amount');
                    const curNet = getRowValue(row, 'raw_net_amount');
                    const curPurchasePrice = getRowValue(row, 'purchase_price');
                    const curGst = getRowValue(row, 'gst_rate');
                    const curBrand = getRowValue(row, 'brand') || '';
                    const curGroup = getRowValue(row, 'group_name') || '';
                    const curSalePrice = getRowValue(row, 'sale_price');
                    const workingPricing = computeWorkingPricing(row, editStates[row.id]);
                    const isNetIncl = workingPricing.gstIncludedInAmount || workingPricing.taxTreatment === 'net_incl_gst';
                    const isPricingUncertain = workingPricing.pricingConfidence === 'uncertain' || workingPricing.taxTreatment === 'ambiguous';
                    const breakdownNote = workingPricing.breakdown?.notes || '';
                    const useNetAsPrimaryInput = isNetIncl && curNet !== null && curNet !== undefined;

                    return (
                      <tr
                        key={row.id}
                        className={`hover:bg-slate-50/80 transition ${isApproved ? 'bg-emerald-50/20' : ''
                          }`}
                      >
                        {/* Line number + Page Jump button */}
                        <td className="py-2 px-2 text-center text-slate-500 font-mono">
                          <button
                            onClick={() => setCurrentPage(row.page_number)}
                            title={`Jump PDF to Page ${row.page_number}`}
                            className="hover:underline font-bold text-indigo-600 block mx-auto text-2xs bg-indigo-50 px-1 py-0.5 rounded"
                          >
                            P{row.page_number} : #{row.line_number}
                          </button>
                        </td>

                        {/* Type (Col 1/A: Product / Service) */}
                        <td className="py-2 px-2">
                          <select
                            value={curType}
                            disabled={isApproved}
                            onChange={(e) => handleFieldChange(row.id, 'type', e.target.value)}
                            className="w-full px-1.5 py-1 rounded text-xs border border-slate-300 bg-white"
                          >
                            <option value="Product">Product</option>
                            <option value="Service">Service</option>
                          </select>
                        </td>

                        {/* Product Name */}
                        <td className="py-2 px-2">
                          <input
                            type="text"
                            value={curName}
                            disabled={isApproved}
                            onChange={(e) => handleFieldChange(row.id, 'product_name', e.target.value)}
                            className={`w-full px-2 py-1 rounded text-xs border ${getFieldIndicator(curName)}`}
                            placeholder="Product Name"
                          />
                        </td>

                        {/* HSN/SAC */}
                        <td className="py-2 px-2">
                          <input
                            type="text"
                            value={curHsn}
                            disabled={isApproved}
                            onChange={(e) => handleFieldChange(row.id, 'hsn_sac', e.target.value)}
                            className={`w-full px-2 py-1 rounded text-xs border font-mono ${getFieldIndicator(curHsn)}`}
                            placeholder="HSN"
                          />
                        </td>

                        {/* Quantity */}
                        <td className="py-2 px-2">
                          <input
                            type="text"
                            inputMode="decimal"
                            value={curQty !== null && curQty !== undefined ? curQty : ''}
                            disabled={isApproved}
                            onChange={(e) => {
                              if (isDecimalInput(e.target.value)) {
                                handleFieldChange(row.id, 'raw_quantity', e.target.value);
                              }
                            }}
                            className={`w-full px-2 py-1 rounded text-xs border text-right font-mono ${getFieldIndicator(curQty)}`}
                          />
                        </td>

                        {/* Unit */}
                        <td className="py-2 px-2">
                          <input
                            type="text"
                            value={curUnit}
                            disabled={isApproved}
                            onChange={(e) => handleFieldChange(row.id, 'unit', e.target.value)}
                            className={`w-full px-2 py-1 rounded text-xs border uppercase ${getFieldIndicator(curUnit)}`}
                            placeholder="Unit"
                          />
                        </td>

                        {/* Taxable / Net Amount */}
                        <td className="py-2 px-2">
                          <div className="space-y-0.5">
                            <input
                              type="number"
                              step="any"
                              value={
                                useNetAsPrimaryInput
                                  ? curNet
                                  : (curTaxable !== null && curTaxable !== undefined ? curTaxable : (curNet !== null && curNet !== undefined ? curNet : ''))
                              }
                              disabled={isApproved}
                              onChange={(e) =>
                                handleFieldChange(
                                  row.id,
                                  useNetAsPrimaryInput || (isNetIncl && curNet !== null && curNet !== undefined && (curTaxable === null || curTaxable === undefined))
                                    ? 'raw_net_amount'
                                    : 'raw_taxable_amount',
                                  e.target.value ? parseFloat(e.target.value) : null
                                )
                              }
                              className={`w-full px-2 py-1 rounded text-xs border text-right font-mono ${getFieldIndicator(useNetAsPrimaryInput ? curNet : (curTaxable ?? curNet))}`}
                              title={isNetIncl && curNet ? `Net (Incl. GST): ₹${curNet}${curTaxable ? ` | Taxable: ₹${curTaxable}` : ''}` : 'Taxable line amount before GST'}
                            />
                            {isNetIncl && curNet ? (
                              <div className="text-[9px] text-teal-700 font-semibold text-right truncate" title={`GST-inclusive Net Amount: ₹${curNet}`}>
                                Net incl GST: ₹{curNet}
                              </div>
                            ) : null}
                          </div>
                        </td>

                        {/* Purchase Price (GST-inclusive unit cost) */}
                        <td className="py-2 px-2">
                          <div className="space-y-0.5">
                            <input
                              type="number"
                              step="any"
                              value={curPurchasePrice !== null && curPurchasePrice !== undefined ? curPurchasePrice : ''}
                              disabled={isApproved}
                              onChange={(e) => handleFieldChange(row.id, 'purchase_price', e.target.value ? parseFloat(e.target.value) : null)}
                              title={breakdownNote || 'GST-inclusive unit Purchase Price'}
                              className={`w-full px-2 py-1 rounded text-xs border text-right font-mono font-semibold ${isPricingUncertain && (curPurchasePrice === null || curPurchasePrice === undefined)
                                  ? 'border-amber-400 bg-amber-50 text-amber-900 focus:border-amber-500'
                                  : getFieldIndicator(curPurchasePrice)
                                }`}
                            />
                            <div className="flex items-center justify-end gap-1 text-[9px]">
                              {workingPricing.purchasePriceSource === 'manual' ? (
                                <span className="px-1 rounded bg-indigo-50 text-indigo-700 font-semibold">Manual</span>
                              ) : isPricingUncertain ? (
                                <span className="px-1 rounded bg-amber-100 text-amber-800 font-semibold" title={breakdownNote}>Verify</span>
                              ) : curPurchasePrice !== null && curPurchasePrice !== undefined ? (
                                <span className="px-1 rounded bg-emerald-50 text-emerald-700 font-medium" title={breakdownNote}>
                                  {isNetIncl ? 'Net÷Qty' : `+${curGst ?? 0}% GST`}
                                </span>
                              ) : null}
                            </div>
                          </div>
                        </td>

                        {/* GST Rate */}
                        <td className="py-2 px-2">
                          <input
                            type="text"
                            inputMode="decimal"
                            value={curGst !== null && curGst !== undefined ? curGst : ''}
                            disabled={isApproved}
                            onChange={(e) => {
                              if (isDecimalInput(e.target.value)) {
                                handleFieldChange(row.id, 'gst_rate', e.target.value);
                              }
                            }}
                            className={`w-full px-2 py-1 rounded text-xs border text-right font-mono ${getGstIndicator(curGst)}`}
                            placeholder="GST %"
                          />
                        </td>

                        {/* Brand (Manual Entry) */}
                        <td className="py-2 px-2">
                          <input
                            type="text"
                            value={curBrand}
                            disabled={isApproved}
                            onChange={(e) => handleFieldChange(row.id, 'brand', e.target.value)}
                            className={`w-full px-2 py-1 rounded text-xs border font-medium ${getFieldIndicator(curBrand, true)}`}
                            placeholder="Brand*"
                            title="Enter the product brand"
                          />
                        </td>

                        {/* Group (Manual Entry) */}
                        <td className="py-2 px-2">
                          <input
                            type="text"
                            value={curGroup}
                            disabled={isApproved}
                            onChange={(e) => handleFieldChange(row.id, 'group_name', e.target.value)}
                            className={`w-full px-2 py-1 rounded text-xs border font-medium ${getFieldIndicator(curGroup, true)}`}
                            placeholder="Group*"
                            title="Assign the appropriate product category"
                          />
                        </td>

                        {/* Sale Price (Auto +20% or Manual Override) */}
                        <td className="py-2 px-2">
                          <div className="space-y-0.5">
                            <input
                              type="text"
                              inputMode="decimal"
                              value={curSalePrice !== null && curSalePrice !== undefined ? curSalePrice : ''}
                              disabled={isApproved}
                              onChange={(e) => {
                                if (isDecimalInput(e.target.value)) {
                                  handleFieldChange(row.id, 'sale_price', e.target.value);
                                }
                              }}
                              className={`w-full px-2 py-1 rounded text-xs border text-right font-mono font-medium ${getFieldIndicator(curSalePrice, true)}`}
                              placeholder="Sale ₹*"
                              title="Auto-populated at +20% markup over GST-inclusive Purchase Price (editable)"
                            />
                            <div className="flex items-center justify-end text-[9px]">
                              {workingPricing.salePriceSource === 'manual' ? (
                                <span className="px-1 rounded bg-indigo-50 text-indigo-700 font-semibold">Manual</span>
                              ) : curSalePrice !== null && curSalePrice !== undefined && curSalePrice !== '' ? (
                                <span className="px-1 rounded bg-emerald-50 text-emerald-700 font-medium">Auto +20%</span>
                              ) : null}
                            </div>
                          </div>
                        </td>

                        {/* Actions */}
                        <td className="py-2 px-2 text-center whitespace-nowrap">
                          <div className="flex items-center justify-center space-x-1">
                            <button
                              onClick={() => handleOpenExpandedEditor(row.id)}
                              className="p-1 rounded text-slate-400 hover:text-indigo-600 hover:bg-indigo-50 transition"
                              title="Edit in Expanded Editor"
                            >
                              <Maximize2 className="w-3.5 h-3.5" />
                            </button>

                            {isDirty && (
                              <button
                                onClick={() => handleSaveRow(row.id)}
                                disabled={savingRowId === row.id}
                                className="p-1 rounded bg-indigo-600 hover:bg-indigo-700 text-white transition shadow-2xs"
                                title="Save changes"
                              >
                                <Save className="w-3.5 h-3.5" />
                              </button>
                            )}

                            {!isApproved ? (
                              <button
                                onClick={() => handleApproveRow(row.id)}
                                disabled={approvingRowId === row.id}
                                className="inline-flex items-center px-2 py-1 rounded bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-2xs transition shadow-2xs"
                                title="Approve row for export"
                              >
                                <Check className="w-3 h-3 mr-0.5" />
                                Approve
                              </button>
                            ) : (
                              <button
                                onClick={() => handleReopenRow(row.id)}
                                className="inline-flex items-center px-2 py-1 rounded bg-slate-200 hover:bg-slate-300 text-slate-700 font-semibold text-2xs transition"
                                title="Reopen approved row"
                              >
                                <Undo2 className="w-3 h-3 mr-0.5" />
                                Reopen
                              </button>
                            )}

                            <button
                              onClick={() => handleDeleteRow(row.id, row.line_number)}
                              className="p-1 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition"
                              title="Delete row"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        </div>
      </div>

      {/* ======================================================== */}
      {/* MODAL: Bulk Apply Brand & Group                          */}
      {/* ======================================================== */}
      {isBulkModalOpen && (
        <div className="fixed inset-0 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-md w-full p-6 space-y-4">
            <h3 className="text-base font-bold text-slate-900 flex items-center">
              <Sparkles className="w-5 h-5 text-indigo-600 mr-2" />
              Bulk Apply Brand & Group
            </h3>
            <p className="text-xs text-slate-500">
              Apply the specified Brand and/or Group to all {rows.length} extracted items in this invoice. Existing manual values will be updated.
            </p>

            <div className="space-y-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Brand</label>
                <input
                  type="text"
                  value={bulkBrand}
                  onChange={(e) => setBulkBrand(e.target.value)}
                  className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg focus:ring-2 focus:ring-indigo-500"
                  placeholder="e.g. ASTRAL, SUPREME, JAQUAR"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Group</label>
                <input
                  type="text"
                  value={bulkGroup}
                  onChange={(e) => setBulkGroup(e.target.value)}
                  className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg focus:ring-2 focus:ring-indigo-500"
                  placeholder="e.g. Pipes, Fittings, Hardware"
                />
              </div>
            </div>

            <div className="flex items-center justify-end space-x-2 pt-2 border-t border-slate-100">
              <button
                type="button"
                onClick={() => setIsBulkModalOpen(false)}
                className="px-3 py-1.5 text-xs text-slate-600 hover:text-slate-800"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleBulkApply}
                disabled={!bulkBrand && !bulkGroup}
                className="px-4 py-1.5 text-xs font-semibold bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg disabled:opacity-50 transition"
              >
                Apply to All Items
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ======================================================== */}
      {/* MODAL: Add Manual Item                                   */}
      {/* ======================================================== */}
      {isAddModalOpen && (
        <div className="fixed inset-0 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-lg w-full p-6 space-y-4">
            <h3 className="text-base font-bold text-slate-900 flex items-center">
              <Plus className="w-5 h-5 text-emerald-600 mr-2" />
              Add Manual Line Item
            </h3>
            <p className="text-xs text-slate-500">
              Add a product row that requires manual entry.
            </p>

            <form onSubmit={handleAddManualRow} className="space-y-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Product Name / Description*
                </label>
                <input
                  type="text"
                  required
                  value={newRowData.product_name}
                  onChange={(e) => setNewRowData({ ...newRowData, product_name: e.target.value })}
                  className="w-full px-3 py-1.5 text-xs border border-slate-300 rounded-lg"
                  placeholder="e.g. Brass Ball Valve 1/2 inch"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">HSN/SAC</label>
                  <input
                    type="text"
                    value={newRowData.hsn_sac}
                    onChange={(e) => setNewRowData({ ...newRowData, hsn_sac: e.target.value })}
                    className="w-full px-3 py-1.5 text-xs border border-slate-300 rounded-lg"
                    placeholder="e.g. 84818090"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Unit</label>
                  <input
                    type="text"
                    value={newRowData.unit}
                    onChange={(e) => setNewRowData({ ...newRowData, unit: e.target.value })}
                    className="w-full px-3 py-1.5 text-xs border border-slate-300 rounded-lg uppercase"
                    placeholder="e.g. PCS, NOS, BOX"
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Quantity</label>
                  <input
                    type="text"
                    inputMode="decimal"
                    value={newRowData.raw_quantity}
                    onChange={(e) => {
                      if (isDecimalInput(e.target.value)) {
                        setNewRowData({ ...newRowData, raw_quantity: e.target.value });
                      }
                    }}
                    className="w-full px-3 py-1.5 text-xs border border-slate-300 rounded-lg"
                    placeholder="10"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Taxable Amt</label>
                  <input
                    type="number"
                    step="any"
                    value={newRowData.raw_taxable_amount}
                    onChange={(e) => setNewRowData({ ...newRowData, raw_taxable_amount: e.target.value })}
                    className="w-full px-3 py-1.5 text-xs border border-slate-300 rounded-lg"
                    placeholder="1000.00"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">GST Rate %</label>
                  <input
                    type="text"
                    inputMode="decimal"
                    value={newRowData.gst_rate}
                    onChange={(e) => {
                      if (isDecimalInput(e.target.value)) {
                        setNewRowData({ ...newRowData, gst_rate: e.target.value });
                      }
                    }}
                    className={`w-full px-3 py-1.5 text-xs border rounded-lg ${getGstIndicator(newRowData.gst_rate)}`}
                    placeholder="GST %"
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3 pt-1 border-t border-slate-100">
                <div>
                  <label className="block text-xs font-semibold text-indigo-700 mb-1" title="Enter the product brand">
                    Brand*
                  </label>
                  <input
                    type="text"
                    value={newRowData.brand}
                    onChange={(e) => setNewRowData({ ...newRowData, brand: e.target.value })}
                    className="w-full px-3 py-1.5 text-xs border border-indigo-200 bg-indigo-50/20 rounded-lg"
                    placeholder="Enter brand"
                    title="Enter the product brand"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-indigo-700 mb-1" title="Assign the appropriate product category">
                    Group*
                  </label>
                  <input
                    type="text"
                    value={newRowData.group_name}
                    onChange={(e) => setNewRowData({ ...newRowData, group_name: e.target.value })}
                    className="w-full px-3 py-1.5 text-xs border border-indigo-200 bg-indigo-50/20 rounded-lg"
                    placeholder="Enter category"
                    title="Assign the appropriate product category"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-indigo-700 mb-1" title="Enter the intended selling price">
                    Sale Price*
                  </label>
                  <input
                    type="text"
                    inputMode="decimal"
                    value={newRowData.sale_price}
                    onChange={(e) => {
                      if (isDecimalInput(e.target.value)) {
                        setNewRowData({ ...newRowData, sale_price: e.target.value });
                      }
                    }}
                    className="w-full px-3 py-1.5 text-xs border border-indigo-200 bg-indigo-50/20 rounded-lg"
                    placeholder="₹ Selling price"
                    title="Enter the intended selling price"
                  />
                </div>
              </div>

              <div className="flex items-center justify-end space-x-2 pt-3 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setIsAddModalOpen(false)}
                  className="px-3 py-1.5 text-xs text-slate-600 hover:text-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-1.5 text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg shadow-xs transition"
                >
                  Add Row
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Expanded Product Details Editing Workspace Modal */}
      {isExpandedEditorOpen && (
        <ExpandedProductEditor
          isOpen={isExpandedEditorOpen}
          onClose={() => setIsExpandedEditorOpen(false)}
          invoice={invoice}
          rows={rows}
          initialRowIndex={expandedRowIndex}
          editStates={editStates}
          dirtyRows={dirtyRows}
          onFieldChange={handleFieldChange}
          onSaveRow={handleSaveRow}
          onApproveRow={handleApproveRow}
          onReopenRow={handleReopenRow}
          onDiscardRowEdits={handleDiscardRowEdits}
        />
      )}
    </div>
  );
}
