import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { CalculationProgress } from './CalculationProgress';

const job = {
  ticketCount: 40,
  rowCount: 82,
  supplierCount: 2,
  included: 37,
  deferred: 3,
  number: 'ORD-007',
  filename: '订单.xlsx',
  plans: ['P1'],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it('排队只显示当前名次、实际耗时和范围，状态待核实时不假定测算阶段', async () => {
  vi.spyOn(Date, 'now').mockReturnValue(19000);
  const { rerender } = render(
    <CalculationProgress {...job} created={12} phase="排队中 · 第 2 位" stage={1} />,
  );
  await waitFor(() =>
    expect(screen.getByRole('heading', { name: '排队中 · 第 2 位' })).toBeVisible(),
  );
  expect(screen.getByText('已用 7 秒')).toBeVisible();
  expect(screen.getByText('等待测算')).toBeVisible();
  expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuetext', '排队中 · 第 2 位');
  expect(screen.getByRole('dialog')).toHaveTextContent('本次纳入 37 票，暂缓 3 票');
  expect(screen.queryByText(/%/)).toBeNull();
  expect(screen.queryByRole('region', { name: '装箱算法' })).toBeNull();
  rerender(<CalculationProgress {...job} phase="状态待核实 · 网络异常" stage={1} />);
  expect(screen.queryByRole('progressbar')).toBeNull();
  expect(screen.queryByText('等待测算')).toBeNull();
});

it('后台任务运行时仅显示来自服务端的进度消息', () => {
  render(
    <CalculationProgress
      {...job}
      phase="已完成比价 19 / 37 票"
      stage={2}
      controls={<button>转入后台</button>}
    />,
  );
  expect(screen.getByRole('status')).toHaveTextContent('已完成比价 19 / 37 票');
  expect(screen.getByRole('button', { name: '转入后台' })).toBeEnabled();
  expect(screen.queryByRole('region', { name: '装箱算法' })).toBeNull();
});
