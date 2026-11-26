import { useEffect, useState, useCallback } from 'react';
import {
  FileSpreadsheet,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  Activity,
  Building2,
  Package,
} from 'lucide-react';
import UploadZone from './components/UploadZone';
import InvoiceList from './components/InvoiceList';
import ReviewWorkspace from './components/ReviewWorkspace';
import ExportDashboard from './components/ExportDashboard';
import StoreWorkspace from './components/StoreWorkspace';
import { Invoice, InvoiceListResponse, HealthStatus } from './types';

type ActiveTab = 'products' | 'stores';

export default function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthLoading, setHealthLoading] = useState<boolean>(true);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [statusSummary, setStatusSummary] = useState<Record<string, number>>({});
  const [selectedStatus, setSelectedStatus] = useState<string>('all');
  const [invoicesLoading, setInvoicesLoading] = useState<boolean>(true);
  const [lastRefreshed, setLastRefreshed] = useState<string>('');
  const [reviewingInvoice, setReviewingInvoice] = useState<Invoice | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>('products');
  const [dataVersion, setDataVersion] = useState<number>(0);

  const checkHealth = async () => {
    setHealthLoading(true);
    setHealthError(null);
    try {
      const res = await fetch('/api/health');
      if (!res.ok) throw new Error(`HTTP error! status: ${res.status}`);
      const data: HealthStatus = await res.json();
      setHealth(data);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to connect to backend';
      setHealthError(msg);
      setHealth(null);
    } finally {
      setHealthLoading(false);
    }
  };

  const fetchInvoices = useCallback(async () => {
    setInvoicesLoading(true);
    try {
      const url =
        selectedStatus && selectedStatus !== 'all'
          ? `/api/invoices?status=${selectedStatus}`
          : '/api/invoices';
      const res = await fetch(url);
      if (res.ok) {
        const data: InvoiceListResponse = await res.json();
        setInvoices(data.items);
        setStatusSummary(data.status_summary);
        setLastRefreshed(new Date().toLocaleTimeString());
        setDataVersion((v) => v + 1);
        setReviewingInvoice((prev) => {
          if (!prev) return null;
          if (selectedStatus !== 'all') return prev;
          return data.items.find((inv) => inv.id === prev.id) ?? null;
        });
      }
    } catch (err) {
      console.error('Failed to fetch invoices:', err);
    } finally {
      setInvoicesLoading(false);
    }
  }, [selectedStatus]);

  useEffect(() => {
    checkHealth();
  }, []);

  useEffect(() => {
    fetchInvoices();
  }, [fetchInvoices]);

  const handleRefreshAll = () => {
    checkHealth();
    fetchInvoices();
  };

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col font-sans">
      {/* Header */}
      <header className="bg-white border-b border-slate-200 px-6 py-4 shadow-sm sticky top-0 z-30">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center space-x-3">
            <div className="bg-emerald-600 p-2.5 rounded-xl text-white shadow-sm">
              <FileSpreadsheet className="w-6 h-6" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-slate-900 tracking-tight">
                Supplier Invoice to Excel
              </h1>
              <p className="text-xs text-slate-500">
                Manage supplier invoices, review extracted products and export structured Excel files.
              </p>
            </div>
          </div>

          <div className="flex items-center space-x-3">
            <button
              onClick={handleRefreshAll}
              disabled={healthLoading || invoicesLoading}
              className="inline-flex items-center px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition shadow-sm"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 mr-1.5 ${healthLoading || invoicesLoading ? 'animate-spin' : ''}`}
              />
              Refresh Data
            </button>
            <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800 border border-emerald-200">
              {healthLoading ? 'Checking...' : health?.status === 'healthy' ? '● System Ready' : '● Offline'}
            </span>
          </div>
        </div>
      </header>

      {/* Main Workspace or Review Workspace */}
      {reviewingInvoice ? (
        <ReviewWorkspace
          invoice={reviewingInvoice}
          onBack={() => setReviewingInvoice(null)}
          onInvoiceUpdated={fetchInvoices}
        />
      ) : (
        <main className="max-w-7xl mx-auto px-6 py-8 flex-1 w-full space-y-6">
          {/* System Status */}
          <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-3">
                <Activity className="w-5 h-5 text-indigo-600" />
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">System Status</h2>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {healthLoading
                      ? 'Connecting to application services...'
                      : health?.status === 'healthy'
                      ? 'All systems operational. Ready to process invoices.'
                      : healthError || 'Unable to connect. Please check that the application is running.'}
                  </p>
                </div>
              </div>
              <div className="flex items-center space-x-2">
                {healthLoading ? (
                  <div className="w-4 h-4 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin" />
                ) : health?.status === 'healthy' ? (
                  <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800 border border-emerald-200">
                    <CheckCircle2 className="w-3.5 h-3.5 mr-1.5 text-emerald-600" />
                    Ready
                  </span>
                ) : (
                  <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-semibold bg-rose-100 text-rose-800 border border-rose-200">
                    <AlertCircle className="w-3.5 h-3.5 mr-1.5 text-rose-600" />
                    Offline
                  </span>
                )}
                {lastRefreshed && (
                  <span className="text-xs text-slate-400">Updated: {lastRefreshed}</span>
                )}
              </div>
            </div>
          </div>

          {/* Upload Zone Section */}
          <UploadZone onUploadComplete={fetchInvoices} />

          {/* Invoice Management & Queue Section */}
          <InvoiceList
            invoices={invoices}
            statusSummary={statusSummary}
            selectedStatus={selectedStatus}
            onStatusChange={setSelectedStatus}
            onRefresh={fetchInvoices}
            loading={invoicesLoading}
            onOpenReview={(inv) => setReviewingInvoice(inv)}
          />

          {/* Workflow Tabs: Product Details | Store Details */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="flex border-b border-slate-100">
              <button
                onClick={() => setActiveTab('products')}
                className={`flex items-center gap-2 px-5 py-3 text-sm font-medium border-b-2 transition ${
                  activeTab === 'products'
                    ? 'border-emerald-600 text-emerald-700 bg-emerald-50'
                    : 'border-transparent text-slate-500 hover:text-slate-700 hover:bg-slate-50'
                }`}
              >
                <Package className="w-4 h-4" />
                Product Details
              </button>
              <button
                onClick={() => setActiveTab('stores')}
                className={`flex items-center gap-2 px-5 py-3 text-sm font-medium border-b-2 transition ${
                  activeTab === 'stores'
                    ? 'border-indigo-600 text-indigo-700 bg-indigo-50'
                    : 'border-transparent text-slate-500 hover:text-slate-700 hover:bg-slate-50'
                }`}
              >
                <Building2 className="w-4 h-4" />
                Store Details
              </button>
            </div>
            <div className="p-0">
              {activeTab === 'products' ? (
                <div className="p-5">
                  <ExportDashboard
                    invoices={invoices}
                    dataVersion={dataVersion}
                    onOpenReview={(inv) => setReviewingInvoice(inv)}
                  />
                </div>
              ) : (
                <StoreWorkspace dataVersion={dataVersion} />
              )}
            </div>
          </div>
        </main>
      )}

      {/* Footer */}
      <footer className="bg-white border-t border-slate-200 px-6 py-4 text-center text-xs text-slate-400">
        Supplier Invoice to Excel Automation
      </footer>
    </div>
  );
}
