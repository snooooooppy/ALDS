import type { components } from '@/services/generated/api-types';

export type ApiErrorPayload = components['schemas']['ErrorResponse'];
export type ApiErrorDetail = components['schemas']['ErrorDetail'];

const FALLBACK_MESSAGE = '请求失败，请稍后重试';

type ApiErrorInit = {
  code: string;
  message: string;
  status?: number;
  details?: ApiErrorDetail[];
  requestId?: string;
};

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: ApiErrorDetail[];
  readonly requestId: string;

  constructor(init: ApiErrorInit) {
    super(init.message || FALLBACK_MESSAGE);
    this.name = 'ApiError';
    this.code = init.code;
    this.status = init.status ?? 0;
    this.details = init.details ?? [];
    this.requestId = init.requestId ?? '';
  }

  get isTimeout(): boolean {
    return this.code === 'TIMEOUT';
  }

  get isCanceled(): boolean {
    return this.code === 'CANCELED';
  }

  get isNetwork(): boolean {
    return this.code === 'NETWORK';
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isDetail(value: unknown): value is ApiErrorDetail {
  return (
    isRecord(value) &&
    (value.row === null || typeof value.row === 'number' || value.row === undefined) &&
    (typeof value.field === 'string' || value.field === undefined)
  );
}

export function parseErrorPayload(value: unknown): ApiErrorPayload | null {
  if (!isRecord(value) || typeof value.code !== 'string' || typeof value.message !== 'string') {
    return null;
  }
  const details = Array.isArray(value.details) ? value.details.filter(isDetail) : [];
  return {
    code: value.code,
    message: value.message,
    details,
    request_id: typeof value.request_id === 'string' ? value.request_id : '',
  };
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error;
  }
  if (error instanceof DOMException && error.name === 'AbortError') {
    return new ApiError({ code: 'CANCELED', message: '请求已取消' });
  }
  if (error instanceof TypeError) {
    return new ApiError({ code: 'NETWORK', message: '无法连接本机服务，请确认应用已启动' });
  }
  return new ApiError({ code: 'UNKNOWN', message: FALLBACK_MESSAGE });
}
