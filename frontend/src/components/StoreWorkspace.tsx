import { useState, useEffect, useCallback } from 'react';
import {
  Building2,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Save,
  Undo2,
  ExternalLink,
  RefreshCw,
  Info,
  GitMerge,
  Layers,
  Phone,
  Mail,
  MapPin,
  FileText,
  Edit3,
} from 'lucide-react';
import { Store, StoreListResponse, StoreUpdate } from '../types';

// ---------------------------------------------------------------------------
// Status badge helpers
// ---------------------------------------------------------------------------

function StatusBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    pending: 'bg-amber-100 text-amber-800 border-amber-200',
    needs_review: 'bg-orange-100 text-orange-800 border-orange-200',
    approved: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  };
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${map[status] ?? 'bg-slate-100 text-slate-700 border-slate-200'}`}>
      {status === 'approved' && <CheckCircle2 className="w-3 h-3 mr-1" />}
      {status === 'pending' && <Info className="w-3 h-3 mr-1" />}
      {status === 'needs_review' && <AlertTriangle className="w-3 h-3 mr-1" />}
      {status.replace('_', ' ')}
    </span>
  );
}

function DuplicateBadge({ status, note }: { status: string; note?: string | null }) {
  if (status === 'unique') return null;
  return (
    <span
      title={note ?? ''}
      className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold border cursor-help ${
        status === 'conflicting_gstin'
          ? 'bg-rose-100 text-rose-800 border-rose-200'
          : 'bg-yellow-100 text-yellow-800 border-yellow-200'
      }`}
    >
      <Layers className="w-3 h-3 mr-1" />
      {status === 'conflicting_gstin' ? 'Conflicting GSTIN' : 'Suspected Duplicate'}
    </span>
  );
}

function FieldStatus({ s }: { s: string }) {
  if (s === 'ok') return <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 flex-shrink-0" />;
  if (s === 'invalid') return <XCircle className="w-3.5 h-3.5 text-rose-500 flex-shrink-0" />;
  return <AlertTriangle className="w-3.5 h-3.5 text-amber-400 flex-shrink-0" />;
}

// ---------------------------------------------------------------------------
// PAN provenance pill
// ---------------------------------------------------------------------------
function PanProvenance({ source }: { source: string }) {
  if (source === 'extracted')
    return <span className="ml-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-indigo-100 text-indigo-700">extracted</span>;
  if (source === 'derived_from_gstin')
    return <span className="ml-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-slate-100 text-slate-500">derived</span>;
  return null;
}

// ---------------------------------------------------------------------------
// Field label for mandatory indicator
// ---------------------------------------------------------------------------
const MANDATORY_FIELDS = ['full_name', 'address', 'state', 'country', 'mobile_no'];

function FieldLabel({ field, label }: { field: string; label: string }) {
  const req = MANDATORY_FIELDS.includes(field);
  return (
    <label className="block text-xs font-medium text-slate-600 mb-0.5">
      {label}{req && <span className="text-rose-500 ml-0.5">*</span>}
    </label>
  );
}

// ---------------------------------------------------------------------------
// Editable field row
// ---------------------------------------------------------------------------
function EditableField({
  field,
  label,
  value,
  editValue,
  isDirty,
  onChange,
  validationStatus,
  placeholder,
  maxLength,
  hint,
}: {
  field: string;
  label: string;
  value?: string | null;
  editValue?: string;
  isDirty: boolean;
  onChange: (v: string) => void;
  validationStatus?: string;
  placeholder?: string;
  maxLength?: number;
  hint?: string;
}) {
  const vs = validationStatus ?? (value ? 'ok' : 'missing');
  return (
    <div>
      <FieldLabel field={field} label={label} />
      <div className="relative flex items-center">
        <input
          type="text"
          value={isDirty ? editValue ?? '' : value ?? ''}
          onChange={(e) => onChange(e.target.value)}
          maxLength={maxLength}
          placeholder={placeholder ?? `Enter ${label.toLowerCase()}`}
          className={`w-full text-sm rounded-lg border px-3 py-2 pr-8 outline-none transition focus:ring-2 focus:ring-indigo-300 ${
            isDirty
              ? 'border-indigo-400 bg-indigo-50'
              : vs === 'ok'
              ? 'border-slate-200 bg-white'
              : vs === 'invalid'
              ? 'border-rose-300 bg-rose-50'
              : 'border-amber-300 bg-amber-50'
          }`}
        />
        <span className="absolute right-2.5 top-1/2 -translate-y-1/2">
          <FieldStatus s={isDirty ? 'ok' : vs} />
        </span>
      </div>
      {hint && <p className="mt-0.5 text-[10px] text-slate-400">{hint}</p>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Store card (compact list row)
// ---------------------------------------------------------------------------
function StoreCard({ store, onSelect }: { store: Store; onSelect: () => void }) {
  return (
    <div
      className="bg-white rounded-xl border border-slate-200 hover:border-indigo-300 hover:shadow-md transition cursor-pointer p-4 flex flex-col gap-2"
      onClick={onSelect}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex-1 min-w-0">
          <p className="text-sm font-semibold text-slate-900 truncate">
            {store.full_name ?? <span className="italic text-slate-400">Unknown Supplier</span>}
          </p>
          <p className="text-xs text-slate-500 mt-0.5 font-mono">{store.gstin ?? '—'}</p>
        </div>
        <div className="flex flex-col items-end gap-1 flex-shrink-0">
          <StatusBadge status={store.review_status} />
          <DuplicateBadge status={store.duplicate_status} note={store.duplicate_note} />
        </div>
      </div>
      <div className="flex flex-wrap gap-3 text-xs text-slate-500">
        {store.city && <span className="flex items-center gap-1"><MapPin className="w-3 h-3" />{store.city}, {store.state}</span>}
        {store.mobile_no && <span className="flex items-center gap-1"><Phone className="w-3 h-3" />{store.mobile_no}</span>}
        {store.email_id && <span className="flex items-center gap-1"><Mail className="w-3 h-3" />{store.email_id}</span>}
        {!store.mobile_no && <span className="flex items-center gap-1 text-rose-400"><Phone className="w-3 h-3" />Mobile missing*</span>}
        {!store.country && <span className="flex items-center gap-1 text-rose-400"><MapPin className="w-3 h-3" />Country missing*</span>}
      </div>
      <div className="flex items-center gap-2 text-xs text-slate-400">
        <FileText className="w-3 h-3" />
        {store.linked_invoices.length} invoice{store.linked_invoices.length !== 1 ? 's' : ''} linked
        {store.blocking_fields.length > 0 && (
          <span className="ml-auto text-rose-500 font-medium">{store.blocking_fields.length} field{store.blocking_fields.length > 1 ? 's' : ''} needed</span>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Store Detail Panel (right side)
// ---------------------------------------------------------------------------
function StoreDetailPanel({
  store,
  onClose,
  onUpdated,
}: {
  store: Store;
  onClose: () => void;
  onUpdated: () => void;
}) {
  const [edits, setEdits] = useState<Partial<StoreUpdate>>({});
  const [dirty, setDirty] = useState<Set<string>>(new Set());
  const [saving, setSaving] = useState(false);
  const [approving, setApproving] = useState(false);
  const [reopening, setReopening] = useState(false);
  const [banner, setBanner] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const [resolvingDup, setResolvingDup] = useState(false);

  const setField = (field: keyof StoreUpdate, value: string) => {
    setEdits((prev) => ({ ...prev, [field]: value }));
    setDirty((prev) => new Set(prev).add(field));
  };

  const showBanner = (type: 'success' | 'error', text: string) => {
    setBanner({ type, text });
    setTimeout(() => setBanner(null), 4000);
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const payload: StoreUpdate = { ...edits, expected_updated_at: store.updated_at };
      const res = await fetch(`/api/stores/${store.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail ?? 'Save failed');
      }
      showBanner('success', 'Changes saved.');
      setEdits({});
      setDirty(new Set());
      onUpdated();
    } catch (e: unknown) {
      showBanner('error', e instanceof Error ? e.message : 'Save failed');
    } finally {
      setSaving(false);
    }
  };

  const handleDiscard = () => {
    setEdits({});
    setDirty(new Set());
  };

  const handleApprove = async () => {
    setApproving(true);
    try {
      const res = await fetch(`/api/stores/${store.id}/approve`, { method: 'POST' });
      if (!res.ok) {
        const err = await res.json();
        const blocking: string[] = err.detail?.blocking_fields ?? [];
        throw new Error(
          blocking.length
            ? `Missing required fields: ${blocking.map((f) => f.replace('_', ' ')).join(', ')}`
            : err.detail ?? 'Approval failed'
        );
      }
      showBanner('success', 'Store approved successfully.');
      onUpdated();
    } catch (e: unknown) {
      showBanner('error', e instanceof Error ? e.message : 'Approval failed');
    } finally {
      setApproving(false);
    }
  };

  const handleReopen = async () => {
    setReopening(true);
    try {
      const res = await fetch(`/api/stores/${store.id}/reopen`, { method: 'POST' });
      if (!res.ok) throw new Error('Reopen failed');
      showBanner('success', 'Store reopened for editing.');
      onUpdated();
    } catch (e: unknown) {
      showBanner('error', e instanceof Error ? e.message : 'Reopen failed');
    } finally {
      setReopening(false);
    }
  };

  const handleKeepSeparate = async () => {
    setResolvingDup(true);
    try {
      const res = await fetch(`/api/stores/${store.id}/resolve-duplicate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'keep_separate' }),
      });
      if (!res.ok) throw new Error('Resolution failed');
      showBanner('success', 'Confirmed as a distinct supplier.');
      onUpdated();
    } catch (e: unknown) {
      showBanner('error', e instanceof Error ? e.message : 'Resolution failed');
    } finally {
      setResolvingDup(false);
    }
  };

  const fv = (field: string) => dirty.has(field) ? String(edits[field as keyof StoreUpdate] ?? '') : (store[field as keyof Store] as string | null) ?? '';
  const isOk = (field: string) => dirty.has(field) ? 'ok' : (store.validation_statuses[field] ?? 'missing');

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm h-full flex flex-col overflow-hidden">
      {/* Header */}
      <div className="px-5 py-4 border-b border-slate-100 flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <Building2 className="w-4 h-4 text-indigo-500 flex-shrink-0" />
            <h2 className="text-sm font-bold text-slate-900 truncate">
              {store.full_name ?? 'Unnamed Supplier'}
            </h2>
            <StatusBadge status={store.review_status} />
            <DuplicateBadge status={store.duplicate_status} note={store.duplicate_note} />
            {store.is_manually_edited && (
              <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 text-[10px] rounded bg-indigo-50 text-indigo-600 border border-indigo-200">
                <Edit3 className="w-2.5 h-2.5" />manually edited
              </span>
            )}
          </div>
          <p className="text-xs text-slate-400 mt-0.5 font-mono">{store.gstin ?? 'GSTIN not extracted'}</p>
        </div>
        <button onClick={onClose} className="text-slate-400 hover:text-slate-700 text-lg leading-none flex-shrink-0">✕</button>
      </div>

      {/* Banner */}
      {banner && (
        <div className={`px-5 py-2 text-xs font-medium ${banner.type === 'success' ? 'bg-emerald-50 text-emerald-800' : 'bg-rose-50 text-rose-700'}`}>
          {banner.text}
        </div>
      )}

      {/* Duplicate resolution banner */}
      {store.duplicate_status !== 'unique' && (
        <div className="mx-5 mt-4 p-3 rounded-lg bg-yellow-50 border border-yellow-200 text-xs">
          <div className="flex items-start gap-2">
            <Layers className="w-4 h-4 text-yellow-600 flex-shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold text-yellow-800">
                {store.duplicate_status === 'conflicting_gstin' ? 'Conflicting GSTIN detected' : 'Possible duplicate supplier'}
              </p>
              {store.duplicate_note && <p className="text-yellow-700 mt-0.5">{store.duplicate_note}</p>}
              <button
                onClick={handleKeepSeparate}
                disabled={resolvingDup}
                className="mt-2 inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-white border border-yellow-300 text-yellow-800 hover:bg-yellow-50 disabled:opacity-50"
              >
                <GitMerge className="w-3 h-3" /> Confirm as distinct supplier
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Body - scrollable */}
      <div className="flex-1 overflow-y-auto px-5 py-4 space-y-5">

        {/* Linked Invoices */}
        <div>
          <h3 className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">
            Linked Invoices ({store.linked_invoices.length})
          </h3>
          {store.linked_invoices.length === 0 ? (
            <p className="text-xs text-slate-400 italic">No invoices linked.</p>
          ) : (
            <div className="space-y-1.5">
              {store.linked_invoices.map((lnk) => (
                <div key={lnk.id} className="flex items-center justify-between p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <FileText className="w-3.5 h-3.5 text-slate-400 flex-shrink-0" />
                    <span className="font-mono font-medium text-slate-700 truncate">
                      {lnk.invoice_number ?? 'No. —'}
                    </span>
                    {lnk.invoice_date && <span className="text-slate-400">{lnk.invoice_date}</span>}
                    {lnk.is_primary && (
                      <span className="px-1 py-0.5 rounded bg-indigo-100 text-indigo-700 text-[10px] font-semibold">Primary</span>
                    )}
                  </div>
                  <a
                    href={`/api/invoices/${lnk.invoice_id}/pdf`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-1 text-indigo-600 hover:text-indigo-800 flex-shrink-0"
                    title="Open original invoice PDF"
                  >
                    <ExternalLink className="w-3 h-3" /> View
                  </a>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Identification */}
        <div>
          <h3 className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3">Supplier Identification</h3>
          <div className="grid grid-cols-1 gap-3">
            <EditableField field="full_name" label="Full Name" value={store.full_name} editValue={fv('full_name')} isDirty={dirty.has('full_name')} onChange={(v) => setField('full_name', v)} validationStatus={isOk('full_name')} maxLength={50} />
            <div className="grid grid-cols-2 gap-3">
              <div>
                <FieldLabel field="gstin" label="GSTIN" />
                <div className="flex items-center gap-1.5 p-2.5 bg-slate-50 rounded-lg border border-slate-200 text-xs font-mono text-slate-700">
                  {store.gstin ?? <span className="text-slate-400 italic font-sans">Not extracted</span>}
                </div>
              </div>
              <div>
                <FieldLabel field="pan_no" label="PAN No" />
                <div className="flex items-center p-2.5 bg-slate-50 rounded-lg border border-slate-200 text-xs font-mono text-slate-700">
                  {store.pan_no ?? <span className="text-slate-400 italic font-sans">—</span>}
                  <PanProvenance source={store.pan_source} />
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Address */}
        <div>
          <h3 className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3">Address</h3>
          <div className="grid grid-cols-1 gap-3">
            <EditableField field="address" label="Address" value={store.address} editValue={fv('address')} isDirty={dirty.has('address')} onChange={(v) => setField('address', v)} validationStatus={isOk('address')} maxLength={200} />
            <div className="grid grid-cols-2 gap-3">
              <EditableField field="city" label="City" value={store.city} editValue={fv('city')} isDirty={dirty.has('city')} onChange={(v) => setField('city', v)} validationStatus={isOk('city')} maxLength={50} />
              <EditableField field="pin" label="PIN Code" value={store.pin} editValue={fv('pin')} isDirty={dirty.has('pin')} onChange={(v) => setField('pin', v)} validationStatus={isOk('pin')} maxLength={6} />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <EditableField field="state" label="State" value={store.state} editValue={fv('state')} isDirty={dirty.has('state')} onChange={(v) => setField('state', v)} validationStatus={isOk('state')} maxLength={50} />
              <EditableField field="country" label="Country" value={store.country} editValue={fv('country')} isDirty={dirty.has('country')} onChange={(v) => setField('country', v)} validationStatus={isOk('country')} maxLength={50} hint="Not pre-filled. Enter if on invoice." />
            </div>
          </div>
        </div>

        {/* Contact */}
        <div>
          <h3 className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3">Contact</h3>
          <div className="grid grid-cols-1 gap-3">
            <EditableField field="mobile_no" label="Mobile No" value={store.mobile_no} editValue={fv('mobile_no')} isDirty={dirty.has('mobile_no')} onChange={(v) => setField('mobile_no', v)} validationStatus={isOk('mobile_no')} maxLength={10} hint="Exactly 10 digits required." />
            <div className="grid grid-cols-2 gap-3">
              <EditableField field="phone_no" label="Phone No" value={store.phone_no} editValue={fv('phone_no')} isDirty={dirty.has('phone_no')} onChange={(v) => setField('phone_no', v)} validationStatus={isOk('phone_no')} maxLength={12} />
              <EditableField field="email_id" label="Email ID" value={store.email_id} editValue={fv('email_id')} isDirty={dirty.has('email_id')} onChange={(v) => setField('email_id', v)} validationStatus={isOk('email_id')} maxLength={50} />
            </div>
          </div>
        </div>

        {/* Document Reference */}
        <div>
          <h3 className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3">Document Reference</h3>
          <div className="grid grid-cols-2 gap-3">
            <EditableField field="default_document_type" label="Document Type" value={store.default_document_type} editValue={fv('default_document_type')} isDirty={dirty.has('default_document_type')} onChange={(v) => setField('default_document_type', v)} validationStatus="ok" maxLength={50} />
            <EditableField field="default_document_no" label="Document No" value={store.default_document_no} editValue={fv('default_document_no')} isDirty={dirty.has('default_document_no')} onChange={(v) => setField('default_document_no', v)} validationStatus="ok" maxLength={50} hint="Invoice number for export" />
          </div>
        </div>

        {/* Blocking fields summary */}
        {store.blocking_fields.length > 0 && store.review_status !== 'approved' && (
          <div className="p-3 rounded-lg bg-rose-50 border border-rose-200">
            <p className="text-xs font-semibold text-rose-800 mb-1">Required before approval:</p>
            <ul className="list-disc list-inside text-xs text-rose-700 space-y-0.5">
              {store.blocking_fields.map((f) => <li key={f}>{f.replace(/_/g, ' ')}</li>)}
            </ul>
          </div>
        )}
      </div>

      {/* Footer actions */}
      <div className="px-5 py-3 border-t border-slate-100 flex items-center gap-2 justify-between flex-wrap">
        <div className="flex items-center gap-2">
          {dirty.size > 0 && (
            <>
              <button
                onClick={handleSave}
                disabled={saving}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700 disabled:opacity-50 shadow-sm"
              >
                {saving ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
                Save changes
              </button>
              <button
                onClick={handleDiscard}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 text-slate-600 text-xs font-medium hover:bg-slate-50"
              >
                <Undo2 className="w-3.5 h-3.5" /> Discard
              </button>
            </>
          )}
        </div>
        <div className="flex items-center gap-2">
          {store.review_status !== 'approved' ? (
            <button
              onClick={handleApprove}
              disabled={approving || dirty.size > 0}
              title={dirty.size > 0 ? 'Save changes before approving' : ''}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700 disabled:opacity-50 shadow-sm"
            >
              {approving ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <CheckCircle2 className="w-3.5 h-3.5" />}
              Approve
            </button>
          ) : (
            <button
              onClick={handleReopen}
              disabled={reopening}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 text-slate-600 text-xs font-medium hover:bg-slate-50 disabled:opacity-50"
            >
              {reopening ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Undo2 className="w-3.5 h-3.5" />}
              Reopen
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main StoreWorkspace component
// ---------------------------------------------------------------------------
export default function StoreWorkspace() {
  const [stores, setStores] = useState<Store[]>([]);
  const [statusSummary, setStatusSummary] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [selectedStatus, setSelectedStatus] = useState('all');
  const [selectedStore, setSelectedStore] = useState<Store | null>(null);
  const [lastRefreshed, setLastRefreshed] = useState('');

  const fetchStores = useCallback(async () => {
    setLoading(true);
    try {
      const url = selectedStatus !== 'all' ? `/api/stores?status=${selectedStatus}` : '/api/stores';
      const res = await fetch(url);
      if (res.ok) {
        const data: StoreListResponse = await res.json();
        setStores(data.items);
        setStatusSummary(data.status_summary);
        setLastRefreshed(new Date().toLocaleTimeString());
        // Refresh selected store if still present
        if (selectedStore) {
          const updated = data.items.find((s) => s.id === selectedStore.id);
          setSelectedStore(updated ?? null);
        }
      }
    } catch (err) {
      console.error('Failed to fetch stores:', err);
    } finally {
      setLoading(false);
    }
  }, [selectedStatus, selectedStore?.id]);

  useEffect(() => { fetchStores(); }, [fetchStores]);

  const statusTabs = [
    { key: 'all', label: 'All', count: statusSummary.all ?? 0 },
    { key: 'pending', label: 'Pending', count: statusSummary.pending ?? 0 },
    { key: 'needs_review', label: 'Needs Review', count: statusSummary.needs_review ?? 0 },
    { key: 'approved', label: 'Approved', count: statusSummary.approved ?? 0 },
  ];

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
      {/* Section header */}
      <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="bg-indigo-100 p-2 rounded-lg">
            <Building2 className="w-4 h-4 text-indigo-600" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Store Details</h2>
            <p className="text-xs text-slate-500">Extracted supplier records from uploaded invoices</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {lastRefreshed && <span className="text-xs text-slate-400">Updated {lastRefreshed}</span>}
          <button
            onClick={fetchStores}
            disabled={loading}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs text-slate-600 border border-slate-200 rounded-lg hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Status filter tabs */}
      <div className="flex border-b border-slate-100 px-5 gap-1 overflow-x-auto">
        {statusTabs.map((tab) => (
          <button
            key={tab.key}
            onClick={() => setSelectedStatus(tab.key)}
            className={`flex items-center gap-1.5 px-3 py-2.5 text-xs font-medium border-b-2 transition whitespace-nowrap ${
              selectedStatus === tab.key
                ? 'border-indigo-600 text-indigo-700'
                : 'border-transparent text-slate-500 hover:text-slate-700'
            }`}
          >
            {tab.label}
            <span className={`px-1.5 py-0.5 rounded-full text-[10px] font-semibold ${
              selectedStatus === tab.key ? 'bg-indigo-100 text-indigo-700' : 'bg-slate-100 text-slate-500'
            }`}>
              {tab.count}
            </span>
          </button>
        ))}
      </div>

      {/* Content */}
      {loading ? (
        <div className="p-10 text-center text-slate-400 text-sm">
          <RefreshCw className="w-6 h-6 animate-spin mx-auto mb-2 text-indigo-400" />
          Loading store records…
        </div>
      ) : stores.length === 0 ? (
        <div className="p-10 text-center">
          <Building2 className="w-10 h-10 mx-auto text-slate-200 mb-3" />
          <p className="text-sm font-medium text-slate-500">No store records found</p>
          <p className="text-xs text-slate-400 mt-1">
            Upload and extract an invoice to automatically identify supplier details.
          </p>
        </div>
      ) : (
        <div className={`flex ${selectedStore ? 'h-[600px]' : ''}`}>
          {/* List */}
          <div className={`flex-shrink-0 overflow-y-auto ${selectedStore ? 'w-80 border-r border-slate-100' : 'w-full'}`}>
            <div className={`p-4 grid gap-3 ${selectedStore ? 'grid-cols-1' : 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3'}`}>
              {stores.map((s) => (
                <StoreCard
                  key={s.id}
                  store={s}
                  onSelect={() => setSelectedStore(s)}
                />
              ))}
            </div>
          </div>
          {/* Detail panel */}
          {selectedStore && (
            <div className="flex-1 overflow-hidden p-4">
              <StoreDetailPanel
                store={selectedStore}
                onClose={() => setSelectedStore(null)}
                onUpdated={fetchStores}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
