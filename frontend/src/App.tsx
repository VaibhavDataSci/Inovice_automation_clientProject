import { useEffect, useState, useCallback } from 'react';
import {
  FileSpreadsheet,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  Activity,
  Building2,
  Package,
  LogOut,
  Users,
  KeyRound,
  Shield,
} from 'lucide-react';
import UploadZone from './components/UploadZone';
import InvoiceList from './components/InvoiceList';
import ReviewWorkspace from './components/ReviewWorkspace';
import ExportDashboard from './components/ExportDashboard';
import StoreWorkspace from './components/StoreWorkspace';
import LoginPage from './components/LoginPage';
import { ChangePasswordModal, AdminUsersModal } from './components/AccountAndUsersModals';
import { Invoice, InvoiceListResponse, HealthStatus, AuthUser, AuthSessionResponse } from './types';
import { apiFetch, resolveApiUrl, setMemoryCsrfToken, setUnauthorizedHandler } from './utils/api';

type ActiveTab = 'products' | 'stores';

export default function App() {
  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [authChecking, setAuthChecking] = useState<boolean>(true);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [isChangePasswordOpen, setIsChangePasswordOpen] = useState<boolean>(false);
  const [isAdminUsersOpen, setIsAdminUsersOpen] = useState<boolean>(false);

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

  // Restore active session on initial page load / refresh
  useEffect(() => {
    setUnauthorizedHandler((reason) => {
      setAuthUser(null);
      setReviewingInvoice(null);
      setInvoices([]);
      setIsAdminUsersOpen(false);
      setIsChangePasswordOpen(false);
      setSessionNotice(reason || 'Your session has expired. Please sign in again.');
    });

    const restoreSession = async () => {
      setAuthChecking(true);
      try {
        const res = await fetch(resolveApiUrl('/api/auth/me'), { credentials: 'include' });
        if (res.ok) {
          const data: AuthSessionResponse = await res.json();
          setMemoryCsrfToken(data.csrf_token);
          setAuthUser(data.user);
          setSessionNotice(null);
        } else {
          setMemoryCsrfToken(null);
          setAuthUser(null);
        }
      } catch {
        setMemoryCsrfToken(null);
        setAuthUser(null);
      } finally {
        setAuthChecking(false);
      }
    };

    restoreSession();
    return () => setUnauthorizedHandler(null);
  }, []);

  const checkHealth = useCallback(async () => {
    setHealthLoading(true);
    setHealthError(null);
    try {
      const res = await apiFetch('/api/health');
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
  }, []);

  const fetchInvoices = useCallback(async () => {
    if (!authUser) return;
    setInvoicesLoading(true);
    try {
      const url =
        selectedStatus && selectedStatus !== 'all'
          ? `/api/invoices?status=${selectedStatus}`
          : '/api/invoices';
      const res = await apiFetch(url);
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
  }, [selectedStatus, authUser]);

  useEffect(() => {
    if (authUser) {
      checkHealth();
    }
  }, [authUser, checkHealth]);

  useEffect(() => {
    if (authUser) {
      fetchInvoices();
    }
  }, [authUser, fetchInvoices]);

  const handleRefreshAll = () => {
    checkHealth();
    fetchInvoices();
  };

  const handleLoginSuccess = (session: AuthSessionResponse) => {
    setMemoryCsrfToken(session.csrf_token);
    setAuthUser(session.user);
    setSessionNotice(null);
    if (session.user.must_change_password) {
      setIsChangePasswordOpen(true);
    }
  };

  const handleLogout = async () => {
    try {
      await apiFetch('/api/auth/logout', { method: 'POST' });
    } catch {
      // Clear client state regardless
    }
    setMemoryCsrfToken(null);
    setAuthUser(null);
    setReviewingInvoice(null);
    setInvoices([]);
    setIsAdminUsersOpen(false);
    setIsChangePasswordOpen(false);
    setSessionNotice(null);
  };

  if (authChecking) {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center font-sans space-y-3">
        <div className="w-8 h-8 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin" />
        <p className="text-xs font-medium text-slate-500">Verifying session...</p>
      </div>
    );
  }

  if (!authUser) {
    return (
      <LoginPage
        sessionNotice={sessionNotice}
        onLoginSuccess={handleLoginSuccess}
      />
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col font-sans">
      {/* Header */}
      <header className="bg-white border-b border-slate-200 px-6 py-4 shadow-sm sticky top-0 z-30">
        <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3">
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

          <div className="flex flex-wrap items-center gap-2.5">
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

            <div className="h-5 w-px bg-slate-200 mx-0.5 hidden sm:block" />

            <div className="inline-flex items-center px-2.5 py-1 rounded-lg bg-slate-100 border border-slate-200 text-xs text-slate-700 space-x-1.5">
              {authUser.role === 'ADMIN' && <Shield className="w-3.5 h-3.5 text-indigo-600" />}
              <span className="font-semibold text-slate-900">{authUser.full_name}</span>
              <span className="text-[10px] uppercase font-bold px-1.5 py-0.2 rounded bg-white border border-slate-200 text-slate-600">
                {authUser.role}
              </span>
            </div>

            {authUser.role === 'ADMIN' && (
              <button
                type="button"
                onClick={() => setIsAdminUsersOpen(true)}
                className="inline-flex items-center px-2.5 py-1.5 text-xs font-medium text-indigo-700 bg-indigo-50 border border-indigo-200 rounded-lg hover:bg-indigo-100 transition"
              >
                <Users className="w-3.5 h-3.5 mr-1.5" />
                Users
              </button>
            )}

            <button
              type="button"
              onClick={() => setIsChangePasswordOpen(true)}
              className="inline-flex items-center px-2.5 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition"
              title="Change Password"
            >
              <KeyRound className="w-3.5 h-3.5 mr-1" />
              Password
            </button>

            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center px-2.5 py-1.5 text-xs font-medium text-rose-700 bg-rose-50 border border-rose-200 rounded-lg hover:bg-rose-100 transition"
            >
              <LogOut className="w-3.5 h-3.5 mr-1.5" />
              Logout
            </button>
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
                className={`flex items-center gap-2 px-5 py-3 text-sm font-medium border-b-2 transition ${activeTab === 'products'
                    ? 'border-emerald-600 text-emerald-700 bg-emerald-50'
                    : 'border-transparent text-slate-500 hover:text-slate-700 hover:bg-slate-50'
                  }`}
              >
                <Package className="w-4 h-4" />
                Product Details
              </button>
              <button
                onClick={() => setActiveTab('stores')}
                className={`flex items-center gap-2 px-5 py-3 text-sm font-medium border-b-2 transition ${activeTab === 'stores'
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

      <ChangePasswordModal
        isOpen={isChangePasswordOpen}
        forceChange={Boolean(authUser.must_change_password)}
        userEmail={authUser.email}
        onClose={() => setIsChangePasswordOpen(false)}
        onPasswordChanged={(updated) => {
          setAuthUser(updated);
          setIsChangePasswordOpen(false);
        }}
      />

      {authUser.role === 'ADMIN' && (
        <AdminUsersModal
          isOpen={isAdminUsersOpen}
          currentUserId={authUser.id}
          onClose={() => setIsAdminUsersOpen(false)}
        />
      )}
    </div>
  );
}
