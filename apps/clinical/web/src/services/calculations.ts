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
