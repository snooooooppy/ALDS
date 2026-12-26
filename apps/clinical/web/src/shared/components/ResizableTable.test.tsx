import { act, cleanup, fireEvent, render, renderHook, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useColumnSizing } from '@alds/workbench/column-sizing';
import { ResizableTable, ResizeHeader } from '@alds/workbench/resizable-table';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
});

it('主数据列宽按页签和账号保存，重开可恢复默认', () => {
  const options = { key: 'alds:clinical:master.1', scope: 'quotes' };
  const useSizing = (props: typeof options) => useColumnSizing(props.scope, props.key);
  const { result, rerender, unmount } = renderHook(useSizing, { initialProps: options });
  act(() => result.current.resize([86, 132]));
  rerender({ ...options, scope: 'pv' });
  expect(result.current.widths).toBeUndefined();
  act(() => result.current.resize([95, 140]));
  rerender({ ...options, key: 'alds:clinical:master.2' });
  expect(result.current.widths).toBeUndefined();
  rerender(options);
  expect(result.current.total).toBe(218);
  unmount();
  const reopened = renderHook(useSizing, { initialProps: options });
  expect(reopened.result.current.widths).toEqual([86, 132]);
  act(() => reopened.result.current.resize());
  reopened.rerender({ ...options, scope: 'pv' });
  expect(reopened.result.current.widths).toEqual([95, 140]);
  reopened.rerender(options);
  expect(reopened.result.current.widths).toBeUndefined();
});

it('恢复结果列宽，Home 和双击均清除该表的偏好，明细独立', () => {
  const results = 'alds:clinical:results.3';
  function table(key: string) {
    return (
      <ResizableTable storageKey={key} initialWidths={[100, 120]}>
        <thead>
          <tr>
            <ResizeHeader>方案</ResizeHeader>
            <ResizeHeader>金额</ResizeHeader>
          </tr>
        </thead>
      </ResizableTable>
    );
  }
  vi.spyOn(HTMLTableCellElement.prototype, 'getBoundingClientRect').mockReturnValue(
    new DOMRect(0, 0, 100, 30),
  );
  let current = render(table(results));
  const resize = () => screen.getAllByRole('separator')[0];
  fireEvent.keyDown(resize(), { key: 'ArrowRight' });
  expect(screen.getByRole('table')).toHaveStyle({ width: '216px' });
  current.unmount();
  current = render(table(results));
  expect(screen.getByRole('table')).toHaveStyle({ width: '216px' });
  current.rerender(table('alds:clinical:detail.3'));
  expect(screen.getByRole('table')).not.toHaveAttribute('data-adjusted');
  current.rerender(table(results));
  fireEvent.keyDown(resize(), { key: 'Home' });
  expect(localStorage.length).toBe(0);
  fireEvent.keyDown(resize(), { key: 'ArrowLeft' });
  fireEvent.doubleClick(resize());
  expect(localStorage.length).toBe(0);
  expect(screen.getByRole('table')).not.toHaveAttribute('data-adjusted');
});

it('未启用偏好的页面仅保留内存列宽，损坏或禁用存储仍可调整', () => {
  const { result, rerender } = renderHook(
    ({ key }: { key?: string }) => useColumnSizing('sample', key),
    { initialProps: {} as { key?: string } },
  );
  act(() => result.current.resize([80]));
  expect(localStorage.length).toBe(0);
  vi.spyOn(Storage.prototype, 'getItem').mockReturnValue('[-12, "invalid"]');
  rerender({ key: 'alds:clinical:master.1' });
  expect(result.current.widths).toBeUndefined();
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
    throw new Error('quota exceeded');
  });
  act(() => result.current.resize([140]));
  expect(result.current.widths).toEqual([140]);
});
