import { ColumnResize, useColumnSizing } from '@alds/workbench/column-sizing';
import { ResizeHeader } from '@alds/workbench/resizable-table';
import {
  createContext,
  memo,
  type RefObject,
  type ComponentPropsWithRef,
  useState,
  useLayoutEffect,
  useContext,
  useMemo,
  useRef,
  useImperativeHandle,
  type Ref,
} from 'react';
import { Table, Tooltip, type TableColumnsType } from 'antd';
import { account } from '@/services/httpClient';
import { storageKey } from '@alds/workbench/storage';
import { statuses as statusLabels } from './reviewIssues';
import type { Ticket } from './reviewIssues';
import { AgGridReact } from 'ag-grid-react';
import {
  ClientSideRowModelModule,
  RowApiModule,
  LocaleModule,
  ScrollApiModule,
  themeQuartz,
  type ColDef,
  type ICellRendererParams,
} from 'ag-grid-community';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import { zoneStyle } from '@/config/warehouse';
import type { OrderRow } from '@/services/api';
import { useToast } from '@/shared/hooks/useToast';
import { type Draft, type Key, core, labels, defaultHidden } from './review';
import { pasteRows } from './paste';

const modules = [ClientSideRowModelModule, ScrollApiModule, RowApiModule, LocaleModule];
const theme = themeQuartz.withParams({
  fontFamily: 'inherit',
  fontSize: 13,
  headerFontSize: 13,
  foregroundColor: '#112d4e',
  headerBackgroundColor: '#f5f9fd',
  borderColor: '#dce6f1',
  accentColor: '#006ba6',
  wrapperBorder: false,
  wrapperBorderRadius: 0,
  cellHorizontalPadding: 7,
});

const widths: Partial<Record<Key, number>> = {
  submitter: 112,
  plan_id: 114,
  center_id: 114,
  hospital_name: 173,
  drug_sap: 148,
  drug_name: 175,
  zone_raw: 116,
  qty: 94,
};
const defaults: ColDef<OrderRow> = {
  sortable: false,
  suppressMovable: true,
  suppressHeaderMenuButton: true,
  cellDataType: false,
  suppressKeyboardEvent: ({ event }) => event.target instanceof HTMLInputElement,
};
type Target = { index: number; key: Key };
export type ReviewHandle = {
  focusCell: (index: number, key: Key) => void;
  resetWidths: () => void;
};
export type Sort = { key: Key; order: 'ascend' | 'descend' };
export type Filters = Partial<Record<Key, string[]>>;
type Indexed = { sourceIndex: number; draft: Draft };
const compare = new Intl.Collator('zh-CN', { numeric: true, sensitivity: 'base' });
function fieldLabel(key: Key) {
  return labels[key] ?? ORDER_COLUMNS.find((c) => c.key === key)!.label;
}
function value(row: Indexed, key: Key) {
  return (row.draft[key] ?? '').trim();
}

type FilterProps = {
  filters: Filters;
  setFilters: (filters: Filters) => void;
  sort?: Sort;
  setSort: (value?: Sort) => void;
};
type Props = FilterProps & {
  cells: Map<string, string>;
  category?: Set<number>;
  statuses: Ticket[];
  sourceRows?: number[];
  restore?: Target;
  rows: Draft[];
  original: OrderRow[];
  hidden: string[];
  zones: string[];
  update: (rows: Draft[], pasted?: boolean) => void;
  busy: boolean;
  ref: Ref<ReviewHandle>;
};
const EditorContext = createContext<{
  cells: Map<string, string>;
  sourceRows?: number[];
  statuses: Ticket[];
  rows: Draft[];
  fields: Key[];
  busy: boolean;
  update: Props['update'];
  focusCell: ReviewHandle['focusCell'];
} | null>(null);

const VisibleRows = createContext<number[]>([]);

function LineNumber({ node }: ICellRendererParams<OrderRow>) {
  const { sourceRows, statuses } = useContext(EditorContext)!;
  const i = Number(node.id);
  const status = statuses[i]?.status;
  return (
    <span className="review-line">
      {sourceRows?.[i] ?? i + 1}
      {status && status !== 'ready' && (
        <small className={'review-' + status}>{statusLabels[status]}</small>
      )}
    </span>
  );
}
function OrderCell({ node, column, data }: ICellRendererParams<OrderRow>) {
  const { rows, fields, busy, update, focusCell, sourceRows, cells } = useContext(EditorContext)!;
  const visible = useContext(VisibleRows);
  const { showToast } = useToast();
  const before = useRef('');
  const i = Number(node.id);
  const key = column!.getColId() as Key;
  if (!data || !rows[i]) return null;
  const value = rows[i][key] ?? '';
  const problem = cells.get(i + ':' + key);
  const label = fieldLabel(key);
  // AG Grid may move an existing node after React renders a new sort order.
  // Resolve the position against the same visible indices used by paste and navigation.
  function position() {
    const pos = node.rowIndex;
    return pos != null && visible[pos] === i ? pos : visible.indexOf(i);
  }
  function set(v: string) {
    const copy = rows.slice();
    copy[i] = { ...rows[i], [key]: v };
    update(copy);
  }
  const input = (
    <input
      data-field={key}
      data-index={i}
      disabled={busy}
      aria-label={'第 ' + (sourceRows?.[i] ?? i + 1) + ' 行' + label}
      title={problem ?? label + ' · ' + value}
      aria-description={problem}
      className={[
        'review-input',
        key,
        key === 'zone_raw' ? zoneStyle(value) : '',
        value !== String(data[key] ?? '') ? 'edited' : '',
      ].join(' ')}
      aria-invalid={!!problem}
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
          if (value !== before.current) set(before.current);
          e.currentTarget.blur();
          return;
        }
        if (e.key !== 'Enter' && e.key !== 'Tab') return;
        const pos = position();
        if (pos < 0) return;
        const step = e.shiftKey ? -1 : 1;
        if (e.key === 'Enter') {
          e.preventDefault();
          if (visible[pos + step] != null) focusCell(visible[pos + step], key);
          else e.currentTarget.blur();
        } else if (e.key === 'Tab') {
          const next = pos * fields.length + fields.indexOf(key) + step;
          if (next >= 0 && next < visible.length * fields.length) {
            e.preventDefault();
            focusCell(visible[Math.floor(next / fields.length)], fields[next % fields.length]);
          }
        }
      }}
      onPaste={(e) => {
        const text = e.clipboardData.getData('text/plain');
        if (!/[\t\n\r]/.test(text)) return;
        e.preventDefault();
        try {
          update(pasteRows(rows, fields, position(), key, text, visible), true);
        } catch (error) {
          showToast(error instanceof Error ? error.message : '无法粘贴', 'error');
        }
      }}
    />
  );
  return (
    <Tooltip
      title={
        !problem && key !== 'drug_name' ? null : (
          <div style={{ userSelect: 'text', overflowWrap: 'anywhere' }}>
            {problem}
            {key === 'drug_name' && (
              <div>
                {value} · SAP {rows[i].drug_sap}
              </div>
            )}
          </div>
        )
      }
      trigger={['hover', 'focus']}
      mouseEnterDelay={0.2}
    >
      {input}
    </Tooltip>
  );
}
export function ReviewGrid({
  rows,
  original,
  hidden,
  zones,
  busy,
  update,
  ref,
  filters,
  setFilters,
  sort,
  setSort,
  cells,
  category,
  restore,
  sourceRows,
  statuses,
}: Props) {
  const grid = useRef<AgGridReact<OrderRow>>(null);
  const root = useRef<HTMLDivElement>(null);
  const pending = useRef<Target | null>(null);
  const fields = useMemo(
    () => [...core, ...defaultHidden].filter((k) => !hidden.includes(k)),
    [hidden],
  );
  function focusCell(index: number, key: Key, restoring = false) {
    const target = { index, key };
    pending.current = target;
    // The grid can recycle the first input while restoring a sorted, filtered range.
    let previous: HTMLInputElement | null = null;
    function reveal(attempt: number) {
      const api = grid.current?.api;
      if (pending.current !== target || !root.current) return;
      if (!api || api.isDestroyed()) {
        if (attempt < 20) requestAnimationFrame(() => reveal(attempt + 1));
        return;
      }
      const input = root.current?.querySelector<HTMLInputElement>(
        `input[data-index="${index}"][data-field="${key}"]`,
      );
      if (attempt === 0 || !input || (restoring && previous !== input)) {
        const position = api.getRowNode(String(index))?.rowIndex;
        if (position != null) api.ensureIndexVisible(position);
        api.ensureColumnVisible(key);
      }
      if (restoring && input && previous !== input && attempt < 20) {
        previous = input;
        requestAnimationFrame(() => reveal(attempt + 1));
        return;
      }
      if (input) {
        input.focus({ preventScroll: true });
        const rect = input.getBoundingClientRect();
        if (rect.top < 60 || rect.bottom > window.innerHeight - 70)
          input.scrollIntoView({ block: 'center', inline: 'nearest' });
        if (restoring && attempt < 20) {
          requestAnimationFrame(() => {
            if (pending.current !== target) return;
            if (!input.isConnected && document.activeElement === document.body) reveal(attempt + 1);
            else pending.current = null;
          });
        } else pending.current = null;
      } else if (attempt < 20) requestAnimationFrame(() => reveal(attempt + 1));
    }
    requestAnimationFrame(() => reveal(0));
  }
  const columnKey = storageKey('clinical', 'order-widths.' + (account.id || 'local'));
  const [reset, setReset] = useState(0);
  useImperativeHandle(ref, () => ({
    focusCell,
    resetWidths: () => {
      for (const key of Object.keys(localStorage))
        if (key.startsWith(columnKey + ':columns:')) localStorage.removeItem(key);
      setReset((v) => v + 1);
    },
  }));

  // A later recheck can temporarily hide the same restoration request. Do not steal focus again.
  const restored = useRef<Target | undefined>(undefined);
  useLayoutEffect(() => {
    if (restore && restored.current !== restore) {
      restored.current = restore;
      focusCell(restore.index, restore.key, true);
    }
  }, [restore]);
  // Keep filtered rows stable while editing. Saving replaces original and re-applies filters.
  const [editing, hold] = useState<{ draft: Draft[]; displayed: Draft[] }>();
  const displayed = editing?.draft === rows ? editing.displayed : rows;
  function updateDraft(next: Draft[], pasted?: boolean) {
    hold({ draft: next, displayed });
    update(next, pasted);
  }
  return (
    <EditorContext.Provider
      value={{
        rows,
        fields,
        update: updateDraft,
        busy,
        focusCell,
        sourceRows,
        statuses,
        cells,
      }}
    >
      <ReviewTable
        key={reset}
        grid={grid}
        columnKey={columnKey}
        sort={sort}
        setSort={setSort}
        root={root}
        fields={fields}
        rows={displayed}
        category={category}
        original={original}
        filters={filters}
        setFilters={setFilters}
        zones={zones}
      />
    </EditorContext.Provider>
  );
}

type TableProps = Pick<
  Props,
  'original' | 'rows' | 'filters' | 'setFilters' | 'zones' | 'category' | 'sort' | 'setSort'
> & {
  columnKey: string;
  grid: RefObject<AgGridReact<OrderRow> | null>;
  root: RefObject<HTMLDivElement | null>;
  fields: Key[];
};

function OrderHeader(props: ComponentPropsWithRef<'th'>) {
  return props.className?.includes('order-line-column') ? (
    <th {...props} />
  ) : (
    <ResizeHeader {...props} />
  );
}

const ReviewTable = memo(function ReviewTable({
  columnKey,
  grid,
  root,
  fields,
  rows,
  original,
  filters,
  setFilters,
  sort,
  setSort,
  zones,
  category,
}: TableProps) {
  const { widths: manual, resize: resizeColumns } = useColumnSizing(fields.join(','), columnKey);
  const [size, resize] = useState({ width: 0, height: 0 });
  const lineWidth = 60;
  const indexed = useMemo(
    () => original.map((row, sourceIndex) => ({ ...row, sourceIndex })),
    [original],
  );
  const records = useMemo(() => {
    const indexed = rows.map((draft, sourceIndex) => ({ draft, sourceIndex }));
    return category ? indexed.filter((record) => category.has(record.sourceIndex)) : indexed;
  }, [rows, category]);
  const filtered = !!category || Object.values(filters).some((v) => v.length);
  useLayoutEffect(() => {
    const node = root.current!;
    const observer = new ResizeObserver(() =>
      resize({ width: node.clientWidth, height: node.clientHeight }),
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [root]);
  const layout = useMemo(() => {
    const base = fields.map(
      (key) => widths[key] ?? Math.max(150, fieldLabel(key).length * 14 + 68),
    );
    const total = base.reduce((a, b) => a + b, 0) + lineWidth;
    const extra = Math.max(0, size.width - total);
    const columns = fields.map((key, i) => ({
      key,
      width:
        manual?.[i + 1] ??
        base[i] +
          Math.floor((extra * (i + 1)) / fields.length) -
          Math.floor((extra * i) / fields.length),
      fixed: key === 'center_id' || key === 'plan_id',
    }));
    // Keep the Ant header and the AG Grid body in agreement when a wider
    // pinned section would otherwise make AG Grid unpin columns on its own.
    let pinned = lineWidth;
    for (const column of columns) {
      if (!column.fixed) continue;
      pinned += column.width;
      column.fixed = pinned <= size.width - 64;
    }
    return columns;
  }, [fields, size.width, manual, lineWidth]);
  const columns = useMemo<ColDef<OrderRow>[]>(
    () => [
      {
        colId: 'line',
        headerName: '行',
        pinned: 'left',
        width: lineWidth,
        resizable: false,
        cellRenderer: LineNumber,
      },
      ...layout.map(({ key, width, fixed }): ColDef<OrderRow> => ({
        field: key,
        headerName: fieldLabel(key),
        pinned: fixed ? 'left' : null,
        width,
        resizable: false,
        cellRenderer: OrderCell,
      })),
    ],
    [layout, lineWidth],
  );
  const header = useMemo<TableColumnsType<Indexed>>(
    () => [
      {
        title: '行',
        key: 'line',
        fixed: 'start',
        width: lineWidth,
        className: 'order-line-column',
      },
      ...layout.map(({ key, width, fixed }, index): TableColumnsType<Indexed>[number] => {
        const choices = new Set(records.map((row) => value(row, key)));
        for (const selected of filters[key] ?? []) choices.add(selected);
        const label = fieldLabel(key);
        return {
          key,
          title: label,
          width,
          fixed: fixed ? 'start' : undefined,
          // The custom body has no HTML cells for Ant to measure sticky offsets.
          onHeaderCell: fixed
            ? () => ({
                style: {
                  insetInlineStart: layout.slice(0, index).reduce((x, c) => x + c.width, lineWidth),
                },
              })
            : undefined,
          filters: [...choices]
            .sort(compare.compare)
            .map((v) => ({ text: v || '（空白）', value: v })),
          filterSearch: choices.size > 8,
          filterMultiple: key !== 'unit',
          filterOnClose: true,
          defaultFilteredValue: [],
          filteredValue: filters[key] ?? null,
          onFilter: (v, row) => value(row, key) === v,
          sortOrder: sort?.key === key ? sort.order : null,
          sorter: (a, b, direction) => {
            const x = value(a, key),
              y = value(b, key);
            if (!x || !y) return (Number(!x) - Number(!y)) * (direction === 'descend' ? -1 : 1);
            return key === 'qty' && Number.isFinite(+x) && Number.isFinite(+y)
              ? Number(x) - Number(y)
              : compare.compare(x, y);
          },
        };
      }),
    ],
    [layout, records, filters, lineWidth, sort],
  );
  const rail = useRef<HTMLInputElement>(null);
  const totalWidth = layout.reduce((n, c) => n + c.width, lineWidth);
  const overflow = Math.max(0, totalWidth - size.width);
  const tableHeight = Math.max(
    150,
    Math.floor(size.height) - 40 - (filtered ? 29 : 0) - (overflow ? 25 : 0),
  );
  return (
    <div ref={root} className="review-grid">
      <datalist id="zones">
        {zones.map((z) => (
          <option key={z} value={z} />
        ))}
      </datalist>
      <ColumnResize.Provider value={resizeColumns}>
        <Table<Indexed>
          className={manual ? 'review-sized' : undefined}
          size="small"
          rowKey="sourceIndex"
          pagination={false}
          columns={header}
          dataSource={records}
          sortDirections={['ascend', 'descend']}
          showSorterTooltip={false}
          scroll={{
            x: totalWidth,
            y: tableHeight,
            scrollToFirstRowOnChange: false,
          }}
          onChange={(_, values, sorter, extra) => {
            if (extra.action === 'sort' && !Array.isArray(sorter))
              setSort(
                sorter.order
                  ? { key: sorter.columnKey as Sort['key'], order: sorter.order }
                  : undefined,
              );
            if (extra.action === 'filter') {
              const next: Filters = {};
              for (const key of fields) {
                const v = values[key];
                if (v?.length) next[key] = v.map(String);
              }
              setFilters(next);
            }
            if (extra.currentDataSource.length) grid.current?.api?.ensureIndexVisible(0, 'top');
          }}
          components={{
            header: { cell: OrderHeader },
            body: (data, { onScroll, ref: bodyRef }) => {
              const visible = data.map((d) => d.sourceIndex);
              return (
                <VisibleRows.Provider value={visible}>
                  {filtered && (
                    <div className="filter-status" role="status">
                      筛选后显示 {visible.length} / {rows.length} 行 ·
                      粘贴只修改可见行，保存和测算包含全部订单
                    </div>
                  )}
                  <div style={{ height: tableHeight }}>
                    <AgGridReact<OrderRow>
                      ref={grid}
                      modules={modules}
                      theme={theme}
                      rowData={visible.map((i) => indexed[i])}
                      getRowId={({ data }) =>
                        String((data as OrderRow & { sourceIndex: number }).sourceIndex)
                      }
                      localeText={{ noRowsToShow: '没有符合列筛选条件的订单，请清除筛选' }}
                      columnDefs={columns}
                      defaultColDef={defaults}
                      rowHeight={44}
                      headerHeight={0}
                      suppressHorizontalScroll
                      onGridReady={() => {
                        // Ant's custom body interface synchronizes the fixed header with the scrollable grid.
                        const viewport = root.current?.querySelector<HTMLElement>(
                          '.ag-body-horizontal-scroll-viewport',
                        );
                        if (viewport && bodyRef && typeof bodyRef !== 'function')
                          bodyRef.current = viewport;
                      }}
                      onBodyScroll={(e) => {
                        if (e.direction !== 'horizontal') return;
                        if (rail.current) rail.current.value = String(e.left);
                        const viewport =
                          bodyRef && typeof bodyRef !== 'function' ? bodyRef.current : null;
                        onScroll({
                          currentTarget: viewport instanceof HTMLElement ? viewport : undefined,
                          scrollLeft: e.left,
                        });
                      }}
                      animateRows={false}
                      rowBuffer={4}
                      suppressCellFocus
                      ensureDomOrder
                      suppressScrollOnNewData
                      suppressColumnMoveAnimation
                    />
                  </div>
                </VisibleRows.Provider>
              );
            },
          }}
        />
      </ColumnResize.Provider>
      {overflow > 0 && (
        <input
          ref={rail}
          type="range"
          className="review-rail"
          aria-label="横向滚动订单明细"
          min={0}
          max={overflow}
          defaultValue={0}
          style={
            {
              '--thumb': Math.max(24, (size.width * size.width) / totalWidth) + 'px',
            } as React.CSSProperties
          }
          onInput={(event) => {
            const viewport = root.current?.querySelector<HTMLElement>('.ag-grid-viewport');
            if (viewport) viewport.scrollLeft = event.currentTarget.valueAsNumber;
          }}
        />
      )}
    </div>
  );
});
