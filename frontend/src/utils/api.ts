// Authenticated API fetch helper with HTTP-only cookies, CSRF header injection,
// and automatic session-expiration handling. Never uses localStorage for tokens.

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS']);
const CSRF_COOKIE_NAME = 'invoice_csrf';

let memoryCsrfToken: string | null = null;
let unauthorizedHandler: ((reason?: string) => void) | null = null;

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

export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const method = (init.method || 'GET').toUpperCase();
  const headers = new Headers(init.headers || undefined);

  if (!SAFE_METHODS.has(method)) {
    const csrf = getCsrfToken();
    if (csrf && !headers.has('X-CSRF-Token')) {
      headers.set('X-CSRF-Token', csrf);
    }
  }

  const response = await fetch(input, {
    ...init,
    method,
    headers,
    credentials: 'include',
  });

  const urlStr = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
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
