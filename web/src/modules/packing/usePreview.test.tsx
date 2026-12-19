import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, renderHook, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { packingApi, type PackingBin } from '@/services/api';
import { usePreview } from './usePreview';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function layout(bin_id: string, isolated: number, depth: number) {
  return {
    bin_id,
    billing_volume_l: '1',
    box_type: 'A',
    temperature: 'T',
    engine: 'Packvium',
    revision: 1,
    schema_version: '1.1',
    checks: {},
    unit_price: null,
    sequence_mode: 'verified_loading',
    inner_size_mm: [100, 100, 100],
    placements: [],
    metrics: {
      packed_count: 0,
      packed_volume_l: 0,
      geometric_utilization: 0,
      effective_utilization: 0,
    },
    preview_rank: [isolated, 120],
    search_depth: depth,
    layouts: { variant_2: { placements: [], metrics: {} } },
  } satisfies PackingBin;
}

function inspect() {
  const client = new QueryClient();
  return renderHook((id: string) => usePreview('job', 'plan', layout(id, 4, 0), true), {
    initialProps: 'A',
    wrapper: ({ children }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
}

it('深搜结果更差时保留前两轮中较好的方案', async () => {
  const api = vi
    .spyOn(packingApi, 'bin')
    .mockResolvedValueOnce(layout('A', 4, 2))
    .mockResolvedValueOnce(layout('A', 2, 2))
    .mockResolvedValueOnce(layout('A', 3, 2));
  const { result } = inspect();
  await waitFor(() => expect(api).toHaveBeenCalledTimes(3));
  await waitFor(() => expect(result.current.isSearching).toBe(false));
  expect(api.mock.calls.map((call) => call[4])).toEqual([0, 1, 2]);
  expect(result.current.improved?.preview_rank).toEqual([2, 120]);
});

it('切箱和关闭预览会终止未完成的请求，不会串箱', async () => {
  const api = vi
    .spyOn(packingApi, 'bin')
    .mockImplementation(async (_job, _plan, id, _signal, stage) => {
      if (!stage) return layout(id, 2, 2);
      return new Promise<PackingBin>(() => {});
    });
  const { result, rerender, unmount } = inspect();
  await waitFor(() => expect(api).toHaveBeenCalledTimes(2));
  rerender('B');
  expect(api.mock.calls[1][3]?.aborted).toBe(true);
  await waitFor(() => expect(api).toHaveBeenCalledTimes(4));
  expect(result.current.initial?.bin_id).toBe('B');
  unmount();
  expect(api.mock.calls[3][3]?.aborted).toBe(true);
});
