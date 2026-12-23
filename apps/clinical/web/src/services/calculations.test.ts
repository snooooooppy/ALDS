import { afterEach, expect, it, vi } from 'vitest';
import { waitForCalculation, type Job } from './calculations';
import { request } from './httpClient';

vi.mock('./httpClient', () => ({ API_PREFIX: '/api/v1', request: vi.fn() }));
const queued = { id: 'test', status: 'queued', position: 2 } as Job;
afterEach(() => {
  vi.useRealTimers();
  vi.resetAllMocks();
});

it('轮询同一任务，断线恢复后获取完成状态，不重新提交', async () => {
  vi.useFakeTimers();
  const ctrl = new AbortController(),
    phase = vi.fn();
  vi.mocked(request)
    .mockRejectedValueOnce(new Error())
    .mockResolvedValueOnce({ ...queued, status: 'running', message: '已比价 3 / 5 票' })
    .mockResolvedValueOnce({ ...queued, status: 'succeeded' });
  const result = waitForCalculation(queued, 5, phase, ctrl.signal);
  expect(phase).toHaveBeenCalledWith('排队中 · 第 2 位');
  await vi.advanceTimersByTimeAsync(3600);
  expect(phase).toHaveBeenLastCalledWith('已比价 3 / 5 票');
  expect((await result)?.status).toBe('succeeded');
  expect(request).toHaveBeenCalledTimes(3);
  for (const call of vi.mocked(request).mock.calls)
    expect(call).toEqual(['/api/v1/calculation-jobs/test', { signal: ctrl.signal }]);
});
it('离开页面后忽略已经在途的成功响应，不取消服务器任务', async () => {
  vi.useFakeTimers();
  const ctrl = new AbortController();
  vi.mocked(request).mockImplementationOnce(async () => {
    ctrl.abort();
    return { ...queued, status: 'succeeded' };
  });
  const result = waitForCalculation(queued, 1, vi.fn(), ctrl.signal);
  await vi.advanceTimersByTimeAsync(1200);
  expect(await result).toBeUndefined();
  expect(request).toHaveBeenCalledTimes(1);
});

it('引擎重试回到排队时暂停装箱阶段，重新运行后恢复', async () => {
  vi.useFakeTimers();
  const status = vi.fn(),
    phase = vi.fn();
  const running = { ...queued, status: 'running' };
  vi.mocked(request)
    .mockResolvedValueOnce(queued)
    .mockResolvedValueOnce(running)
    .mockResolvedValueOnce({ ...queued, status: 'succeeded' });
  const result = waitForCalculation(running, 5, phase, new AbortController().signal, status);
  await vi.advanceTimersByTimeAsync(1200);
  expect(status).toHaveBeenLastCalledWith('queued');
  expect(phase).toHaveBeenLastCalledWith('排队中 · 第 2 位');
  await vi.advanceTimersByTimeAsync(2400);
  expect(status.mock.calls.flat()).toEqual(['running', 'queued', 'running']);
  expect((await result)?.status).toBe('succeeded');
});
