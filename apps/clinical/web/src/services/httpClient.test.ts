import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './apiError';
import { request } from './httpClient';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('request', () => {
  it('returns parsed JSON', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ status: 'ok' })));

    await expect(request<{ status: string }>('/api/v1/health')).resolves.toEqual({ status: 'ok' });
  });

  it('maps a structured error payload to ApiError', async () => {
    const payload = {
      code: 'INVALID_ORDER_QUANTITY',
      message: '订单数量必须为正整数',
      details: [{ row: 12, field: 'quantity', value: '1.5' }],
      request_id: 'req-1',
    };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(payload, 422)));

    await expect(request('/api/v1/orders')).rejects.toMatchObject({
      code: 'INVALID_ORDER_QUANTITY',
      status: 422,
      requestId: 'req-1',
      message: '订单数量必须为正整数',
    });
  });

  it('falls back to an HTTP error when the body is not a contract payload', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('oops', { status: 500 })));

    await expect(request('/api/v1/orders')).rejects.toMatchObject({
      code: 'HTTP_ERROR',
      status: 500,
    });
  });

  it('classifies timeout', async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_url: string, init?: RequestInit) =>
          new Promise((_resolve, reject) => {
            init?.signal?.addEventListener('abort', () =>
              reject(new DOMException('Aborted', 'AbortError')),
            );
          }),
      ),
    );

    const pending = request('/api/v1/slow', { timeoutMs: 1000 });
    const rejection = pending.catch((error: unknown) => error);
    await vi.advanceTimersByTimeAsync(1000);

    const error = await rejection;
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ code: 'TIMEOUT' });
  });

  it('classifies external cancellation', async () => {
    const controller = new AbortController();
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_url: string, init?: RequestInit) =>
          new Promise((_resolve, reject) => {
            init?.signal?.addEventListener('abort', () =>
              reject(new DOMException('Aborted', 'AbortError')),
            );
          }),
      ),
    );

    const pending = request('/api/v1/slow', { signal: controller.signal });
    const rejection = pending.catch((error: unknown) => error);
    controller.abort();

    expect(await rejection).toMatchObject({ code: 'CANCELED' });
  });

  it('classifies network failure', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('failed to fetch')));

    await expect(request('/api/v1/health')).rejects.toMatchObject({ code: 'NETWORK' });
  });

  it('adds the local session token to mutating requests', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/session')) {
        return jsonResponse({ token: 'token-1' });
      }
      return jsonResponse({ ok: true });
    });
    vi.stubGlobal('fetch', fetchMock);

    await request('/api/v1/preferences', {
      method: 'PUT',
      body: { hidden_order_columns: [] },
    });

    const call = fetchMock.mock.calls.find(([input]) => String(input).includes('/preferences'));
    const init = call?.[1];
    expect(init?.headers).toMatchObject({ 'X-ALDS-Token': 'token-1' });
  });

  it('refreshes the session token once after a backend restart', async () => {
    let sampleCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/session')) {
        return jsonResponse({ token: 'fresh-token' });
      }
      if (url.includes('/orders/sample')) {
        sampleCalls += 1;
        if (sampleCalls === 1) {
          return jsonResponse(
            {
              code: 'INVALID_SESSION_TOKEN',
              message: '会话令牌无效',
              details: [],
              request_id: '',
            },
            403,
          );
        }
        return jsonResponse({ imported: 64 });
      }
      return jsonResponse({});
    });
    vi.stubGlobal('fetch', fetchMock);

    await expect(request('/api/v1/orders/sample', { method: 'POST' })).resolves.toEqual({
      imported: 64,
    });
    expect(sampleCalls).toBe(2);
  });
});

it('换号后拒绝旧标签页的写入，不重新获取令牌或重放请求', async () => {
  vi.resetModules();
  const { openSession, request: send, account } = await import('./httpClient');
  const reload = vi.fn();
  vi.stubGlobal('window', { location: { reload } });
  const session = jsonResponse({ token: 'alice-token' });
  session.headers.set('X-ALDS-User-ID', '1');
  session.headers.set('X-ALDS-Username', encodeURIComponent('测试员'));
  session.headers.set('X-ALDS-Maintain', '0');
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(session)
    .mockResolvedValueOnce(
      jsonResponse(
        { code: 'SESSION_CHANGED', message: '请刷新', details: [], request_id: '' },
        403,
      ),
    );
  vi.stubGlobal('fetch', fetchMock);
  expect(await openSession()).toBe(true);
  expect(account).toEqual({ id: '1', name: '测试员', maintain: false });
  await expect(send('/api/v1/orders/sample', { method: 'POST' })).rejects.toMatchObject({
    code: 'SESSION_CHANGED',
  });
  expect(fetchMock.mock.calls[1][1].headers['X-ALDS-Token']).toBe('alice-token');
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(reload).toHaveBeenCalledOnce();
});
