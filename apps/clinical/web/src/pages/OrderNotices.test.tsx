import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { ToastProvider } from '@/shared/components/ToastProvider';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { SimulationSettingsPage } from './SimulationSettingsPage';
import { SimulationResultsPage } from './SimulationResultsPage';

vi.mock('@/modules/orders/ReviewGrid', () => ({ ReviewGrid: () => null }));
vi.mock('@/modules/packing/PackingViewer', () => ({ default: () => null }));
vi.mock('@/services/api', () => ({
  getDatasets: async () => ({ workspace_id: 'test', missing: [], suppliers: ['A'] }),
  getPreferences: async () => ({ preferences: {} }),
  getOrders: async () => ({
    rows: [
      {
        plan_id: 'P1',
        center_id: '01',
        center_sap: '02',
        drug_sap: '03',
        drug_name: '药品',
        unit: '盒',
        hospital_name: '医院',
        hospital_city: '上海',
        zone_raw: '冷藏',
        qty: 1,
      },
    ],
  }),
  reviewOrders: async () => [
    { row: 1, field: 'drug_sap', master: 'pv', message: '产品缺少包装尺寸' },
  ],
}));

const client = new QueryClient();
afterEach(() => {
  cleanup();
  client.clear();
  useWorkbenchStore.getState().reset();
  vi.restoreAllMocks();
});

function show(Page: typeof SimulationSettingsPage | typeof SimulationResultsPage) {
  render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <ToastProvider>
          <Page />
        </ToastProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

it('全部暂缓时禁止测算，按票展开问题并允许补录或下载', async () => {
  show(SimulationSettingsPage);
  const button = await screen.findByRole('button', { name: '查看问题' });
  expect(screen.getByText('暂无可测算订单')).toBeDisabled();
  expect(screen.getByText('补录尺寸')).toBeEnabled();
  expect(screen.getByText('下载待维护清单')).toBeEnabled();
  fireEvent.click(button);
  expect(await screen.findByText('产品缺少包装尺寸')).toBeVisible();
  expect(screen.getByText(/核对问题 · 1 票 . 1 行 . 1 项/)).toBeVisible();
  expect(screen.getByRole('button', { name: '第 1 行「SAP 编码」' })).toBeEnabled();
});

it('关闭结果提示后可恢复待维护订单及原因', async () => {
  useWorkbenchStore.getState().setSimulation('run', ['A'], '苏州');
  client.setQueryData(['new-simulation', 'run'], {
    simulation_id: 'run',
    orders: [],
    parameters: { default_origin_city: '苏州', suppliers: ['A'] },
    pending_orders: { P1: ['温区缺失'] },
  });
  show(SimulationResultsPage);
  fireEvent.click(screen.getByText('查看待维护订单及原因'));
  expect(await screen.findByText('温区缺失')).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: '关闭待维护提示' }));
  expect(screen.queryByText(/整票暂缓/)).toBeNull();
  expect(screen.queryByText('温区缺失')).toBeNull();
  const reopen = screen.getByRole('button', { name: '查看待维护订单 (1)' });
  expect(reopen).toHaveFocus();
  fireEvent.click(reopen);
  expect(screen.getByText(/1 票待维护，整票暂缓/)).toBeVisible();
  fireEvent.click(screen.getByText('查看待维护订单及原因'));
  expect(await screen.findByText('温区缺失')).toBeVisible();
});
