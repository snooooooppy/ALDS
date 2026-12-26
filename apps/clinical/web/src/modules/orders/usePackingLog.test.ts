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

it('每条文案独立随机停留 1 到 3 秒，暂停期间保留当前文案', () => {
  vi.useFakeTimers();
  const { result, rerender, unmount } = renderHook((active) => usePackingLog(active), {
    initialProps: false,
  });
  vi.spyOn(Math, 'random').mockReturnValueOnce(0).mockReturnValueOnce(0.99999).mockReturnValue(0.5);
  rerender(true);
  const first = result.current;
  expect(first).toBeTruthy();
  advance(999);
  expect(result.current).toEqual(first);
  advance(1);
  const second = result.current;
  expect(second).not.toBe(first);
  advance(2999);
  expect(result.current).toBe(second);
  advance(1);
  const current = result.current;
  expect(current).not.toBe(second);
  rerender(false);
  expect(result.current).toBeNull();
  advance(5000);
  rerender(true);
  expect(result.current).toEqual(current);
  advance(1999);
  expect(result.current).toEqual(current);
  advance(1);
  expect(result.current).not.toBe(current);
  unmount();
  expect(vi.getTimerCount()).toBe(0);
});
