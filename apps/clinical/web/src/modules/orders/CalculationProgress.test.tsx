import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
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
  expect(screen.queryByText((text) => packingMessages.includes(text))).toBeNull();
  rerender(<CalculationProgress {...job} phase="状态待核实 · 网络异常" stage={1} />);
  expect(screen.queryByRole('progressbar')).toBeNull();
  expect(screen.queryByText('等待测算')).toBeNull();
});

it('测算时只显示一条原文，进度变化不重置轮播，保留范围和转后台操作', () => {
  vi.useFakeTimers();
  vi.spyOn(Math, 'random').mockReturnValue(0.5);
  const progress = (phase: string) => (
    <CalculationProgress {...job} phase={phase} stage={2} controls={<button>转入后台</button>} />
  );
  const phase = '已核验 91 组组合，正在复核低价箱型';
  const { rerender } = render(progress(phase));
  const message = () => screen.getByText((text) => packingMessages.includes(text));
  const first = message().textContent;
  expect(screen.getByRole('status').textContent).toBe(first);
  expect(screen.getByRole('dialog')).not.toHaveTextContent(/已核验|复核低价箱型|示例|示意|模拟/);
  expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuetext', '智能装箱计算中');
  expect(screen.getByRole('dialog')).toHaveTextContent('本次纳入 37 票，暂缓 3 票');
  act(() => {
    vi.advanceTimersByTime(1200);
  });
  rerender(progress('已完成比价 19 / 37 票'));
  expect(message().textContent).toBe(first);
  act(() => {
    vi.advanceTimersByTime(800);
  });
  expect(message().textContent).not.toBe(first);
  expect(screen.getByRole('status').textContent).toBe(message().textContent);
  expect(screen.getByRole('dialog')).not.toHaveTextContent('已完成比价 19 / 37 票');
  expect(screen.getByRole('button', { name: '转入后台' })).toBeEnabled();
  const current = message().textContent;
  rerender(progress('正在重新连接'));
  expect(screen.getByRole('heading', { name: '正在重新连接' })).toBeInTheDocument();
  expect(screen.queryByText((text) => packingMessages.includes(text))).toBeNull();
  act(() => {
    vi.advanceTimersByTime(3000);
  });
  rerender(progress('已完成比价 21 / 37 票'));
  expect(message().textContent).toBe(current);
});
