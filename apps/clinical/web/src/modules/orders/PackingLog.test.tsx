import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { PackingLog } from './PackingLog';

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it('断线或重新排队时停止更新，恢复后继续原票序', () => {
  vi.useFakeTimers();
  const plans = ['A', 'B', 'C', 'D', 'E'];
  const { rerender } = render(<PackingLog plans={plans} active />);
  act(() => {
    vi.advanceTimersByTime(3000);
  });
  expect(screen.getAllByRole('listitem')).toHaveLength(1);
  const before = screen.getByRole('list').textContent;
  expect(before).toContain('B');
  expect(before).not.toMatch(/\[\d+\/\d+\]/);
  expect(screen.queryByRole('button')).toBeNull();
  rerender(<PackingLog plans={plans} active={false} />);
  expect(screen.queryByRole('list')).toBeNull();
  act(() => {
    vi.advanceTimersByTime(2600);
  });
  rerender(<PackingLog plans={plans} active />);
  expect(screen.getByRole('list').textContent).toBe(before);

  act(() => {
    vi.advanceTimersByTime(3000);
  });
  expect(screen.getByRole('list').textContent).not.toBe(before);
});
