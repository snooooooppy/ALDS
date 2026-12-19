import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { SimulationResultsPage } from '@/pages/SimulationResultsPage';
import { shipment, type OrderResult } from '@/services/api';
import { ToastProvider } from '@/shared/components/ToastProvider';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { PendingOrders } from './PendingOrders';

vi.mock('@/services/api', async (original) => ({
  ...(await original<typeof import('@/services/api')>()),
  shipment: vi.fn(async () => ({ boxes: [], cost: { current: '200' }, order_ids: ['A', 'B'] })),
}));
vi.mock('@/modules/packing/PackingViewer', () => ({ default: () => null }));
// JSDOM has no measured viewport. Render the supplied rows without virtualization.
vi.mock('./VirtualOrders', () => ({
  VirtualOrders: ({
    orders,
    children,
  }: {
    orders: OrderResult[];
    children: (o: OrderResult) => ReactNode;
  }) => orders.map((o) => <tbody key={o.order_id}>{children(o)}</tbody>),
}));

function order(id: string, index: number, warn: boolean) {
  return {
    order_id: id,
    plan_no: id,
    source_order: index,
    current_amount: '100',
    selected_supplier_id: 'S1',
    status: { complete: true, kind: warn ? 'warn' : 'ok', text: '待复核' },
    proposals: [
      {
        supplier_id: 'S1',
        complete: true,
        under_constraint: true,
        total_amount: '100',
        segments: [{ unit_id: id, box_id: 'BX', box_count: 2, volume_utilization: '0.91' }],
      },
    ],
    rows: ['A', 'B'].map((sap_code) => ({ sap_code, unit_id: id, qty: 1 })),
  };
}

it('组合筛选采用全量最低价，排序或清空筛选不会重新发起发运预览', () => {
  const client = new QueryClient();
  const orders = [order('A', 1, true), order('B', 0, false)];
  const store = useWorkbenchStore.getState();
  store.setSimulation('test', ['S1'], '苏州');
  client.setQueryData(['new-simulation', 'test'], {
    simulation_id: 'test',
    orders,
    parameters: { default_origin_city: '苏州', suppliers: ['S1'], strategy: 'boxes' },
    cost_summary: {
      orders: [
        { order_id: 'A', best: '90' },
        { order_id: 'B', best: '100' },
      ],
    },
  });
  const { container, unmount } = render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <ToastProvider>
          <SimulationResultsPage />
        </ToastProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
  try {
    container.querySelector<HTMLElement>('.decision-scroll')!.scrollTo = vi.fn();
    const shown = () =>
      screen.getAllByLabelText(/^发运 /).map((node) => node.getAttribute('aria-label'));
    expect(shown()).toEqual(['发运 B', '发运 A']);
    fireEvent.click(screen.getByText('异常优先'));
    expect(shown()).toEqual(['发运 A', '发运 B']);
    fireEvent.click(screen.getByText('原订单顺序'));
    fireEvent.click(screen.getByLabelText('一票多药'));
    fireEvent.click(screen.getByLabelText('一票多箱'));
    fireEvent.change(screen.getByLabelText('筛选测算结果'), { target: { value: 'premium' } });
    expect(shown()).toEqual(['发运 A']);
    expect(screen.getByText('最低 ¥90.00')).toBeInTheDocument();
    expect(screen.getByText('91.0%')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: '装载率' })).toHaveAttribute('value', '0.91');
    fireEvent.change(screen.getByLabelText('装载率大于百分之'), { target: { value: '91' } });
    expect(screen.getByText('显示 0 / 2 票')).toBeInTheDocument();
    fireEvent.click(screen.getByText('清空筛选'));
    expect(shown()).toEqual(['发运 B', '发运 A']);
    expect(screen.getByLabelText('发运 A')).toBeChecked();
    expect(screen.getByLabelText('发运 B')).toBeChecked();
    expect(shipment).toHaveBeenCalledTimes(1);
    expect(shipment).toHaveBeenCalledWith('test', orders);
  } finally {
    unmount();
    client.clear();
    store.reset();
  }
});

it('待维护订单仅展开时渲染明细，收起后保留设置的排序', async () => {
  const pending = { P2: ['温区缺失'], P1: ['产品缺失'] };
  const { container, unmount } = render(
    <MemoryRouter>
      <PendingOrders pending={pending} count={2} included={10} />
    </MemoryRouter>,
  );
  try {
    const toggle = screen.getByText('查看待维护订单及原因');
    expect(screen.getByText(/2 票待维护/)).toBeVisible();
    expect(container.querySelector('.pending-orders')).toBeNull();
    fireEvent.click(toggle);
    fireEvent.click(await screen.findByRole('button', { name: '按订单号排序' }));
    expect(container.querySelector('tbody td')).toHaveTextContent('P1');
    fireEvent.click(toggle);
    await vi.waitFor(() => expect(container.querySelector('.pending-orders')).toBeNull());
    fireEvent.click(toggle);
    await screen.findByText('温区缺失');
    expect(container.querySelector('tbody td')).toHaveTextContent('P1');
  } finally {
    unmount();
  }
});
