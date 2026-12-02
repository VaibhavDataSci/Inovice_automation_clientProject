import { useState, useEffect, useCallback } from 'react';
import {
  FileSpreadsheet,
  Download,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  RotateCw,
  Clock,
  History,
  CheckSquare,
  Square,
  Sparkles,
} from 'lucide-react';
import {
  Invoice,
  ExportPreviewResponse,
  ExportBatchResponse,
} from '../types';
import { apiFetch, downloadAuthenticatedFile } from '../utils/api';

interface ExportDashboardProps {
  invoices: Invoice[];
  dataVersion?: number;
  onOpenReview?: (invoice: Invoice) => void;
}

export default function ExportDashboard({
  invoices,
  dataVersion = 0,
  onOpenReview,
}: ExportDashboardProps) {
  // Selected invoices for multi-invoice export
  const [selectedInvoiceIds, setSelectedInvoiceIds] = useState<Set<string>>(new Set());

  // Export Preview State
  const [preview, setPreview] = useState<ExportPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState<boolean>(false);
  const [showBlockedDetails, setShowBlockedDetails] = useState<boolean>(false);

  // Export Generation State
  const [isExporting, setIsExporting] = useState<boolean>(false);
  const [latestBatch, setLatestBatch] = useState<ExportBatchResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Export History State
  const [history, setHistory] = useState<ExportBatchResponse[]>([]);
  const [activeTab, setActiveTab] = useState<'export' | 'history'>('export');
  const [downloadingBatchId, setDownloadingBatchId] = useState<string | null>(null);

  const handleDownloadBatch = async (batch: ExportBatchResponse) => {
    setDownloadingBatchId(batch.id);
    setErrorMessage(null);
    try {
      await downloadAuthenticatedFile(batch.download_url, batch.filename);
    } catch (err: unknown) {
      setErrorMessage(err instanceof Error ? err.message : 'Download failed');
    } finally {
      setDownloadingBatchId(null);
    }
  };

  // Load export history
  const fetchHistory = useCallback(async () => {
    try {
      const res = await apiFetch('/api/export/batches');
      if (res.ok) {
        const data = await res.json();
        setHistory(data.batches);
      }
    } catch (err) {
      console.error('Failed to load export history:', err);
    }
  }, []);

  useEffect(() => {
    fetchHistory();
  }, [fetchHistory, dataVersion]);

  // Keep selectedInvoiceIds synchronized with current invoices:
  // - Prune deleted or ineligible invoice IDs immediately
  // - Auto-select eligible invoices on initial load
  useEffect(() => {
    const eligibleIds = invoices
      .filter((inv) => ['verified', 'extracted', 'needs_review'].includes(inv.processing_status))
      .map((inv) => inv.id);
    const eligibleSet = new Set(eligibleIds);

    setSelectedInvoiceIds((prev) => {
      if (prev.size === 0) {
        return eligibleIds.length > 0 ? new Set(eligibleIds) : prev;
      }
      const pruned = new Set(Array.from(prev).filter((id) => eligibleSet.has(id)));
      if (pruned.size === prev.size && Array.from(prev).every((id) => pruned.has(id))) {
        return prev;
      }
      return pruned;
    });
  }, [invoices]);

  // Fetch preview whenever selected invoices or underlying invoice data change
  useEffect(() => {
    if (selectedInvoiceIds.size === 0) {
      setPreview(null);
      return;
    }

    const fetchPreview = async () => {
      setPreviewLoading(true);
      try {
        const res = await apiFetch('/api/export/preview', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ invoice_ids: Array.from(selectedInvoiceIds) }),
        });
        if (res.ok) {
          const data: ExportPreviewResponse = await res.json();
          setPreview(data);
        }
      } catch (err) {
        console.error('Failed to fetch export preview:', err);
      } finally {
        setPreviewLoading(false);
      }
    };

    fetchPreview();
  }, [selectedInvoiceIds, dataVersion]);

  const handleToggleInvoice = (invoiceId: string) => {
    setSelectedInvoiceIds((prev) => {
      const next = new Set(prev);
      if (next.has(invoiceId)) {
        next.delete(invoiceId);
      } else {
        next.add(invoiceId);
      }
      return next;
    });
  };

  const handleSelectAll = () => {
    const eligibleInvoices = invoices.filter((inv) =>
      ['verified', 'extracted', 'needs_review'].includes(inv.processing_status)
    );
    setSelectedInvoiceIds(new Set(eligibleInvoices.map((i) => i.id)));
  };

  const handleDeselectAll = () => {
    setSelectedInvoiceIds(new Set());
  };

  const handleExport = async () => {
    if (selectedInvoiceIds.size === 0 || !preview || preview.eligible_rows_count === 0) {
      return;
    }

    setIsExporting(true);
    setErrorMessage(null);

    try {
      const res = await apiFetch('/api/export/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          invoice_ids: Array.from(selectedInvoiceIds),
          exported_by: 'Operator',
        }),
      });

      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Failed to generate Excel export');
      }

      const batch: ExportBatchResponse = await res.json();
      setLatestBatch(batch);
      fetchHistory();

      // Trigger authenticated Blob auto-download
      await downloadAuthenticatedFile(batch.download_url, batch.filename);
    } catch (err: any) {
      setErrorMessage(err.message || 'Export failed');
    } finally {
      setIsExporting(false);
    }
  };

  const eligibleInvoices = invoices.filter((inv) =>
    ['verified', 'extracted', 'needs_review'].includes(inv.processing_status)
  );

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden space-y-6">
      {/* Dashboard Top Header & Tabs */}
      <div className="p-6 border-b border-slate-100 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-bold text-slate-900 flex items-center">
            <FileSpreadsheet className="w-5 h-5 text-emerald-600 mr-2" />
            Export to Excel
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Generate structured Excel files combining approved items from selected supplier invoices.
          </p>
        </div>

        <div className="flex items-center space-x-2 bg-slate-100 p-1 rounded-lg">
          <button
            onClick={() => setActiveTab('export')}
            className={`px-3 py-1.5 text-xs font-semibold rounded-md transition ${activeTab === 'export'
                ? 'bg-white text-slate-900 shadow-2xs'
                : 'text-slate-600 hover:text-slate-900'
              }`}
          >
            Export Workbook
          </button>
          <button
            onClick={() => setActiveTab('history')}
            className={`px-3 py-1.5 text-xs font-semibold rounded-md transition flex items-center ${activeTab === 'history'
                ? 'bg-white text-slate-900 shadow-2xs'
                : 'text-slate-600 hover:text-slate-900'
              }`}
          >
            <History className="w-3.5 h-3.5 mr-1 text-slate-500" />
            Export History ({history.length})
          </button>
        </div>
      </div>

      {/* Success Notification Banner */}
      {latestBatch && (
        <div className="mx-6 p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-between">
          <div className="flex items-center space-x-3">
            <CheckCircle2 className="w-6 h-6 text-emerald-600 shrink-0" />
            <div>
              <p className="text-sm font-bold text-emerald-900">
                Workbook Generated Successfully: {latestBatch.filename}
              </p>
              <p className="text-xs text-emerald-700 mt-0.5">
                Exported {latestBatch.row_count} approved product rows from {latestBatch.source_invoice_count} invoices • Batch ID: {latestBatch.id.slice(0, 8)}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => handleDownloadBatch(latestBatch)}
            disabled={downloadingBatchId === latestBatch.id}
            className="inline-flex items-center px-4 py-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white rounded-lg text-xs font-bold shadow-xs transition"
          >
            <Download className="w-4 h-4 mr-1.5" />
            {downloadingBatchId === latestBatch.id ? 'Downloading...' : 'Download .xlsx'}
          </button>
        </div>
      )}

      {/* Error Message Banner */}
      {errorMessage && (
        <div className="mx-6 p-4 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between">
          <div className="flex items-center space-x-2 text-rose-800 text-xs">
            <XCircle className="w-4 h-4 text-rose-600" />
            <span>{errorMessage}</span>
          </div>
          <button
            onClick={() => setErrorMessage(null)}
            className="text-rose-400 hover:text-rose-600"
          >
            <XCircle className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* TAB 1: EXPORT WORKSPACE */}
      {activeTab === 'export' ? (
        <div className="p-6 pt-0 grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Left Column: Invoice Selection List */}
          <div className="lg:col-span-2 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-3">
                <span className="text-xs font-bold text-slate-700 uppercase tracking-wider">
                  Select Invoices to Combine ({selectedInvoiceIds.size} selected)
                </span>
              </div>

              <div className="flex items-center space-x-2 text-xs">
                <button
                  onClick={handleSelectAll}
                  className="text-indigo-600 hover:text-indigo-800 font-semibold"
                >
                  Select All
                </button>
                <span className="text-slate-300">•</span>
                <button
                  onClick={handleDeselectAll}
                  className="text-slate-500 hover:text-slate-700"
                >
                  Clear Selection
                </button>
              </div>
            </div>

            {eligibleInvoices.length === 0 ? (
              <div className="p-8 text-center text-slate-400 bg-slate-50 rounded-xl border border-slate-200 text-sm">
                No invoices ready for export yet. Extract data and review items first.
              </div>
            ) : (
              <div className="space-y-2 max-h-[460px] overflow-y-auto pr-1">
                {eligibleInvoices.map((inv) => {
                  const isSelected = selectedInvoiceIds.has(inv.id);
                  return (
                    <div
                      key={inv.id}
                      onClick={() => handleToggleInvoice(inv.id)}
                      className={`p-3.5 rounded-xl border transition cursor-pointer flex items-center justify-between ${isSelected
                          ? 'bg-indigo-50/40 border-indigo-200'
                          : 'bg-white border-slate-200 hover:bg-slate-50'
                        }`}
                    >
                      <div className="flex items-center space-x-3">
                        <button
                          type="button"
                          className="text-indigo-600"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleToggleInvoice(inv.id);
                          }}
                        >
                          {isSelected ? (
                            <CheckSquare className="w-4 h-4 text-indigo-600" />
                          ) : (
                            <Square className="w-4 h-4 text-slate-400" />
                          )}
                        </button>

                        <div>
                          <p className="text-sm font-semibold text-slate-900">
                            {inv.supplier_name || inv.filename}
                          </p>
                          <p className="text-2xs text-slate-500 mt-0.5">
                            {inv.invoice_number ? `Inv #${inv.invoice_number} • ` : ''}
                            {inv.invoice_date ? `${inv.invoice_date} • ` : ''}
                            File: {inv.filename}
                          </p>
                        </div>
                      </div>

                      <div className="flex items-center space-x-3">
                        <span
                          className={`text-2xs px-2.5 py-1 rounded-full font-semibold border ${inv.processing_status === 'verified'
                              ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                              : 'bg-amber-50 text-amber-700 border-amber-200'
                            }`}
                        >
                          {inv.processing_status === 'verified' ? 'Verified' : 'Needs Review'}
                        </span>

                        {onOpenReview && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onOpenReview(inv);
                            }}
                            className="px-2 py-1 text-2xs bg-white border border-slate-200 hover:bg-slate-50 rounded text-slate-600 font-semibold"
                          >
                            Review
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right Column: Live Export Readiness Summary Panel */}
          <div className="bg-slate-50 border border-slate-200 rounded-xl p-5 space-y-5 flex flex-col justify-between">
            <div className="space-y-4">
              <div className="flex items-center justify-between pb-3 border-b border-slate-200">
                <h3 className="text-xs font-bold text-slate-700 uppercase tracking-wider flex items-center">
                  <Sparkles className="w-4 h-4 text-indigo-600 mr-1.5" />
                  Export Readiness Preview
                </h3>
                {previewLoading && <RotateCw className="w-3.5 h-3.5 animate-spin text-indigo-600" />}
              </div>

              {preview ? (
                <div className="space-y-3">
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="bg-white p-2.5 rounded-lg border border-slate-200">
                      <p className="text-slate-400 text-2xs uppercase">Selected Invoices</p>
                      <p className="text-base font-bold text-slate-900 mt-0.5">
                        {preview.total_selected_invoices}
                      </p>
                    </div>

                    <div className="bg-white p-2.5 rounded-lg border border-slate-200">
                      <p className="text-slate-400 text-2xs uppercase">Total Product Rows</p>
                      <p className="text-base font-bold text-slate-900 mt-0.5">
                        {preview.total_product_rows}
                      </p>
                    </div>

                    <div className="bg-emerald-50/60 p-2.5 rounded-lg border border-emerald-200">
                      <p className="text-emerald-700 text-2xs uppercase font-semibold">Eligible to Export</p>
                      <p className="text-base font-bold text-emerald-800 mt-0.5">
                        {preview.eligible_rows_count}
                      </p>
                    </div>

                    <div className="bg-amber-50/60 p-2.5 rounded-lg border border-amber-200">
                      <p className="text-amber-700 text-2xs uppercase font-semibold">Blocked / Incomplete</p>
                      <p className="text-base font-bold text-amber-800 mt-0.5">
                        {preview.blocked_rows_count}
                      </p>
                    </div>
                  </div>

                  {/* Blocked items explanation */}
                  {preview.blocked_rows_count > 0 && (
                    <div className="p-3 bg-amber-50 rounded-lg border border-amber-200 space-y-2">
                      <div className="flex items-center justify-between text-xs text-amber-900 font-semibold">
                        <span className="flex items-center">
                          <AlertTriangle className="w-3.5 h-3.5 mr-1 text-amber-600" />
                          {preview.blocked_rows_count} items excluded from export
                        </span>
                        <button
                          type="button"
                          onClick={() => setShowBlockedDetails(!showBlockedDetails)}
                          className="text-amber-800 underline text-2xs"
                        >
                          {showBlockedDetails ? 'Hide Reasons' : 'View Reasons'}
                        </button>
                      </div>

                      {showBlockedDetails && (
                        <div className="space-y-1.5 pt-1 text-2xs text-amber-800 max-h-36 overflow-y-auto">
                          {preview.blocked_rows.map((b) => (
                            <div key={b.row_id} className="bg-white/80 p-1.5 rounded border border-amber-200">
                              <span className="font-semibold">
                                {b.invoice_filename} #{b.line_number}
                              </span>
                              : {b.missing_fields.join(', ')}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  <div className="text-2xs text-slate-500 space-y-1 pt-1">
                    <p className="flex items-center">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 mr-1.5" />
                      Standard 29-column Item Import format
                    </p>
                    <p className="flex items-center">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 mr-1.5" />
                      Includes only approved items from selected invoices
                    </p>
                    <p className="flex items-center">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 mr-1.5" />
                      Validated numeric pricing and quantities
                    </p>
                  </div>
                </div>
              ) : (
                <div className="py-8 text-center text-xs text-slate-400">
                  Select at least one invoice to calculate export readiness.
                </div>
              )}
            </div>

            {/* Export Trigger Action Button */}
            <div className="pt-4 border-t border-slate-200">
              <button
                type="button"
                onClick={handleExport}
                disabled={!preview || preview.eligible_rows_count === 0 || isExporting}
                className="w-full py-2.5 px-4 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-40 text-white font-bold text-xs rounded-xl shadow-xs transition flex items-center justify-center space-x-2"
              >
                {isExporting ? (
                  <>
                    <RotateCw className="w-4 h-4 animate-spin mr-1.5" />
                    Generating Excel...
                  </>
                ) : (
                  <>
                    <FileSpreadsheet className="w-4 h-4 mr-1.5" />
                    Export {preview ? preview.eligible_rows_count : 0} Items to Excel
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      ) : (
        /* TAB 2: EXPORT BATCH HISTORY */
        <div className="p-6 pt-0 space-y-4">
          <div className="flex items-center justify-between pb-2 border-b border-slate-100">
            <span className="text-xs font-bold text-slate-700 uppercase tracking-wider">
              Previous Export Batches ({history.length})
            </span>
          </div>

          {history.length === 0 ? (
            <div className="p-8 text-center text-slate-400 bg-slate-50 rounded-xl border border-slate-200 text-sm">
              No previous export workbooks found.
            </div>
          ) : (
            <div className="divide-y divide-slate-100 border border-slate-200 rounded-xl overflow-hidden">
              {history.map((batch) => (
                <div
                  key={batch.id}
                  className="p-4 bg-white hover:bg-slate-50 transition flex items-center justify-between"
                >
                  <div className="flex items-center space-x-3">
                    <div className="p-2 bg-emerald-50 text-emerald-600 rounded-lg border border-emerald-100">
                      <FileSpreadsheet className="w-5 h-5" />
                    </div>
                    <div>
                      <p className="text-sm font-bold text-slate-900">{batch.filename}</p>
                      <p className="text-xs text-slate-500 mt-0.5 flex items-center space-x-2">
                        <Clock className="w-3 h-3 text-slate-400 mr-1" />
                        <span>{new Date(batch.created_at).toLocaleString()}</span>
                        <span>•</span>
                        <span className="font-semibold text-emerald-700">{batch.row_count} rows</span>
                        <span>•</span>
                        <span>{batch.source_invoice_count} invoices</span>
                      </p>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={() => handleDownloadBatch(batch)}
                    disabled={downloadingBatchId === batch.id}
                    className="inline-flex items-center px-3 py-1.5 bg-slate-100 hover:bg-slate-200 disabled:opacity-60 text-slate-700 rounded-lg text-xs font-semibold border border-slate-200 transition"
                  >
                    <Download className="w-3.5 h-3.5 mr-1" />
                    {downloadingBatchId === batch.id ? 'Downloading...' : 'Download'}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

