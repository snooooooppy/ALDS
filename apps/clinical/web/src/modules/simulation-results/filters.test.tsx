import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, within } from '@testing-library/react';
import type { ReactNode } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { SimulationResultsPage } from '@/pages/SimulationResultsPage';
import {
  previewAdjustment,
  shipment,
  getSimulation,
  type SimulationResponse,
  type OrderResult,
} from '@/services/api';
import { ToastProvider } from '@/shared/components/ToastProvider';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { ResizeHeader } from '@alds/workbench/resizable-table';
import { ResultTable } from './ResultTable';
import { PendingOrders } from './PendingOrders';
import { request } from '@/services/httpClient';
import { ApiError } from '@/services/apiError';

vi.mock('@/services/httpClient', async (original) => ({
  ...(await original<typeof import('@/services/httpClient')>()),
  request: vi.fn(),
}));

vi.mock('@/services/api', async (original) => ({
  ...(await original<typeof import('@/services/api')>()),
  getSimulation: vi.fn(),
  previewAdjustment: vi.fn(async () => {
    throw new Error('未找到符合指定箱数的布局');
  }),
  shipment: vi.fn(async (id: string, orders: OrderResult[]) => ({
    simulation_id: id,
    boxes: [],
    cost: {
      current: '200',
      covered: 2,
      benchmark_count: 2,
      pool_count: 1,
      benchmark_mean: '195.00',
      benchmark_saving: '-5.00',
      pool_alternative: '90.00',
      pool_difference: '-10.00',
    },
    order_ids: orders.map((o) => o.order_id),
  })),
}));
vi.mock('@/modules/packing/PackingViewer', () => ({ default: () => null }));
vi.mock('@/shared/components/Modal', () => ({
  Modal: ({ children, footer }: { children: ReactNode; footer: ReactNode }) => (
    <div role="dialog">
      {children}
      {footer}
    </div>
  ),
}));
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
        segments: [
          { unit_id: id, box_id: 'BX', box_count: 2, max_box_count: 2, volume_utilization: '0.91' },
        ],
      },
    ],
    rows: ['A', 'B'].map((sap_code) => ({ sap_code, unit_id: id, qty: 1 })),
  };
}

it('筛选排序不改变发运范围，顶部两项按顺序显示有符号金额，明细只保留整票比价', async () => {
  const client = new QueryClient();
  const orders = [order('A', 1, true), order('B', 0, false)];
  const store = useWorkbenchStore.getState();
  store.setSimulation('test', ['S1'], '苏州');
  client.setQueryData(['new-simulation', 'test'], {
    simulation_id: 'test',
    orders,
    parameters: { default_origin_city: '苏州', suppliers: ['S1'], strategy: 'cost' },
    cost_summary: {
      orders: [
        {
          order_id: 'A',
          current: '100.00',
          benchmark_mean: '95.00',
          benchmark_saving: '-5.00',
          pool_alternative: '90.00',
          pool_difference: '-10.00',
          pool_alternative_suppliers: ['S2'],
          quotes: [
            { supplier_id: 'S1', in_pool: true, amount: '100.00' },
            { supplier_id: 'S2', in_pool: true, amount: '90.00' },
            { supplier_id: 'S3', in_pool: false, amount: null, reason: '冷藏 BX56 线路无报价' },
          ],
        },
        {
          order_id: 'B',
          current: '100.00',
          benchmark_mean: '100.00',
          benchmark_saving: '0.00',
          pool_alternative: null,
          pool_difference: null,
          pool_alternative_suppliers: [],
          quotes: [
            { supplier_id: 'S1', in_pool: true, amount: '100.00' },
            { supplier_id: 'S3', in_pool: false, amount: '100.00' },
          ],
        },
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
    expect(screen.queryByText('已最优')).toBeNull();
    vi.stubGlobal(
      'ResizeObserver',
      vi.fn(() => ({ observe: vi.fn(), unobserve: vi.fn(), disconnect: vi.fn() })),
    );
    fireEvent.click(await screen.findByText('异常优先'));
    expect(shown()).toEqual(['发运 A', '发运 B']);
    fireEvent.click(screen.getByText('异常优先'));
    fireEvent.click(screen.getByText('订单筛选'));
    fireEvent.click(await screen.findByLabelText('一票多药'));
    fireEvent.click(screen.getByLabelText('一票多箱'));
    fireEvent.change(screen.getByLabelText('筛选测算结果'), { target: { value: 'alerts' } });
    expect(shown()).toEqual(['发运 A']);
    const summary = screen.getByLabelText('已勾选订单费用');
    await vi.waitFor(() =>
      expect(Array.from(summary.children, (item) => item.textContent)).toEqual([
        '当前方案费用¥200.00已选 2 票，共 0 箱',
        '本轮竞价节省-¥10.00高于备选价 · 1 票可比 · 1 票不可比',
      ]),
    );
    fireEvent.click(screen.getByLabelText('展开明细 A'));
    expect(screen.getByText('整票比价')).toBeVisible();
    expect(screen.queryByText('同箱型报价')).toBeNull();
    expect(screen.queryByText('冷藏 BX56 线路无报价')).toBeNull();
    expect(screen.getByText('超 ¥10.00')).toBeVisible();
    fireEvent.click(screen.getByLabelText('收起明细 A'));
    expect(screen.getByText('91.0%')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: '装载率' })).toHaveAttribute('value', '0.91');
    fireEvent.change(screen.getByLabelText('装载率大于百分之'), { target: { value: '91' } });
    expect(screen.getByText('显示 0 / 2 票')).toBeInTheDocument();
    fireEvent.click(screen.getByText('清空筛选'));
    expect(shown()).toEqual(['发运 B', '发运 A']);
    expect(screen.getByLabelText('发运 A')).toBeChecked();
    expect(screen.getByLabelText('发运 B')).toBeChecked();
    fireEvent.click(screen.getByLabelText('展开明细 B'));
    expect(screen.queryByText('同箱型报价')).toBeNull();
    expect(screen.getByText('暂无可比报价')).toBeVisible();
    expect(shipment).toHaveBeenCalledTimes(1);
    expect(shipment).toHaveBeenCalledWith('test', orders);
  } finally {
    vi.unstubAllGlobals();
    unmount();
    client.clear();
    store.reset();
  }
});

it('待维护订单仅展开时渲染明细，收起后保留设置的排序', async () => {
  const pending = { P2: ['温区缺失'], P1: ['产品缺失'] };
  const { container, unmount } = render(
    <MemoryRouter>
      <PendingOrders pending={pending} count={2} />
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

it('箱数上限按温区件数，10 箱只提交当前温区且不改动混合箱组', async () => {
  const client = new QueryClient();
  const store = useWorkbenchStore.getState();
  const ticket = order('A', 1, false);
  const offer = {
    ...ticket.proposals[0],
    segments: [
      {
        unit_id: 'A',
        box_id: 'L,S',
        box_count: 2,
        box_parts: [
          { box_id: 'L', count: 1 },
          { box_id: 'S', count: 1 },
        ],
        max_box_count: 2,
      },
      {
        unit_id: 'B',
        box_id: 'S',
        box_count: 1,
        max_box_count: 10,
        editable: true,
      },
      { unit_id: 'C', box_id: 'S', box_count: 1, max_box_count: 1, manual_price: true },
    ],
  };
  const rows = offer.segments.map(({ unit_id, max_box_count }) => ({
    unit_id,
    sap_code: unit_id,
    qty: max_box_count,
  }));
  store.setSimulation('proof', ['S1'], '苏州');
  client.setQueryData(['new-simulation', 'proof'], {
    simulation_id: 'proof',
    orders: [{ ...ticket, revision: 1, proposals: [offer], rows }],
    parameters: { default_origin_city: '苏州', suppliers: ['S1'], strategy: 'cost' },
  });
  const { unmount } = render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <ToastProvider>
          <SimulationResultsPage />
        </ToastProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
  try {
    fireEvent.click(screen.getByLabelText('展开明细 A'));
    expect(screen.getByText('含人工价')).toBeVisible();
    const input = screen.getByLabelText('箱数');
    fireEvent.change(input, { target: { value: '11' } });
    fireEvent.blur(input);
    expect(previewAdjustment).not.toHaveBeenCalled();
    expect(input).toHaveValue(1);
    fireEvent.change(input, { target: { value: '10' } });
    fireEvent.blur(input);
    expect(previewAdjustment).toHaveBeenCalledWith(
      'proof',
      'A',
      expect.objectContaining({
        segments: [expect.objectContaining({ unit_id: 'B', box_id: 'S', box_count: 10 })],
      }),
    );
    expect(await screen.findByText('未找到符合指定箱数的布局')).toBeInTheDocument();
    expect(input).toHaveValue(1);
  } finally {
    unmount();
    client.clear();
    store.reset();
  }
});

function showRun(
  id: string,
  orders: object[],
  suppliers = ['S1'],
  extra: Partial<SimulationResponse> = {},
) {
  const client = new QueryClient();
  useWorkbenchStore.getState().setSimulation(id, suppliers, '苏州');
  client.setQueryData(['new-simulation', id], {
    simulation_id: id,
    orders,
    parameters: { default_origin_city: '苏州', suppliers, strategy: 'cost' },
    selection_version: 0,
    ...extra,
  });
  const { unmount } = render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <ToastProvider>
          <SimulationResultsPage />
        </ToastProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
  return () => {
    unmount();
    client.clear();
  };
}

it('重算箱数只在操作票显示进度，失败后恢复可编辑状态和原箱数', async () => {
  const ticket = order('A', 1, false);
  const proposal = ticket.proposals[0];
  const close = showRun('recalculating', [
    {
      ...ticket,
      proposals: [{ ...proposal, segments: [{ ...proposal.segments[0], editable: true }] }],
    },
    order('B', 2, false),
  ]);
  try {
    let fail!: (error: Error) => void;
    vi.mocked(previewAdjustment).mockImplementationOnce(
      () =>
        new Promise((_, reject) => {
          fail = reject;
        }),
    );
    fireEvent.click(screen.getByLabelText('展开明细 A'));
    const count = screen.getByLabelText('箱数');
    fireEvent.change(count, { target: { value: '1' } });
    fireEvent.blur(count);
    const row = screen.getByLabelText('发运 A').closest('tr')!;
    expect(within(row).getByRole('status')).toHaveTextContent('正在重算');
    expect(screen.getByText('正常可发')).toBeVisible();
    expect(count).toHaveAttribute('readonly');
    fail(new Error('重新测算失败'));
    expect(await screen.findByText('重新测算失败')).toBeVisible();
    expect(within(row).queryByRole('status')).toBeNull();
    expect(count).not.toHaveAttribute('readonly');
    expect(count).toHaveValue(2);
  } finally {
    close();
    useWorkbenchStore.getState().reset();
  }
});

it('逐票比较默认与已保存范围，换票仍需保存，撤销及重开保留空选', async () => {
  const orders = [order('A', 1, false), order('B', 2, false)];
  const unavailable = { ...orders[1], selected_supplier_id: null, status: { complete: false } };
  vi.mocked(request)
    .mockClear()
    .mockResolvedValueOnce({ version: 1 })
    .mockResolvedValueOnce({ version: 2 });
  let close = showRun('first', orders);
  try {
    const toggle = (id: string) => fireEvent.click(screen.getByLabelText('发运 ' + id));
    toggle('A');
    expect(screen.getByText('移出 1 票，未保存')).toBeVisible();
    toggle('A');
    expect(screen.getByText('默认范围')).toBeVisible();
    expect(screen.queryByText('保存发运范围')).toBeNull();
    expect(request).not.toHaveBeenCalled();
    toggle('A');
    fireEvent.click(screen.getByText('保存发运范围'));
    await screen.findByText('已保存发运范围，共 1 票');
    expect(request).toHaveBeenCalledWith('/api/v1/simulations/first/selection', {
      method: 'PUT',
      body: { positions: [2], version: 0 },
    });
    toggle('A');
    toggle('B');
    expect(screen.getByText(/新增 1 票，移出 1 票，未保存/)).toBeVisible();
    fireEvent.click(screen.getByText('撤销勾选修改'));
    expect(screen.getByLabelText('发运 A')).not.toBeChecked();
    expect(screen.getByLabelText('发运 B')).toBeChecked();
    toggle('B');
    expect(screen.getByText('未选择发运订单')).toBeVisible();
    expect(screen.getByText('确认发运').closest('button')).toBeDisabled();
    fireEvent.click(screen.getByText('保存发运范围'));
    await screen.findByText('已保存发运范围，共 0 票');
    expect(request).toHaveBeenLastCalledWith('/api/v1/simulations/first/selection', {
      method: 'PUT',
      body: { positions: [], version: 1 },
    });
    close();
    close = showRun('first', orders, ['S1'], { positions: [], selection_version: 2 });
    expect(screen.getByLabelText('发运 A')).not.toBeChecked();
    expect(screen.getByLabelText('发运 B')).not.toBeChecked();
    close();
    close = showRun('second', [orders[0], unavailable]);
    expect(screen.getByLabelText('发运 A')).toBeChecked();
    expect(screen.getByLabelText('发运 B')).not.toBeChecked();
    expect(screen.getByLabelText('发运 B')).toBeDisabled();
    close();
    close = showRun('released', orders, ['S1'], { default_positions: [1] });
    expect(screen.getByLabelText('发运 B')).toBeEnabled();
    expect(screen.getByLabelText('发运 B')).not.toBeChecked();
  } finally {
    close();
    useWorkbenchStore.getState().reset();
  }
});

it('保存响应延迟时保留后续勾选，网络中断先查原任务，服务端失败可重试', async () => {
  let release!: (value: { version: number }) => void;
  vi.mocked(request)
    .mockClear()
    .mockReturnValueOnce(
      new Promise((resolve) => {
        release = resolve;
      }),
    )
    .mockRejectedValueOnce(new ApiError({ code: 'REJECTED', message: '暂时无法保存', status: 422 }))
    .mockRejectedValueOnce(new ApiError({ code: 'TIMEOUT', message: '超时' }));
  vi.mocked(getSimulation).mockResolvedValueOnce({
    simulation_id: 'slow',
    selection_version: 2,
    positions: [],
  } as unknown as SimulationResponse);
  const close = showRun('slow', [order('A', 1, false), order('B', 2, false)]);
  try {
    fireEvent.click(screen.getByLabelText('发运 A'));
    fireEvent.click(screen.getByText('保存发运范围'));
    fireEvent.click(screen.getByLabelText('发运 B'));
    release({ version: 1 });
    await screen.findByText('已保存发运范围，共 1 票');
    expect(screen.getByText(/上次保存 1 票/)).toBeVisible();
    expect(screen.getByLabelText('发运 B')).not.toBeChecked();
    fireEvent.click(screen.getByText('保存发运范围'));
    await screen.findByText('暂时无法保存');
    expect(screen.getByText(/上次保存 1 票/)).toBeVisible();
    fireEvent.click(screen.getByText('保存发运范围'));
    await screen.findByText('已保存发运范围，共 0 票');
    expect(getSimulation).toHaveBeenCalledWith('slow');
    expect(screen.queryByText('保存发运范围')).toBeNull();
  } finally {
    close();
    useWorkbenchStore.getState().reset();
  }
});

it('展示未找到布局的温区，人工复核只提交有效报价的箱型和确切箱数', async () => {
  const ticket = order('A', 1, false);
  const failed = {
    unit_id: 'B',
    zone_label: '冷藏',
    box_id: null,
    box_count: 0,
    max_box_count: 10,
    amount: null,
    packing_failure: { code: 'UNKNOWN', message: '未找到完整布局', termination: 'time_limit' },
    box_options: [{ box_id: 'S', label: '小箱' }],
  };
  const proposal = {
    ...ticket.proposals[0],
    complete: false,
    total_amount: null,
    segments: [...ticket.proposals[0].segments, failed],
  };
  const close = showRun(
    'check',
    [
      {
        ...ticket,
        revision: 0,
        status: { complete: false, text: '无可用方案' },
        selected_supplier_id: null,
        current_amount: null,
        rows: [ticket.rows[0], { ...ticket.rows[1], unit_id: 'B', qty: 10 }],
        proposals: [
          proposal,
          { ...proposal, supplier_id: 'S2', segments: [{ ...failed, box_options: [] }] },
        ],
      },
    ],
    ['S1', 'S2'],
  );
  try {
    fireEvent.click(screen.getByLabelText('展开明细 A'));
    expect(screen.getAllByText(/冷藏.*未找到完整布局.*已达到计算时限/)).toHaveLength(2);
    expect(screen.queryAllByText('暂无可用箱型')).toHaveLength(0);
    expect(screen.getAllByText('待复核装箱方案')).toHaveLength(2);
    expect(document.querySelectorAll('.offer-strip .unavailable-offer')).toHaveLength(2);
    expect(document.querySelector('.offer-strip > button')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '人工指定' }));
    const dialog = within(screen.getByRole('dialog'));
    expect(dialog.queryByRole('option', { name: 'S2' })).toBeNull();
    expect(dialog.getByText(/未找到完整布局/)).toBeVisible();
    expect(dialog.queryByLabelText(/人工单价/)).toBeNull();
    const preview = dialog.getByRole('button', { name: '预览' });
    expect(preview).toBeDisabled();
    expect(dialog.getByLabelText('箱型 冷藏')).toHaveValue('');
    fireEvent.change(dialog.getByLabelText('箱型 冷藏'), { target: { value: 'S' } });
    fireEvent.change(dialog.getByLabelText('箱数 冷藏'), { target: { value: '11' } });
    fireEvent.click(preview);
    expect(dialog.getByRole('alert')).toHaveTextContent('冷藏 箱数须为 1 至 10 的整数');
    fireEvent.change(dialog.getByLabelText('箱数 冷藏'), { target: { value: '10' } });
    fireEvent.click(preview);
    expect(previewAdjustment).toHaveBeenCalledWith(
      'check',
      'A',
      expect.objectContaining({
        supplier_id: 'S1',
        segments: [
          expect.objectContaining({ unit_id: 'B', box_id: 'S', box_count: 10, unit_price: null }),
        ],
      }),
    );
    expect(await dialog.findByText('未找到符合指定箱数的布局')).toBeVisible();
  } finally {
    close();
    useWorkbenchStore.getState().reset();
  }
});

it('整票最低价与可降价提示分别展示，提示不阻断发运', () => {
  const close = showRun('price-review', [
    { ...order('A', 1, false), minimum_cost_confirmed: true },
    {
      ...order('B', 2, false),
      minimum_cost_confirmed: false,
      cost_review_reason: 'S1 的 28L 仍可能降低运费',
    },
  ]);
  try {
    expect(screen.getByText(/全批 1 票可能降价/)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('展开明细 A'));
    expect(screen.getByText('整票最低价已确认')).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('展开明细 B'));
    expect(screen.getByText(/S1 的 28L 仍可能降低运费/)).toBeInTheDocument();
    expect(screen.getByLabelText('发运 B')).toBeEnabled();
  } finally {
    close();
    useWorkbenchStore.getState().reset();
  }
});

it('表头三态只切换筛选内可发票，勾选条件独立于状态且筛选外选择保持不变', async () => {
  const unavailable = {
    ...order('C', 3, true),
    selected_supplier_id: null,
    status: { complete: false, kind: 'warn', text: '待复核' },
  };
  const close = showRun('filter-scope', [order('A', 1, true), order('B', 2, false), unavailable]);
  try {
    document.querySelector<HTMLElement>('.decision-scroll')!.scrollTo = vi.fn();
    vi.stubGlobal(
      'ResizeObserver',
      vi.fn(() => ({ observe: vi.fn(), unobserve: vi.fn(), disconnect: vi.fn() })),
    );
    const head = screen.getByLabelText('全选当前筛选结果');
    expect(head).toBeChecked();
    expect(head.closest('th')!.querySelector('button,[role=separator]')).toBeNull();
    expect(screen.getByLabelText('发运 C')).toBeDisabled();
    fireEvent.click(screen.getByLabelText('发运 A'));
    expect(head).toBePartiallyChecked();
    expect(document.querySelector('.order-detail')).toBeNull();
    fireEvent.click(screen.getByText('订单筛选'));
    fireEvent.click(await screen.findByRole('radio', { name: '未勾选 2' }));
    expect(screen.getByText('· 筛选外已选 1 票')).toBeVisible();
    expect(head).not.toBeChecked();
    expect(head).not.toBePartiallyChecked();
    fireEvent.change(screen.getByLabelText('筛选测算结果'), { target: { value: 'alerts' } });
    expect(screen.getByRole('radio', { name: '已勾选 0' })).not.toBeChecked();
    expect(screen.getByRole('radio', { name: '全部 2' })).not.toBeChecked();
    expect(screen.getByRole('radio', { name: '未勾选 2' })).toBeChecked();
    fireEvent.click(head);
    expect(screen.getByLabelText('发运 C')).toBeDisabled();
    expect(screen.queryByLabelText('发运 A')).toBeNull();
    expect(head).toBeDisabled();
    expect(screen.getByText('· 筛选外已选 2 票')).toBeVisible();
    expect(screen.getByRole('radio', { name: '未勾选 1' })).toBeChecked();
    expect(screen.getByRole('radio', { name: '已勾选 1' })).not.toBeChecked();
    fireEvent.click(screen.getByText('清空筛选'));
    expect(screen.getByLabelText('发运 A')).toBeChecked();
    expect(screen.getByLabelText('发运 B')).toBeChecked();
    expect(screen.getByLabelText('发运 C')).not.toBeChecked();
    expect(head).toBeChecked();
    expect(screen.queryByText(/筛选外已选/)).toBeNull();
  } finally {
    vi.unstubAllGlobals();
    close();
    useWorkbenchStore.getState().reset();
  }
});

it('已确认方案使用归档范围，发运结果与资格分开，未发运和暂缓原因分别可查', async () => {
  const close = showRun('archive', [order('A', 1, false), order('B', 2, false)], ['S1'], {
    committed: true,
    shipment_ids: ['A'],
    positions: [1],
    pending_orders: { C: ['线路无报价'] },
  });
  try {
    expect(screen.getByRole('heading', { name: '已确认的发运方案' })).toBeVisible();
    expect(screen.getByText('已发运').closest('tr')).toHaveTextContent('A');
    const unshipped = screen.getByText('未发运').closest('tr')!;
    expect(unshipped).toHaveTextContent('B');
    expect(unshipped).toHaveTextContent('符合条件');
    expect(unshipped).toHaveTextContent('未计入合计');
    expect(screen.queryByLabelText('全选当前筛选结果')).toBeNull();
    expect(screen.queryByRole('button', { name: '批量勾选' })).toBeNull();
    expect(screen.getByText('2 票未发运')).toBeVisible();
    fireEvent.click(screen.getByText('查看未发运原因'));
    expect(await screen.findByText('主动未选')).toBeVisible();
    expect(screen.getByText('线路无报价')).toBeVisible();
    fireEvent.click(screen.getByLabelText('展开明细 A'));
    expect(screen.getByText('当前').closest('button')).toBeNull();
    expect(document.querySelector('.offer-strip button')).toBeNull();
    expect(screen.queryByLabelText('箱数')).toBeNull();
  } finally {
    close();
    useWorkbenchStore.getState().reset();
  }
});

it('沿用旧的列宽偏好，忽略旧发运列且后续只写入其余列', () => {
  const key = 'alds:clinical:results.local:columns:v1:[null,8]';
  const previous = [265, 120, 300, 124, 160, 130, 120, 140];
  localStorage.setItem(key, JSON.stringify(previous));
  const { container, unmount } = render(
    <ResultTable locked={false}>
      <thead>
        <tr>
          <th>发运</th>
          {previous.slice(1).map((_, i) => (
            <ResizeHeader key={i}>列 {i}</ResizeHeader>
          ))}
        </tr>
      </thead>
    </ResultTable>,
  );
  try {
    const columns = container.querySelectorAll('col');
    expect(columns[0].style.width).not.toBe('265px');
    expect(columns[1].style.width).toBe('120px');
    expect(columns[2].style.width).toBe('300px');
    container.querySelectorAll('th').forEach((cell, i) => {
      vi.spyOn(cell, 'getBoundingClientRect').mockReturnValue({ width: previous[i] } as DOMRect);
    });
    const firstResizable = screen.getAllByRole('separator')[0];
    fireEvent.keyDown(firstResizable, { key: 'ArrowRight' });
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual([136, 300, 124, 160, 130, 120, 140]);
    expect(columns[1].style.width).toBe('136px');
    fireEvent.keyDown(firstResizable, { key: 'Home' });
    expect(localStorage.getItem(key)).toBeNull();
    expect(columns[1].style.width).toBe('12%');
  } finally {
    localStorage.removeItem(key);
    unmount();
  }
});
