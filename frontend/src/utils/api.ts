// Authenticated API fetch helper with VITE_API_BASE_URL resolution, HTTP-only cookies,
// CSRF header injection, Blob preview/download helpers, and session-expiration handling.

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS']);
const CSRF_COOKIE_NAME = 'invoice_csrf';

let memoryCsrfToken: string | null = null;
let unauthorizedHandler: ((reason?: string) => void) | null = null;
let warnedMissingProdBase = false;

export function setMemoryCsrfToken(token: string | null): void {
  memoryCsrfToken = token;
}

export function setUnauthorizedHandler(handler: ((reason?: string) => void) | null): void {
  unauthorizedHandler = handler;
}

function readCookie(name: string): string | null {
  if (typeof document === 'undefined') return null;
  const escaped = name.replace(/[-[\]{}()*+?.,\\^$|#\s]/g, '\\$&');
  const match = document.cookie.match(new RegExp(`(?:^|;\\s*)${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

export function getCsrfToken(): string | null {
  return readCookie(CSRF_COOKIE_NAME) || memoryCsrfToken;
}

function getRuntimeViteEnv(): { baseUrl?: string; isProd: boolean } {
  try {
    // Direct static property access so Vite inlines import.meta.env.* at build time;
    // falls into catch safely when tests run outside Vite under plain Node.js.
    const rawBaseUrl = import.meta.env.VITE_API_BASE_URL;
    const rawProd = import.meta.env.PROD;
    return {
      baseUrl: typeof rawBaseUrl === 'string' ? rawBaseUrl : undefined,
      isProd: Boolean(rawProd),
    };
  } catch {
    return { baseUrl: undefined, isProd: false };
  }
}

export function normalizeApiBaseUrl(rawBaseUrl?: string | null): string {
  const trimmed = (rawBaseUrl || '').trim();
  if (!trimmed) return '';

  let normalized = trimmed.replace(/\/+$/, '');
  if (normalized.endsWith('/api')) {
    normalized = normalized.slice(0, -4).replace(/\/+$/, '');
  }

  if (!/^https?:\/\/[^/\s]+/i.test(normalized)) {
    throw new Error('Invalid VITE_API_BASE_URL configuration: expected an http(s) origin.');
  }

  return normalized;
}

export function resolveApiUrl(
  pathOrUrl: string,
  configuredBaseUrl?: string | null,
  isProdOverride?: boolean
): string {
  if (/^(https?:\/\/|blob:|data:)/i.test(pathOrUrl)) {
    return pathOrUrl;
  }

  const normalizedPath = pathOrUrl.startsWith('/') ? pathOrUrl : `/${pathOrUrl}`;
  const dedupedPath = normalizedPath.replace(/^\/api\/api(\/|$)/, '/api$1');

  const runtime = getRuntimeViteEnv();
  const rawBase = configuredBaseUrl !== undefined ? configuredBaseUrl : runtime.baseUrl;
  const isProd = isProdOverride !== undefined ? isProdOverride : runtime.isProd;
  const baseUrl = normalizeApiBaseUrl(rawBase);

  if (!baseUrl) {
    if (isProd && !warnedMissingProdBase && typeof console !== 'undefined') {
      warnedMissingProdBase = true;
      console.warn(
        'VITE_API_BASE_URL is not configured; falling back to same-origin relative /api requests.'
      );
    }
    return dedupedPath;
  }

  return `${baseUrl}${dedupedPath}`;
}

export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const method = (init.method || 'GET').toUpperCase();
  const headers = new Headers(init.headers || undefined);

  if (!SAFE_METHODS.has(method)) {
    const csrf = getCsrfToken();
    if (csrf && !headers.has('X-CSRF-Token')) {
      headers.set('X-CSRF-Token', csrf);
    }
  }

  const target: RequestInfo | URL = typeof input === 'string' ? resolveApiUrl(input) : input;

  const response = await fetch(target, {
    ...init,
    method,
    headers,
    credentials: 'include',
  });

  const urlStr = typeof target === 'string' ? target : target instanceof URL ? target.toString() : target.url;
  const isPublicAuthCall =
    urlStr.includes('/api/auth/login') || urlStr.includes('/api/auth/password-reset/confirm');

  if (response.status === 401 && !isPublicAuthCall && unauthorizedHandler) {
    let detail = 'Your session has expired. Please sign in again.';
    try {
      const cloned = response.clone();
      const body = await cloned.json();
      if (body && typeof body.detail === 'string') {
        detail = body.detail;
      }
    } catch {
      // Ignore parse errors
    }
    memoryCsrfToken = null;
    unauthorizedHandler(detail);
  }

  return response;
}

function parseFilenameFromDisposition(headerValue: string | null): string | null {
  if (!headerValue) return null;
  const utf8Match = headerValue.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim().replace(/^"|"$/g, ''));
    } catch {
      return utf8Match[1].trim().replace(/^"|"$/g, '');
    }
  }
  const plainMatch = headerValue.match(/filename="?([^";]+)"?/i);
  return plainMatch?.[1]?.trim() || null;
}

async function extractErrorDetail(res: Response, fallbackMessage: string): Promise<string> {
  if (res.status === 401) {
    return 'Your session has expired. Please sign in again.';
  }
  try {
    const contentType = res.headers.get('content-type') || '';
    if (contentType.includes('application/json')) {
      const body = await res.json();
      if (body && typeof body.detail === 'string') {
        return body.detail;
      }
    }
  } catch {
    // Fall back to default message
  }
  return `${fallbackMessage} (HTTP ${res.status})`;
}

export async function fetchAuthenticatedBlobUrl(
  apiPath: string,
  options?: { signal?: AbortSignal }
): Promise<{ blobUrl: string; filename: string | null; contentType: string | null }> {
  const res = await apiFetch(apiPath, {
    method: 'GET',
    signal: options?.signal,
  });

  if (!res.ok) {
    throw new Error(await extractErrorDetail(res, 'Failed to fetch protected file'));
  }

  const contentType = res.headers.get('content-type');
  if (contentType && contentType.includes('text/html')) {
    throw new Error('Received HTML instead of file stream. Verify VITE_API_BASE_URL is configured.');
  }

  const blob = await res.blob();
  const blobUrl = URL.createObjectURL(blob);
  const filename = parseFilenameFromDisposition(res.headers.get('content-disposition'));
  return { blobUrl, filename, contentType };
}

export async function downloadAuthenticatedFile(
  apiPath: string,
  fallbackFilename: string
): Promise<void> {
  const { blobUrl, filename } = await fetchAuthenticatedBlobUrl(apiPath);
  const dlLink = document.createElement('a');
  dlLink.href = blobUrl;
  dlLink.download = filename || fallbackFilename;
  document.body.appendChild(dlLink);
  try {
    dlLink.click();
  } finally {
    document.body.removeChild(dlLink);
    setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
  }
}

export async function openAuthenticatedPdfInNewTab(apiPath: string): Promise<void> {
  const { blobUrl } = await fetchAuthenticatedBlobUrl(apiPath);
  const opened = window.open(blobUrl, '_blank', 'noopener,noreferrer');
  if (!opened) {
    const fallbackLink = document.createElement('a');
    fallbackLink.href = blobUrl;
    fallbackLink.target = '_blank';
    fallbackLink.rel = 'noopener noreferrer';
    document.body.appendChild(fallbackLink);
    try {
      fallbackLink.click();
    } finally {
      document.body.removeChild(fallbackLink);
    }
  }
  setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
}
