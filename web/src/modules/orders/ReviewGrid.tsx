import { createContext, useContext, useMemo, useRef, useImperativeHandle, type Ref } from 'react';
import { AgGridReact } from 'ag-grid-react';
import {
  ClientSideRowModelModule,
  ScrollApiModule,
  themeQuartz,
  type ColDef,
  type ICellRendererParams,
} from 'ag-grid-community';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import { zoneStyle } from '@/config/warehouse';
import type { OrderRow } from '@/services/api';
import { useToast } from '@/shared/hooks/useToast';
import { type Draft, type Key, core, labels, invalid, defaultHidden } from './review';
import { pasteRows } from './paste';

const modules = [ClientSideRowModelModule, ScrollApiModule];
const theme = themeQuartz.withParams({
  fontFamily: 'inherit',
  fontSize: 13,
  headerFontSize: 13,
  foregroundColor: '#18263c',
  headerBackgroundColor: '#f5f8fc',
  borderColor: '#e3eaf2',
  accentColor: '#2879b6',
  wrapperBorder: false,
  wrapperBorderRadius: 0,
  cellHorizontalPadding: 7,
});
const widths: Partial<Record<Key, number>> = {
  submitter: 112,
  plan_id: 105,
  center_id: 96,
  hospital_name: 173,
  drug_sap: 148,
  drug_name: 175,
  zone_raw: 116,
  qty: 78,
};
const defaults: ColDef<OrderRow> = {
  sortable: false,
  suppressMovable: true,
  suppressHeaderMenuButton: true,
  cellDataType: false,
  suppressKeyboardEvent: ({ event }) => event.target instanceof HTMLInputElement,
};
type Target = { index: number; key: Key };
export type ReviewHandle = { focusCell: (index: number, key: Key) => void };
type Props = {
  rows: Draft[];
  original: OrderRow[];
  hidden: string[];
  zones: string[];
  update: (rows: Draft[], pasted?: boolean) => void;
  busy: boolean;
  ref: Ref<ReviewHandle>;
};
const EditorContext = createContext<{
  rows: Draft[];
  fields: Key[];
  busy: boolean;
  update: Props['update'];
  focusCell: ReviewHandle['focusCell'];
} | null>(null);

function OrderCell({ node, column, data }: ICellRendererParams<OrderRow>) {
  const { rows, fields, busy, update, focusCell } = useContext(EditorContext)!;
  const { showToast } = useToast();
  const before = useRef('');
  const i = node.rowIndex!;
  const key = column!.getColId() as Key;
  if (!data || !rows[i]) return null;
  const value = rows[i][key] ?? '';
  const label = labels[key] ?? ORDER_COLUMNS.find((c) => c.key === key)!.label;
  function set(v: string) {
    const copy = rows.slice();
    copy[i] = { ...rows[i], [key]: v };
    update(copy);
  }
  return (
    <input
      data-field={key}
      data-index={i}
      disabled={busy}
      aria-label={'第 ' + (i + 1) + ' 行' + label}
      title={label + ' · ' + value}
      className={[
        'review-input',
        key,
        key === 'zone_raw' ? zoneStyle(value) : '',
        value !== String(data[key] ?? '') ? 'edited' : '',
      ].join(' ')}
      aria-invalid={invalid(key, value)}
      value={value}
      list={key === 'zone_raw' ? 'zones' : undefined}
      inputMode={key === 'qty' ? 'numeric' : 'text'}
      onChange={(e) => set(e.target.value)}
      onFocus={(e) => {
        before.current = value;
        e.currentTarget.select();
      }}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing) return;
        if (e.key === 'Escape') {
          set(before.current);
          e.currentTarget.blur();
          return;
        }
        const step = e.shiftKey ? -1 : 1;
        if (e.key === 'Enter') {
          e.preventDefault();
          if (rows[i + step]) focusCell(i + step, key);
          else e.currentTarget.blur();
        } else if (e.key === 'Tab') {
          const pos = i * fields.length + fields.indexOf(key) + step;
          if (pos >= 0 && pos < rows.length * fields.length) {
            e.preventDefault();
            focusCell(Math.floor(pos / fields.length), fields[pos % fields.length]);
          }
        }
      }}
      onPaste={(e) => {
        const text = e.clipboardData.getData('text/plain');
        if (!/[\t\n\r]/.test(text)) return;
        e.preventDefault();
        try {
          update(pasteRows(rows, fields, i, key, text), true);
        } catch (error) {
          showToast(error instanceof Error ? error.message : '无法粘贴', 'error');
        }
      }}
    />
  );
}
export function ReviewGrid({ rows, original, hidden, zones, busy, update, ref }: Props) {
  const grid = useRef<AgGridReact<OrderRow>>(null);
  const root = useRef<HTMLDivElement>(null);
  const pending = useRef<Target | null>(null);
  const fields = useMemo(
    () => [...core, ...defaultHidden].filter((k) => !hidden.includes(k)),
    [hidden],
  );
  const columns = useMemo<ColDef<OrderRow>[]>(
    () => [
      {
        colId: 'line',
        headerName: '行',
        pinned: 'left',
        width: 52,
        resizable: false,
        valueGetter: (p) => (p.node?.rowIndex ?? 0) + 1,
      },
      ...fields.map((key): ColDef<OrderRow> => ({
        field: key,
        headerName: labels[key] ?? ORDER_COLUMNS.find((c) => c.key === key)!.label,
        pinned: key === 'submitter' || key === 'plan_id' ? 'left' : undefined,
        minWidth: widths[key] ?? 150,
        width: widths[key] ?? 150,
        flex: key === 'submitter' || key === 'plan_id' ? undefined : (widths[key] ?? 150),
        cellRenderer: OrderCell,
      })),
    ],
    [fields],
  );
  function focusCell(index: number, key: Key) {
    const target = { index, key };
    pending.current = target;
    // Row and column renderers may mount in different frames after a long jump.
    function reveal(attempt: number) {
      const api = grid.current?.api;
      if (!api || api.isDestroyed() || pending.current !== target) return;
      const input = root.current?.querySelector<HTMLInputElement>(
        `input[data-index="${index}"][data-field="${key}"]`,
      );
      if (attempt === 0 || !input) {
        api.ensureIndexVisible(index);
        api.ensureColumnVisible(key);
      }
      if (input) {
        input.focus({ preventScroll: true });
        pending.current = null;
      } else if (attempt < 12) requestAnimationFrame(() => reveal(attempt + 1));
    }
    requestAnimationFrame(() => reveal(0));
  }
  useImperativeHandle(ref, () => ({ focusCell }));
  // The grid owns layout only. The draft survives virtual row/column unmounts.
  return (
    <EditorContext.Provider value={{ rows, fields, update, busy, focusCell }}>
      <div ref={root} className="review-grid">
        <datalist id="zones">
          {zones.map((z) => (
            <option key={z} value={z} />
          ))}
        </datalist>
        <AgGridReact<OrderRow>
          ref={grid}
          modules={modules}
          theme={theme}
          rowData={original}
          columnDefs={columns}
          defaultColDef={defaults}
          rowHeight={42}
          headerHeight={38}
          animateRows={false}
          rowBuffer={4}
          suppressCellFocus
          ensureDomOrder
          suppressScrollOnNewData
          suppressColumnMoveAnimation
        />
      </div>
    </EditorContext.Provider>
  );
}
