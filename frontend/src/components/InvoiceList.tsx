import { useState } from 'react';
import {
  FileText,
  ExternalLink,
  Download,
  RotateCw,
  Trash2,
  Clock,
  CheckCircle,
  AlertCircle,
  Search,
  Filter,
  Sparkles,
  Package,
} from 'lucide-react';
import { Invoice } from '../types';
import ExtractedProductsModal from './ExtractedProductsModal';
import { apiFetch, downloadAuthenticatedFile, openAuthenticatedPdfInNewTab } from '../utils/api';

interface InvoiceListProps {
  invoices: Invoice[];
  statusSummary: Record<string, number>;
  selectedStatus: string;
  onStatusChange: (status: string) => void;
  onRefresh: () => void;
  loading: boolean;
  onOpenReview?: (invoice: Invoice) => void;
}

export default function InvoiceList({
  invoices,
  statusSummary,
  selectedStatus,
  onStatusChange,
  onRefresh,
  loading,
  onOpenReview,
}: InvoiceListProps) {
  const [searchTerm, setSearchTerm] = useState('');
  const [invoiceToDelete, setInvoiceToDelete] = useState<Invoice | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [extractingId, setExtractingId] = useState<string | null>(null);
  const [selectedInvoiceForProducts, setSelectedInvoiceForProducts] = useState<Invoice | null>(null);
  const [fileActionError, setFileActionError] = useState<string | null>(null);

  const handleViewPdf = async (inv: Invoice) => {
    setFileActionError(null);
    try {
      await openAuthenticatedPdfInNewTab(`/api/invoices/${inv.id}/file`);
    } catch (err: unknown) {
      setFileActionError(err instanceof Error ? err.message : 'Unable to open PDF.');
    }
  };

  const handleDownloadPdf = async (inv: Invoice) => {
    setFileActionError(null);
    try {
      await downloadAuthenticatedFile(`/api/invoices/${inv.id}/file?download=true`, inv.filename);
    } catch (err: unknown) {
      setFileActionError(err instanceof Error ? err.message : 'Unable to download PDF.');
    }
  };

  const formatFileSize = (bytes?: number): string => {
    if (!bytes) return '—';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  };

  const formatDate = (isoString: string): string => {
    try {
      const d = new Date(isoString);
      return d.toLocaleDateString(undefined, {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      });
    } catch {
      return isoString;
    }
  };

  const handleRetry = async (invoiceId: string) => {
    setRetryingId(invoiceId);
    try {
      const res = await apiFetch(`/api/invoices/${invoiceId}/retry`, { method: 'POST' });
      if (res.ok) {
        onRefresh();
      }
    } catch (err) {
      console.error('Failed to retry invoice:', err);
    } finally {
      setRetryingId(null);
    }
  };

  const pollExtractUntilComplete = async (inv: Invoice): Promise<void> => {
    const maxAttempts = 72; // ~3 minutes
    for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 2500));
      const statusRes = await apiFetch(`/api/invoices/${inv.id}/extract/status`);
      if (!statusRes.ok) {
        continue;
      }
      const statusData = await statusRes.json();
      if (
        statusData.processing_status === 'extracted' ||
        statusData.processing_status === 'needs_review' ||
        statusData.processing_status === 'verified'
      ) {
        const invRes = await apiFetch(`/api/invoices/${inv.id}`);
        const updatedInv = invRes.ok ? await invRes.json() : inv;
        onRefresh();
        setSelectedInvoiceForProducts({
          ...inv,
          ...updatedInv,
          processing_status: statusData.processing_status,
        });
        return;
      }
      if (statusData.processing_status === 'failed') {
        onRefresh();
        alert(`Extraction failed: ${statusData.error_message || 'Background OCR failed'}`);
        return;
      }
    }
    onRefresh();
    alert('OCR job is still running in the background. Refresh the queue shortly to view results.');
  };

  const handleExtract = async (inv: Invoice) => {
    setExtractingId(inv.id);
    try {
      const res = await apiFetch(`/api/invoices/${inv.id}/extract`, { method: 'POST' });
      if (res.status === 202) {
        onRefresh();
        await pollExtractUntilComplete(inv);
      } else if (res.ok) {
        const summary = await res.json();
        onRefresh();
        // Open modal showing extracted products
        setSelectedInvoiceForProducts({
          ...inv,
          supplier_name: summary.supplier_name,
          supplier_gstin: summary.supplier_gstin,
          invoice_number: summary.invoice_number,
          invoice_date: summary.invoice_date,
          buyer_name: summary.buyer_name,
          buyer_gstin: summary.buyer_gstin,
          total_taxable_amount: summary.total_taxable_amount,
          total_invoice_amount: summary.total_invoice_amount,
          processing_status: 'extracted',
        });
      } else {
        const errorData = await res.json().catch(() => ({}));
        alert(`Extraction failed: ${errorData.detail || 'Unknown error'}`);
        onRefresh();
      }
    } catch (err) {
      console.error('Failed to run extraction:', err);
      alert('Failed to connect to extraction service');
    } finally {
      setExtractingId(null);
    }
  };

  const handleDelete = async () => {
    if (!invoiceToDelete) return;
    setIsDeleting(true);
    try {
      const res = await apiFetch(`/api/invoices/${invoiceToDelete.id}`, { method: 'DELETE' });
      if (res.ok) {
        setInvoiceToDelete(null);
        onRefresh();
      }
    } catch (err) {
      console.error('Failed to delete invoice:', err);
    } finally {
      setIsDeleting(false);
    }
  };

  // Filter invoices based on search term
  const filteredInvoices = invoices.filter((inv) =>
    inv.filename.toLowerCase().includes(searchTerm.toLowerCase())
  );

  const filterTabs = [
    { id: 'all', label: 'All Invoices', count: Object.values(statusSummary).reduce((a, b) => a + b, 0) },
    { id: 'verified', label: 'Verified', count: statusSummary['verified'] || 0 },
    { id: 'needs_review', label: 'Needs Review', count: statusSummary['needs_review'] || 0 },
    { id: 'extracted', label: 'Data Extracted', count: statusSummary['extracted'] || 0 },
    { id: 'ready_for_ocr', label: 'Ready for Extraction', count: statusSummary['ready_for_ocr'] || 0 },
    { id: 'uploaded', label: 'Uploaded', count: statusSummary['uploaded'] || 0 },
    { id: 'queued', label: 'Queued', count: statusSummary['queued'] || 0 },
    { id: 'failed', label: 'Failed', count: statusSummary['failed'] || 0 },
  ];

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
      {/* Header & Controls */}
      <div className="p-6 border-b border-slate-100 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900 flex items-center">
            <FileText className="w-5 h-5 text-indigo-600 mr-2" />
            Invoice Queue
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Upload and manage supplier invoices. Extract product data and track processing status.
          </p>
        </div>

        {/* Search Input */}
        <div className="flex items-center space-x-3">
          <div className="relative">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search by filename..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="pl-9 pr-3 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500 w-64 transition"
            />
          </div>
        </div>
      </div>

      {/* File View / Download Error Banner */}
      {fileActionError && (
        <div className="mx-6 mt-4 p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-center justify-between">
          <div className="flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
            <span>{fileActionError}</span>
          </div>
          <button
            type="button"
            onClick={() => setFileActionError(null)}
            className="text-rose-500 hover:text-rose-700 font-semibold"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Filter Tabs */}
      <div className="px-6 pt-3 border-b border-slate-100 bg-slate-50/50 flex items-center space-x-2 overflow-x-auto">
        <Filter className="w-3.5 h-3.5 text-slate-400 mr-1" />
        {filterTabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => onStatusChange(tab.id)}
            className={`px-3 py-2 text-xs font-medium border-b-2 transition whitespace-nowrap flex items-center space-x-1.5 ${selectedStatus === tab.id
                ? 'border-indigo-600 text-indigo-600 font-semibold bg-white rounded-t-md'
                : 'border-transparent text-slate-500 hover:text-slate-800'
              }`}
          >
            <span>{tab.label}</span>
            <span
              className={`px-1.5 py-0.5 text-[10px] rounded-full font-semibold ${selectedStatus === tab.id ? 'bg-indigo-100 text-indigo-700' : 'bg-slate-200 text-slate-600'
                }`}
            >
              {tab.count}
            </span>
          </button>
        ))}
      </div>

      {/* Invoices Table */}
      <div className="overflow-x-auto">
        {loading ? (
          <div className="p-12 text-center text-xs text-slate-400">
            <div className="w-6 h-6 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mx-auto mb-2" />
            Loading invoices...
          </div>
        ) : filteredInvoices.length === 0 ? (
          <div className="p-12 text-center">
            <div className="w-12 h-12 rounded-full bg-slate-100 text-slate-400 flex items-center justify-center mx-auto mb-3">
              <FileText className="w-6 h-6" />
            </div>
            <p className="text-sm font-medium text-slate-700">No invoices found</p>
            <p className="text-xs text-slate-400 mt-1 max-w-sm mx-auto">
              {searchTerm
                ? `No documents match "${searchTerm}".`
                : 'Upload supplier PDF invoices above to see them in this queue.'}
            </p>
          </div>
        ) : (
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="bg-slate-50 text-slate-500 font-semibold border-b border-slate-100 uppercase tracking-wider text-[11px]">
                <th className="py-3 px-4">Invoice Document</th>
                <th className="py-3 px-4">Upload Timestamp</th>
                <th className="py-3 px-4 text-center">Pages</th>
                <th className="py-3 px-4">File Size</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filteredInvoices.map((inv) => (
                <tr key={inv.id} className="hover:bg-slate-50/70 transition">
                  {/* Filename & Hash */}
                  <td className="py-3 px-4">
                    <div className="flex items-center space-x-3">
                      <div className="w-8 h-8 rounded-lg bg-rose-50 text-rose-600 flex items-center justify-center shrink-0">
                        <FileText className="w-4 h-4" />
                      </div>
                      <div className="truncate max-w-xs md:max-w-sm">
                        <p className="font-semibold text-slate-900 truncate" title={inv.filename}>
                          {inv.filename}
                        </p>
                        <p className="text-[10px] text-slate-400 font-mono truncate" title={inv.file_hash}>
                          SHA: {inv.file_hash ? `${inv.file_hash.slice(0, 12)}...` : '—'}
                        </p>
                      </div>
                    </div>
                  </td>

                  {/* Upload Date */}
                  <td className="py-3 px-4 text-slate-600 whitespace-nowrap">
                    {formatDate(inv.created_at)}
                  </td>

                  {/* Page Count */}
                  <td className="py-3 px-4 text-center">
                    <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-slate-100 text-slate-700">
                      {inv.page_count} {inv.page_count === 1 ? 'page' : 'pages'}
                    </span>
                  </td>

                  {/* File Size */}
                  <td className="py-3 px-4 text-slate-600 font-medium whitespace-nowrap">
                    {formatFileSize(inv.file_size_bytes)}
                  </td>

                  {/* Status Badge */}
                  <td className="py-3 px-4 whitespace-nowrap">
                    {inv.processing_status === 'verified' && (
                      <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-emerald-100 text-emerald-800 border border-emerald-300">
                        <CheckCircle className="w-3 h-3 mr-1 text-emerald-600" />
                        Verified
                      </span>
                    )}
                    {inv.processing_status === 'needs_review' && (
                      <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-amber-50 text-amber-700 border border-amber-200">
                        <AlertCircle className="w-3 h-3 mr-1 text-amber-500" />
                        Needs Review
                      </span>
                    )}
                    {inv.processing_status === 'extracted' && (
                      <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                        <Sparkles className="w-3 h-3 mr-1 text-indigo-600" />
                        Extracted
                      </span>
                    )}
                    {inv.processing_status === 'processing' && (
                      <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                        <RotateCw className="w-3 h-3 mr-1 animate-spin text-indigo-600" />
                        Extracting Data...
                      </span>
                    )}
                    {inv.processing_status === 'ready_for_ocr' && (
                      <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                        <CheckCircle className="w-3 h-3 mr-1" />
                        Ready for Extraction
                      </span>
                    )}
                    {inv.processing_status === 'uploaded' && (
                      <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-slate-100 text-slate-700 border border-slate-200">
                        <Clock className="w-3 h-3 mr-1" />
                        Uploaded
                      </span>
                    )}
                    {inv.processing_status === 'queued' && (
                      <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-amber-50 text-amber-700 border border-amber-200">
                        <Clock className="w-3 h-3 mr-1" />
                        Queued
                      </span>
                    )}
                    {inv.processing_status === 'failed' && (
                      <span
                        className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-rose-50 text-rose-700 border border-rose-200"
                        title={inv.error_message || 'Processing failed'}
                      >
                        <AlertCircle className="w-3 h-3 mr-1" />
                        Failed
                      </span>
                    )}
                  </td>

                  {/* Actions */}
                  <td className="py-3 px-4 text-right whitespace-nowrap">
                    <div className="flex items-center justify-end space-x-1.5">
                      {/* Extract Data Trigger Button */}
                      {(inv.processing_status === 'ready_for_ocr' ||
                        inv.processing_status === 'uploaded' ||
                        inv.processing_status === 'failed') && (
                          <button
                            onClick={() => handleExtract(inv)}
                            disabled={extractingId === inv.id}
                            title="Extract invoice data"
                            className="inline-flex items-center px-2.5 py-1 bg-indigo-600 hover:bg-indigo-700 text-white rounded text-xs font-semibold shadow-xs transition disabled:opacity-50"
                          >
                            {extractingId === inv.id ? (
                              <>
                                <RotateCw className="w-3 h-3 mr-1 animate-spin" />
                                Extracting...
                              </>
                            ) : (
                              <>
                                <Sparkles className="w-3 h-3 mr-1" />
                                Extract Data
                              </>
                            )}
                          </button>
                        )}

                      {/* Review Invoice Button */}
                      {(inv.processing_status === 'extracted' ||
                        inv.processing_status === 'needs_review' ||
                        inv.processing_status === 'verified') && onOpenReview && (
                          <button
                            onClick={() => onOpenReview(inv)}
                            title="Open review and approval workspace"
                            className="inline-flex items-center px-2.5 py-1 bg-indigo-600 hover:bg-indigo-700 text-white rounded text-xs font-semibold shadow-2xs transition"
                          >
                            <Sparkles className="w-3 h-3 mr-1" />
                            Review Invoice
                          </button>
                        )}

                      {/* View Extracted Products Quick Modal Button */}
                      {(inv.processing_status === 'extracted' ||
                        inv.processing_status === 'needs_review' ||
                        inv.processing_status === 'verified') && (
                          <button
                            onClick={() => setSelectedInvoiceForProducts(inv)}
                            title="Quick View Extracted Line Items"
                            className="inline-flex items-center px-2 py-1 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded text-xs font-medium border border-slate-300 transition"
                          >
                            <Package className="w-3 h-3 mr-1" />
                            Quick View
                          </button>
                        )}

                      {/* View PDF */}
                      <button
                        type="button"
                        onClick={() => handleViewPdf(inv)}
                        title="View PDF in new tab"
                        className="p-1.5 text-slate-500 hover:text-indigo-600 hover:bg-slate-100 rounded transition"
                      >
                        <ExternalLink className="w-4 h-4" />
                      </button>

                      {/* Download PDF */}
                      <button
                        type="button"
                        onClick={() => handleDownloadPdf(inv)}
                        title="Download PDF"
                        className="p-1.5 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded transition"
                      >
                        <Download className="w-4 h-4" />
                      </button>

                      {/* Retry Button */}
                      {(inv.processing_status === 'failed' || inv.processing_status === 'uploaded') && (
                        <button
                          onClick={() => handleRetry(inv.id)}
                          disabled={retryingId === inv.id}
                          title="Re-queue for processing"
                          className="p-1.5 text-slate-500 hover:text-indigo-600 hover:bg-slate-100 rounded transition"
                        >
                          <RotateCw
                            className={`w-4 h-4 ${retryingId === inv.id ? 'animate-spin text-indigo-600' : ''}`}
                          />
                        </button>
                      )}

                      {/* Delete Button */}
                      <button
                        onClick={() => setInvoiceToDelete(inv)}
                        title="Delete invoice"
                        className="p-1.5 text-slate-400 hover:text-rose-600 hover:bg-rose-50 rounded transition"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Delete Confirmation Modal */}
      {invoiceToDelete && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-xl max-w-sm w-full p-6 shadow-xl border border-slate-200">
            <div className="flex items-start space-x-3">
              <div className="w-10 h-10 rounded-full bg-rose-100 text-rose-600 flex items-center justify-center shrink-0">
                <Trash2 className="w-5 h-5" />
              </div>
              <div className="flex-1">
                <h3 className="text-sm font-bold text-slate-900">Delete Invoice?</h3>
                <p className="text-xs text-slate-500 mt-1">
                  This will permanently delete{' '}
                  <span className="font-semibold text-slate-800">{invoiceToDelete.filename}</span> and purge the
                  original file from storage.
                </p>

                <div className="mt-5 flex items-center justify-end space-x-2">
                  <button
                    onClick={() => setInvoiceToDelete(null)}
                    disabled={isDeleting}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-50 transition"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={handleDelete}
                    disabled={isDeleting}
                    className="px-3 py-1.5 rounded-lg bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700 transition"
                  >
                    {isDeleting ? 'Deleting...' : 'Delete Permanently'}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Extracted Products Inspection Modal */}
      <ExtractedProductsModal
        invoice={selectedInvoiceForProducts}
        isOpen={!!selectedInvoiceForProducts}
        onClose={() => setSelectedInvoiceForProducts(null)}
      />
    </div>
  );
}

