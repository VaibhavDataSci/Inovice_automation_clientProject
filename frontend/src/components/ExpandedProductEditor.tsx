import { useState, useEffect, useCallback } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Save,
  Undo2,
  Check,
  CheckCircle2,
  AlertTriangle,
  FileText,
  ExternalLink,
  Layers,
  Tag,
  DollarSign,
  Info,
  X,
  Eye,
  EyeOff,
  Maximize2,
  Sparkles,
} from 'lucide-react';
import { Invoice, ProductRow, ProductRowUpdate } from '../types';
import { computeWorkingPricing } from '../utils/pricing';
import { fetchAuthenticatedBlobUrl, openAuthenticatedPdfInNewTab } from '../utils/api';

interface ExpandedProductEditorProps {
  isOpen: boolean;
  onClose: () => void;
  invoice: Invoice;
  rows: ProductRow[];
  initialRowIndex?: number;
  editStates: Record<string, ProductRowUpdate>;
  dirtyRows: Set<string>;
  onFieldChange: (rowId: string, field: keyof ProductRowUpdate, value: any) => void;
  onSaveRow: (rowId: string) => Promise<boolean | void>;
  onApproveRow: (rowId: string) => Promise<void>;
  onReopenRow: (rowId: string) => Promise<void>;
  onDiscardRowEdits: (rowId: string) => void;
}

export default function ExpandedProductEditor({
  isOpen,
  onClose,
  invoice,
  rows,
  initialRowIndex = 0,
  editStates,
  dirtyRows,
  onFieldChange,
  onSaveRow,
  onApproveRow,
  onReopenRow,
  onDiscardRowEdits,
}: ExpandedProductEditorProps) {
  // Navigation State
  const [currentIndex, setCurrentIndex] = useState<number>(initialRowIndex);

  // PDF Preview State
  const [showInvoice, setShowInvoice] = useState<boolean>(true);
  const [pdfPage, setPdfPage] = useState<number>(1);
  const totalInvoicePages = invoice.page_count || 1;
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);
  const [pdfLoading, setPdfLoading] = useState<boolean>(false);
  const [pdfError, setPdfError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen || !showInvoice) {
      return;
    }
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
  }, [isOpen, showInvoice, invoice.id]);

  // Unsaved changes dialog state
  const [pendingTargetIndex, setPendingTargetIndex] = useState<number | null>(null);
  const [isPendingClose, setIsPendingClose] = useState<boolean>(false);
  const [showUnsavedPrompt, setShowUnsavedPrompt] = useState<boolean>(false);

  // Local feedback message
  const [statusMessage, setStatusMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const [isSaving, setIsSaving] = useState<boolean>(false);
  const [isApproving, setIsApproving] = useState<boolean>(false);

  // Reset or initialize index when modal opens or initialRowIndex changes
  useEffect(() => {
    if (isOpen) {
      const validIndex = Math.max(0, Math.min(initialRowIndex, rows.length - 1));
      setCurrentIndex(validIndex);
      setStatusMessage(null);
      setShowUnsavedPrompt(false);
      setPendingTargetIndex(null);
      setIsPendingClose(false);
    }
  }, [isOpen, initialRowIndex, rows.length]);

  // Current row being edited
  const currentRow: ProductRow | undefined = rows[currentIndex];

  // Auto-sync PDF page to the current product's source page
  useEffect(() => {
    if (currentRow && currentRow.page_number) {
      setPdfPage(currentRow.page_number);
    }
  }, [currentRow?.id, currentRow?.page_number]);

  // Helper to get effective value for current row (edited value, live preview, or original)
  const getFieldValue = useCallback(
    (field: keyof ProductRowUpdate) => {
      if (!currentRow) return '';
      const rowEdits = editStates[currentRow.id];
      if (rowEdits && rowEdits[field] !== undefined) {
        return rowEdits[field];
      }
      if (field === 'purchase_price') {
        return computeWorkingPricing(currentRow, rowEdits).purchasePrice ?? '';
      }
      if (field === 'sale_price') {
        return computeWorkingPricing(currentRow, rowEdits).salePrice ?? '';
      }
      return (currentRow as any)[field] ?? '';
    },
    [currentRow, editStates]
  );

  // Check if a specific field on the current row is dirty/modified
  const isFieldDirty = useCallback(
    (field: keyof ProductRowUpdate) => {
      if (!currentRow) return false;
      const rowEdits = editStates[currentRow.id];
      return rowEdits !== undefined && rowEdits[field] !== undefined;
    },
    [currentRow, editStates]
  );

  const isCurrentRowDirty = currentRow ? dirtyRows.has(currentRow.id) : false;

  // Safe navigation handler that checks for unsaved changes
  const requestNavigate = (targetIndex: number) => {
    if (targetIndex < 0 || targetIndex >= rows.length || targetIndex === currentIndex) {
      return;
    }

    if (isCurrentRowDirty) {
      setPendingTargetIndex(targetIndex);
      setIsPendingClose(false);
      setShowUnsavedPrompt(true);
    } else {
      setCurrentIndex(targetIndex);
      setStatusMessage(null);
    }
  };

  // Safe close handler that checks for unsaved changes
  const requestClose = () => {
    if (isCurrentRowDirty) {
      setIsPendingClose(true);
      setPendingTargetIndex(null);
      setShowUnsavedPrompt(true);
    } else {
      onClose();
    }
  };

  // Dialog actions for unsaved changes
  const handlePromptSaveAndContinue = async () => {
    if (!currentRow) return;
    setIsSaving(true);
    try {
      await onSaveRow(currentRow.id);
      setShowUnsavedPrompt(false);
      if (isPendingClose) {
        onClose();
      } else if (pendingTargetIndex !== null) {
        setCurrentIndex(pendingTargetIndex);
      }
    } catch {
      // onSaveRow handles error
    } finally {
      setIsSaving(false);
      setPendingTargetIndex(null);
      setIsPendingClose(false);
    }
  };

  const handlePromptDiscardAndContinue = () => {
    if (currentRow) {
      onDiscardRowEdits(currentRow.id);
    }
    setShowUnsavedPrompt(false);
    if (isPendingClose) {
      onClose();
    } else if (pendingTargetIndex !== null) {
      setCurrentIndex(pendingTargetIndex);
    }
    setPendingTargetIndex(null);
    setIsPendingClose(false);
  };

  const handlePromptCancel = () => {
    setShowUnsavedPrompt(false);
    setPendingTargetIndex(null);
    setIsPendingClose(false);
  };

  // Direct Save handler
  const handleSaveCurrent = async () => {
    if (!currentRow) return;
    setIsSaving(true);
    try {
      await onSaveRow(currentRow.id);
      setStatusMessage({ type: 'success', text: `Product #${currentRow.line_number} saved successfully.` });
      setTimeout(() => setStatusMessage(null), 4000);
    } catch (err: any) {
      setStatusMessage({ type: 'error', text: err?.message || 'Failed to save product details.' });
    } finally {
      setIsSaving(false);
    }
  };

  // Direct Approve handler
  const handleApproveCurrent = async () => {
    if (!currentRow) return;
    setIsApproving(true);
    try {
      await onApproveRow(currentRow.id);
      setStatusMessage({ type: 'success', text: `Product #${currentRow.line_number} approved for export.` });
      setTimeout(() => setStatusMessage(null), 4000);
    } catch (err: any) {
      setStatusMessage({ type: 'error', text: err?.message || 'Cannot approve product.' });
    } finally {
      setIsApproving(false);
    }
  };

  // Direct Reopen handler
  const handleReopenCurrent = async () => {
    if (!currentRow) return;
    try {
      await onReopenRow(currentRow.id);
      setStatusMessage({ type: 'success', text: `Product #${currentRow.line_number} reopened for editing.` });
      setTimeout(() => setStatusMessage(null), 4000);
    } catch (err: any) {
      setStatusMessage({ type: 'error', text: err?.message || 'Failed to reopen product.' });
    }
  };

  // Keyboard shortcut listener (Escape to close, Ctrl/Cmd+S to save)
  useEffect(() => {
    if (!isOpen) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        requestClose();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        if (isCurrentRowDirty) {
          handleSaveCurrent();
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, isCurrentRowDirty, currentRow]);

  if (!isOpen || !currentRow) return null;

  // Validation state checks for current product
  const typeVal = getFieldValue('type') || 'Product';
  const nameVal = String(getFieldValue('product_name') || '');
  const hsnVal = String(getFieldValue('hsn_sac') || '');
  const qtyVal = getFieldValue('raw_quantity');
  const unitVal = String(getFieldValue('unit') || '');
  const taxableVal = getFieldValue('raw_taxable_amount');
  const netAmountVal = getFieldValue('raw_net_amount');
  const purchasePriceVal = getFieldValue('purchase_price');
  const gstRateVal = getFieldValue('gst_rate');
  const brandVal = String(getFieldValue('brand') || '');
  const groupVal = String(getFieldValue('group_name') || '');
  const salePriceVal = getFieldValue('sale_price');
  const workingPricing = computeWorkingPricing(currentRow, editStates[currentRow.id]);
  const isNetIncl = workingPricing.gstIncludedInAmount || workingPricing.taxTreatment === 'net_incl_gst';
  const useNetAsPrimaryInput =
    isNetIncl && netAmountVal !== null && netAmountVal !== undefined && netAmountVal !== '';

  const isNameMissing = !nameVal.trim();
  const isBrandMissing = !brandVal.trim();
  const isGroupMissing = !groupVal.trim();
  const isSalePriceMissing = salePriceVal === null || salePriceVal === undefined || salePriceVal === '';
  const isPurchasePriceMissing = purchasePriceVal === null || purchasePriceVal === undefined || purchasePriceVal === '';
  const isGstMissing = gstRateVal === null || gstRateVal === undefined || gstRateVal === '';

  const missingMandatoryCount = [
    isNameMissing,
    isBrandMissing,
    isGroupMissing,
    isSalePriceMissing,
    isPurchasePriceMissing,
    isGstMissing,
  ].filter(Boolean).length;

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/80 backdrop-blur-xs flex flex-col p-2 sm:p-4 overflow-hidden animate-in fade-in duration-150">
      <div className="bg-slate-100 rounded-2xl shadow-2xl border border-slate-300 w-full h-full max-w-[1720px] mx-auto flex flex-col overflow-hidden">
        {/* =================================================================== */}
        {/* TOP TOOLBAR: Title, Product Navigation, View Controls & Close       */}
        {/* =================================================================== */}
        <header className="bg-white border-b border-slate-200 px-5 py-3 shrink-0 flex items-center justify-between gap-3 shadow-xs">
          {/* Left: Branding & Invoice Context */}
          <div className="flex items-center space-x-3 min-w-0">
            <div className="bg-indigo-600 p-2 rounded-xl text-white shadow-xs shrink-0">
              <Maximize2 className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center space-x-2">
                <h1 className="text-base font-bold text-slate-900 tracking-tight truncate">
                  Expanded Product Editor
                </h1>
                <span className="text-xs px-2 py-0.5 rounded-full font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200 shrink-0">
                  Detailed Form Mode
                </span>
              </div>
              <p className="text-xs text-slate-500 truncate">
                {invoice.supplier_name || invoice.filename}
                {invoice.invoice_number ? ` • Inv #${invoice.invoice_number}` : ''}
                {invoice.invoice_date ? ` • ${invoice.invoice_date}` : ''}
              </p>
            </div>
          </div>

          {/* Center: Product Navigation (Previous, "Product X of Y", Next, Jump selector) */}
          <div className="flex items-center space-x-2 bg-slate-50 border border-slate-200 px-3 py-1.5 rounded-xl shrink-0">
            <button
              onClick={() => requestNavigate(currentIndex - 1)}
              disabled={currentIndex <= 0}
              className="inline-flex items-center px-2.5 py-1 text-xs font-semibold rounded-lg bg-white border border-slate-300 text-slate-700 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition shadow-2xs"
              title="Previous Product (shortcut: Left Arrow)"
            >
              <ChevronLeft className="w-4 h-4 mr-1 text-slate-600" />
              Previous Product
            </button>

            <div className="flex items-center space-x-2 px-2">
              <span className="text-xs font-bold text-slate-800 font-mono">
                Product {currentIndex + 1} of {rows.length}
              </span>
              <span className="text-slate-300">•</span>
              {/* Quick Jump Selector */}
              <select
                value={currentIndex}
                onChange={(e) => requestNavigate(Number(e.target.value))}
                className="text-xs font-medium bg-white border border-slate-300 rounded-md px-2 py-1 text-slate-700 outline-none focus:ring-1 focus:ring-indigo-500 max-w-[160px] truncate"
                title="Jump directly to any product in this invoice"
              >
                {rows.map((r, idx) => (
                  <option key={r.id} value={idx}>
                    #{r.line_number} — {r.product_name ? r.product_name.slice(0, 24) : 'Unnamed Item'}{' '}
                    {r.is_approved ? '(✓)' : '(!)'}
                  </option>
                ))}
              </select>
            </div>

            <button
              onClick={() => requestNavigate(currentIndex + 1)}
              disabled={currentIndex >= rows.length - 1}
              className="inline-flex items-center px-2.5 py-1 text-xs font-semibold rounded-lg bg-white border border-slate-300 text-slate-700 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition shadow-2xs"
              title="Next Product (shortcut: Right Arrow)"
            >
              Next Product
              <ChevronRight className="w-4 h-4 ml-1 text-slate-600" />
            </button>
          </div>

          {/* Right: Toggle Invoice View & Close Button */}
          <div className="flex items-center space-x-2 shrink-0">
            <button
              onClick={() => setShowInvoice(!showInvoice)}
              className={`inline-flex items-center px-3 py-1.5 text-xs font-semibold rounded-lg border transition shadow-2xs ${
                showInvoice
                  ? 'bg-slate-100 text-slate-800 border-slate-300 hover:bg-slate-200'
                  : 'bg-white text-indigo-700 border-indigo-300 hover:bg-indigo-50'
              }`}
              title={showInvoice ? 'Collapse invoice preview to expand form' : 'Show original invoice preview'}
            >
              {showInvoice ? (
                <>
                  <EyeOff className="w-3.5 h-3.5 mr-1.5 text-slate-500" />
                  Hide Invoice
                </>
              ) : (
                <>
                  <Eye className="w-3.5 h-3.5 mr-1.5 text-indigo-600" />
                  Show Invoice
                </>
              )}
            </button>

            <button
              type="button"
              onClick={async () => {
                try {
                  await openAuthenticatedPdfInNewTab(`/api/invoices/${invoice.id}/file`);
                } catch (err: unknown) {
                  setStatusMessage({
                    type: 'error',
                    text: err instanceof Error ? err.message : 'Failed to open invoice PDF.',
                  });
                }
              }}
              className="inline-flex items-center px-2.5 py-1.5 text-xs font-semibold bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 rounded-lg transition shadow-2xs"
              title="Open full invoice PDF in a new browser tab"
            >
              <ExternalLink className="w-3.5 h-3.5 mr-1 text-slate-500" />
              Pop Out PDF
            </button>

            <div className="h-5 w-px bg-slate-200" />

            <button
              onClick={requestClose}
              className="inline-flex items-center px-3 py-1.5 text-xs font-bold bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg border border-slate-300 transition"
              title="Close expanded editor (Escape)"
            >
              <X className="w-4 h-4 mr-1 text-slate-500" />
              Close Editor
            </button>
          </div>
        </header>

        {/* Status / Error Toast Banner */}
        {statusMessage && (
          <div
            className={`px-6 py-2 text-xs flex items-center justify-between border-b ${
              statusMessage.type === 'success'
                ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                : 'bg-rose-50 border-rose-200 text-rose-800'
            }`}
          >
            <div className="flex items-center space-x-2">
              {statusMessage.type === 'success' ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              ) : (
                <AlertTriangle className="w-4 h-4 text-rose-600" />
              )}
              <span className="font-medium">{statusMessage.text}</span>
            </div>
            <button onClick={() => setStatusMessage(null)} className="text-slate-400 hover:text-slate-600">
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* =================================================================== */}
        {/* MAIN BODY: Split View (Left: Original Invoice, Right: Large Form)   */}
        {/* =================================================================== */}
        <div className="flex-1 flex overflow-hidden">
          {/* LEFT: Synchronized Invoice PDF Preview (Collapsible) */}
          {showInvoice && (
            <div className="w-2/5 min-w-[340px] max-w-[580px] flex flex-col border-r border-slate-300 bg-slate-900 shrink-0">
              {/* PDF Sub-Toolbar */}
              <div className="bg-slate-800 text-white px-4 py-2 flex items-center justify-between shrink-0 text-xs">
                <div className="flex items-center space-x-2">
                  <FileText className="w-4 h-4 text-indigo-400" />
                  <span className="font-semibold text-slate-200">Original Invoice</span>
                  <span className="text-slate-500">•</span>
                  <span className="bg-slate-700 px-2 py-0.5 rounded text-slate-200 font-mono">
                    Page {pdfPage} of {totalInvoicePages}
                  </span>
                </div>

                <div className="flex items-center space-x-1.5">
                  <button
                    onClick={() => setPdfPage((p) => Math.max(1, p - 1))}
                    disabled={pdfPage <= 1}
                    className="p-1 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-40 text-white transition"
                    title="Previous Page"
                  >
                    <ChevronLeft className="w-4 h-4" />
                  </button>
                  <button
                    onClick={() => setPdfPage((p) => Math.min(totalInvoicePages, p + 1))}
                    disabled={pdfPage >= totalInvoicePages}
                    className="p-1 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-40 text-white transition"
                    title="Next Page"
                  >
                    <ChevronRight className="w-4 h-4" />
                  </button>
                </div>
              </div>

              {/* Embedded PDF iframe via authenticated Blob URL */}
              <div className="flex-1 relative bg-slate-950 flex items-center justify-center">
                {pdfLoading ? (
                  <div className="flex flex-col items-center space-y-2 text-slate-300 text-xs">
                    <div className="w-6 h-6 border-2 border-indigo-400 border-t-transparent rounded-full animate-spin" />
                    <span>Loading authenticated PDF...</span>
                  </div>
                ) : pdfError || !pdfBlobUrl ? (
                  <div className="p-6 text-center text-xs text-rose-300 max-w-xs space-y-2">
                    <p className="font-semibold">Unable to display PDF preview</p>
                    <p>{pdfError || 'PDF stream unavailable.'}</p>
                  </div>
                ) : (
                  <iframe
                    key={`expanded-pdf-page-${pdfPage}`}
                    src={`${pdfBlobUrl}#page=${pdfPage}&toolbar=0&navpanes=0`}
                    className="w-full h-full border-0"
                    title="Source Invoice PDF Preview"
                  />
                )}
              </div>
            </div>
          )}

          {/* RIGHT: Large, Comfortable Form Workspace */}
          <div className="flex-1 flex flex-col bg-slate-100 overflow-hidden">
            {/* Form Scroll Area */}
            <div className="flex-1 overflow-y-auto p-6 space-y-6">
              <div className="max-w-5xl mx-auto space-y-6">
                {/* Product Header Card & Meta Badges */}
                <div className="bg-white rounded-xl p-5 border border-slate-200 shadow-xs flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center space-x-2.5 flex-wrap gap-y-1">
                      <span className="text-base font-extrabold text-slate-900 font-mono">
                        Item #{currentRow.line_number}
                      </span>
                      <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-slate-100 text-slate-700 border border-slate-200">
                        Invoice Page {currentRow.page_number}
                      </span>
                      {currentRow.is_approved ? (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">
                          <CheckCircle2 className="w-3.5 h-3.5 mr-1 text-emerald-600" />
                          Approved for Export
                        </span>
                      ) : (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-100 text-amber-800 border border-amber-200">
                          <AlertTriangle className="w-3.5 h-3.5 mr-1 text-amber-600" />
                          Pending Approval
                        </span>
                      )}

                      {isCurrentRowDirty && (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-indigo-100 text-indigo-800 border border-indigo-200 animate-pulse">
                          ● Unsaved Changes
                        </span>
                      )}

                      {currentRow.is_manually_edited && (
                        <span className="text-xs px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-100 font-medium">
                          Manually Edited
                        </span>
                      )}
                    </div>

                    <p className="text-xs text-slate-500 mt-1">
                      Review, correct and enrich this item before exporting to the 29-column Product Master template.
                    </p>
                  </div>

                  {/* Summary of Missing Fields */}
                  {missingMandatoryCount > 0 && !currentRow.is_approved && (
                    <div className="bg-amber-50 border border-amber-200 px-3 py-1.5 rounded-lg flex items-center space-x-2 text-xs text-amber-800 shrink-0">
                      <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                      <span className="font-semibold">
                        {missingMandatoryCount} required detail{missingMandatoryCount > 1 ? 's' : ''} needed
                      </span>
                    </div>
                  )}
                </div>

                {/* SECTION 1: Product Information */}
                <div className="bg-white rounded-xl p-6 border border-slate-200 shadow-xs space-y-4">
                  <div className="flex items-center space-x-2 pb-2 border-b border-slate-100">
                    <Info className="w-4 h-4 text-indigo-600" />
                    <h2 className="text-sm font-bold text-slate-800 uppercase tracking-wider">
                      1. Product Information
                    </h2>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                    {/* Type (Product / Service) */}
                    <div>
                      <label className="block text-xs font-bold text-slate-700 mb-1.5">
                        Type <span className="text-rose-500">*</span>
                        {isFieldDirty('type') && (
                          <span className="ml-1.5 text-[10px] text-indigo-600 font-semibold bg-indigo-50 px-1 py-0.2 rounded">
                            Modified
                          </span>
                        )}
                      </label>
                      <select
                        value={typeVal}
                        disabled={currentRow.is_approved}
                        onChange={(e) => onFieldChange(currentRow.id, 'type', e.target.value)}
                        className="w-full h-11 px-3 text-sm rounded-lg border border-slate-300 bg-white text-slate-900 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 font-medium outline-none transition"
                      >
                        <option value="Product">Product</option>
                        <option value="Service">Service</option>
                      </select>
                      <p className="text-[11px] text-slate-400 mt-1">Col 1 (A): Item Import Type classification</p>
                    </div>

                    {/* HSN / SAC Code */}
                    <div className="md:col-span-2">
                      <label className="block text-xs font-bold text-slate-700 mb-1.5">
                        HSN / SAC Code
                        {isFieldDirty('hsn_sac') && (
                          <span className="ml-1.5 text-[10px] text-indigo-600 font-semibold bg-indigo-50 px-1 py-0.2 rounded">
                            Modified
                          </span>
                        )}
                      </label>
                      <input
                        type="text"
                        value={hsnVal}
                        disabled={currentRow.is_approved}
                        onChange={(e) => onFieldChange(currentRow.id, 'hsn_sac', e.target.value)}
                        placeholder="e.g. 44121000"
                        className="w-full h-11 px-3 text-sm rounded-lg border border-slate-300 bg-white font-mono text-slate-900 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 outline-none transition"
                      />
                      <p className="text-[11px] text-slate-400 mt-1">Col 18 (R): 6 to 8 digit Indian GST tariff classification</p>
                    </div>

                    {/* Product Description (Full Width, Large Textarea) */}
                    <div className="md:col-span-3">
                      <div className="flex items-center justify-between mb-1.5">
                        <label className="block text-xs font-bold text-slate-700">
                          Product Description / Name <span className="text-rose-500">*</span>
                          {isFieldDirty('product_name') && (
                            <span className="ml-1.5 text-[10px] text-indigo-600 font-semibold bg-indigo-50 px-1 py-0.2 rounded">
                              Modified
                            </span>
                          )}
                        </label>
                        <span className="text-[11px] text-slate-400">{nameVal.length} characters</span>
                      </div>
                      <textarea
                        rows={3}
                        value={nameVal}
                        disabled={currentRow.is_approved}
                        onChange={(e) => onFieldChange(currentRow.id, 'product_name', e.target.value)}
                        placeholder="Enter complete product description as printed on supplier bill"
                        className={`w-full p-3 text-sm rounded-lg border leading-relaxed outline-none transition focus:ring-2 ${
                          isNameMissing
                            ? 'border-rose-300 bg-rose-50/50 text-rose-900 focus:ring-rose-200'
                            : isFieldDirty('product_name')
                            ? 'border-indigo-400 bg-indigo-50/20 text-slate-900 focus:ring-indigo-200'
                            : 'border-slate-300 bg-white text-slate-900 focus:ring-indigo-200'
                        }`}
                      />
                      <p className="text-[11px] text-slate-400 mt-1">
                        Col 5 (E): Full text without truncation. Long product names can be reviewed and edited comfortably.
                      </p>
                    </div>
                  </div>
                </div>

                {/* SECTION 2: Quantity Details */}
                <div className="bg-white rounded-xl p-6 border border-slate-200 shadow-xs space-y-4">
                  <div className="flex items-center space-x-2 pb-2 border-b border-slate-100">
                    <Layers className="w-4 h-4 text-indigo-600" />
                    <h2 className="text-sm font-bold text-slate-800 uppercase tracking-wider">
                      2. Quantity & Packaging
                    </h2>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    {/* Quantity */}
                    <div>
                      <label className="block text-xs font-bold text-slate-700 mb-1.5">
                        Quantity <span className="text-rose-500">*</span>
                        {isFieldDirty('raw_quantity') && (
                          <span className="ml-1.5 text-[10px] text-indigo-600 font-semibold bg-indigo-50 px-1 py-0.2 rounded">
                            Modified
                          </span>
                        )}
                      </label>
                      <input
                        type="text"
                        inputMode="decimal"
                        value={qtyVal !== null && qtyVal !== undefined ? qtyVal : ''}
                        disabled={currentRow.is_approved}
                        onChange={(e) => {
                          if (/^\d*\.?\d*$/.test(e.target.value)) {
                            onFieldChange(currentRow.id, 'raw_quantity', e.target.value);
                          }
                        }}
                        placeholder="0.00"
                        className="w-full h-11 px-3 text-sm rounded-lg border border-slate-300 bg-white font-mono font-semibold text-slate-900 text-right focus:ring-2 focus:ring-indigo-500 outline-none transition"
                      />
                      <p className="text-[11px] text-slate-400 mt-1">Col 8 (H): Invoiced units / quantity</p>
                    </div>

                    {/* Unit of Measurement */}
                    <div>
                      <label className="block text-xs font-bold text-slate-700 mb-1.5">
                        Unit of Measurement
                        {isFieldDirty('unit') && (
                          <span className="ml-1.5 text-[10px] text-indigo-600 font-semibold bg-indigo-50 px-1 py-0.2 rounded">
                            Modified
                          </span>
                        )}
                      </label>
                      <input
                        type="text"
                        value={unitVal}
                        disabled={currentRow.is_approved}
                        onChange={(e) => onFieldChange(currentRow.id, 'unit', e.target.value.toUpperCase())}
                        placeholder="e.g. PCS, NOS, SQFT, MTR"
                        className="w-full h-11 px-3 text-sm rounded-lg border border-slate-300 bg-white uppercase font-semibold text-slate-900 focus:ring-2 focus:ring-indigo-500 outline-none transition"
                      />
                      <p className="text-[11px] text-slate-400 mt-1">Col 7 (G): Standard measurement unit</p>
                    </div>
                  </div>
                </div>

                {/* SECTION 3: Pricing & Taxation */}
                <div className="bg-white rounded-xl p-6 border border-slate-200 shadow-xs space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-100">
                    <div className="flex items-center space-x-2">
                      <DollarSign className="w-4 h-4 text-indigo-600" />
                      <h2 className="text-sm font-bold text-slate-800 uppercase tracking-wider">
                        3. Pricing & Taxation (GST-Inclusive Cost & +20% Sale Price)
                      </h2>
                    </div>

                    <div className="flex items-center space-x-2">
                      {/* Detected Tax Basis Badge */}
                      {isNetIncl ? (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-teal-50 text-teal-800 border border-teal-200">
                          Net Amount Already Incl. GST
                        </span>
                      ) : workingPricing.taxTreatment === 'ambiguous' || workingPricing.pricingConfidence === 'uncertain' ? (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-100 text-amber-800 border border-amber-300">
                          <AlertTriangle className="w-3.5 h-3.5 mr-1 text-amber-600" />
                          Uncertain Tax Basis — Verify
                        </span>
                      ) : (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-50 text-blue-800 border border-blue-200">
                          Taxable Excl. GST (+{gstRateVal !== '' && gstRateVal !== null ? gstRateVal : '?'}% applied)
                        </span>
                      )}

                      {(workingPricing.purchasePriceSource === 'manual' || workingPricing.salePriceSource === 'manual') && !currentRow.is_approved && (
                        <button
                          type="button"
                          onClick={() => onFieldChange(currentRow.id, 'recalculate_prices', true)}
                          className="inline-flex items-center px-2 py-0.5 text-[11px] font-semibold text-indigo-700 bg-indigo-50 hover:bg-indigo-100 rounded border border-indigo-200 transition"
                          title="Reset manual price overrides and recalculate using invoice formula"
                        >
                          <Undo2 className="w-3 h-3 mr-1" />
                          Reset to Auto
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Uncertain calculation warning */}
                  {(workingPricing.pricingConfidence === 'uncertain' || isPurchasePriceMissing || isGstMissing) && (
                    <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900 flex items-start gap-2">
                      <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                      <div>
                        <p className="font-semibold">Human Verification Required</p>
                        <p className="text-[11px] text-amber-800 mt-0.5">
                          {workingPricing.breakdown?.notes ||
                            'Tax rate or amount basis could not be confirmed automatically. Please verify GST %, Taxable/Net amount, and enter/confirm prices.'}
                        </p>
                      </div>
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                    {/* Taxable / Net Line Amount */}
                    <div>
                      <div className="flex items-center justify-between mb-1.5">
                        <label className="block text-xs font-bold text-slate-700">
                          {useNetAsPrimaryInput ? 'Net Amount (Incl. GST) (₹)' : 'Taxable Amount (₹)'}
                          {(isFieldDirty('raw_taxable_amount') || isFieldDirty('raw_net_amount')) && (
                            <span className="ml-1.5 text-[10px] text-indigo-600 font-semibold bg-indigo-50 px-1 py-0.2 rounded">
                              Modified
                            </span>
                          )}
                        </label>
                      </div>
                      <div className="relative">
                        <span className="absolute left-3 top-3 text-slate-400 font-bold text-sm">₹</span>
                        <input
                          type="number"
                          step="any"
                          value={
                            useNetAsPrimaryInput
                              ? netAmountVal
                              : taxableVal !== null && taxableVal !== undefined && taxableVal !== ''
                                ? taxableVal
                                : netAmountVal
                          }
                          disabled={currentRow.is_approved}
                          onChange={(e) =>
                            onFieldChange(
                              currentRow.id,
                              useNetAsPrimaryInput || (isNetIncl && netAmountVal && (taxableVal === '' || taxableVal === null))
                                ? 'raw_net_amount'
                                : 'raw_taxable_amount',
                              e.target.value ? parseFloat(e.target.value) : null
                            )
                          }
                          placeholder="0.00"
                          className="w-full h-11 pl-7 pr-3 text-sm rounded-lg border border-slate-300 bg-white font-mono text-slate-900 text-right focus:ring-2 focus:ring-indigo-500 outline-none transition"
                        />
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">
                        {netAmountVal !== null && netAmountVal !== undefined && netAmountVal !== ''
                          ? `Net (Incl. GST): ₹${Number(netAmountVal).toFixed(2)}`
                          : 'Line total before GST'}
                      </p>
                    </div>

                    {/* GST Rate (%) */}
                    <div>
                      <label className="block text-xs font-bold text-slate-700 mb-1.5">
                        GST Rate (%) <span className="text-rose-500">*</span>
                        {isFieldDirty('gst_rate') && (
                          <span className="ml-1.5 text-[10px] text-indigo-600 font-semibold bg-indigo-50 px-1 py-0.2 rounded">
                            Modified
                          </span>
                        )}
                      </label>
                      <div className="relative">
                        <input
                          type="text"
                          inputMode="decimal"
                          value={gstRateVal !== null && gstRateVal !== undefined ? gstRateVal : ''}
                          disabled={currentRow.is_approved}
                          onChange={(e) => {
                            if (/^\d*\.?\d*$/.test(e.target.value)) {
                              onFieldChange(currentRow.id, 'gst_rate', e.target.value);
                            }
                          }}
                          placeholder="18"
                          className={`w-full h-11 px-3 pr-7 text-sm rounded-lg border font-mono font-semibold text-slate-900 text-right focus:ring-2 outline-none transition ${
                            isGstMissing
                              ? 'border-rose-300 bg-rose-50/50 text-rose-900 focus:ring-rose-200'
                              : 'border-slate-300 bg-white focus:ring-indigo-500'
                          }`}
                        />
                        <span className="absolute right-3 top-3 text-slate-400 font-bold text-sm">%</span>
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">
                        Col 15 (O): {isNetIncl ? 'Already included in Net Amt' : 'Applied to Taxable Amt'}
                      </p>
                    </div>

                    {/* Purchase Price (GST-inclusive) */}
                    <div>
                      <div className="flex items-center justify-between mb-1.5">
                        <label className="block text-xs font-bold text-slate-700">
                          Purchase Price (₹) <span className="text-rose-500">*</span>
                          {isFieldDirty('purchase_price') && (
                            <span className="ml-1.5 text-[10px] text-indigo-600 font-semibold bg-indigo-50 px-1 py-0.2 rounded">
                              Modified
                            </span>
                          )}
                        </label>
                        <span
                          className={`text-[10px] font-semibold px-1.5 py-0.2 rounded ${
                            workingPricing.purchasePriceSource === 'manual'
                              ? 'text-indigo-700 bg-indigo-50'
                              : 'text-emerald-700 bg-emerald-50'
                          }`}
                        >
                          {workingPricing.purchasePriceSource === 'manual' ? 'Manual' : 'Auto (Incl. GST)'}
                        </span>
                      </div>
                      <div className="relative">
                        <span className="absolute left-3 top-3 text-slate-400 font-bold text-sm">₹</span>
                        <input
                          type="number"
                          step="any"
                          value={purchasePriceVal !== null && purchasePriceVal !== undefined ? purchasePriceVal : ''}
                          disabled={currentRow.is_approved}
                          onChange={(e) =>
                            onFieldChange(
                              currentRow.id,
                              'purchase_price',
                              e.target.value ? parseFloat(e.target.value) : null
                            )
                          }
                          placeholder="0.00"
                          className={`w-full h-11 pl-7 pr-3 text-sm rounded-lg border font-mono font-bold text-slate-900 text-right focus:ring-2 outline-none transition ${
                            isPurchasePriceMissing
                              ? 'border-rose-300 bg-rose-50/50 text-rose-900 focus:ring-rose-200'
                              : 'border-slate-300 bg-white focus:ring-indigo-500'
                          }`}
                        />
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">Col 10 (J): GST-inclusive unit cost</p>
                    </div>

                    {/* Sale Price (Auto +20% or Manual Override) */}
                    <div>
                      <div className="flex items-center justify-between mb-1.5">
                        <label className="block text-xs font-bold text-slate-700">
                          Sale Price (₹) <span className="text-rose-500">*</span>
                          {isFieldDirty('sale_price') && (
                            <span className="ml-1.5 text-[10px] text-indigo-600 font-semibold bg-indigo-50 px-1 py-0.2 rounded">
                              Modified
                            </span>
                          )}
                        </label>
                        <span
                          className={`text-[10px] font-semibold px-1.5 py-0.2 rounded ${
                            workingPricing.salePriceSource === 'manual'
                              ? 'text-indigo-700 bg-indigo-50'
                              : 'text-emerald-700 bg-emerald-50'
                          }`}
                        >
                          {workingPricing.salePriceSource === 'manual' ? 'Manual' : 'Auto (+20%)'}
                        </span>
                      </div>
                      <div className="relative">
                        <span className="absolute left-3 top-3 text-slate-400 font-bold text-sm">₹</span>
                        <input
                          type="text"
                          inputMode="decimal"
                          value={salePriceVal !== null && salePriceVal !== undefined ? salePriceVal : ''}
                          disabled={currentRow.is_approved}
                          onChange={(e) => {
                            if (/^\d*\.?\d*$/.test(e.target.value)) {
                              onFieldChange(currentRow.id, 'sale_price', e.target.value);
                            }
                          }}
                          placeholder="Auto +20% or edit"
                          className={`w-full h-11 pl-7 pr-3 text-sm rounded-lg border font-mono font-bold text-right focus:ring-2 outline-none transition ${
                            isSalePriceMissing
                              ? 'border-amber-300 bg-amber-50 text-amber-900 focus:ring-amber-200'
                              : 'border-emerald-300 bg-emerald-50/20 text-slate-900 focus:ring-emerald-200'
                          }`}
                        />
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">Col 11 (K): Purchase Price × 1.20</p>
                    </div>
                  </div>

                  {/* Transparency Calculation Breakdown Card */}
                  {workingPricing.breakdown && (
                    <div className="p-3.5 rounded-lg bg-slate-50 border border-slate-200 text-xs space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-bold text-slate-700 uppercase tracking-wide text-[11px]">
                          Calculation Breakdown
                        </span>
                        {workingPricing.breakdown.formula && (
                          <code className="text-[11px] px-2 py-0.5 bg-white border border-slate-200 rounded text-indigo-700 font-mono">
                            {workingPricing.breakdown.formula}
                          </code>
                        )}
                      </div>
                      {workingPricing.breakdown.notes && (
                        <p className="text-slate-700 font-mono text-[11px]">
                          • Purchase Price: {workingPricing.breakdown.notes}
                        </p>
                      )}
                      {purchasePriceVal !== null && purchasePriceVal !== undefined && purchasePriceVal !== '' && (
                        <p className="text-slate-700 font-mono text-[11px]">
                          • Sale Price (+20%): ₹{Number(purchasePriceVal).toFixed(2)} × 1.20 = ₹
                          {(Number(purchasePriceVal) * 1.2).toFixed(2)}
                          {workingPricing.salePriceSource === 'manual' && salePriceVal !== '' && (
                            <span className="ml-2 text-indigo-700 font-sans font-semibold">
                              (Manual override active: ₹{Number(salePriceVal).toFixed(2)})
                            </span>
                          )}
                        </p>
                      )}
                    </div>
                  )}
                </div>

                {/* SECTION 4: Classification (Brand & Group) */}
                <div className="bg-white rounded-xl p-6 border border-indigo-200 bg-gradient-to-br from-white to-indigo-50/20 shadow-xs space-y-4">
                  <div className="flex items-center justify-between pb-2 border-b border-indigo-100">
                    <div className="flex items-center space-x-2">
                      <Tag className="w-4 h-4 text-indigo-600" />
                      <h2 className="text-sm font-bold text-slate-800 uppercase tracking-wider">
                        4. Product Classification (Mandatory Manual Entry)
                      </h2>
                    </div>
                    <span className="text-xs text-indigo-700 font-semibold flex items-center">
                      <Sparkles className="w-3.5 h-3.5 mr-1" />
                      Required for 29-col Export
                    </span>
                  </div>

                  <p className="text-xs text-slate-600">
                    Brand and Group do not appear on supplier tax invoices and must be specified by the operator.
                  </p>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    {/* Brand */}
                    <div>
                      <div className="flex items-center justify-between mb-1.5">
                        <label className="block text-xs font-bold text-slate-700">
                          Brand Name <span className="text-rose-500">*</span>
                          {isFieldDirty('brand') && (
                            <span className="ml-1.5 text-[10px] text-indigo-600 font-semibold bg-indigo-50 px-1 py-0.2 rounded">
                              Modified
                            </span>
                          )}
                        </label>
                        <span className="text-[10px] font-semibold text-amber-700 bg-amber-50 px-1.5 py-0.2 rounded">
                          Required Manual
                        </span>
                      </div>
                      <input
                        type="text"
                        value={brandVal}
                        disabled={currentRow.is_approved}
                        onChange={(e) => onFieldChange(currentRow.id, 'brand', e.target.value)}
                        placeholder="e.g. CenturyPly, Astral, Greenply, Merino"
                        className={`w-full h-11 px-3 text-sm rounded-lg border font-semibold outline-none transition focus:ring-2 ${
                          isBrandMissing
                            ? 'border-amber-300 bg-amber-50 text-amber-900 focus:ring-amber-200'
                            : 'border-emerald-300 bg-emerald-50/20 text-slate-900 focus:ring-emerald-200'
                        }`}
                      />
                      <p className="text-[11px] text-slate-400 mt-1">Col 3 (C): Manufacturer brand identifier</p>
                    </div>

                    {/* Group */}
                    <div>
                      <div className="flex items-center justify-between mb-1.5">
                        <label className="block text-xs font-bold text-slate-700">
                          Group / Category <span className="text-rose-500">*</span>
                          {isFieldDirty('group_name') && (
                            <span className="ml-1.5 text-[10px] text-indigo-600 font-semibold bg-indigo-50 px-1 py-0.2 rounded">
                              Modified
                            </span>
                          )}
                        </label>
                        <span className="text-[10px] font-semibold text-amber-700 bg-amber-50 px-1.5 py-0.2 rounded">
                          Required Manual
                        </span>
                      </div>
                      <input
                        type="text"
                        value={groupVal}
                        disabled={currentRow.is_approved}
                        onChange={(e) => onFieldChange(currentRow.id, 'group_name', e.target.value)}
                        placeholder="e.g. Plywood, Laminates, Fittings, Hardware"
                        className={`w-full h-11 px-3 text-sm rounded-lg border font-semibold outline-none transition focus:ring-2 ${
                          isGroupMissing
                            ? 'border-amber-300 bg-amber-50 text-amber-900 focus:ring-amber-200'
                            : 'border-emerald-300 bg-emerald-50/20 text-slate-900 focus:ring-emerald-200'
                        }`}
                      />
                      <p className="text-[11px] text-slate-400 mt-1">Col 2 (B): ERP Item Group category</p>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* =================================================================== */}
            {/* FOOTER ACTIONS: Save, Cancel, Approve, Reopen, and Close            */}
            {/* =================================================================== */}
            <footer className="bg-white border-t border-slate-200 px-6 py-3.5 flex items-center justify-between gap-4 shrink-0 shadow-xs">
              <div className="flex items-center space-x-3">
                {isCurrentRowDirty ? (
                  <div className="flex items-center space-x-2">
                    <span className="w-2.5 h-2.5 rounded-full bg-indigo-600 animate-ping" />
                    <span className="text-xs font-bold text-indigo-700">You have unsaved changes</span>
                    <button
                      onClick={() => onDiscardRowEdits(currentRow.id)}
                      className="inline-flex items-center px-2.5 py-1 text-xs font-medium text-slate-600 hover:text-slate-900 hover:bg-slate-100 rounded-lg border border-slate-200 transition"
                      title="Discard local edits made to this product"
                    >
                      <Undo2 className="w-3.5 h-3.5 mr-1" />
                      Discard Edits
                    </button>
                  </div>
                ) : (
                  <span className="text-xs text-slate-400">All changes saved for this item.</span>
                )}
              </div>

              <div className="flex items-center space-x-3">
                {/* Save Changes button */}
                <button
                  onClick={handleSaveCurrent}
                  disabled={!isCurrentRowDirty || isSaving}
                  className="inline-flex items-center px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-40 disabled:cursor-not-allowed text-white text-xs font-bold shadow-sm transition"
                  title="Save edits for this product (shortcut: Ctrl+S)"
                >
                  <Save className={`w-3.5 h-3.5 mr-1.5 ${isSaving ? 'animate-spin' : ''}`} />
                  {isSaving ? 'Saving...' : 'Save Changes'}
                </button>

                {/* Approve / Reopen Button */}
                {!currentRow.is_approved ? (
                  <button
                    onClick={handleApproveCurrent}
                    disabled={isApproving}
                    className="inline-flex items-center px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-bold shadow-sm transition"
                    title={
                      missingMandatoryCount > 0
                        ? `Fix ${missingMandatoryCount} missing field(s) before approval`
                        : 'Approve product row for Excel export'
                    }
                  >
                    <Check className={`w-4 h-4 mr-1.5 ${isApproving ? 'animate-spin' : ''}`} />
                    {isApproving ? 'Approving...' : 'Approve Product'}
                  </button>
                ) : (
                  <button
                    onClick={handleReopenCurrent}
                    className="inline-flex items-center px-4 py-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-2xs transition"
                    title="Reopen approved item for further corrections"
                  >
                    <Undo2 className="w-4 h-4 mr-1.5 text-slate-500" />
                    Reopen Product
                  </button>
                )}

                <div className="h-5 w-px bg-slate-200" />

                <button
                  onClick={requestClose}
                  className="inline-flex items-center px-3.5 py-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-100 text-slate-700 text-xs font-semibold transition"
                >
                  Close Editor
                </button>
              </div>
            </footer>
          </div>
        </div>
      </div>

      {/* =================================================================== */}
      {/* UNSAVED CHANGES CONFIRMATION MODAL                                  */}
      {/* =================================================================== */}
      {showUnsavedPrompt && (
        <div className="fixed inset-0 z-60 bg-slate-900/60 backdrop-blur-2xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl p-6 max-w-md w-full shadow-2xl border border-slate-200 space-y-4 animate-in zoom-in-95 duration-100">
            <div className="flex items-start space-x-3">
              <div className="p-2 bg-amber-100 text-amber-700 rounded-xl">
                <AlertTriangle className="w-6 h-6" />
              </div>
              <div className="flex-1">
                <h3 className="text-base font-bold text-slate-900">
                  Unsaved Changes on Item #{currentRow.line_number}
                </h3>
                <p className="text-xs text-slate-600 mt-1 leading-relaxed">
                  You have made changes to this product that have not been saved. What would you like to do before
                  leaving?
                </p>
              </div>
            </div>

            <div className="flex flex-col sm:flex-row items-center justify-end gap-2 pt-2 border-t border-slate-100">
              <button
                onClick={handlePromptCancel}
                className="w-full sm:w-auto px-3.5 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-lg border border-slate-200 transition"
              >
                Stay on Item
              </button>
              <button
                onClick={handlePromptDiscardAndContinue}
                className="w-full sm:w-auto px-3.5 py-2 text-xs font-semibold text-rose-700 bg-rose-50 hover:bg-rose-100 rounded-lg border border-rose-200 transition"
              >
                Discard & Continue
              </button>
              <button
                onClick={handlePromptSaveAndContinue}
                disabled={isSaving}
                className="w-full sm:w-auto px-4 py-2 text-xs font-bold text-white bg-indigo-600 hover:bg-indigo-700 rounded-lg shadow-sm transition"
              >
                {isSaving ? 'Saving...' : 'Save & Continue'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
