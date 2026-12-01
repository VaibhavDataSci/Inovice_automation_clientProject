import { useEffect, useState } from 'react';
import { X, AlertTriangle, Package, FileText } from 'lucide-react';
import { Invoice, ProductRow, ProductRowListResponse } from '../types';
import { apiFetch } from '../utils/api';

interface ExtractedProductsModalProps {
  invoice: Invoice | null;
  isOpen: boolean;
  onClose: () => void;
}

export default function ExtractedProductsModal({
  invoice,
  isOpen,
  onClose,
}: ExtractedProductsModalProps) {
  const [products, setProducts] = useState<ProductRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (isOpen && invoice) {
      fetchProducts();
    } else {
      setProducts([]);
      setError(null);
    }
  }, [isOpen, invoice]);

  const fetchProducts = async () => {
    if (!invoice) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch(`/api/invoices/${invoice.id}/products`);
      if (!res.ok) {
        throw new Error(`Failed to load extracted products (${res.status})`);
      }
      const data: ProductRowListResponse = await res.json();
      setProducts(data.items);
    } catch (err: any) {
      setError(err.message || 'Error fetching products');
    } finally {
      setLoading(false);
    }
  };

  if (!isOpen || !invoice) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm animate-in fade-in duration-150">
      <div className="bg-white rounded-xl shadow-2xl border border-slate-200 w-full max-w-5xl max-h-[90vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50">
          <div>
            <div className="flex items-center space-x-2">
              <Package className="w-5 h-5 text-indigo-600" />
              <h3 className="text-base font-semibold text-slate-900">
                Extracted Product Details
              </h3>
              <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                {products.length} {products.length === 1 ? 'Item' : 'Items'}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Source file: <span className="font-medium text-slate-700">{invoice.filename}</span>
            </p>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 text-slate-400 hover:text-slate-600 rounded-lg hover:bg-slate-200/60 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Invoice Metadata Strip */}
        <div className="px-6 py-3 bg-indigo-50/50 border-b border-indigo-100 grid grid-cols-2 md:grid-cols-4 gap-4 text-xs">
          <div>
            <span className="text-slate-500 block">Supplier</span>
            <span className="font-semibold text-slate-900 truncate block" title={invoice.supplier_name || '—'}>
              {invoice.supplier_name || '—'}
            </span>
            <span className="text-[10px] text-slate-500 block font-mono">
              GSTIN: {invoice.supplier_gstin || '—'}
            </span>
          </div>
          <div>
            <span className="text-slate-500 block">Invoice No / Date</span>
            <span className="font-semibold text-slate-900 block">
              {invoice.invoice_number || '—'}
            </span>
            <span className="text-[10px] text-slate-500 block">
              {invoice.invoice_date || '—'}
            </span>
          </div>
          <div>
            <span className="text-slate-500 block">Buyer</span>
            <span className="font-semibold text-slate-900 block truncate" title={invoice.buyer_name || '—'}>
              {invoice.buyer_name || '—'}
            </span>
            <span className="text-[10px] text-slate-500 block font-mono">
              GSTIN: {invoice.buyer_gstin || '—'}
            </span>
          </div>
          <div>
            <span className="text-slate-500 block">Taxable / Total (₹)</span>
            <span className="font-semibold text-slate-900 block font-mono">
              ₹{invoice.total_taxable_amount?.toLocaleString() ?? '—'}
            </span>
            <span className="text-[10px] text-slate-500 block font-mono">
              Total: ₹{invoice.total_invoice_amount?.toLocaleString() ?? '—'}
            </span>
          </div>
        </div>

        {/* Notice on Manual Entry fields */}
        <div className="px-6 py-2.5 bg-blue-50 border-b border-blue-100 flex items-center text-xs text-blue-800">
          <AlertTriangle className="w-4 h-4 text-blue-500 mr-2 flex-shrink-0" />
          <span>
            Please complete <strong>Brand</strong>, <strong>Group</strong>, and <strong>Sale Price</strong> for each product in the Review workspace before approving items for export.
          </span>
        </div>

        {/* Table Content */}
        <div className="flex-1 overflow-y-auto p-6">
          {loading ? (
            <div className="py-16 text-center">
              <div className="inline-block animate-spin rounded-full h-8 w-8 border-4 border-indigo-600 border-t-transparent mb-3" />
              <p className="text-sm font-medium text-slate-600">Loading extracted product rows...</p>
            </div>
          ) : error ? (
            <div className="p-4 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 text-sm">
              <p className="font-medium">Error loading products:</p>
              <p className="text-xs mt-1">{error}</p>
            </div>
          ) : products.length === 0 ? (
            <div className="py-12 text-center text-slate-400">
              <FileText className="w-10 h-10 mx-auto mb-2 text-slate-300" />
              <p className="text-sm font-medium">No product rows found for this invoice.</p>
            </div>
          ) : (
            <div className="border border-slate-200 rounded-lg overflow-x-auto shadow-sm">
              <table className="w-full text-xs text-left border-collapse">
                <thead className="bg-slate-100 text-slate-700 font-semibold border-b border-slate-200 uppercase tracking-wider text-[10px]">
                  <tr>
                    <th className="py-2.5 px-3">#</th>
                    <th className="py-2.5 px-3">Pg</th>
                    <th className="py-2.5 px-3">Product Name (Description)</th>
                    <th className="py-2.5 px-3">HSN/SAC</th>
                    <th className="py-2.5 px-3 text-right">Qty</th>
                    <th className="py-2.5 px-3">Unit</th>
                    <th className="py-2.5 px-3 text-right">List Rate (₹)</th>
                    <th className="py-2.5 px-3 text-right">Eff. Purchase Price (₹)</th>
                    <th className="py-2.5 px-3 text-right">GST %</th>
                    <th className="py-2.5 px-3 text-right">Taxable (₹)</th>
                    <th className="py-2.5 px-3 text-center">Review Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {products.map((p) => (
                    <tr key={p.id} className="hover:bg-slate-50/80 transition">
                      <td className="py-2.5 px-3 font-mono text-slate-400">{p.line_number}</td>
                      <td className="py-2.5 px-3 text-slate-500">p.{p.page_number}</td>
                      <td className="py-2.5 px-3 font-medium text-slate-900 max-w-xs truncate" title={p.product_name || ''}>
                        {p.product_name || '—'}
                      </td>
                      <td className="py-2.5 px-3 font-mono text-slate-600">{p.hsn_sac || '—'}</td>
                      <td className="py-2.5 px-3 text-right font-mono text-slate-800">{p.raw_quantity ?? '—'}</td>
                      <td className="py-2.5 px-3 text-slate-600">{p.unit || '—'}</td>
                      <td className="py-2.5 px-3 text-right font-mono text-slate-600">
                        {p.raw_list_price != null ? `₹${p.raw_list_price.toFixed(2)}` : '—'}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono font-semibold text-emerald-700 bg-emerald-50/30">
                        {p.purchase_price != null ? `₹${p.purchase_price.toFixed(2)}` : '—'}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono text-slate-600">
                        {p.gst_rate != null ? `${p.gst_rate}%` : '—'}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono font-semibold text-slate-900">
                        {p.raw_taxable_amount != null ? `₹${p.raw_taxable_amount.toLocaleString(undefined, { minimumFractionDigits: 2 })}` : '—'}
                      </td>
                      <td className="py-2.5 px-3 text-center">
                        <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-amber-50 text-amber-700 border border-amber-200">
                          {p.review_status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3 border-t border-slate-200 bg-slate-50 flex items-center justify-between text-xs text-slate-500">
          <div>
            Showing <strong className="text-slate-700">{products.length}</strong> extracted rows
          </div>
          <button
            onClick={onClose}
            className="px-4 py-2 bg-slate-200 hover:bg-slate-300 text-slate-700 font-medium rounded-lg transition"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
