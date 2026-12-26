import { ColumnResize, useColumnSizing, type Widths } from './columnSizing';
import {
  useContext,
  useRef,
  useLayoutEffect,
  type ComponentPropsWithRef,
  type ComponentPropsWithoutRef,
} from 'react';
import './resizableTable.css';

function measure(cell: HTMLTableCellElement) {
  const row = cell.parentElement as HTMLTableRowElement;
  return Array.from(row.cells)
    .filter((c) => !c.classList.contains('ant-table-cell-scrollbar'))
    .map((c) => Math.round(c.getBoundingClientRect().width));
}

export function ResizeHeader({ children, ...props }: ComponentPropsWithRef<'th'>) {
  const resize = useContext(ColumnResize);
  const enabled = !!resize && !props.className?.includes('ant-table-cell-scrollbar');
  const grip = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const node = grip.current;
    const cell = node?.closest('th');
    if (!node || !cell) return;
    const update = () => {
      const width = Math.round(cell.getBoundingClientRect().width);
      node.setAttribute('aria-valuemin', String(Math.min(48, width)));
      node.setAttribute('aria-valuenow', String(width));
      node.setAttribute('aria-valuetext', width + ' 像素');
      node.setAttribute('aria-valuemax', String(Math.max(1600, width)));
    };
    update();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(update);
    observer.observe(cell);
    return () => observer.disconnect();
  }, [enabled]);
  const drag = useRef<{ x: number; widths: Widths; id: number } | null>(null);
  const apply = (cell: HTMLTableCellElement, widths: Widths, delta: number) => {
    const next = [...widths];
    const index = cell.cellIndex;
    next[index] = Math.max(48, Math.min(1600, Math.round(widths[index] + delta)));
    resize?.(next);
  };
  return (
    <th {...props}>
      {children}
      {enabled && resize && (
        <span
          ref={grip}
          className="column-resizer"
          role="separator"
          aria-orientation="vertical"
          title="拖动或按左右键调整列宽，双击或按 Home 恢复默认布局"
          aria-label="调整列宽"
          tabIndex={0}
          onClick={(e) => e.stopPropagation()}
          onDoubleClick={(e) => {
            e.stopPropagation();
            resize();
          }}
          onPointerDown={(e) => {
            if (e.button !== 0 || !e.isPrimary) return;
            e.stopPropagation();
            e.preventDefault();
            const handle = e.currentTarget;
            handle.setPointerCapture(e.pointerId);
            drag.current = {
              x: e.clientX,
              widths: measure(handle.closest('th')!),
              id: e.pointerId,
            };
          }}
          onPointerMove={(e) => {
            const start = drag.current;
            if (start?.id === e.pointerId)
              apply(e.currentTarget.closest('th')!, start.widths, e.clientX - start.x);
          }}
          onLostPointerCapture={() => {
            drag.current = null;
          }}
          onKeyDown={(e) => {
            e.stopPropagation();
            if (e.key === 'Home') {
              e.preventDefault();
              resize();
            }
            if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
              e.preventDefault();
              const cell = e.currentTarget.closest('th')!;
              apply(cell, measure(cell), e.key === 'ArrowLeft' ? -16 : 16);
            }
          }}
        />
      )}
    </th>
  );
}

type Props = ComponentPropsWithoutRef<'table'> & {
  scopeKey?: string;
  storageKey?: string;
  initialWidths?: (string | number | undefined)[];
};

export function ResizableTable({
  scopeKey,
  storageKey,
  initialWidths,
  children,
  style,
  ...props
}: Props) {
  const { widths, total, resize } = useColumnSizing(
    storageKey ? JSON.stringify([scopeKey, initialWidths?.length]) : scopeKey,
    storageKey,
  );
  const columns = widths ?? initialWidths;
  return (
    <ColumnResize.Provider value={resize}>
      <table
        {...props}
        style={total ? { ...style, tableLayout: 'fixed', width: total, minWidth: 0 } : style}
        data-adjusted={total ? 'true' : undefined}
      >
        {columns && (
          <colgroup>
            {columns.map((width, i) => (
              <col key={i} style={{ width }} />
            ))}
          </colgroup>
        )}
        {children}
      </table>
    </ColumnResize.Provider>
  );
}
