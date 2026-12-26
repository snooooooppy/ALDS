import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useEffect } from 'react';
import { useCalculation } from './useCalculation';
import { type Job } from '@/services/calculations';
import { ApiError } from '@/services/apiError';
import { request } from '@/services/httpClient';
import { getSimulation, type SimulationResponse } from '@/services/api';

const stubs = vi.hoisted(() => ({
  navigate: vi.fn(),
  client: { setQueryData: vi.fn(), invalidateQueries: vi.fn() },
  showToast: vi.fn(),
  setSimulation: vi.fn(),
}));
vi.mock('react-router-dom', () => ({ useNavigate: () => stubs.navigate }));
vi.mock('@tanstack/react-query', () => ({ useQueryClient: () => stubs.client }));
vi.mock('@/shared/hooks/useToast', () => ({ useToast: () => ({ showToast: stubs.showToast }) }));
vi.mock('@/stores/workbenchStore', () => ({
  useWorkbenchStore: { getState: () => ({ setSimulation: stubs.setSimulation }) },
}));
vi.mock('@/services/httpClient', () => ({
  API_PREFIX: '/api/v1',
  request: vi.fn(),
  account: { id: 'account' },
  selection: { batch: 'batch' },
}));
vi.mock('@/services/api', () => ({ getSimulation: vi.fn() }));

const queued = {
  id: 'job',
  batch: 'batch',
  number: 'ALDS-1',
  status: 'queued',
  position: 3,
  included_count: 37,
} as Job;
const complete = { ...queued, status: 'succeeded' };
const simulation = {
  simulation_id: 'job',
  parameters: { suppliers: ['A'], default_origin_city: '苏州' },
} as SimulationResponse;
const path = '/api/v1/calculation-jobs/job';
function Status() {
  const { observe, phase, controls, error } = useCalculation();
  useEffect(() => observe(queued), [observe]);
  return (
    <>
      {phase}
      {controls}
      {error}
    </>
  );
}

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.useRealTimers();
  vi.resetAllMocks();
});

it('转入后台记录本人任务，离开后不再自动打开结果', async () => {
  vi.useFakeTimers();
  const { unmount } = render(<Status />);
  expect(screen.getByText('排队中 · 第 3 位')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: '转入后台' }));
  expect(sessionStorage.getItem('alds:clinical:watch.account.job')).toBe('1');
  expect(stubs.navigate).toHaveBeenCalledWith('/data-preparation');
  unmount();
  await act(() => vi.advanceTimersByTimeAsync(1800));
  expect(request).not.toHaveBeenCalled();
  expect(stubs.navigate).toHaveBeenCalledTimes(1);
});

it('取消需要确认，同时已完成则取回原任务结果', async () => {
  vi.mocked(request)
    .mockRejectedValueOnce(new ApiError({ code: 'JOB_FINISHED', message: '已结束', status: 409 }))
    .mockResolvedValueOnce(complete);
  vi.mocked(getSimulation).mockResolvedValueOnce(simulation);
  render(<Status />);
  fireEvent.click(screen.getByRole('button', { name: '取消测算' }));
  expect(request).not.toHaveBeenCalled();
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: '确认取消' }));
  });
  expect(request).toHaveBeenNthCalledWith(1, path + '/cancel', { method: 'POST' });
  expect(request).toHaveBeenNthCalledWith(
    2,
    path,
    expect.objectContaining({ signal: expect.anything() }),
  );
  expect(getSimulation).toHaveBeenCalledWith('job');
  expect(stubs.navigate).toHaveBeenCalledWith('/simulation-results?task=batch&result=job', {
    replace: true,
  });
});

it('汇总后读取结果失败时只允许重新连接原任务，不能再提交或取消', async () => {
  vi.useFakeTimers();
  vi.mocked(request)
    .mockResolvedValueOnce({ ...queued, status: 'running', message: '已完成比价 19 / 37 票' })
    .mockResolvedValueOnce({ ...queued, status: 'running', message: '正在汇总结果' })
    .mockResolvedValue(complete);
  vi.mocked(getSimulation)
    .mockRejectedValueOnce(new Error('临时断网'))
    .mockResolvedValueOnce(simulation);
  render(<Status />);
  await act(() => vi.advanceTimersByTimeAsync(1200));
  expect(screen.getByText('已完成比价 19 / 37 票')).toBeTruthy();
  await act(() => vi.advanceTimersByTimeAsync(1200));
  expect(screen.getByText('正在汇总结果')).toBeTruthy();
  expect(getSimulation).not.toHaveBeenCalled();
  await act(() => vi.advanceTimersByTimeAsync(1200));
  expect(screen.getAllByRole('button')).toHaveLength(1);
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: '重新连接原任务' }));
  });
  expect(stubs.navigate).toHaveBeenCalledTimes(1);
  expect(getSimulation).toHaveBeenCalledTimes(2);
  for (const [url, options] of vi.mocked(request).mock.calls) {
    expect(url).toBe(path);
    expect(options?.method).toBeUndefined();
  }
});
