import { API_PREFIX, request, selection } from './httpClient';
import type { components } from './generated/api-types';
import { ApiError } from './apiError';

export type Job = components['schemas']['Job'];
export const jobsUrl = API_PREFIX + '/calculation-jobs';
export const jobsKey = ['calculation-jobs'];
let uncertain: { input: string; key: string } | undefined;

export async function enqueueCalculation(parameters: {
  suppliers: string[];
  default_origin_city: string;
}) {
  const input = JSON.stringify([selection.batch, selection.revision, selection.master, parameters]);
  // getRandomValues is also available on the explicitly enabled HTTP trial.
  const key =
    uncertain?.input === input
      ? uncertain.key
      : crypto.getRandomValues(new Uint32Array(4)).join('-');
  uncertain = { input, key };
  try {
    const job = await request<Job>(jobsUrl, {
      method: 'POST',
      headers: { 'Idempotency-Key': key },
      body: { parameters },
    });
    uncertain = undefined;
    return job;
  } catch (error) {
    if (error instanceof ApiError && error.status >= 400 && error.status < 500)
      uncertain = undefined;
    throw error;
  }
}

// Leaving the page stops observation only. The owner can still open the job from history.
export async function waitForCalculation(
  job: Job,
  ticketCount: number,
  setPhase: (value: string) => void,
  signal: AbortSignal,
  onStatus?: (status: Job['status']) => void,
) {
  let attempts = 0;
  while (!signal.aborted && ['queued', 'running', 'cancelling'].includes(job.status)) {
    if (!attempts) onStatus?.(job.status);
    if (!attempts)
      setPhase(
        job.status === 'queued'
          ? job.position
            ? '排队中 · 第 ' + job.position + ' 位'
            : '排队中'
          : job.status === 'running'
            ? job.message || '正在装箱与比价' + (ticketCount ? ' · ' + ticketCount + ' 票' : '')
            : '正在取消测算…',
      );
    await new Promise((resolve) => window.setTimeout(resolve, 1200));
    if (signal.aborted) return;
    try {
      job = await getCalculation(job.id, signal);
      attempts = 0;
    } catch (error) {
      if (signal.aborted) return;
      if (++attempts < 3) {
        setPhase('正在重新连接…');
        continue;
      }
      throw new Error(
        '暂时无法确认测算状态，请在历史记录中查看，避免重复提交。' +
          (error instanceof Error ? error.message : ''),
      );
    }
  }

  return signal.aborted ? undefined : job;
}

export function getCalculation(id: string, signal?: AbortSignal) {
  return request<Job>(jobsUrl + '/' + encodeURIComponent(id), { signal });
}

export async function batchCalculation(batch: string, signal?: AbortSignal) {
  const jobs = await request<Job[]>(jobsUrl + '?batch=' + encodeURIComponent(batch), { signal });
  return jobs.find((job) => job.batch === batch);
}

export function changeCalculation(id: string, action: 'resume' | 'cancel') {
  return request<Job>(jobsUrl + '/' + encodeURIComponent(id) + '/' + action, { method: 'POST' });
}
