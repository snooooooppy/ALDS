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
      const width = box.clientWidth;
      let right = 0;
      for (const header of headers.slice().reverse()) {
        const enabled = header.classList.contains('enabled');
        const status = header.classList.contains('mc-status');
        if ((!enabled && !status) || tab !== 'geo') continue;
        const size = header.getBoundingClientRect().width;
        const pin = enabled ? right + size <= width * 0.34 : width >= 1024 && size <= width * 0.17;
        box.style.setProperty(
          enabled ? '--mc-enabled-right' : '--mc-status-right',
          pin ? right + 'px' : 'auto',
        );
        if (pin) right += size;
      }
      let left = 0;
      const count = tab === 'quotes' ? 5 : 4;
      const limit = Math.min(width * 0.58, width - right - 150);
      const identityWidth = headers
        .slice(0, 4)
        .reduce((sum, th) => sum + th.getBoundingClientRect().width, 0);
      for (const [index, header] of headers.slice(0, count).entries()) {
        const size = header.getBoundingClientRect().width;
        const skipSupplier =
          tab === 'geo' && identityWidth > limit && header.classList.contains('supplier_id');
        const pinned = !skipSupplier && left + size <= limit;
        box.style.setProperty('--mc-pin-' + index, pinned ? left + 'px' : 'auto');
        if (pinned) left += size;
      }
      box.style.scrollPaddingInline = left + 'px ' + right + 'px';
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
    // Native Tab order includes toggles, row actions and the selection column.
    if (event.key !== 'Enter') return;
    const { row, col, cells } = locate(target);
    if (row < 0) return;
    const next = cells[row + (event.shiftKey ? -1 : 1)]?.[col];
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
