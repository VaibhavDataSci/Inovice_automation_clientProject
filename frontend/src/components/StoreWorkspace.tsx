import { useState, useEffect, useCallback, useMemo } from 'react';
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
  FileSpreadsheet,
  Edit3,
  ChevronDown,
  ChevronUp,
  Check,
  ShieldAlert,
  HelpCircle,
} from 'lucide-react';
import { Store, StoreListResponse, StoreUpdate, StoreInvoiceLink } from '../types';
import StoreExportDashboard from './StoreExportDashboard';
import { apiFetch, openAuthenticatedPdfInNewTab } from '../utils/api';

// ---------------------------------------------------------------------------
// Constants & Validation Rules
// ---------------------------------------------------------------------------

function isMobileValid(mobile?: string | null): boolean {
  if (!mobile) return false;
  const digits = mobile.replace(/\D/g, '');
  return digits.length === 10;
}

// ---------------------------------------------------------------------------
// Status Badge Helpers
// ---------------------------------------------------------------------------

function StatusBadge({ status }: { status: string }) {
  const map: Record<string, { bg: string; text: string; border: string; label: string }> = {
    pending: {
      bg: 'bg-amber-50',
      text: 'text-amber-700',
      border: 'border-amber-200',
      label: 'Pending Review',
    },
    needs_review: {
      bg: 'bg-orange-50',
      text: 'text-orange-700',
      border: 'border-orange-200',
      label: 'Needs Attention',
    },
    approved: {
      bg: 'bg-emerald-50',
      text: 'text-emerald-700',
      border: 'border-emerald-200',
      label: 'Approved for Export',
    },
  };
  const cfg = map[status] ?? {
    bg: 'bg-slate-50',
    text: 'text-slate-700',
    border: 'border-slate-200',
    label: status.replace('_', ' '),
  };

  return (
    <span
      className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${cfg.bg} ${cfg.text} ${cfg.border}`}
    >
      {status === 'approved' && <CheckCircle2 className="w-3 h-3 text-emerald-600" />}
      {status === 'pending' && <Info className="w-3 h-3 text-amber-600" />}
      {status === 'needs_review' && <AlertTriangle className="w-3 h-3 text-orange-600" />}
      {cfg.label}
    </span>
  );
}

function DuplicateBadge({ status, note }: { status: string; note?: string | null }) {
  if (status === 'unique') return null;
  const isConflict = status === 'conflicting_gstin';
  return (
    <span
      title={note ?? ''}
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold border ${isConflict
        ? 'bg-rose-50 text-rose-700 border-rose-200'
        : 'bg-amber-50 text-amber-700 border-amber-200'
        }`}
    >
      <Layers className="w-3 h-3" />
      {isConflict ? 'Conflicting GSTIN' : 'Suspected Duplicate'}
    </span>
  );
}

function ConfidencePill({ level }: { level?: string }) {
  if (!level) return null;
  const map: Record<string, { bg: string; text: string; label: string }> = {
    high: { bg: 'bg-emerald-50 border-emerald-200', text: 'text-emerald-700', label: 'OCR: High' },
    medium: { bg: 'bg-blue-50 border-blue-200', text: 'text-blue-700', label: 'OCR: Medium' },
    low: { bg: 'bg-amber-50 border-amber-200', text: 'text-amber-700', label: 'OCR: Low' },
  };
  const cfg = map[level.toLowerCase()] ?? {
    bg: 'bg-slate-50 border-slate-200',
    text: 'text-slate-600',
    label: `OCR: ${level}`,
  };

  return (
    <span
      title={`Confidence score assessed by OCR engine: ${level}`}
      className={`inline-flex items-center px-1.5 py-0.2 rounded text-[10px] font-medium border ${cfg.bg} ${cfg.text}`}
    >
      {cfg.label}
    </span>
  );
}

// ---------------------------------------------------------------------------
// PAN Provenance Badge
// ---------------------------------------------------------------------------

function PanProvenanceBadge({ source }: { source: string }) {
  if (source === 'extracted') {
    return (
      <span
        title="PAN was directly extracted from invoice text"
        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200"
      >
        <Check className="w-2.5 h-2.5" /> Extracted on Invoice
      </span>
    );
  }
  if (source === 'derived_from_gstin') {
    return (
      <span
        title="PAN was derived from validated GSTIN (characters 3 through 12)"
        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-medium bg-indigo-50 text-indigo-700 border border-indigo-200"
      >
        <HelpCircle className="w-2.5 h-2.5" /> Derived from GSTIN (chars 3–12)
      </span>
    );
  }
  return (
    <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium bg-slate-50 text-slate-500 border border-slate-200">
      Not Available
    </span>
  );
}

// ---------------------------------------------------------------------------
// Mobile Provenance Badge
// ---------------------------------------------------------------------------

function MobileProvenanceBadge({ source }: { source?: string }) {
  if (source === 'ocr_extracted') {
    return (
      <span
        title="Mobile number was directly extracted from supplier invoice"
        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200"
      >
        <Check className="w-2.5 h-2.5" /> Extracted from invoice
      </span>
    );
  }
  if (source === 'manual') {
    return (
      <span
        title="Mobile number was manually entered by operator"
        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-medium bg-indigo-50 text-indigo-700 border border-indigo-200"
      >
        <Edit3 className="w-2.5 h-2.5" /> Manually entered
      </span>
    );
  }
  if (source === 'synthetic_placeholder') {
    return (
      <span
        title="Unique 10-digit synthetic identifier assigned for ERP import uniqueness"
        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-medium bg-amber-50 text-amber-800 border border-amber-200"
      >
        <AlertTriangle className="w-2.5 h-2.5" /> Synthetic placeholder
      </span>
    );
  }
  return (
    <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium bg-slate-50 text-slate-500 border border-slate-200">
      Not Assigned
    </span>
  );
}

// ---------------------------------------------------------------------------
// Editable Field Row Component
// ---------------------------------------------------------------------------

interface EditableFieldProps {
  field: string;
  label: string;
  value?: string | null;
  editValue?: string;
  isDirty: boolean;
  onChange: (v: string) => void;
  confidence?: string;
  placeholder?: string;
  maxLength?: number;
  hint?: string;
  isMandatory?: boolean;
}

function EditableField({
  field,
  label,
  value,
  editValue,
  isDirty,
  onChange,
  confidence,
  placeholder,
  maxLength,
  hint,
  isMandatory = false,
}: EditableFieldProps) {
  const effectiveValue = isDirty ? (editValue ?? '') : (value ?? '');
  const isEmpty = !effectiveValue.trim();

  // Validation rules
  let validationError: string | null = null;
  if (isMandatory && isEmpty) {
    validationError = `${label} is required`;
  } else if (field === 'mobile_no' && !isEmpty) {
    if (!isMobileValid(effectiveValue)) {
      validationError = 'Must contain exactly 10 digits';
    }
  } else if (field === 'pin' && !isEmpty) {
    const digits = effectiveValue.replace(/\D/g, '');
    if (digits.length !== 6) {
      validationError = 'PIN code must be 6 digits';
    }
  }

  const isInvalid = !!validationError;

  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between">
        <label className="block text-xs font-medium text-slate-700">
          {label}
          {isMandatory && <span className="text-rose-500 font-bold ml-0.5">*</span>}
        </label>
        <div className="flex items-center gap-1.5">
          {confidence && !isDirty && <ConfidencePill level={confidence} />}
          {isDirty && (
            <span className="text-[10px] font-medium text-indigo-600 bg-indigo-50 px-1.5 py-0.2 rounded border border-indigo-200">
              Edited
            </span>
          )}
        </div>
      </div>

      <div className="relative">
        <input
          type="text"
          value={effectiveValue}
          onChange={(e) => onChange(e.target.value)}
          maxLength={maxLength}
          placeholder={placeholder ?? `Enter ${label.toLowerCase()}`}
          className={`w-full text-sm rounded-lg border px-3 py-2 pr-8 outline-none transition focus:ring-2 ${isInvalid
            ? 'border-rose-300 bg-rose-50/50 text-rose-900 focus:ring-rose-200'
            : isDirty
              ? 'border-indigo-400 bg-indigo-50/30 text-indigo-950 focus:ring-indigo-200'
              : isEmpty
                ? 'border-amber-200 bg-amber-50/20 text-slate-700 focus:ring-amber-200'
                : 'border-slate-200 bg-white text-slate-900 focus:ring-indigo-100'
            }`}
        />
        <div className="absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none">
          {isInvalid ? (
            <XCircle className="w-4 h-4 text-rose-500" />
          ) : !isEmpty ? (
            <CheckCircle2 className="w-4 h-4 text-emerald-500" />
          ) : isMandatory ? (
            <AlertTriangle className="w-4 h-4 text-amber-500" />
          ) : null}
        </div>
      </div>

      {/* Helper / Error Message */}
      {validationError ? (
        <p className="text-[11px] font-medium text-rose-600 flex items-center gap-1">
          <AlertTriangle className="w-3 h-3 flex-shrink-0" />
          {validationError}
        </p>
      ) : hint ? (
        <p className="text-[10px] text-slate-400">{hint}</p>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Store Card (List Row)
// ---------------------------------------------------------------------------

function StoreCard({
  store,
  isSelected,
  onSelect,
}: {
  store: Store;
  isSelected: boolean;
  onSelect: () => void;
}) {
  const missingCount = store.blocking_fields.length;

  return (
    <div
      onClick={onSelect}
      className={`rounded-xl border p-4 transition cursor-pointer flex flex-col gap-2.5 ${isSelected
        ? 'border-indigo-600 bg-indigo-50/30 shadow-sm ring-1 ring-indigo-600'
        : 'border-slate-200 bg-white hover:border-indigo-300 hover:shadow-md'
        }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex-1 min-w-0">
          <p className="text-sm font-bold text-slate-900 truncate">
            {store.full_name ?? <span className="italic text-slate-400">Unnamed Supplier</span>}
          </p>
          <p className="text-xs text-slate-500 font-mono mt-0.5">
            {store.gstin ? `GSTIN: ${store.gstin}` : 'No GSTIN'}
          </p>
        </div>
        <div className="flex flex-col items-end gap-1 flex-shrink-0">
          <StatusBadge status={store.review_status} />
          <DuplicateBadge status={store.duplicate_status} note={store.duplicate_note} />
        </div>
      </div>

      {/* Location & Contact Summary */}
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-600">
        {store.city ? (
          <span className="flex items-center gap-1">
            <MapPin className="w-3 h-3 text-slate-400" />
            {store.city}{store.state ? `, ${store.state}` : ''}
          </span>
        ) : null}

        {store.mobile_no ? (
          <span className="flex items-center gap-1 font-mono">
            <Phone className="w-3 h-3 text-slate-400" />
            {store.mobile_no}
            {store.mobile_source === 'synthetic_placeholder' && (
              <span className="font-sans text-[10px] px-1 py-0.2 rounded bg-amber-50 text-amber-700 border border-amber-200">
                Synthetic
              </span>
            )}
          </span>
        ) : (
          <span className="flex items-center gap-1 text-amber-700">
            <Phone className="w-3 h-3" /> {store.mobile_config_warning ? 'Config needed' : 'Mobile: N/A'}
          </span>
        )}

        {store.email_id && (
          <span className="flex items-center gap-1 truncate max-w-[140px]">
            <Mail className="w-3 h-3 text-slate-400" />
            {store.email_id}
          </span>
        )}

        {!store.country && (
          <span className="flex items-center gap-1 text-slate-400">
            <MapPin className="w-3 h-3" /> Country: defaulted
          </span>
        )}
      </div>

      {/* Footer Info: Linked Invoices & Blocking Status */}
      <div className="flex items-center justify-between text-xs text-slate-500 pt-1 border-t border-slate-100">
        <span className="flex items-center gap-1">
          <FileText className="w-3 h-3 text-slate-400" />
          {new Set(
            store.linked_invoices.map(
              (l) => `${(l.invoice_number || '').trim().toLowerCase()}__${(l.invoice_date || '').trim().toLowerCase()}`
            )
          ).size} invoice{new Set(
            store.linked_invoices.map(
              (l) => `${(l.invoice_number || '').trim().toLowerCase()}__${(l.invoice_date || '').trim().toLowerCase()}`
            )
          ).size !== 1 ? 's' : ''}
        </span>
        {store.review_status !== 'approved' && missingCount > 0 ? (
          <span className="text-xs font-semibold text-amber-600 bg-amber-50 px-2 py-0.5 rounded-full border border-amber-100">
            {missingCount} field{missingCount > 1 ? 's' : ''} to fix
          </span>
        ) : store.review_status === 'approved' ? (
          <span className="text-xs font-semibold text-emerald-600 flex items-center gap-1">
            <CheckCircle2 className="w-3 h-3" /> Ready for export
          </span>
        ) : null}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Store Detail Panel (Inspection & Review)
// ---------------------------------------------------------------------------

function StoreDetailPanel({
  store,
  allStores,
  onClose,
  onUpdated,
}: {
  store: Store;
  allStores: Store[];
  onClose: () => void;
  onUpdated: () => void;
}) {
  const [edits, setEdits] = useState<Partial<StoreUpdate>>({});
  const [dirty, setDirty] = useState<Set<string>>(new Set());
  const [saving, setSaving] = useState(false);
  const [approving, setApproving] = useState(false);
  const [reopening, setReopening] = useState(false);
  const [settingPrimary, setSettingPrimary] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  // Duplicate resolution state
  const [resolvingDup, setResolvingDup] = useState(false);
  const [mergeTargetId, setMergeTargetId] = useState<string>('');
  const [showRawOcr, setShowRawOcr] = useState(false);

  // Reset local state when a different store is selected
  useEffect(() => {
    setEdits({});
    setDirty(new Set());
    setBanner(null);
    setMergeTargetId('');
  }, [store.id]);

  // Group linked invoices by invoice_number, date, and document_type to avoid duplicate rows
  const distinctInvoiceGroups = useMemo(() => {
    const map = new Map<
      string,
      {
        key: string;
        invoice_number: string | null;
        invoice_date: string | null;
        document_type: string | null;
        is_primary: boolean;
        primaryLink: StoreInvoiceLink;
        links: StoreInvoiceLink[];
      }
    >();

    for (const lnk of store.linked_invoices) {
      const normNum = (lnk.invoice_number || '').trim();
      const normDate = (lnk.invoice_date || '').trim();
      const normType = (lnk.document_type || '').trim();
      const groupKey = `${normNum.toLowerCase()}__${normDate.toLowerCase()}__${normType.toLowerCase()}`;

      const existing = map.get(groupKey);
      if (!existing) {
        map.set(groupKey, {
          key: groupKey,
          invoice_number: lnk.invoice_number || null,
          invoice_date: lnk.invoice_date || null,
          document_type: lnk.document_type || null,
          is_primary: lnk.is_primary,
          primaryLink: lnk,
          links: [lnk],
        });
      } else {
        existing.links.push(lnk);
        if (lnk.is_primary) {
          existing.is_primary = true;
          existing.primaryLink = lnk;
        }
      }
    }

    return Array.from(map.values());
  }, [store.linked_invoices]);

  const setField = (field: keyof StoreUpdate, value: string) => {
    setEdits((prev) => ({ ...prev, [field]: value }));
    setDirty((prev) => new Set(prev).add(field));
  };

  const showBanner = (type: 'success' | 'error', text: string) => {
    setBanner({ type, text });
    setTimeout(() => setBanner(null), 5000);
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const payload: StoreUpdate = {
        ...edits,
        expected_updated_at: store.updated_at,
      };
      const res = await apiFetch(`/api/stores/${store.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail ?? 'Failed to save changes');
      }
      showBanner('success', 'Supplier details saved successfully.');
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
      const res = await apiFetch(`/api/stores/${store.id}/approve`, { method: 'POST' });
      if (!res.ok) {
        const err = await res.json();
        const blocking: string[] = err.detail?.blocking_fields ?? [];
        if (blocking.length > 0) {
          throw new Error(
            `Cannot approve: Mandatory fields missing or invalid (${blocking.map((f) => f.replace('_', ' ')).join(', ')}).`
          );
        }
        throw new Error(err.detail?.message ?? err.detail ?? 'Approval failed');
      }
      showBanner('success', 'Supplier profile approved for Excel export.');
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
      const res = await apiFetch(`/api/stores/${store.id}/reopen`, { method: 'POST' });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail ?? 'Reopen failed');
      }
      showBanner('success', 'Store reopened for review and editing.');
      onUpdated();
    } catch (e: unknown) {
      showBanner('error', e instanceof Error ? e.message : 'Reopen failed');
    } finally {
      setReopening(false);
    }
  };

  const handleSetPrimaryInvoice = async (link: StoreInvoiceLink) => {
    setSettingPrimary(link.id);
    try {
      const res = await apiFetch(`/api/stores/${store.id}/set-primary-invoice/${link.id}`, {
        method: 'POST',
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail ?? 'Failed to set primary invoice');
      }
      showBanner(
        'success',
        `Invoice ${link.invoice_number ?? link.invoice_id} set as default export reference.`
      );
      onUpdated();
    } catch (e: unknown) {
      showBanner('error', e instanceof Error ? e.message : 'Update failed');
    } finally {
      setSettingPrimary(null);
    }
  };

  const handleKeepSeparate = async () => {
    setResolvingDup(true);
    try {
      const res = await apiFetch(`/api/stores/${store.id}/resolve-duplicate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'keep_separate' }),
      });
      if (!res.ok) throw new Error('Failed to resolve duplicate flag');
      showBanner('success', 'Confirmed as distinct supplier. Duplicate flag cleared.');
      onUpdated();
    } catch (e: unknown) {
      showBanner('error', e instanceof Error ? e.message : 'Resolution failed');
    } finally {
      setResolvingDup(false);
    }
  };

  const handleMergeInto = async () => {
    if (!mergeTargetId) {
      showBanner('error', 'Please select a target supplier to merge into.');
      return;
    }
    setResolvingDup(true);
    try {
      const res = await apiFetch(`/api/stores/${store.id}/resolve-duplicate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'merge_into', target_store_id: mergeTargetId }),
      });
      if (!res.ok) throw new Error('Failed to merge suppliers');
      showBanner('success', 'Supplier merged successfully. Invoices re-linked.');
      onUpdated();
      onClose();
    } catch (e: unknown) {
      showBanner('error', e instanceof Error ? e.message : 'Merge failed');
    } finally {
      setResolvingDup(false);
    }
  };

  // Helper to get current value (dirty or stored)
  const getVal = (field: string) => {
    if (dirty.has(field)) {
      return String(edits[field as keyof StoreUpdate] ?? '');
    }
    return (store[field as keyof Store] as string | null) ?? '';
  };

  const getConfidence = (field: string) => {
    return store.field_confidences?.[field];
  };

  // Check if store is ready for approval
  const canApprove =
    store.review_status !== 'approved' &&
    store.blocking_fields.length === 0 &&
    dirty.size === 0;

  const candidateMergeStores = allStores.filter((s) => s.id !== store.id);

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm h-full flex flex-col overflow-hidden">
      {/* Header */}
      <div className="px-5 py-4 border-b border-slate-100 flex items-start justify-between gap-3 bg-slate-50/50">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <Building2 className="w-5 h-5 text-indigo-600 flex-shrink-0" />
            <h2 className="text-base font-bold text-slate-900 truncate">
              {store.full_name ?? 'Unnamed Supplier'}
            </h2>
            <StatusBadge status={store.review_status} />
            <DuplicateBadge status={store.duplicate_status} note={store.duplicate_note} />
            {store.is_manually_edited && (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                <Edit3 className="w-3 h-3" /> Manually Edited
              </span>
            )}
          </div>
          <div className="flex items-center gap-3 text-xs text-slate-500 font-mono mt-1">
            <span>GSTIN: {store.gstin ?? '—'}</span>
            <span>•</span>
            <span>PAN: {store.pan_no ?? '—'}</span>
          </div>
        </div>
        <button
          onClick={onClose}
          className="text-slate-400 hover:text-slate-700 text-lg leading-none p-1 rounded-lg hover:bg-slate-100 transition"
        >
          ✕
        </button>
      </div>

      {/* Banner */}
      {banner && (
        <div
          className={`px-5 py-2.5 text-xs font-semibold flex items-center gap-2 ${banner.type === 'success'
            ? 'bg-emerald-50 text-emerald-800 border-b border-emerald-100'
            : 'bg-rose-50 text-rose-800 border-b border-rose-100'
            }`}
        >
          {banner.type === 'success' ? (
            <CheckCircle2 className="w-4 h-4 text-emerald-600 flex-shrink-0" />
          ) : (
            <AlertTriangle className="w-4 h-4 text-rose-600 flex-shrink-0" />
          )}
          {banner.text}
        </div>
      )}

      {/* Duplicate / Conflicting GSTIN Warning Banner */}
      {store.duplicate_status !== 'unique' && (
        <div className="mx-5 mt-4 p-4 rounded-xl bg-amber-50 border border-amber-200 text-xs shadow-xs">
          <div className="flex items-start gap-3">
            <ShieldAlert className="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" />
            <div className="flex-1 space-y-2">
              <div>
                <p className="font-bold text-amber-900 text-sm">
                  {store.duplicate_status === 'conflicting_gstin'
                    ? 'Conflicting GSTIN Detected'
                    : 'Suspected Duplicate Supplier'}
                </p>
                <p className="text-amber-800 mt-1 leading-relaxed">
                  {store.duplicate_note ||
                    'This supplier profile shares substantial name or address similarity with another supplier entity. Please disambiguate.'}
                </p>
              </div>

              {/* Action Buttons */}
              <div className="flex flex-wrap items-center gap-3 pt-2">
                <button
                  onClick={handleKeepSeparate}
                  disabled={resolvingDup}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-white border border-amber-300 text-amber-800 hover:bg-amber-100 transition shadow-2xs disabled:opacity-50"
                >
                  <Check className="w-3.5 h-3.5" />
                  Confirm as Distinct Supplier
                </button>

                {candidateMergeStores.length > 0 && (
                  <div className="flex items-center gap-2">
                    <select
                      value={mergeTargetId}
                      onChange={(e) => setMergeTargetId(e.target.value)}
                      className="text-xs rounded-lg border border-amber-300 bg-white px-2.5 py-1.5 text-slate-700 outline-none"
                    >
                      <option value="">Select supplier to merge into…</option>
                      {candidateMergeStores.map((cand) => (
                        <option key={cand.id} value={cand.id}>
                          {cand.full_name} ({cand.gstin || 'No GSTIN'})
                        </option>
                      ))}
                    </select>
                    <button
                      onClick={handleMergeInto}
                      disabled={resolvingDup || !mergeTargetId}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-amber-600 text-white hover:bg-amber-700 transition shadow-2xs disabled:opacity-50"
                    >
                      <GitMerge className="w-3.5 h-3.5" />
                      Merge Into Target
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Main Body - Scrollable */}
      <div className="flex-1 overflow-y-auto px-5 py-4 space-y-6">

        {/* Section 1: Associated Invoices & Export Document Reference */}
        <div className="bg-slate-50/70 rounded-xl p-4 border border-slate-200">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-bold text-slate-700 uppercase tracking-wider flex items-center gap-1.5">
              <FileText className="w-3.5 h-3.5 text-indigo-600" />
              Associated Invoices ({distinctInvoiceGroups.length}
              {store.linked_invoices.length > distinctInvoiceGroups.length
                ? ` · ${store.linked_invoices.length} files`
                : ''})
            </h3>
            <span className="text-[11px] text-slate-400">
              Select which invoice provides the export Document No.
            </span>
          </div>

          {distinctInvoiceGroups.length === 0 ? (
            <p className="text-xs text-slate-400 italic">No invoices linked.</p>
          ) : (
            <div className="space-y-2 mt-2">
              {distinctInvoiceGroups.map((grp) => (
                <div
                  key={grp.key}
                  className={`flex items-center justify-between p-3 rounded-lg border text-xs gap-3 transition ${grp.is_primary
                      ? 'border-indigo-300 bg-indigo-50/50 shadow-2xs'
                      : 'border-slate-200 bg-white hover:border-slate-300'
                    }`}
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <input
                      type="radio"
                      name={`primary_invoice_${store.id}`}
                      checked={grp.is_primary}
                      onChange={() => handleSetPrimaryInvoice(grp.primaryLink)}
                      disabled={settingPrimary === grp.primaryLink.id}
                      className="w-4 h-4 text-indigo-600 focus:ring-indigo-500 cursor-pointer"
                      title="Set as export Document Reference"
                    />
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-mono font-bold text-slate-800">
                          {grp.invoice_number ?? 'Invoice No. Not Found'}
                        </span>
                        {grp.is_primary && (
                          <span className="px-1.5 py-0.2 rounded bg-indigo-100 text-indigo-700 text-[10px] font-bold">
                            Default Export Reference
                          </span>
                        )}
                        {grp.links.length > 1 && (
                          <span className="px-1.5 py-0.2 rounded bg-amber-100 text-amber-800 border border-amber-200 text-[10px] font-medium">
                            {grp.links.length} source files
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-3 text-slate-500 text-[11px] mt-0.5">
                        {grp.invoice_date && <span>Date: {grp.invoice_date}</span>}
                        <span>Type: {grp.document_type || 'Tax Invoice'}</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 flex-shrink-0 flex-wrap justify-end">
                    {grp.links.length === 1 ? (
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            await openAuthenticatedPdfInNewTab(`/api/invoices/${grp.links[0].invoice_id}/file`);
                          } catch (err: unknown) {
                            showBanner('error', err instanceof Error ? err.message : 'Unable to open PDF.');
                          }
                        }}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded bg-white border border-slate-200 text-indigo-600 hover:text-indigo-800 hover:border-indigo-200 transition text-xs font-medium shadow-2xs"
                        title={
                          grp.links[0].filename
                            ? `Open ${grp.links[0].filename} in a new tab`
                            : 'Open and inspect original invoice PDF in a new tab'
                        }
                      >
                        <ExternalLink className="w-3.5 h-3.5" /> View PDF
                      </button>
                    ) : (
                      grp.links.map((lnk, idx) => (
                        <button
                          key={lnk.id}
                          type="button"
                          onClick={async () => {
                            try {
                              await openAuthenticatedPdfInNewTab(`/api/invoices/${lnk.invoice_id}/file`);
                            } catch (err: unknown) {
                              showBanner('error', err instanceof Error ? err.message : 'Unable to open PDF.');
                            }
                          }}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded bg-white border border-slate-200 text-indigo-600 hover:text-indigo-800 hover:border-indigo-200 transition text-xs font-medium shadow-2xs"
                          title={
                            lnk.filename
                              ? `Open ${lnk.filename} in a new tab`
                              : `Open source file #${idx + 1} in a new tab`
                          }
                        >
                          <ExternalLink className="w-3 h-3" />
                          View PDF {lnk.filename ? `(${lnk.filename})` : `#${idx + 1}`}
                        </button>
                      ))
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Section 2: Supplier Identification */}
        <div>
          <h3 className="text-xs font-bold text-slate-700 uppercase tracking-wider mb-3">
            Supplier Identification
          </h3>
          <div className="space-y-3">
            <EditableField
              field="full_name"
              label="Full Name (Legal Supplier Entity)"
              value={store.full_name}
              editValue={getVal('full_name')}
              isDirty={dirty.has('full_name')}
              onChange={(v) => setField('full_name', v)}
              confidence={getConfidence('full_name')}
              isMandatory={false}
              maxLength={50}
              placeholder="e.g. KRISHNA WOODLAM"
            />

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {/* GSTIN Display */}
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  GSTIN
                </label>
                <div className="flex items-center justify-between p-2.5 bg-slate-50 rounded-lg border border-slate-200 text-xs font-mono text-slate-800">
                  <span>{store.gstin ?? <span className="text-slate-400 italic">Not extracted</span>}</span>
                  {store.gstin && (
                    <span className="text-[10px] text-emerald-700 bg-emerald-50 px-1.5 py-0.2 rounded border border-emerald-200 font-sans font-medium">
                      Validated
                    </span>
                  )}
                </div>
              </div>

              {/* PAN Display & Provenance */}
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  PAN & Provenance
                </label>
                <div className="flex items-center justify-between p-2.5 bg-slate-50 rounded-lg border border-slate-200 text-xs font-mono text-slate-800">
                  <span>{store.pan_no ?? <span className="text-slate-400 italic">—</span>}</span>
                  <PanProvenanceBadge source={store.pan_source} />
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Section 3: Physical Address */}
        <div>
          <h3 className="text-xs font-bold text-slate-700 uppercase tracking-wider mb-3">
            Physical Address
          </h3>
          <div className="space-y-3">
            <EditableField
              field="address"
              label="Address"
              value={store.address}
              editValue={getVal('address')}
              isDirty={dirty.has('address')}
              onChange={(v) => setField('address', v)}
              confidence={getConfidence('address')}
              isMandatory={false}
              maxLength={200}
              placeholder="Street address, building, premises"
            />

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <EditableField
                field="city"
                label="City"
                value={store.city}
                editValue={getVal('city')}
                isDirty={dirty.has('city')}
                onChange={(v) => setField('city', v)}
                confidence={getConfidence('city')}
                maxLength={50}
                placeholder="City / District"
              />
              <EditableField
                field="pin"
                label="PIN Code"
                value={store.pin}
                editValue={getVal('pin')}
                isDirty={dirty.has('pin')}
                onChange={(v) => setField('pin', v)}
                confidence={getConfidence('pin')}
                maxLength={6}
                placeholder="6-digit postal code"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <EditableField
                field="state"
                label="State"
                value={store.state}
                editValue={getVal('state')}
                isDirty={dirty.has('state')}
                onChange={(v) => setField('state', v)}
                confidence={getConfidence('state')}
                isMandatory={false}
                maxLength={50}
                placeholder="State / Union Territory"
              />
              <EditableField
                field="country"
                label="Country"
                value={store.country}
                editValue={getVal('country')}
                isDirty={dirty.has('country')}
                onChange={(v) => setField('country', v)}
                confidence={getConfidence('country')}
                isMandatory={false}
                maxLength={50}
                placeholder="e.g. India"
                hint={
                  store.country_source === 'extracted'
                    ? 'Extracted from invoice text.'
                    : store.country_source === 'defaulted'
                      ? 'Auto-defaulted to India (not found on invoice). Editable.'
                      : store.country_source === 'manual'
                        ? 'Manually entered by operator.'
                        : 'Defaults to India when not on invoice.'
                }
              />
            </div>
          </div>
        </div>

        {/* Section 4: Contact Information */}
        <div>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-xs font-bold text-slate-700 uppercase tracking-wider">
              Contact Details
            </h3>
            <MobileProvenanceBadge source={store.mobile_source} />
          </div>
          <div className="space-y-3">
            <EditableField
              field="mobile_no"
              label="Mobile No"
              value={store.mobile_no}
              editValue={getVal('mobile_no')}
              isDirty={dirty.has('mobile_no')}
              onChange={(v) => setField('mobile_no', v)}
              confidence={getConfidence('mobile_no')}
              isMandatory={false}
              maxLength={10}
              placeholder="10-digit mobile number (optional)"
              hint={
                store.mobile_source === 'synthetic_placeholder'
                  ? 'Synthetic placeholder assigned during extraction. You may replace it with an actual 10-digit mobile number anytime.'
                  : store.mobile_source === 'ocr_extracted'
                    ? 'Extracted from supplier invoice.'
                    : store.mobile_source === 'manual'
                      ? 'Manually entered by operator.'
                      : 'Optional for approval. Export requires a 10-digit mobile or configured synthetic range.'
              }
            />
            {store.mobile_config_warning && !store.mobile_no && (
              <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-800 flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 text-amber-600 flex-shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold">Synthetic Mobile Configuration Required</p>
                  <p className="mt-0.5 text-[11px]">{store.mobile_config_warning}</p>
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <EditableField
                field="phone_no"
                label="Phone No"
                value={store.phone_no}
                editValue={getVal('phone_no')}
                isDirty={dirty.has('phone_no')}
                onChange={(v) => setField('phone_no', v)}
                confidence={getConfidence('phone_no')}
                maxLength={12}
                placeholder="Landline / Alternate phone"
              />
              <EditableField
                field="email_id"
                label="Email ID"
                value={store.email_id}
                editValue={getVal('email_id')}
                isDirty={dirty.has('email_id')}
                onChange={(v) => setField('email_id', v)}
                confidence={getConfidence('email_id')}
                maxLength={50}
                placeholder="contact@supplier.com"
              />
            </div>
          </div>
        </div>

        {/* Section 5: Document Reference for Export */}
        <div>
          <h3 className="text-xs font-bold text-slate-700 uppercase tracking-wider mb-3">
            Export Document Reference
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <EditableField
              field="default_document_type"
              label="Document Type"
              value={store.default_document_type}
              editValue={getVal('default_document_type')}
              isDirty={dirty.has('default_document_type')}
              onChange={(v) => setField('default_document_type', v)}
              maxLength={50}
              placeholder="Tax Invoice"
            />
            <EditableField
              field="default_document_no"
              label="Document No (Invoice No)"
              value={store.default_document_no}
              editValue={getVal('default_document_no')}
              isDirty={dirty.has('default_document_no')}
              onChange={(v) => setField('default_document_no', v)}
              maxLength={50}
              placeholder="e.g. 002 or 43/26-27"
              hint="Distinguished from IRN or e-way bill"
            />
          </div>
        </div>

        {/* Section 6: Raw OCR Header Snippet (Audit & Verification) */}
        {store.raw_header_text && (
          <div className="border border-slate-200 rounded-xl overflow-hidden bg-white">
            <button
              onClick={() => setShowRawOcr(!showRawOcr)}
              className="w-full px-4 py-2.5 bg-slate-50 flex items-center justify-between text-xs font-medium text-slate-700 hover:bg-slate-100 transition"
            >
              <span className="flex items-center gap-1.5 font-semibold">
                <FileText className="w-3.5 h-3.5 text-slate-500" />
                Raw OCR Header Text (Audit Reference)
              </span>
              {showRawOcr ? <ChevronUp className="w-4 h-4 text-slate-500" /> : <ChevronDown className="w-4 h-4 text-slate-500" />}
            </button>
            {showRawOcr && (
              <div className="p-3 bg-slate-900 text-slate-200 font-mono text-[11px] leading-relaxed max-h-48 overflow-y-auto whitespace-pre-wrap select-all">
                {store.raw_header_text}
              </div>
            )}
          </div>
        )}

        {/* Blocking Fields Alert Box — only shows if mobile_no format is invalid */}
        {store.blocking_fields.length > 0 && store.review_status !== 'approved' && (
          <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-xs">
            <p className="font-bold text-amber-800 mb-1.5 flex items-center gap-1.5">
              <AlertTriangle className="w-4 h-4 text-amber-600" />
              Fix before approving:
            </p>
            <ul className="list-disc list-inside text-amber-700 space-y-0.5 ml-1">
              {store.blocking_fields.map((f) => (
                <li key={f} className="capitalize">
                  {f.replace(/_/g, ' ')}
                  {f === 'mobile_no' ? ' (must be 10 numeric digits)' : ''}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Footer Controls */}
      <div className="px-5 py-3.5 border-t border-slate-200 bg-slate-50/50 flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2">
          {dirty.size > 0 && (
            <>
              <button
                onClick={handleSave}
                disabled={saving}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700 disabled:opacity-50 shadow-sm transition"
              >
                {saving ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
                Save Changes ({dirty.size})
              </button>
              <button
                onClick={handleDiscard}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 text-slate-700 text-xs font-medium hover:bg-slate-100 transition"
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
              disabled={!canApprove || approving}
              title={
                dirty.size > 0
                  ? 'Please save changes first'
                  : store.blocking_fields.length > 0
                    ? 'Fix invalid fields before approval'
                    : 'Approve store profile for export'
              }
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed shadow-sm transition"
            >
              {approving ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <CheckCircle2 className="w-4 h-4" />}
              Approve Store Profile
            </button>
          ) : (
            <button
              onClick={handleReopen}
              disabled={reopening}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 text-xs font-semibold hover:bg-slate-50 disabled:opacity-50 transition"
            >
              {reopening ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Undo2 className="w-3.5 h-3.5" />}
              Reopen Store for Editing
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main StoreWorkspace Container
// ---------------------------------------------------------------------------

export default function StoreWorkspace({ dataVersion = 0 }: { dataVersion?: number }) {
  const [subTab, setSubTab] = useState<'review' | 'export'>('review');
  const [stores, setStores] = useState<Store[]>([]);
  const [statusSummary, setStatusSummary] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [selectedStatus, setSelectedStatus] = useState('all');
  const [selectedStore, setSelectedStore] = useState<Store | null>(null);
  const [lastRefreshed, setLastRefreshed] = useState('');

  const fetchStores = useCallback(async () => {
    setLoading(true);
    try {
      const url =
        selectedStatus !== 'all' ? `/api/stores?status=${selectedStatus}` : '/api/stores';
      const res = await apiFetch(url);
      if (res.ok) {
        const data: StoreListResponse = await res.json();
        setStores(data.items);
        setStatusSummary(data.status_summary);
        setLastRefreshed(new Date().toLocaleTimeString());

        // Update currently selected store instance (clears if deleted/archived)
        setSelectedStore((prev) => {
          if (!prev) return null;
          return data.items.find((s) => s.id === prev.id) ?? null;
        });
      }
    } catch (err) {
      console.error('Failed to fetch stores:', err);
    } finally {
      setLoading(false);
    }
  }, [selectedStatus]);

  useEffect(() => {
    fetchStores();
  }, [fetchStores, dataVersion]);

  const statusTabs = [
    { key: 'all', label: 'All Suppliers', count: statusSummary.all ?? 0 },
    { key: 'pending', label: 'Pending Review', count: statusSummary.pending ?? 0 },
    { key: 'needs_review', label: 'Needs Attention', count: statusSummary.needs_review ?? 0 },
    { key: 'approved', label: 'Approved', count: statusSummary.approved ?? 0 },
  ];

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden flex flex-col min-h-[680px]">
      {/* Top Header */}
      <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between bg-white">
        <div className="flex items-center gap-3">
          <div className="bg-indigo-600 p-2.5 rounded-xl text-white shadow-sm">
            <Building2 className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Supplier & Store Master Review
            </h2>
            <p className="text-xs text-slate-500">
              Verify, edit, deduplicate, and approve unique supplier details for Client Import export.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {/* Sub-tab Navigation */}
          <div className="inline-flex rounded-lg border border-slate-200 p-0.5 bg-slate-100">
            <button
              onClick={() => setSubTab('review')}
              className={`px-3 py-1.5 text-xs font-semibold rounded-md transition ${subTab === 'review'
                ? 'bg-white text-indigo-700 shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
                }`}
            >
              Review & Verification
            </button>
            <button
              onClick={() => setSubTab('export')}
              className={`px-3 py-1.5 text-xs font-semibold rounded-md transition flex items-center gap-1.5 ${subTab === 'export'
                ? 'bg-white text-indigo-700 shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
                }`}
            >
              <FileSpreadsheet className="w-3.5 h-3.5" />
              Excel Export (cust.xlsx)
            </button>
          </div>

          {lastRefreshed && (
            <span className="text-xs text-slate-400">Updated: {lastRefreshed}</span>
          )}
          <button
            onClick={fetchStores}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition shadow-2xs disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {subTab === 'export' ? (
        <div className="p-6">
          <StoreExportDashboard
            dataVersion={dataVersion}
            onNavigateToStore={(id) => {
              const target = stores.find((s) => s.id === id);
              if (target) {
                setSelectedStore(target);
                setSubTab('review');
              }
            }}
          />
        </div>
      ) : (
        <>
          {/* Filter Tabs */}
          <div className="flex border-b border-slate-200 px-6 gap-2 bg-slate-50/50 overflow-x-auto">
            {statusTabs.map((tab) => (
              <button
                key={tab.key}
                onClick={() => setSelectedStatus(tab.key)}
                className={`flex items-center gap-2 px-4 py-3 text-xs font-semibold border-b-2 transition whitespace-nowrap ${selectedStatus === tab.key
                  ? 'border-indigo-600 text-indigo-700 bg-white'
                  : 'border-transparent text-slate-600 hover:text-slate-900 hover:bg-white/60'
                  }`}
              >
                {tab.label}
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${selectedStatus === tab.key
                    ? 'bg-indigo-100 text-indigo-800'
                    : 'bg-slate-200/80 text-slate-600'
                    }`}
                >
                  {tab.count}
                </span>
              </button>
            ))}
          </div>

          {/* Main Content Area */}
          {loading && stores.length === 0 ? (
            <div className="flex-1 p-16 text-center text-slate-400 flex flex-col items-center justify-center">
              <RefreshCw className="w-8 h-8 animate-spin text-indigo-500 mb-3" />
              <p className="text-sm font-medium text-slate-600">Loading supplier profiles…</p>
            </div>
          ) : stores.length === 0 ? (
            <div className="flex-1 p-16 text-center flex flex-col items-center justify-center">
              <div className="bg-slate-100 p-4 rounded-full mb-3 text-slate-400">
                <Building2 className="w-10 h-10" />
              </div>
              <p className="text-base font-bold text-slate-700">No Supplier Records Found</p>
              <p className="text-xs text-slate-500 max-w-sm mt-1">
                Upload supplier invoices to extract and manage supplier master records for Sri Jain Plywoods & Glasses.
              </p>
            </div>
          ) : (
            <div className="flex-1 flex overflow-hidden min-h-[580px]">
              {/* Supplier Master Cards List */}
              <div
                className={`overflow-y-auto p-5 transition-all ${selectedStore
                  ? 'w-full md:w-96 border-r border-slate-200 flex-shrink-0'
                  : 'w-full'
                  }`}
              >
                <div
                  className={`grid gap-3.5 ${selectedStore
                    ? 'grid-cols-1'
                    : 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3'
                    }`}
                >
                  {stores.map((s) => (
                    <StoreCard
                      key={s.id}
                      store={s}
                      isSelected={selectedStore?.id === s.id}
                      onSelect={() => setSelectedStore(s)}
                    />
                  ))}
                </div>
              </div>

              {/* Supplier Detail & Editing Panel */}
              {selectedStore ? (
                <div className="flex-1 overflow-hidden p-5 bg-slate-50/40">
                  <StoreDetailPanel
                    store={selectedStore}
                    allStores={stores}
                    onClose={() => setSelectedStore(null)}
                    onUpdated={fetchStores}
                  />
                </div>
              ) : (
                <div className="hidden md:flex flex-1 items-center justify-center text-center p-8 text-slate-400 bg-slate-50/30">
                  <div>
                    <Building2 className="w-12 h-12 mx-auto text-slate-300 mb-2" />
                    <p className="text-sm font-semibold text-slate-600">Select a Supplier</p>
                    <p className="text-xs text-slate-400 max-w-xs mt-1">
                      Click any supplier card on the left to verify details, make manual corrections, and approve.
                    </p>
                  </div>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
