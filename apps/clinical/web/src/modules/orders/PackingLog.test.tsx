import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { PackingLog } from './PackingLog';

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it('断线或重新排队时隐藏示意，恢复运行后保留暂停与票序', () => {
  vi.useFakeTimers();
  const plans = ['A', 'B', 'C', 'D', 'E'];
  const { rerender } = render(<PackingLog plans={plans} active />);
  act(() => {
    vi.advanceTimersByTime(1300);
  });
  const before = screen.getByRole('list').textContent;
  expect(before).toContain('E');
  fireEvent.click(screen.getByRole('button', { name: '暂停轮播' }));
  rerender(<PackingLog plans={plans} active={false} />);
  expect(screen.queryByRole('list')).toBeNull();
  rerender(<PackingLog plans={plans} active />);
  act(() => {
    vi.advanceTimersByTime(2600);
  });
  expect(screen.getByRole('list').textContent).toBe(before);
  fireEvent.click(screen.getByRole('button', { name: '继续轮播' }));
  act(() => {
    vi.advanceTimersByTime(1300);
  });
  expect(screen.getByRole('list').textContent).not.toBe(before);
});
