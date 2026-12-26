import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { usePackingLog } from './usePackingLog';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

function advance(ms: number) {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}

it('每条文案独立随机停留 1 到 3 秒，暂停期间保留文案和票序', () => {
  vi.useFakeTimers();
  const plans = ['A', 'B', 'C'];
  const { result, rerender, unmount } = renderHook((active) => usePackingLog(active, plans), {
    initialProps: false,
  });
  vi.spyOn(Math, 'random').mockReturnValueOnce(0).mockReturnValueOnce(0.99999).mockReturnValue(0.5);
  rerender(true);
  const first = result.current;
  expect(first?.plan).toBe('A');
  advance(999);
  expect(result.current).toEqual(first);
  advance(1);
  expect(result.current?.plan).toBe('B');
  expect(result.current?.message).not.toBe(first?.message);
  advance(2999);
  expect(result.current?.plan).toBe('B');
  advance(1);
  const current = result.current;
  expect(current?.plan).toBe('C');
  rerender(false);
  expect(result.current).toBeNull();
  advance(5000);
  rerender(true);
  expect(result.current).toEqual(current);
  advance(1999);
  expect(result.current).toEqual(current);
  advance(1);
  expect(result.current?.plan).toBe('A');
  unmount();
  expect(vi.getTimerCount()).toBe(0);
});
