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
  ExternalLink,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import {
  StoreExportPreviewResponse,
  StoreExportBatchResponse,
  StoreExportGenerateRequest,
} from '../types';
import { apiFetch, downloadAuthenticatedFile } from '../utils/api';

interface StoreExportDashboardProps {
  dataVersion?: number;
  onNavigateToStore?: (storeId: string) => void;
}

export default function StoreExportDashboard({
  dataVersion = 0,
  onNavigateToStore,
}: StoreExportDashboardProps) {
  // Active tab: 'export' | 'history'
  const [activeTab, setActiveTab] = useState<'export' | 'history'>('export');

  // Preview state
  const [preview, setPreview] = useState<StoreExportPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState<boolean>(false);
  const [selectedStoreIds, setSelectedStoreIds] = useState<Set<string>>(new Set());
  const [expandedPreviewStoreId, setExpandedPreviewStoreId] = useState<string | null>(null);

  // Generation state
  const [isExporting, setIsExporting] = useState<boolean>(false);
  const [latestBatch, setLatestBatch] = useState<StoreExportBatchResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // History state
  const [history, setHistory] = useState<StoreExportBatchResponse[]>([]);
  const [historyLoading, setHistoryLoading] = useState<boolean>(false);
  const [downloadingBatchId, setDownloadingBatchId] = useState<string | null>(null);

  const handleDownloadStoreBatch = async (batch: StoreExportBatchResponse) => {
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

  // -------------------------------------------------------------------------
  // Load Preview
  // -------------------------------------------------------------------------
  const fetchPreview = useCallback(async () => {
    setPreviewLoading(true);
    setErrorMessage(null);
    try {
      const res = await apiFetch('/api/export/stores/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Failed to load store export preview');
      }
      const data: StoreExportPreviewResponse = await res.json();
      setPreview(data);

      // Auto-select all eligible stores by default
      const eligibleIds = new Set(
        data.items.filter((item) => item.is_eligible).map((item) => item.store_id)
      );
      setSelectedStoreIds(eligibleIds);
    } catch (err: unknown) {
      setErrorMessage(err instanceof Error ? err.message : 'Error fetching preview');
    } finally {
      setPreviewLoading(false);
    }
  }, []);

  // -------------------------------------------------------------------------
  // Load History
  // -------------------------------------------------------------------------
  const fetchHistory = useCallback(async () => {
    setHistoryLoading(true);
    try {
      const res = await apiFetch('/api/export/stores/batches');
      if (res.ok) {
        const data = await res.json();
        setHistory(data.batches);
      }
    } catch (err) {
      console.error('Failed to load store export history:', err);
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab === 'export') {
      fetchPreview();
    } else {
      fetchHistory();
    }
  }, [activeTab, fetchPreview, fetchHistory, dataVersion]);

  // -------------------------------------------------------------------------
  // Selection Handlers
  // -------------------------------------------------------------------------
  const toggleSelectStore = (storeId: string) => {
    setSelectedStoreIds((prev) => {
      const next = new Set(prev);
      if (next.has(storeId)) {
        next.delete(storeId);
      } else {
        next.add(storeId);
      }
      return next;
    });
  };

  const handleSelectAllEligible = () => {
    if (!preview) return;
    const eligibleIds = new Set(
      preview.items.filter((item) => item.is_eligible).map((item) => item.store_id)
    );
    setSelectedStoreIds(eligibleIds);
  };

  const handleDeselectAll = () => {
    setSelectedStoreIds(new Set());
  };

  // -------------------------------------------------------------------------
  // Generate Export
  // -------------------------------------------------------------------------
  const handleGenerateExport = async () => {
    if (selectedStoreIds.size === 0) return;
    setIsExporting(true);
    setErrorMessage(null);

    try {
      const payload: StoreExportGenerateRequest = {
        store_ids: Array.from(selectedStoreIds),
        exported_by: 'Operator',
      };

      const res = await apiFetch('/api/export/stores/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errorData = await res.json();
        throw new Error(errorData.detail || 'Failed to generate store export workbook');
      }

      const batchData: StoreExportBatchResponse = await res.json();
      setLatestBatch(batchData);
      // Refresh preview to reflect any status changes
      fetchPreview();
    } catch (err: unknown) {
      setErrorMessage(err instanceof Error ? err.message : 'Unknown export error');
    } finally {
      setIsExporting(false);
    }
  };

  // Selected eligible count
  const selectedEligibleCount = preview
    ? preview.items.filter((item) => item.is_eligible && selectedStoreIds.has(item.store_id)).length
    : 0;

  return (
    <div className="space-y-6">
      {/* Header & Mode Tabs */}
      <div className="flex items-center justify-between border-b border-slate-200 pb-4">
        <div>
          <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
            <FileSpreadsheet className="w-5 h-5 text-indigo-600" />
            Store Export — cust.xlsx (Client Import)
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Export approved supplier profiles into the authoritative 18-column Excel format.
          </p>
        </div>

        <div className="flex items-center space-x-2">
          <div className="inline-flex rounded-lg border border-slate-200 p-0.5 bg-slate-100">
            <button
              onClick={() => setActiveTab('export')}
              className={`px-3 py-1.5 text-xs font-semibold rounded-md transition ${activeTab === 'export'
                  ? 'bg-white text-indigo-700 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
                }`}
            >
              Export Workbook
            </button>
            <button
              onClick={() => setActiveTab('history')}
              className={`px-3 py-1.5 text-xs font-semibold rounded-md transition flex items-center gap-1.5 ${activeTab === 'history'
                  ? 'bg-white text-indigo-700 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
                }`}
            >
              <History className="w-3.5 h-3.5" />
              Batch History
              {history.length > 0 && (
                <span className="ml-1 px-1.5 py-0.2 rounded-full bg-slate-200 text-slate-700 text-[10px] font-bold">
                  {history.length}
                </span>
              )}
            </button>
          </div>

          <button
            onClick={activeTab === 'export' ? fetchPreview : fetchHistory}
            disabled={previewLoading || historyLoading}
            className="p-1.5 text-slate-500 hover:text-slate-700 rounded-lg hover:bg-slate-100 transition border border-slate-200"
            title="Refresh"
          >
            <RotateCw
              className={`w-4 h-4 ${previewLoading || historyLoading ? 'animate-spin' : ''}`}
            />
          </button>
        </div>
      </div>

      {/* Error Message */}
      {errorMessage && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-start gap-2.5">
          <AlertTriangle className="w-4 h-4 text-rose-600 flex-shrink-0 mt-0.5" />
          <div className="flex-1">
            <p className="font-bold">Export Error</p>
            <p className="mt-0.5">{errorMessage}</p>
          </div>
          <button
            onClick={() => setErrorMessage(null)}
            className="text-rose-400 hover:text-rose-700 font-bold"
          >
            ✕
          </button>
        </div>
      )}

      {/* Success Download Banner */}
      {latestBatch && (
        <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-900 shadow-xs flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-emerald-600 text-white">
              <CheckCircle2 className="w-5 h-5" />
            </div>
            <div>
              <p className="font-bold text-sm">Workbook Generated Successfully!</p>
              <p className="text-emerald-700 mt-0.5">
                <span className="font-mono font-medium">{latestBatch.filename}</span> &bull;{' '}
                {latestBatch.store_count} supplier{latestBatch.store_count !== 1 ? 's' : ''} exported to{' '}
                <span className="font-semibold">Client Import</span>.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => handleDownloadStoreBatch(latestBatch)}
            disabled={downloadingBatchId === latestBatch.id}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-700 text-white font-bold hover:bg-emerald-800 disabled:opacity-60 transition shadow-sm text-xs flex-shrink-0"
          >
            <Download className="w-4 h-4" /> {downloadingBatchId === latestBatch.id ? 'Downloading...' : 'Download .xlsx'}
          </button>
        </div>
      )}

      {/* TAB 1: EXPORT WORKBOOK */}
      {activeTab === 'export' && (
        <div className="space-y-5">
          {/* Summary Cards */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
              <div className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                Total Evaluated
              </div>
              <div className="text-2xl font-black text-slate-800 mt-1">
                {preview ? preview.total_selected : 0}
              </div>
              <p className="text-[11px] text-slate-400 mt-0.5">All suppliers in the system</p>
            </div>

            <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
              <div className="text-xs font-semibold text-emerald-600 uppercase tracking-wider flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5" />
                Eligible & Approved
              </div>
              <div className="text-2xl font-black text-emerald-700 mt-1">
                {preview ? preview.eligible_count : 0}
              </div>
              <p className="text-[11px] text-emerald-600/80 mt-0.5">
                Approved and pass 4 mandatory fields
              </p>
            </div>

            <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
              <div className="text-xs font-semibold text-amber-600 uppercase tracking-wider flex items-center gap-1.5">
                <AlertTriangle className="w-3.5 h-3.5" />
                Blocked / Excluded
              </div>
              <div className="text-2xl font-black text-amber-700 mt-1">
                {preview ? preview.blocked_count : 0}
              </div>
              <p className="text-[11px] text-amber-600/80 mt-0.5">
                Pending review or missing mandatory fields
              </p>
            </div>
          </div>

          {/* Action Bar */}
          <div className="flex items-center justify-between p-4 bg-slate-50 rounded-xl border border-slate-200 gap-4 flex-wrap">
            <div className="flex items-center gap-3">
              <button
                onClick={handleSelectAllEligible}
                className="text-xs font-semibold text-indigo-700 hover:text-indigo-900 inline-flex items-center gap-1"
              >
                <CheckSquare className="w-3.5 h-3.5" /> Select All Eligible
              </button>
              <span className="text-slate-300">|</span>
              <button
                onClick={handleDeselectAll}
                className="text-xs font-semibold text-slate-600 hover:text-slate-800 inline-flex items-center gap-1"
              >
                <Square className="w-3.5 h-3.5" /> Deselect All
              </button>
              <span className="text-xs text-slate-500 ml-2">
                Selected:{' '}
                <strong className="text-slate-800">{selectedEligibleCount}</strong> eligible store
                {selectedEligibleCount !== 1 ? 's' : ''}
              </span>
            </div>

            <button
              onClick={handleGenerateExport}
              disabled={selectedEligibleCount === 0 || isExporting}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-indigo-600 text-white font-bold text-xs hover:bg-indigo-700 transition shadow-sm disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {isExporting ? (
                <>
                  <RotateCw className="w-4 h-4 animate-spin" />
                  Generating Workbook…
                </>
              ) : (
                <>
                  <Sparkles className="w-4 h-4" />
                  Generate cust.xlsx ({selectedEligibleCount})
                </>
              )}
            </button>
          </div>

          {/* Table of Preview Items */}
          {previewLoading ? (
            <div className="p-12 text-center text-slate-400">
              <RotateCw className="w-6 h-6 animate-spin mx-auto mb-2 text-indigo-500" />
              Loading export preview…
            </div>
          ) : !preview || preview.items.length === 0 ? (
            <div className="p-12 text-center bg-white rounded-xl border border-slate-200">
              <FileSpreadsheet className="w-10 h-10 text-slate-300 mx-auto mb-2" />
              <p className="text-sm font-semibold text-slate-700">No Supplier Records to Export</p>
              <p className="text-xs text-slate-400 mt-1">
                Upload supplier invoices and review supplier details before generating an export.
              </p>
            </div>
          ) : (
            <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-xs">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold">
                    <tr>
                      <th className="p-3 w-10 text-center">Select</th>
                      <th className="p-3">Supplier Name & GSTIN</th>
                      <th className="p-3">Eligibility Status</th>
                      <th className="p-3">Export Document No.</th>
                      <th className="p-3">Mandatory Fields</th>
                      <th className="p-3 text-right">Details</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {preview.items.map((item) => {
                      const isSelected = selectedStoreIds.has(item.store_id);
                      const isExpanded = expandedPreviewStoreId === item.store_id;

                      return (
                        <tr
                          key={item.store_id}
                          className={`hover:bg-slate-50/70 transition ${!item.is_eligible ? 'bg-slate-50/40 opacity-80' : ''
                            }`}
                        >
                          {/* Selection Checkbox */}
                          <td className="p-3 text-center">
                            <input
                              type="checkbox"
                              checked={isSelected}
                              disabled={!item.is_eligible}
                              onChange={() => toggleSelectStore(item.store_id)}
                              className="w-4 h-4 rounded text-indigo-600 focus:ring-indigo-500 cursor-pointer disabled:cursor-not-allowed"
                            />
                          </td>

                          {/* Supplier Name & GSTIN */}
                          <td className="p-3">
                            <button
                              onClick={() => onNavigateToStore?.(item.store_id)}
                              className="font-bold text-slate-900 hover:text-indigo-600 transition flex items-center gap-1.5 text-left"
                              title="Click to review supplier profile"
                            >
                              <span>{item.full_name}</span>
                              <ExternalLink className="w-3 h-3 text-slate-400 flex-shrink-0" />
                            </button>
                            <div className="font-mono text-slate-500 text-[11px] mt-0.5">
                              {item.gstin ? `GSTIN: ${item.gstin}` : 'No GSTIN'}
                            </div>
                          </td>

                          {/* Eligibility Status */}
                          <td className="p-3">
                            {item.is_eligible ? (
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                                <CheckCircle2 className="w-3 h-3 text-emerald-600" />
                                Ready for Export
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-rose-50 text-rose-700 border border-rose-200">
                                <XCircle className="w-3 h-3 text-rose-600" />
                                Excluded
                              </span>
                            )}
                          </td>

                          {/* Export Document No. */}
                          <td className="p-3">
                            <div className="font-mono font-medium text-slate-800">
                              {item.selected_document_no || '—'}
                            </div>
                            <div className="text-slate-400 text-[10px]">
                              {item.selected_document_type || 'Tax Invoice'}
                            </div>
                          </td>

                          {/* Mandatory Fields */}
                          <td className="p-3">
                            {item.missing_fields.length === 0 ? (
                              <span className="text-emerald-600 font-medium flex items-center gap-1">
                                <CheckCircle2 className="w-3 h-3" /> All 5 present
                              </span>
                            ) : (
                              <div className="text-rose-600 font-medium">
                                {item.missing_fields.map((issue, idx) => (
                                  <div key={idx} className="text-[11px]">
                                    &bull; {issue}
                                  </div>
                                ))}
                              </div>
                            )}
                          </td>

                          {/* Expandable Mapped Values */}
                          <td className="p-3 text-right">
                            <button
                              onClick={() =>
                                setExpandedPreviewStoreId(isExpanded ? null : item.store_id)
                              }
                              className="text-xs font-semibold text-slate-600 hover:text-slate-900 inline-flex items-center gap-1"
                            >
                              Mapped Values{' '}
                              {isExpanded ? (
                                <ChevronUp className="w-3 h-3" />
                              ) : (
                                <ChevronDown className="w-3 h-3" />
                              )}
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {/* Expandable Mapped Columns Detail View */}
              {expandedPreviewStoreId && (
                <div className="p-4 bg-slate-900 text-slate-200 text-xs font-mono border-t border-slate-700">
                  <div className="flex items-center justify-between mb-2">
                    <span className="font-bold text-slate-100">
                      18-Column Export Mapping Preview:
                    </span>
                    <button
                      onClick={() => setExpandedPreviewStoreId(null)}
                      className="text-slate-400 hover:text-white"
                    >
                      Close
                    </button>
                  </div>
                  <pre className="overflow-x-auto whitespace-pre-wrap leading-relaxed text-[11px]">
                    {JSON.stringify(
                      preview.items.find((i) => i.store_id === expandedPreviewStoreId)?.mapped_values,
                      null,
                      2
                    )}
                  </pre>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: EXPORT BATCH HISTORY */}
      {activeTab === 'history' && (
        <div className="space-y-4">
          {historyLoading ? (
            <div className="p-12 text-center text-slate-400">
              <RotateCw className="w-6 h-6 animate-spin mx-auto mb-2 text-indigo-500" />
              Loading history…
            </div>
          ) : history.length === 0 ? (
            <div className="p-12 text-center bg-white rounded-xl border border-slate-200">
              <History className="w-10 h-10 text-slate-300 mx-auto mb-2" />
              <p className="text-sm font-semibold text-slate-700">No Export History</p>
              <p className="text-xs text-slate-400 mt-1">
                Generated Store workbooks will appear here with full download history.
              </p>
            </div>
          ) : (
            <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-xs">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold">
                    <tr>
                      <th className="p-3">File Name</th>
                      <th className="p-3">Stores Exported</th>
                      <th className="p-3">Created Date</th>
                      <th className="p-3">Exported By</th>
                      <th className="p-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {history.map((batch) => (
                      <tr key={batch.id} className="hover:bg-slate-50/70 transition">
                        <td className="p-3">
                          <div className="font-mono font-bold text-slate-800 flex items-center gap-1.5">
                            <FileSpreadsheet className="w-3.5 h-3.5 text-indigo-600" />
                            {batch.filename}
                          </div>
                        </td>
                        <td className="p-3">
                          <span className="font-bold text-slate-800">{batch.store_count}</span> supplier
                          {batch.store_count !== 1 ? 's' : ''}
                        </td>
                        <td className="p-3 text-slate-500">
                          <div className="flex items-center gap-1">
                            <Clock className="w-3 h-3 text-slate-400" />
                            {new Date(batch.created_at).toLocaleString()}
                          </div>
                        </td>
                        <td className="p-3 text-slate-600">{batch.exported_by || 'Operator'}</td>
                        <td className="p-3 text-right">
                          <button
                            type="button"
                            onClick={() => handleDownloadStoreBatch(batch)}
                            disabled={downloadingBatchId === batch.id}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-50 border border-indigo-200 text-indigo-700 font-bold hover:bg-indigo-100 disabled:opacity-60 transition shadow-2xs"
                          >
                            <Download className="w-3.5 h-3.5" /> {downloadingBatchId === batch.id ? 'Downloading...' : 'Download'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
