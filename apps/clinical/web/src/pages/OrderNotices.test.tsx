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

it('关闭核对提示可恢复补录和下载，重新校验仍拦截问题订单', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
  show(SimulationSettingsPage);
  const close = await screen.findByRole('button', { name: '关闭核对提示' });
  fireEvent.click(close);
  expect(screen.queryByText(/项待处理/)).toBeNull();
  expect(screen.getByText('定位错误 (1)')).toBeEnabled();
  const reopen = screen.getByRole('button', { name: '查看核对提示' });
  expect(reopen).toHaveFocus();
  fireEvent.click(reopen);
  expect(screen.getByText('补录尺寸')).toBeEnabled();
  expect(screen.getByText('下载待维护清单')).toBeEnabled();
  fireEvent.click(screen.getByRole('button', { name: '关闭核对提示' }));
  fireEvent.click(screen.getByText(/开始执行测算/));
  expect(await screen.findByText('产品缺少包装尺寸')).toBeVisible();
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining('1 项订单或主数据问题'));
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
  expect(screen.queryByText(/本次模拟纳入/)).toBeNull();
  expect(screen.queryByText('温区缺失')).toBeNull();
  const reopen = screen.getByRole('button', { name: '查看待维护订单 (1)' });
  expect(reopen).toHaveFocus();
  fireEvent.click(reopen);
  expect(screen.getByText(/本次模拟纳入 0 票，1 票待维护/)).toBeVisible();
  fireEvent.click(screen.getByText('查看待维护订单及原因'));
  expect(await screen.findByText('温区缺失')).toBeVisible();
});
