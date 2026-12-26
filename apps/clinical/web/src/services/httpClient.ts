import { ApiError, parseErrorPayload, toApiError } from '@/services/apiError';

export const API_PREFIX = import.meta.env.VITE_ALDS_SERVER === '1' ? '/clinical/api/v1' : '/api/v1';
export const DEFAULT_TIMEOUT_MS = 15_000;
export const LONG_TIMEOUT_MS = 120_000;

type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

export type RequestOptions = {
  method?: HttpMethod;
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
  headers?: Record<string, string>;
  responseType?: 'json' | 'blob' | 'download' | 'jsonWithHeaders';
};

const SAFE_METHODS = new Set<string>(['GET', 'HEAD', 'OPTIONS']);

let sessionToken: string | null = null;

export const account = { id: '', name: '', maintain: true };
export const selection = { batch: '', master: '', revision: 0, workspace: '' };
const demoKey = () => 'alds:clinical:demo.' + account.id;
const editorKey = 'alds:clinical:editor';
// sessionStorage can be cloned into a new tab. Only reuse a lease within this browsing context.
const tabId = sessionStorage.getItem(editorKey);
const editor =
  tabId && window.name === 'alds-clinical-' + tabId
    ? tabId
    : crypto.getRandomValues(new Uint32Array(4)).join('-');
if (!window.name || window.name.startsWith('alds-clinical-'))
  window.name = 'alds-clinical-' + editor;
sessionStorage.setItem(editorKey, editor);
const batchKey = () => 'alds:clinical:batch.' + account.id;

// Only report reads, their shipment summary and the viewer use the archived
// batch. The active upload, draft, revision and workspace stay untouched.
let reportScope: { base: string; batch: string } | undefined;
export function bindReportBatch(id: string, batch: string) {
  const scope = { base: API_PREFIX + '/simulations/' + encodeURIComponent(id), batch };
  reportScope = scope;
  return () => {
    if (reportScope === scope) reportScope = undefined;
  };
}

export function selectBatch(id: string, result?: string, newlyCreated = false) {
  if (newlyCreated) sessionStorage.setItem(batchKey() + '.new', id);
  sessionStorage.setItem(batchKey(), id);
  if (result) sessionStorage.setItem(batchKey() + '.result', result);
  window.location.assign(
    import.meta.env.BASE_URL +
      (result ? 'simulation-results' : 'order-verification') +
      '?task=' +
      encodeURIComponent(id) +
      (result ? '&result=' + encodeURIComponent(result) : ''),
  );
}

const channel =
  import.meta.env.VITE_ALDS_SERVER === '1' && typeof BroadcastChannel !== 'undefined'
    ? new BroadcastChannel('alds-clinical-session')
    : null;
if (channel) channel.onmessage = () => window.location.reload();

const lastOwner = 'alds:clinical:last-owner';
function rememberPage(id: string | null) {
  if (!id) return;
  sessionStorage.setItem(
    'alds:resume',
    JSON.stringify({
      id,
      url: window.location.pathname + window.location.search + window.location.hash,
    }),
  );
}

export function sessionChanged() {
  sessionStorage.removeItem(lastOwner);
  sessionStorage.removeItem('alds:resume');
  sessionStorage.removeItem(demoKey());
  channel?.postMessage('changed');
  window.location.reload();
}

export async function openSession() {
  const response = await fetch(API_PREFIX + '/session', {
    cache: 'no-store',
    signal: AbortSignal.timeout(DEFAULT_TIMEOUT_MS),
  });
  if (response.status === 401) {
    rememberPage(sessionStorage.getItem(lastOwner));
    return false;
  }
  if (!response.ok) throw new Error('会话初始化失败');
  const data = await response.json();
  if (typeof data.token !== 'string' || !data.token) throw new Error('会话令牌无效');
  sessionToken = data.token;
  account.id = response.headers.get('X-ALDS-User-ID') || '';
  if (account.id) {
    sessionStorage.setItem(lastOwner, account.id);
    const task = new URLSearchParams(window.location.search).get('task');
    if (task && /^[a-f0-9]{32}$/.test(task)) sessionStorage.setItem(batchKey(), task);
    selection.batch = sessionStorage.getItem(batchKey()) || '';
  }
  account.name = decodeURIComponent(response.headers.get('X-ALDS-Username') || '');
  account.maintain = response.headers.get('X-ALDS-Maintain') !== '0';
  return true;
}

async function fetchSessionToken(signal: AbortSignal): Promise<string> {
  if (sessionToken !== null) {
    return sessionToken;
  }
  const response = await fetch(API_PREFIX + '/session', { signal, credentials: 'same-origin' });
  if (!response.ok) {
    throw new ApiError({
      code: 'SESSION_UNAVAILABLE',
      message: '无法获取本机会话令牌',
      status: response.status,
    });
  }
  const data: unknown = await response.json();
  if (
    !data ||
    typeof data !== 'object' ||
    !('token' in data) ||
    typeof data.token !== 'string' ||
    !data.token
  ) {
    throw new ApiError({ code: 'SESSION_UNAVAILABLE', message: '本机会话令牌格式错误' });
  }
  sessionToken = data.token;
  return sessionToken;
}

async function readErrorPayload(response: Response) {
  try {
    return parseErrorPayload(await response.json());
  } catch {
    return null;
  }
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return execute<T>(path, options, true);
}

async function execute<T>(
  path: string,
  options: RequestOptions,
  allowTokenRetry: boolean,
): Promise<T> {
  const { method = 'GET', body, signal, timeoutMs = DEFAULT_TIMEOUT_MS, headers = {} } = options;

  const archived =
    reportScope &&
    (path === reportScope.base ||
      path.startsWith(reportScope.base + '/') ||
      path.startsWith(API_PREFIX + '/packing-jobs/'))
      ? reportScope.batch
      : undefined;
  const batch = archived ?? selection.batch;
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const forwardAbort = () => controller.abort();
  if (signal?.aborted) {
    controller.abort();
  } else {
    signal?.addEventListener('abort', forwardAbort, { once: true });
  }

  try {
    const token = SAFE_METHODS.has(method)
      ? account.id
        ? sessionToken
        : null
      : await fetchSessionToken(controller.signal);
    const isForm = typeof FormData !== 'undefined' && body instanceof FormData;
    const entering = account.id && path === API_PREFIX + '/orders/sample' && method === 'POST';
    const demo =
      account.id && !archived ? sessionStorage.getItem(demoKey()) || (entering ? editor : '') : '';
    const response = await fetch(path, {
      method,
      headers: {
        Accept:
          options.responseType && options.responseType !== 'json' ? '*/*' : 'application/json',
        ...(account.id &&
        !archived &&
        selection.workspace &&
        !SAFE_METHODS.has(method) &&
        !path.includes('/session/')
          ? { 'X-ALDS-Workspace': selection.workspace }
          : {}),
        ...(demo ? { 'X-ALDS-Sample': demo } : {}),
        ...(account.id ? { 'X-ALDS-Editor': editor } : {}),
        ...(account.id && batch ? { 'X-ALDS-Batch': batch } : {}),
        ...(account.id && !archived && selection.master
          ? { 'X-ALDS-Master': selection.master, 'X-ALDS-Revision': String(selection.revision) }
          : {}),
        ...(token ? { 'X-ALDS-Token': token } : {}),
        ...(body === undefined || isForm ? {} : { 'Content-Type': 'application/json' }),
        ...headers,
      },
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
      signal: controller.signal,
      credentials: 'same-origin',
    });

    if (!response.ok) {
      const payload = await readErrorPayload(response);
      if (
        account.id &&
        payload?.code === 'BATCH_NOT_FOUND' &&
        !archived &&
        selection.batch &&
        !path.includes('/batches/')
      ) {
        sessionStorage.removeItem(batchKey());
        window.location.replace(import.meta.env.BASE_URL);
      }
      if (payload?.code === 'SAMPLE_ENDED') {
        sessionStorage.removeItem(demoKey());
        window.location.replace(import.meta.env.BASE_URL);
      }
      if (account.id && payload?.code === 'EDITOR_CHANGED')
        window.dispatchEvent(new Event('alds:lost-editor'));
      if (account.id && response.status === 401) {
        rememberPage(account.id);
        window.location.replace('/');
      } else if (account.id && payload?.code === 'SESSION_CHANGED') window.location.reload();
      if (
        !account.id &&
        payload &&
        payload.code === 'INVALID_SESSION_TOKEN' &&
        allowTokenRetry &&
        !signal?.aborted
      ) {
        // 后端重启会生成新令牌；清掉缓存后重试一次。
        sessionToken = null;
        return execute<T>(path, options, false);
      }
      if (payload) {
        throw new ApiError({
          code: payload.code,
          message: payload.message,
          status: response.status,
          details: payload.details,
          requestId: payload.request_id,
        });
      }
      throw new ApiError({
        code: 'HTTP_ERROR',
        message: `请求失败（HTTP ${response.status}）`,
        status: response.status,
      });
    }

    if (entering) sessionStorage.setItem(demoKey(), demo);
    if (demo && path === API_PREFIX + '/orders/sample' && method === 'DELETE')
      sessionStorage.removeItem(demoKey());
    if (response.status === 204) {
      return undefined as T;
    }
    if (options.responseType === 'blob') return (await response.blob()) as T;
    if (options.responseType === 'download') {
      return {
        blob: await response.blob(),
        disposition: response.headers.get('Content-Disposition') ?? '',
      } as T;
    }
    if (options.responseType === 'jsonWithHeaders') {
      return { data: await response.json(), headers: response.headers } as T;
    }
    return (await response.json()) as T;
  } catch (error) {
    if (controller.signal.aborted) {
      if (timedOut) {
        throw new ApiError({
          code: 'TIMEOUT',
          message: `请求超时（${Math.round(timeoutMs / 1000)} 秒）`,
        });
      }
      throw new ApiError({ code: 'CANCELED', message: '请求已取消' });
    }
    throw toApiError(error);
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', forwardAbort);
  }
}
