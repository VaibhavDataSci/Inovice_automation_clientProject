import { useState, useRef, DragEvent, ChangeEvent } from 'react';
import { UploadCloud, FileText, X, AlertTriangle, CheckCircle2, Loader2, ArrowUpRight } from 'lucide-react';
import { UploadBatchResponse, UploadItemResult } from '../types';
import { apiFetch } from '../utils/api';

interface UploadZoneProps {
  onUploadComplete: () => void;
}

export default function UploadZone({ onUploadComplete }: UploadZoneProps) {
  const [isDragging, setIsDragging] = useState(false);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadResults, setUploadResults] = useState<UploadBatchResponse | null>(null);
  const [duplicateWarning, setDuplicateWarning] = useState<{
    file: File;
    warning: UploadItemResult;
  } | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  const formatFileSize = (bytes: number): string => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  };

  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const validateAndAddFiles = (files: FileList | File[]) => {
    setErrorMessage(null);
    setUploadResults(null);
    const validPdfs: File[] = [];
    const invalidNames: string[] = [];
    const oversizedNames: string[] = [];

    Array.from(files).forEach((file) => {
      // Must have .pdf extension or application/pdf type
      if (!file.name.toLowerCase().endsWith('.pdf') && file.type !== 'application/pdf') {
        invalidNames.push(file.name);
        return;
      }
      // Max 25 MB
      if (file.size > 25 * 1024 * 1024) {
        oversizedNames.push(file.name);
        return;
      }
      // Check if already in selectedFiles list
      if (!selectedFiles.some((f) => f.name === file.name && f.size === file.size)) {
        validPdfs.push(file);
      }
    });

    if (invalidNames.length > 0) {
      setErrorMessage(`Unsupported format: ${invalidNames.join(', ')}. Only PDF invoices are accepted.`);
    } else if (oversizedNames.length > 0) {
      setErrorMessage(`File too large: ${oversizedNames.join(', ')}. Maximum allowed size is 25 MB.`);
    }

    if (validPdfs.length > 0) {
      setSelectedFiles((prev) => [...prev, ...validPdfs]);
    }
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      validateAndAddFiles(e.dataTransfer.files);
    }
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      validateAndAddFiles(e.target.files);
    }
  };

  const removeFile = (index: number) => {
    setSelectedFiles((prev) => prev.filter((_, i) => i !== index));
  };

  const clearAll = () => {
    setSelectedFiles([]);
    setErrorMessage(null);
    setUploadResults(null);
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const performUpload = async (filesToUpload: File[], allowDuplicate: boolean = false) => {
    if (filesToUpload.length === 0) return;

    setIsUploading(true);
    setUploadProgress(15);
    setErrorMessage(null);

    const formData = new FormData();
    filesToUpload.forEach((file) => {
      formData.append('files', file);
    });
    formData.append('allow_duplicate', allowDuplicate ? 'true' : 'false');
    formData.append('target_status', 'ready_for_ocr');

    try {
      setUploadProgress(50);
      const res = await apiFetch('/api/invoices/upload', {
        method: 'POST',
        body: formData,
      });

      setUploadProgress(90);
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `Upload failed with status: ${res.status}`);
      }

      const data: UploadBatchResponse = await res.json();
      setUploadResults(data);
      setUploadProgress(100);

      // Check for duplicate warnings
      const firstDuplicate = data.items.find((item) => item.status === 'duplicate_warning');
      if (firstDuplicate && !allowDuplicate) {
        const matchingFile = filesToUpload.find((f) => f.name === firstDuplicate.filename);
        if (matchingFile) {
          setDuplicateWarning({ file: matchingFile, warning: firstDuplicate });
        }
      }

      // If at least one uploaded successfully, remove uploaded files from staged list
      const successfulFilenames = new Set(
        data.items.filter((i) => i.status === 'uploaded').map((i) => i.filename)
      );
      setSelectedFiles((prev) => prev.filter((f) => !successfulFilenames.has(f.name)));

      if (data.uploaded_count > 0) {
        onUploadComplete();
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Upload failed due to network error';
      setErrorMessage(msg);
    } finally {
      setIsUploading(false);
      setTimeout(() => setUploadProgress(0), 1000);
    }
  };

  const handleForceUploadDuplicate = async () => {
    if (!duplicateWarning) return;
    const fileToUpload = duplicateWarning.file;
    setDuplicateWarning(null);
    await performUpload([fileToUpload], true);
  };

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm">
      <div className="flex items-center justify-between pb-4 border-b border-slate-100">
        <div>
          <h2 className="text-base font-semibold text-slate-900 flex items-center">
            <UploadCloud className="w-5 h-5 text-indigo-600 mr-2" />
            Upload Scanned Supplier Invoices
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Supports multi-page tax invoices. PDF files only (up to 25 MB per file).
          </p>
        </div>
        {selectedFiles.length > 0 && (
          <button
            onClick={clearAll}
            disabled={isUploading}
            className="text-xs text-slate-500 hover:text-slate-800 transition"
          >
            Clear Selected
          </button>
        )}
      </div>

      {/* Drag & Drop Area */}
      <div
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onClick={() => fileInputRef.current?.click()}
        className={`mt-4 border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition flex flex-col items-center justify-center ${
          isDragging
            ? 'border-indigo-500 bg-indigo-50/50'
            : 'border-slate-300 hover:border-slate-400 bg-slate-50/50'
        }`}
      >
        <input
          type="file"
          ref={fileInputRef}
          onChange={handleFileChange}
          multiple
          accept=".pdf,application/pdf"
          className="hidden"
        />

        <div className="w-12 h-12 rounded-full bg-indigo-100 text-indigo-600 flex items-center justify-center mb-3">
          <UploadCloud className="w-6 h-6" />
        </div>

        <p className="text-sm font-medium text-slate-900">
          <span className="text-indigo-600 hover:underline">Click to browse</span> or drag and drop invoice PDFs here
        </p>
        <p className="text-xs text-slate-400 mt-1">
          Batch upload supported • Single & multi-page tax invoices
        </p>
      </div>

      {/* Error Message Alert */}
      {errorMessage && (
        <div className="mt-4 p-3 bg-rose-50 border border-rose-200 rounded-lg flex items-start space-x-2 text-xs text-rose-800">
          <AlertTriangle className="w-4 h-4 text-rose-500 shrink-0 mt-0.5" />
          <span>{errorMessage}</span>
        </div>
      )}

      {/* Staged File List */}
      {selectedFiles.length > 0 && (
        <div className="mt-4 space-y-2">
          <div className="flex items-center justify-between text-xs text-slate-500 font-medium px-1">
            <span>Selected Files ({selectedFiles.length})</span>
            <span>Total: {formatFileSize(selectedFiles.reduce((acc, f) => acc + f.size, 0))}</span>
          </div>

          <div className="max-h-48 overflow-y-auto space-y-2 pr-1">
            {selectedFiles.map((file, idx) => (
              <div
                key={`${file.name}-${idx}`}
                className="flex items-center justify-between p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs"
              >
                <div className="flex items-center space-x-2.5 truncate">
                  <FileText className="w-4 h-4 text-rose-600 shrink-0" />
                  <span className="font-medium text-slate-800 truncate">{file.name}</span>
                  <span className="text-slate-400 shrink-0">({formatFileSize(file.size)})</span>
                </div>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    removeFile(idx);
                  }}
                  disabled={isUploading}
                  className="text-slate-400 hover:text-slate-600 p-1"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>

          {/* Upload Progress Bar */}
          {isUploading && (
            <div className="mt-3">
              <div className="flex items-center justify-between text-xs text-slate-500 mb-1">
                <span>Uploading invoices...</span>
                <span>{uploadProgress}%</span>
              </div>
              <div className="w-full bg-slate-100 rounded-full h-2 overflow-hidden">
                <div
                  className="bg-indigo-600 h-2 rounded-full transition-all duration-300"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
            </div>
          )}

          {/* Action Button */}
          <div className="mt-4 flex justify-end">
            <button
              onClick={() => performUpload(selectedFiles, false)}
              disabled={isUploading || selectedFiles.length === 0}
              className="inline-flex items-center px-4 py-2 bg-indigo-600 text-white text-xs font-semibold rounded-lg hover:bg-indigo-700 disabled:opacity-50 transition shadow-sm"
            >
              {isUploading ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" />
                  Uploading...
                </>
              ) : (
                <>
                  <UploadCloud className="w-3.5 h-3.5 mr-1.5" />
                  Upload {selectedFiles.length} {selectedFiles.length === 1 ? 'Invoice' : 'Invoices'}
                </>
              )}
            </button>
          </div>
        </div>
      )}

      {/* Upload Results Summary */}
      {uploadResults && (
        <div className="mt-4 p-4 rounded-lg bg-slate-50 border border-slate-200 space-y-2">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-800">
            <span>Upload Batch Summary</span>
            <div className="flex space-x-2">
              {uploadResults.uploaded_count > 0 && (
                <span className="text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                  {uploadResults.uploaded_count} Uploaded
                </span>
              )}
              {uploadResults.duplicate_count > 0 && (
                <span className="text-amber-700 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">
                  {uploadResults.duplicate_count} Duplicate
                </span>
              )}
              {uploadResults.failed_count > 0 && (
                <span className="text-rose-700 bg-rose-50 px-2 py-0.5 rounded border border-rose-200">
                  {uploadResults.failed_count} Failed
                </span>
              )}
            </div>
          </div>

          <div className="space-y-1.5 pt-2">
            {uploadResults.items.map((item, idx) => (
              <div
                key={idx}
                className="flex items-center justify-between text-xs py-1 px-2 rounded bg-white border border-slate-100"
              >
                <div className="flex items-center space-x-2 truncate">
                  {item.status === 'uploaded' && <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />}
                  {item.status === 'duplicate_warning' && <AlertTriangle className="w-3.5 h-3.5 text-amber-600 shrink-0" />}
                  {item.status === 'failed' && <X className="w-3.5 h-3.5 text-rose-600 shrink-0" />}
                  <span className="font-medium text-slate-800 truncate">{item.filename}</span>
                </div>
                <span className="text-slate-500 text-[11px] shrink-0 ml-2">
                  {item.status === 'uploaded' && `${item.invoice?.page_count} pages • Ready for Extraction`}
                  {item.status === 'duplicate_warning' && 'Duplicate detected'}
                  {item.status === 'failed' && item.error}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Duplicate Warning Modal */}
      {duplicateWarning && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-xl max-w-md w-full p-6 shadow-xl border border-slate-200 animate-in fade-in duration-200">
            <div className="flex items-start space-x-3">
              <div className="w-10 h-10 rounded-full bg-amber-100 text-amber-600 flex items-center justify-center shrink-0">
                <AlertTriangle className="w-5 h-5" />
              </div>
              <div className="flex-1">
                <h3 className="text-sm font-bold text-slate-900">Duplicate Invoice Detected</h3>
                <p className="text-xs text-slate-600 mt-1">
                  An identical document (SHA-256 fingerprint match) already exists in the system:
                </p>

                <div className="mt-3 p-3 bg-slate-50 border border-slate-200 rounded-lg text-xs space-y-1">
                  <p className="text-slate-700 font-medium truncate">
                    File: <span className="font-bold text-slate-900">{duplicateWarning.file.name}</span>
                  </p>
                  <p className="text-slate-500 text-[11px]">
                    Already stored as ID: <code className="text-indigo-600">{duplicateWarning.warning.existing_invoice_id?.slice(0, 8)}...</code>
                  </p>
                  <p className="text-slate-500 text-[11px]">
                    Timestamp: {duplicateWarning.warning.existing_invoice?.created_at ? new Date(duplicateWarning.warning.existing_invoice.created_at).toLocaleString() : 'Earlier'}
                  </p>
                </div>

                <p className="text-xs text-slate-500 mt-3">
                  Do you want to skip this duplicate or explicitly upload another copy?
                </p>

                <div className="mt-5 flex items-center justify-end space-x-2">
                  <button
                    onClick={() => setDuplicateWarning(null)}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-50 transition"
                  >
                    Skip Duplicate
                  </button>
                  <button
                    onClick={handleForceUploadDuplicate}
                    className="inline-flex items-center px-3 py-1.5 rounded-lg bg-amber-600 text-white text-xs font-medium hover:bg-amber-700 transition"
                  >
                    Upload Copy Anyway
                    <ArrowUpRight className="w-3.5 h-3.5 ml-1" />
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

