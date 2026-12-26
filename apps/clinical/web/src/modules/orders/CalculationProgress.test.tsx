import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { CalculationProgress } from './CalculationProgress';
import { packingMessages } from './packingMessages';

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
  vi.useRealTimers();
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

it('正式任务保留实时进度与转后台操作，另行每三秒轮换装箱说明', () => {
  vi.useFakeTimers();
  const progress = (phase: string) => (
    <CalculationProgress
      {...job}
      plans={['P1', 'P2']}
      phase={phase}
      stage={2}
      controls={<button>转入后台</button>}
    />
  );
  const { rerender } = render(progress('已核验 72 组供应商与温区组合'));
  const log = screen.getByRole('region', { name: '装箱算法' });
  const message = () => within(log).getByText((text) => packingMessages.includes(text)).textContent;
  const first = message();
  expect(log).toHaveTextContent('P1');
  act(() => {
    vi.advanceTimersByTime(2999);
  });
  expect(message()).toBe(first);
  rerender(progress('已完成比价 19 / 37 票'));
  act(() => {
    vi.advanceTimersByTime(1);
  });
  expect(log).toHaveTextContent('P2');
  expect(message()).not.toBe(first);
  expect(screen.getByRole('status')).toHaveTextContent(/^已完成比价 19 \/ 37 票$/);
  expect(screen.getByRole('button', { name: '转入后台' })).toBeEnabled();
  const current = log.textContent;
  rerender(progress('正在重新连接'));
  expect(screen.queryByRole('region', { name: '装箱算法' })).toBeNull();
  act(() => {
    vi.advanceTimersByTime(3000);
  });
  rerender(progress('已完成比价 21 / 37 票'));
  expect(screen.getByRole('region', { name: '装箱算法' }).textContent).toBe(current);
});
