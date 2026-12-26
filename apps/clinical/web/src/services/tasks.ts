import { useQuery } from '@tanstack/react-query';
import { account, API_PREFIX, request, selection } from './httpClient';
import type { components } from './generated/api-types';

export type Task = components['schemas']['Task'];
export const taskUrl = API_PREFIX + '/batches';
export const taskKey = ['tasks', account.id];
export const running = (s: string) => ['running', 'queued', 'cancelling'].includes(s);
export const statusLabel: Record<string, string> = {
  review: '待核对',
  queued: '排队中',
  running: '测算中',
  cancelling: '正在取消',
  interrupted: '执行中断',
  failed: '测算失败',
  timeout: '测算超时',
  cancelled: '已取消',
  pending: '待确认',
  confirmed: '已确认',
  expired: '报表已过期',
  abandoned: '已放弃',
};
export function useTasks(enabled = true) {
  return useQuery({
    queryKey: taskKey,
    enabled: !!account.id && enabled,
    queryFn: ({ signal }) => request<Task[]>(taskUrl, { signal }),
    refetchInterval: (query) => (query.state.data?.some((t) => running(t.status)) ? 3000 : 30000),
    retry: false,
  });
}
export function editLease(id: string, action: 'claim' | 'takeover' | 'release' | 'renew') {
  return request<boolean>(taskUrl + '/' + encodeURIComponent(id) + '/editor/' + action, {
    method: 'POST',
  });
}
export function currentTask(result?: string | null) {
  return request<Task>(
    taskUrl +
      '/' +
      encodeURIComponent(selection.batch) +
      (result ? '?result=' + encodeURIComponent(result) : ''),
  );
}
