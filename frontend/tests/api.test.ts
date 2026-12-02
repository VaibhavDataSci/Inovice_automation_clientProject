import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  apiFetch,
  downloadAuthenticatedFile,
  fetchAuthenticatedBlobUrl,
  normalizeApiBaseUrl,
  resolveApiUrl,
  setMemoryCsrfToken,
  setUnauthorizedHandler,
} from '../src/utils/api.ts';

test('resolveApiUrl preserves relative /api path for Vite proxy when base URL is empty', () => {
  assert.equal(resolveApiUrl('/api/invoices', '', false), '/api/invoices');
  assert.equal(resolveApiUrl('api/auth/me', undefined, false), '/api/auth/me');
  assert.equal(resolveApiUrl('/api/api/health', '', false), '/api/health');
});

test('resolveApiUrl resolves production VITE_API_BASE_URL cleanly without double /api/api prefix', () => {
  assert.equal(
    resolveApiUrl('/api/invoices', 'https://api.example.com', true),
    'https://api.example.com/api/invoices'
  );
  assert.equal(
    resolveApiUrl('/api/invoices/123/file', 'https://api.example.com/', true),
    'https://api.example.com/api/invoices/123/file'
  );
  assert.equal(
    resolveApiUrl('/api/export/batches/b1/download', 'https://api.example.com/api/', true),
    'https://api.example.com/api/export/batches/b1/download'
  );
  assert.equal(
    resolveApiUrl('/api/api/stores', 'https://api.example.com', true),
    'https://api.example.com/api/stores'
  );
});

test('normalizeApiBaseUrl rejects invalid URLs and handles missing prod config safely', () => {
  assert.throws(() => normalizeApiBaseUrl('not-a-valid-origin'), /Invalid VITE_API_BASE_URL/);
  const warns: string[] = [];
  const origWarn = console.warn;
  console.warn = (msg?: unknown) => warns.push(String(msg));
  try {
    assert.equal(resolveApiUrl('/api/health', '', true), '/api/health');
    assert.ok(warns.some((w) => w.includes('VITE_API_BASE_URL')));
  } finally {
    console.warn = origWarn;
  }
});

test('apiFetch injects CSRF header on unsafe methods and preserves credentials include', async () => {
  const calls: Array<{ input: RequestInfo | URL; init: RequestInit | undefined }> = [];
  const origFetch = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ input, init });
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  }) as typeof fetch;

  setMemoryCsrfToken('csrf-token-123');
  try {
    await apiFetch('/api/export/generate', { method: 'POST' });
    assert.equal(calls.length, 1);
    assert.equal(calls[0].init?.credentials, 'include');
    const hdrs = new Headers(calls[0].init?.headers);
    assert.equal(hdrs.get('X-CSRF-Token'), 'csrf-token-123');
  } finally {
    setMemoryCsrfToken(null);
    globalThis.fetch = origFetch;
  }
});

test('fetchAuthenticatedBlobUrl handles PDF/Excel blobs and session expiry cleanly', async () => {
  const origFetch = globalThis.fetch;
  const origCreate = URL.createObjectURL;
  const origRevoke = URL.revokeObjectURL;

  const createdBlobs: Blob[] = [];
  const revokedUrls: string[] = [];
  URL.createObjectURL = ((obj: Blob) => {
    createdBlobs.push(obj);
    return 'blob:https://app.example.com/mock-blob-1';
  }) as typeof URL.createObjectURL;
  URL.revokeObjectURL = ((url: string) => {
    revokedUrls.push(url);
  }) as typeof URL.revokeObjectURL;

  try {
    // 1. Successful PDF / Excel blob fetch
    globalThis.fetch = (async () =>
      new Response(new Uint8Array([1, 2, 3, 4]), {
        status: 200,
        headers: {
          'content-type': 'application/pdf',
          'content-disposition': 'inline; filename="invoice_1.pdf"',
        },
      })) as typeof fetch;

    const result = await fetchAuthenticatedBlobUrl('/api/invoices/inv-1/file');
    assert.equal(result.blobUrl, 'blob:https://app.example.com/mock-blob-1');
    assert.equal(result.filename, 'invoice_1.pdf');
    assert.equal(createdBlobs.length, 1);

    // 2. HTML fallback response detection when API base URL is misrouted
    globalThis.fetch = (async () =>
      new Response('<!doctype html><html></html>', {
        status: 200,
        headers: { 'content-type': 'text/html' },
      })) as typeof fetch;

    await assert.rejects(
      () => fetchAuthenticatedBlobUrl('/api/export/batches/b1/download'),
      /Verify VITE_API_BASE_URL/
    );

    // 3. 401 session expiry triggers unauthorizedHandler and rejects download
    let expiredReason: string | undefined;
    setUnauthorizedHandler((reason) => {
      expiredReason = reason;
    });
    setMemoryCsrfToken('active-csrf');
    globalThis.fetch = (async () =>
      new Response(JSON.stringify({ detail: 'Session expired' }), {
        status: 401,
        headers: { 'content-type': 'application/json' },
      })) as typeof fetch;

    await assert.rejects(
      () => fetchAuthenticatedBlobUrl('/api/export/stores/batches/sb1/download'),
      /session has expired/i
    );
    assert.equal(expiredReason, 'Session expired');
    assert.equal(revokedUrls.length, 0);
  } finally {
    setUnauthorizedHandler(null);
    setMemoryCsrfToken(null);
    globalThis.fetch = origFetch;
    URL.createObjectURL = origCreate;
    URL.revokeObjectURL = origRevoke;
  }
});

test('downloadAuthenticatedFile triggers anchor click with filename and revokes Blob URL', async () => {
  const origFetch = globalThis.fetch;
  const origCreate = URL.createObjectURL;
  const origRevoke = URL.revokeObjectURL;
  const origDocument = globalThis.document;
  const origSetTimeout = globalThis.setTimeout;

  const createdAnchors: Array<{ href: string; download: string; clicked: boolean }> = [];
  const revokedUrls: string[] = [];

  globalThis.fetch = (async () =>
    new Response(new Uint8Array([80, 75, 3, 4]), {
      status: 200,
      headers: {
        'content-type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'content-disposition': 'attachment; filename="Export_MasterData_test.xlsx"',
      },
    })) as typeof fetch;

  URL.createObjectURL = (() => 'blob:https://app.example.com/xlsx-1') as typeof URL.createObjectURL;
  URL.revokeObjectURL = ((url: string) => {
    revokedUrls.push(url);
  }) as typeof URL.revokeObjectURL;

  globalThis.document = {
    createElement: () => {
      const anchor = {
        href: '',
        download: '',
        target: '',
        rel: '',
        clicked: false,
        click() {
          this.clicked = true;
        },
      };
      createdAnchors.push(anchor);
      return anchor;
    },
    body: {
      appendChild: () => undefined,
      removeChild: () => undefined,
    },
  } as unknown as Document;

  globalThis.setTimeout = ((fn: () => void) => {
    fn();
    return 0 as unknown as ReturnType<typeof setTimeout>;
  }) as typeof setTimeout;

  try {
    await downloadAuthenticatedFile('/api/export/batches/b1/download', 'fallback.xlsx');
    assert.equal(createdAnchors.length, 1);
    assert.equal(createdAnchors[0].href, 'blob:https://app.example.com/xlsx-1');
    assert.equal(createdAnchors[0].download, 'Export_MasterData_test.xlsx');
    assert.equal(createdAnchors[0].clicked, true);
    assert.deepEqual(revokedUrls, ['blob:https://app.example.com/xlsx-1']);
  } finally {
    globalThis.fetch = origFetch;
    URL.createObjectURL = origCreate;
    URL.revokeObjectURL = origRevoke;
    globalThis.document = origDocument;
    globalThis.setTimeout = origSetTimeout;
  }
});

test('vercel.json includes SPA rewrite and security headers', () => {
  const vercelPath = path.resolve(import.meta.dirname, '../vercel.json');
  const parsed = JSON.parse(fs.readFileSync(vercelPath, 'utf-8'));
  assert.deepEqual(parsed.rewrites, [{ source: '/(.*)', destination: '/index.html' }]);
  const hdrs = parsed.headers[0].headers as Array<{ key: string; value: string }>;
  const keys = hdrs.map((h) => h.key);
  assert.ok(keys.includes('X-Content-Type-Options'));
  assert.ok(keys.includes('Referrer-Policy'));
  assert.ok(keys.includes('Permissions-Policy'));
});
