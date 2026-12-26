import { useLayoutEffect, useRef, type ClipboardEvent, type KeyboardEvent } from 'react';
import { notice } from '@/shared/components/decision';
import type { Row, Tab } from './center';

type Apply = (rows: Row[], patches: Row[]) => void;
type Control = HTMLInputElement | HTMLSelectElement;

export function useMasterCells(tab: Tab, rows: Row[], apply?: Apply, scope?: string) {
  const scroller = useRef<HTMLDivElement>(null);
  const undo = useRef<{ rows: Row[]; patches: Row[] } | undefined>(undefined);
  const focused = useRef('');
  useLayoutEffect(() => {
    undo.current = undefined;
  }, [scope]);
  const selector = 'input[data-key],select[data-key]';
  useLayoutEffect(() => {
    const box = scroller.current;
    if (!box) return;
    const headers = [...box.querySelectorAll<HTMLElement>('thead th')];
    function pin() {
      if (!box) return;
      let left = 0;
      const count = tab === 'quotes' ? 5 : 4;
      for (const [index, header] of headers.entries()) {
        const width = header.getBoundingClientRect().width;
        const pinned = index < count && left + width < box.clientWidth * 0.58;
        box.style.setProperty('--mc-pin-' + index, pinned ? left + 'px' : 'auto');
        left += width;
      }
    }
    pin();
    const observer = new ResizeObserver(pin);
    [box, ...headers].forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  });
  function locate(target: Control) {
    const lines = [...(scroller.current?.querySelectorAll('tbody tr[data-row-key]') ?? [])];
    const cells = lines.map((tr) => [...tr.querySelectorAll<Control>(selector)]);
    const row = cells.findIndex((line) => line.includes(target));
    return { cells, row, col: cells[row]?.indexOf(target) ?? -1 };
  }
  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const target = event.target as Control;
    if (!target.matches(selector) || event.nativeEvent.isComposing) return;
    if (
      (event.metaKey || event.ctrlKey) &&
      event.key.toLowerCase() === 'z' &&
      undo.current &&
      apply
    ) {
      event.preventDefault();
      apply(undo.current.rows, undo.current.patches);
      undo.current = undefined;
      return;
    }
    if (event.key === 'Escape' && target instanceof HTMLInputElement) {
      const { row } = locate(target);
      if (row >= 0 && apply && target.value !== focused.current) {
        event.preventDefault();
        apply([rows[row]], [{ [target.dataset.key!]: focused.current }]);
        undo.current = undefined;
      }
      return;
    }
    if (!['Enter', 'Tab'].includes(event.key)) return;
    const { row, col, cells } = locate(target);
    if (row < 0) return;
    const delta = event.shiftKey ? -1 : 1;
    const next =
      event.key === 'Enter'
        ? cells[row + delta]?.[col]
        : cells.flat()[row * cells[row].length + col + delta];
    if (next) {
      event.preventDefault();
      next.focus();
      if (next instanceof HTMLInputElement) next.select();
    }
  }
  function onPaste(event: ClipboardEvent<HTMLDivElement>) {
    const target = event.target as Control;
    if (!apply || !target.matches(selector)) return;
    const text = event.clipboardData
      .getData('text/plain')
      .replace(/\r\n?/g, '\n')
      .replace(/\n$/, '');
    if (!/[\n\t]/.test(text)) return;
    event.preventDefault();
    const matrix = text.split('\n').map((line) => line.split('\t'));
    const { row, col, cells } = locate(target);
    if (
      row < 0 ||
      matrix.some((line, i) => !cells[row + i] || col + line.length > cells[row + i].length)
    )
      return notice('粘贴超出当前页可见范围，未写入任何内容。');
    const changed = rows.slice(row, row + matrix.length);
    const patches = matrix.map((line, i) =>
      Object.fromEntries(line.map((value, j) => [cells[row + i][col + j].dataset.key!, value])),
    );
    undo.current = { rows: changed, patches: changed.map((r) => ({ ...r })) };
    apply(changed, patches);
  }
  return {
    ref: scroller,
    onKeyDown,
    onPaste,
    onFocus: (event: React.FocusEvent<HTMLDivElement>) => {
      focused.current = (event.target as unknown as Control).value;
    },
    onChange: () => {
      undo.current = undefined;
    },
  };
}
