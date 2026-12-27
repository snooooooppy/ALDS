import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { ToastProvider } from '@/shared/components/ToastProvider';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { account, selection, request } from '@/services/httpClient';
import { HistoryPage } from './HistoryPage';
import { SimulationResultsPage } from './SimulationResultsPage';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  account.id = '';
  selection.batch = '';
  useWorkbenchStore.getState().reset();
});
it('从历史打开已确认的跨批结果时，先解析所属批次，保留原草稿和配置', async () => {
  account.id = 'owner';
  selection.batch = 'current';
  const job = {
    id: 'result',
    number: 'B1',
    revision: 1,
    status: 'succeeded',
    created: 1700000000,
    confirmed: true,
    batch: 'archived',
  };
  const fetch = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith('/session')) return Response.json({ token: 'session' });
    if (url.endsWith('/simulations/result'))
      return Response.json({
        simulation_id: 'result',
        batch_number: 'B1',
        plan_number: 'archive-1',
        committed: true,
        shipment_ids: ['P1'],
        parameters: { default_origin_city: '苏州', suppliers: ['S2'], mode: 'scalar' },
        orders: [
          {
            order_id: 'P1',
            source_order: 1,
            revision: 0,
            plan_no: 'P1',
            status: { complete: true, kind: 'ok' },
            proposals: [],
            rows: [],
          },
        ],
      });
    if (url.endsWith('/shipment?confirm=false'))
      return Response.json({
        simulation_id: 'result',
        committed_at: '2026-01-01T01:00:00Z',
        boxes: [],
        order_ids: ['P1'],
        cost: { covered: 1, current: '100.00' },
      });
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
  const { unmount } = render(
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
  expect(await screen.findByRole('heading', { name: '已确认的发运方案' })).toBeVisible();
  expect(screen.getByText('任务 B1')).toBeVisible();
  const resultBatches = () =>
    fetch.mock.calls
      .filter(([url]) => String(url).includes('/simulations/result'))
      .map(([, init]) => new Headers(init?.headers).get('X-ALDS-Batch'));
  await waitFor(() => expect(resultBatches()).toEqual(['archived', 'archived']));
  expect(useWorkbenchStore.getState()).toMatchObject(state);
  unmount();
  await request('/api/v1/simulations/result');
  expect(resultBatches()).toEqual(['archived', 'archived', 'current']);
});
