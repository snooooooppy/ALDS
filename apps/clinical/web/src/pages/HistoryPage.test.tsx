import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { ToastProvider } from '@/shared/components/ToastProvider';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { bindReportBatch } from '@/services/httpClient';
import { HistoryPage } from './HistoryPage';
import { SimulationResultsPage } from './SimulationResultsPage';

vi.mock('@/services/httpClient', async (original) => ({
  ...(await original<typeof import('@/services/httpClient')>()),
  account: { id: 'owner' },
  selection: { batch: 'current' },
  bindReportBatch: vi.fn(),
}));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  useWorkbenchStore.getState().reset();
});
it('从历史打开已确认的跨批结果时，先解析所属批次，保留原草稿和配置', async () => {
  const job = {
    id: 'result',
    number: 'B1',
    revision: 1,
    status: 'succeeded',
    created: 1700000000,
    confirmed: true,
    batch: 'archived',
  };
  const fetch = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    return Response.json(
      url.endsWith('/calculation-jobs/result')
        ? job
        : url.endsWith('/batches')
          ? [
              {
                ...job,
                id: 'archived',
                job_id: job.id,
                status: 'confirmed',
                filename: 'test.csv',
                origin: '上海',
                actions: [],
                files: ['appointment', 'simulation'],
                created: '2026-01-01T00:00:00Z',
              },
            ]
          : {},
    );
  });
  vi.stubGlobal('fetch', fetch);
  const state = {
    sample: false,
    simulationId: 'draft',
    shipmentDraft: { simulationId: 'draft', positions: [1] },
    origin: '上海',
    suppliers: ['S1'],
  };
  useWorkbenchStore.setState(state);
  render(
    <MemoryRouter initialEntries={['/history']}>
      <ToastProvider>
        <QueryClientProvider client={new QueryClient()}>
          <Routes>
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/simulation-results" element={<SimulationResultsPage />} />
          </Routes>
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
  fireEvent.click(await screen.findByRole('button', { name: '查看结果' }));
  await waitFor(() => expect(bindReportBatch).toHaveBeenCalledWith('result', 'archived'));
  expect(fetch.mock.calls.some(([url]) => String(url).includes('/simulations/result'))).toBe(true);
  expect(useWorkbenchStore.getState()).toMatchObject(state);
});
