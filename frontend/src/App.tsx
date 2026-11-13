import { useEffect, useState, useCallback } from 'react';
import {
  FileSpreadsheet,
  RefreshCw,
  ShieldCheck,
  CheckCircle2,
  AlertCircle,
  Database,
  HardDrive,
} from 'lucide-react';
import UploadZone from './components/UploadZone';
import InvoiceList from './components/InvoiceList';
import ReviewWorkspace from './components/ReviewWorkspace';
import ExportDashboard from './components/ExportDashboard';
import { Invoice, InvoiceListResponse, HealthStatus } from './types';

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
                Supplier Invoice to Excel Automation
              </h1>
              <p className="text-xs text-slate-500">
                Phase 5: Exact 29-Column Master Data Export Engine • Authoritative Template Cloner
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
              Phase 5 Active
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
          {/* Core Infrastructure & System Diagnostics */}
          <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm">
            <div className="flex items-center justify-between pb-4 border-b border-slate-100">
              <h2 className="text-base font-semibold text-slate-900 flex items-center">
                <ShieldCheck className="w-5 h-5 text-indigo-600 mr-2" />
                Infrastructure Status
              </h2>
              {lastRefreshed && (
                <span className="text-xs text-slate-400">Last synchronized: {lastRefreshed}</span>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-4">
              {/* FastAPI Backend */}
              <div className="p-4 rounded-lg bg-slate-50 border border-slate-100 flex items-start space-x-3">
                {healthLoading ? (
                  <div className="w-5 h-5 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mt-0.5" />
                ) : health?.status === 'healthy' ? (
                  <CheckCircle2 className="w-5 h-5 text-emerald-500 mt-0.5" />
                ) : (
                  <AlertCircle className="w-5 h-5 text-rose-500 mt-0.5" />
                )}
                <div>
                  <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">FastAPI Backend</p>
                  <p className="text-sm font-medium text-slate-900 mt-0.5">
                    {healthLoading
                      ? 'Connecting...'
                      : health?.status === 'healthy'
                      ? 'Connected & Operational'
                      : healthError || 'Offline'}
                  </p>
                  <p className="text-xs text-slate-400 mt-1">API Port: 8000</p>
                </div>
              </div>

              {/* Database Layer */}
              <div className="p-4 rounded-lg bg-slate-50 border border-slate-100 flex items-start space-x-3">
                <Database className="w-5 h-5 text-blue-500 mt-0.5" />
                <div>
                  <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Database Layer</p>
                  <p className="text-sm font-medium text-slate-900 mt-0.5">
                    {healthLoading
                      ? 'Checking...'
                      : health?.database === 'connected'
                      ? 'SQLite (Postgres Compatible)'
                      : 'Disconnected'}
                  </p>
                  <p className="text-xs text-slate-400 mt-1">SQLAlchemy 2.0 ORM</p>
                </div>
              </div>

              {/* Persistent Storage */}
              <div className="p-4 rounded-lg bg-slate-50 border border-slate-100 flex items-start space-x-3">
                <HardDrive className="w-5 h-5 text-amber-500 mt-0.5" />
                <div>
                  <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">PDF Storage</p>
                  <p className="text-sm font-medium text-slate-900 mt-0.5">
                    {healthLoading
                      ? 'Checking...'
                      : health?.storage.initialized
                      ? `Local Persistent (${health.storage.backend})`
                      : 'Uninitialized'}
                  </p>
                  <p className="text-xs text-slate-400 mt-1">StorageService Abstraction</p>
                </div>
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

          {/* 29-Column Master Data Export Engine */}
          <ExportDashboard
            invoices={invoices}
            onOpenReview={(inv) => setReviewingInvoice(inv)}
          />
        </main>
      )}

      {/* Footer */}
      <footer className="bg-white border-t border-slate-200 px-6 py-4 text-center text-xs text-slate-400">
        Supplier Tax Invoice Automation • Phase 5: Exact 29-Column Excel Export Engine • Authoritative Template Clone
      </footer>
    </div>
  );
}
