import { ApiError, parseErrorPayload, toApiError } from '@/services/apiError';

export const DEFAULT_TIMEOUT_MS = 15_000;
export const LONG_TIMEOUT_MS = 120_000;

type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

export type RequestOptions = {
  method?: HttpMethod;
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
  headers?: Record<string, string>;
};

async function readErrorPayload(response: Response) {
  try {
    return parseErrorPayload(await response.json());
  } catch {
    return null;
  }
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, signal, timeoutMs = DEFAULT_TIMEOUT_MS, headers = {} } = options;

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
    const isForm = typeof FormData !== 'undefined' && body instanceof FormData;
    const response = await fetch(path, {
      method,
      headers: {
        Accept: 'application/json',
        ...(body === undefined || isForm ? {} : { 'Content-Type': 'application/json' }),
        ...headers,
      },
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
      signal: controller.signal,
      credentials: 'same-origin',
    });

    if (!response.ok) {
      const payload = await readErrorPayload(response);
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

    if (response.status === 204) {
      return undefined as T;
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
