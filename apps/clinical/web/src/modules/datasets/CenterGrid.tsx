import { useMasterCells } from './useMasterCells';
import { account } from '@/services/httpClient';
import { ask } from '@/shared/components/decision';
import type { RemoteGrid } from './useQuotePage';
import { ColumnResize, useColumnSizing } from '@alds/workbench/column-sizing';
import { ResizeHeader } from '@alds/workbench/resizable-table';
import { Table, Pagination, type TableColumnsType } from 'antd';
import { useState, type ComponentPropsWithRef } from 'react';
import { SelectionCell } from '@/shared/components/SelectionCell';
import { useHeaderFilters, type ColumnReader } from '@alds/workbench/table';
import { zoneStyle } from '@/config/warehouse';
import type { ImportChange } from './importDraft';
import {
  active,
  calculationStatus,
  enabledLabel,
  removalAction,
  columns,
  keys,
  numeric,
  size,
  suppliers,
  volume,
  type Row,
  type Tab,
  type Tables,
} from './center';
const paths = {
  quotes: 'M3 5h18v14H3z M3 9h18 M7 15h4',
  geo: 'M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10 M7.5 4.5l9 5',
  pv: 'M3 16L16 3l5 5-13 13z M7 12l3 3 M10 9l2 2 M13 6l3 3',
  zones: 'M9 14V5a3 3 0 016 0v9a5 5 0 11-6 0z M12 10v7 M18 5h3 M18 9h2',
  download: 'M12 3v12 M7 10l5 5 5-5 M4 15v5h16v-5',
  upload: 'M12 16V3 M7 8l5-5 5 5 M4 15v5h16v-5',
  add: 'M12 4v16 M4 12h16',
  save: 'M4 3h13l4 4v14H4z M8 3v6h8V3 M8 21v-8h9v8',
  search: 'M17 10a7 7 0 11-14 0 7 7 0 0114 0 M15 15l6 6',
  trash: 'M3 6h18 M9 6V3h6v3 M6 6l1 15h10l1-15 M10 10v7 M14 10v7',
  history: 'M3 12a9 9 0 1 0 2.6-6.4L3 8 M3 3v5h5 M12 7v5l3 2',
  close: 'M5 5l14 14M19 5L5 19',
};
export function Icon({ name }: { name: keyof typeof paths }) {
  return (
    <svg
      aria-hidden="true"
      width="16"
      height="16"
      viewBox="0 0 24 24"
      stroke="currentColor"
      fill="none"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  );
}

function MasterHeader(props: ComponentPropsWithRef<'th'>) {
  return props.className?.includes('mc-fixed') ? <th {...props} /> : <ResizeHeader {...props} />;
}

type Props = {
  tab: Tab;
  scope?: string;
  readOnly?: boolean;
  links?: Map<string, number>;
  original?: Map<string, Row>;
  pageSize?: number;
  resizePage?: (size: number) => void;
  paste?: (rows: Row[], patches: Row[]) => void;
  remote?: RemoteGrid;
  loading?: boolean;
  rows: Row[];
  data: Tables;
  errors: Map<string, Row>;
  blocked: Map<string, string>;
  dirty?: Set<string>;
  change: (r: Row, k: string, v: string) => void;
  remove: (rows: Row[]) => void;
  bulkEdit?: (rows: Row[], k: string, v: string) => void;
  preview?: Map<string, ImportChange>;
};

function BulkActions({
  tab,
  data,
  rows,
  clear,
  bulkEdit,
  remove,
}: Pick<Props, 'tab' | 'data' | 'rows' | 'bulkEdit' | 'remove'> & { clear: () => void }) {
  const personal = !!account.id;
  const saved = rows.some((row) => row.id.startsWith(tab));
  const canRemove =
    !personal ||
    !saved ||
    ((tab === 'pv' || tab === 'quotes') && rows.every((row) => row.id.startsWith(tab)));
  const fields = Object.keys(columns[tab]).filter(
    (k) => k !== 'volume' && k !== 'zone_id' && !keys[tab].includes(k),
  );
  const [key, setKey] = useState(fields[0]);
  const [value, setValue] = useState('');
  const props = { 'aria-label': '批量修改值', value };
  return (
    <div className="mc-filter mc-bulk">
      已选 {rows.length} 条
      <select
        aria-label="批量修改字段"
        value={key}
        onChange={(e) => {
          setKey(e.target.value);
          setValue('');
        }}
      >
        {fields.map((k) => (
          <option key={k} value={k}>
            {columns[tab][k]}
          </option>
        ))}
      </select>
      {key === 'temperature' || key === 'enabled' ? (
        <select {...props} onChange={(e) => setValue(e.target.value)}>
          <option value="" disabled>
            请选择
          </option>
          {key === 'enabled' ? (
            <>
              <option value="1">启用</option>
              <option value="0">停用</option>
            </>
          ) : (
            active(data).map((t) => <option key={t}>{t}</option>)
          )}
        </select>
      ) : (
        <input
          {...props}
          inputMode={numeric(key) ? 'decimal' : 'text'}
          placeholder="输入新值"
          onChange={(e) => setValue(e.target.value)}
        />
      )}
      <button
        className="portal-btn"
        disabled={!value.trim()}
        onClick={async () => {
          if (
            await ask(
              '将所选 ' +
                rows.length +
                ' 条记录的「' +
                columns[tab][key] +
                '」改为「' +
                (key === 'enabled' ? (value === '1' ? '启用' : '停用') : value.trim()) +
                '」？',
            )
          ) {
            bulkEdit?.(rows, key, value.trim());
            clear();
          }
        }}
      >
        批量修改
      </button>
      {canRemove && (
        <button className="plain mc-danger" onClick={() => remove(rows)}>
          {!saved ? '批量删除新增行' : personal ? '批量停用' : '批量删除'}
        </button>
      )}
      <button className="plain" onClick={clear}>
        取消选择
      </button>
    </div>
  );
}

export function CenterGrid({
  tab,
  readOnly = false,
  links,
  scope,
  remote,
  loading,
  rows: source,
  original,
  pageSize = 20,
  resizePage,
  paste,
  data,
  errors,
  blocked,
  dirty,
  change,
  remove,
  bulkEdit,
  preview,
}: Props) {
  const personal = !!account.id;
  const showActions =
    !readOnly &&
    (!!preview ||
      !personal ||
      (tab !== 'geo' && tab !== 'zones') ||
      source.some((r) => removalAction(tab, r, personal)));
  const {
    widths: manual,
    total: tableWidth,
    resize: resizeColumns,
  } = useColumnSizing(
    (preview ? 'import.' : '') + tab + (readOnly ? '.read' : showActions ? '.actions' : '.fields'),
    'alds:clinical:master.' + (account.id || 'local'),
  );
  const sized = (cols: TableColumnsType<Row>) =>
    manual ? cols.map((c, i) => ({ ...c, width: manual[i] })) : cols;
  const [page, setPage] = useState(0);
  const [selection, select] = useState(new Set<string>());
  // Re-evaluate the visible order on an explicit sort/filter, never on cell blur.
  const status = (r: Row) => calculationStatus(tab, r, errors, blocked);
  const [positions, setPositions] = useState<Map<string, Row>>();
  const [previousScope, setPreviousScope] = useState(scope);
  function resetPage(reason?: 'sort' | 'filter' | 'reset') {
    setPositions(
      reason === 'reset'
        ? undefined
        : new Map(source.map((r) => [r.id, { ...r, status: status(r) }])),
    );
    setPage(0);
    if (reason !== 'sort') select(new Set());
  }
  if (scope !== previousScope) {
    setPreviousScope(scope);
    resetPage();
  }
  const labels = columns[tab],
    zones = active(data),
    carriers = suppliers(data);
  const serials = new Map(source.map((row, i) => [row.id, i + 1]));
  const serial = (row: Row) => remote?.result?.indices[row.id] ?? serials.get(row.id)!;

  // Keep the active editor in place until blur, even when it changes a filtered field.
  const [editing, setEditing] = useState<{ id: string; values: Row } | null>(null);
  function cellValue(r: Row, k: string) {
    if (k === 'status') return r.status ?? status(r);
    if (k === 'action') return preview?.get(r.id)?.action ?? '';
    if (k === 'volume') return volume(r, tab).replaceAll(',', '').replace('—', '');
    if (k === 'references') return String(links?.get(r.temperature?.trim()) ?? 0);
    if (k === 'enabled') return enabledLabel(r);
    return r[k] ?? '';
  }
  const readers: Record<string, ColumnReader<Row>> = {};
  for (const key of [...Object.keys(labels), 'status', 'action', 'references']) {
    readers[key] = (r) =>
      !original && editing?.id === r.id
        ? editing.values[key]
        : cellValue(positions?.get(r.id) ?? r, key);
  }
  const meta = remote?.result;
  const table = useHeaderFilters(
    source,
    readers,
    resetPage,
    remote && {
      ...remote,
      choices: meta?.choices ?? {},
    },
  );
  const rows = table.rows;
  const selected = remote
    ? remote.selection
    : selection.size
      ? rows.filter((r) => selection.has(r.id))
      : [];
  const rowCount = meta?.total ?? rows.length;
  const selectedIds = remote ? new Set(selected.map((r) => r.id)) : selection;
  function clear() {
    if (remote) remote.select([]);
    else select(new Set());
  }

  const total = Math.max(1, Math.ceil(rowCount / pageSize)),
    current = meta?.page ?? Math.min(page, total - 1);
  const visible = remote ? rows : rows.slice(current * pageSize, (current + 1) * pageSize);
  const controls = useMasterCells(tab, visible, readOnly ? undefined : paste, scope);
  function field(r: Row, k: string, index: number) {
    const v = r[k] ?? '',
      set = (value: string) => change(r, k, value);
    const props = {
      'data-key': k,
      'aria-label': labels[k] + ' 第' + index + '行',
      'aria-invalid': !!errors.get(r.id)?.[k],
    };
    if (readOnly) return <span>{cellValue(r, k) || '—'}</span>;
    const tone = v === '干冰' ? 'cold' : zoneStyle(v) || 'neutral';
    if (k === 'zone_id') return <output>{v || '自动生成'}</output>;
    if (k === 'volume') return <output>{volume(r, tab)}</output>;
    if (k === 'enabled')
      return (
        <button
          type="button"
          role="switch"
          aria-checked={v === '1'}
          {...props}
          aria-label={[r.supplier_id, r.box_id, r.temperature, props['aria-label']]
            .filter(Boolean)
            .join(' ')}
          onClick={() => set(v === '1' ? '0' : '1')}
        >
          <i />
          {enabledLabel(r, original?.get(r.id))}
        </button>
      );
    if (
      (k === 'temperature' && tab !== 'zones') ||
      (tab === 'quotes' && (k === 'supplier_id' || k === 'box_id'))
    ) {
      const boxes = new Map(
        (k === 'box_id' ? data.geo : [])
          .filter(
            (b) =>
              b.enabled !== '0' &&
              b.box_id?.trim() &&
              b.temperature === r.temperature &&
              b.supplier_id?.trim() === r.supplier_id,
          )
          .map((b) => [b.box_id.trim(), b]),
      );
      const options =
        k === 'temperature' ? zones : k === 'supplier_id' ? carriers : [...boxes.keys()];
      const hint =
        k === 'box_id' && !options.length
          ? r.temperature && r.supplier_id
            ? '暂无匹配箱型'
            : '先选供应商和温区'
          : '请选择';
      const box = k === 'box_id' ? boxes.get(v) : undefined;
      return (
        <select
          {...props}
          title={box ? v + ' · ' + size(box) : v}
          className={k === 'temperature' && v ? 'zone ' + tone : ''}
          value={v}
          onChange={(e) => set(e.target.value)}
        >
          <option value="" disabled>
            {hint}
          </option>
          {v && !options.includes(v) && (
            <option value={v} disabled>
              {v}
            </option>
          )}
          {options.map((a) => (
            <option key={a} value={a}>
              {a}
            </option>
          ))}
        </select>
      );
    }
    return (
      <input
        {...props}
        className={k === 'temperature' ? 'zone ' + tone : ''}
        title={v}
        inputMode={numeric(k) ? 'decimal' : 'text'}
        placeholder={k === 'temperature' ? '如 2-8℃' : '填写' + labels[k].split('（')[0]}
        value={v}
        onChange={(e) => set(e.target.value)}
      />
    );
  }

  const fields: TableColumnsType<Row> = Object.entries(labels).map(([k, title]) => ({
    key: k,
    title: table.header(k, title),
    className: numeric(k) ? 'num' : k,
    width: k === 'temperature' ? 134 : k === 'enabled' ? 132 : k === 'volume' ? 146 : undefined,
    onCell: (r) => ({ className: errors.get(r.id)?.[k] ? 'invalid' : '' }),
    render: (_, r) => {
      const err = errors.get(r.id)?.[k];
      const before = preview?.get(r.id)?.before?.[k];
      return (
        <>
          {field(r, k, serial(r))}
          {before !== undefined && (
            <small className="mc-before">
              原值 {k === 'enabled' ? enabledLabel({ enabled: before }) : before || '空'}
            </small>
          )}
          {err && <small>{err}</small>}
        </>
      );
    },
  }));
  if (tab === 'zones' && links)
    fields.push({
      key: 'references',
      className: 'num',
      title: table.header('references', '关联记录'),
      width: 132,
      render: (_, r) => (
        <span title="引用该温区的箱型、物料和报价记录数">{cellValue(r, 'references')} 条</span>
      ),
    });
  if (tab !== 'zones')
    fields.push({
      title: table.header('status', '测算状态'),
      key: 'status',
      className: 'mc-status',
      width: 132,
      render: (_, r) => {
        const text = status(r);
        const tone =
          text === '不参与'
            ? 'muted'
            : text === '待修正'
              ? 'danger'
              : text === '可用'
                ? 'available'
                : 'pending';
        return (
          <small
            className={'mc-' + tone}
            title={
              text === '不参与'
                ? '该箱型已关闭，不参加测算'
                : text === '可用'
                  ? '具备候选资格，实际使用还需满足报价和线路规则'
                  : text
            }
          >
            {text}
          </small>
        );
      },
    });
  if (preview)
    fields.unshift({
      title: table.header('action', '导入'),
      key: 'action',
      width: 84,
      render: (_, r) => <b>{preview.get(r.id)?.action}</b>,
    });
  else if (!readOnly)
    fields.unshift({
      key: 'selection',
      className: 'mc-fixed mc-select',
      width: 40,
      title: (
        <SelectionCell
          aria-label="全选筛选结果"
          title={rows.length ? '全选筛选结果，共 ' + rowCount + ' 条' : '没有可选择的记录'}
          disabled={!rows.length}
          checked={!!rows.length && selected.length === rowCount}
          indeterminate={selected.length > 0 && selected.length < rowCount}
          onChange={(e) =>
            !e.target.checked
              ? clear()
              : remote
                ? void remote.selectAll()
                : select(new Set(rows.map((r) => r.id)))
          }
        />
      ),
      render: (_, r) => (
        <SelectionCell
          aria-label={'选择第' + serial(r) + '行'}
          checked={selectedIds.has(r.id)}
          onChange={(e) => {
            if (remote)
              return remote.select(
                e.target.checked ? [...selected, r] : selected.filter((item) => item.id !== r.id),
              );
            const next = new Set(selection);
            if (e.target.checked) next.add(r.id);
            else next.delete(r.id);
            select(next);
          }}
        />
      ),
    });
  return (
    <>
      {!readOnly && !!selected.length && (
        <BulkActions
          tab={tab}
          data={data}
          rows={selected}
          clear={clear}
          bulkEdit={bulkEdit}
          remove={remove}
        />
      )}
      <div
        {...controls}
        className="mc-scroll"
        key={current}
        tabIndex={0}
        role="region"
        aria-label="主数据表格"
      >
        <ColumnResize.Provider value={resizeColumns}>
          <Table<Row>
            components={{ header: { cell: MasterHeader } }}
            style={tableWidth ? { width: tableWidth, minWidth: 0 } : undefined}
            rowKey="id"
            onRow={(r) => ({
              onFocus: () => {
                if (table.active)
                  setEditing({
                    id: r.id,
                    values: Object.fromEntries(
                      Object.keys(readers).map((k) => [k, cellValue(r, k)]),
                    ),
                  });
              },
              onBlur: () => setEditing(null),
            })}
            className={'mc-table ' + tab}
            tableLayout="fixed"
            size="small"
            loading={loading}
            pagination={false}
            rowClassName={(r) => (dirty?.has(r.id) ? 'changed' : '')}
            dataSource={visible}
            locale={{
              emptyText:
                remote || data[tab].length || preview
                  ? '没有符合条件的记录'
                  : '暂无记录，可新增一行或批量导入 Excel',
            }}
            columns={sized([
              {
                title: '行',
                key: 'index',
                className: 'mc-fixed mc-index',
                width: 48,
                render: (_, r) => serial(r),
              },
              ...fields,
              ...(showActions
                ? [
                    {
                      title: '操作',
                      key: 'actions',
                      className: 'mc-fixed mc-action',
                      width: 72,
                      render: (_: unknown, r: Row) => {
                        const action = removalAction(tab, r, personal, !!preview);
                        if (!action) return null;
                        const label =
                          action === '停用' || action === '删除'
                            ? action + '第' + serial(r) + '行'
                            : action + ' 第' + serial(r) + '行';
                        return (
                          <button
                            type="button"
                            className="mc-delete"
                            title={action}
                            aria-label={label}
                            onClick={() => remove([r])}
                          >
                            {action === '停用' ? action : <Icon name="trash" />}
                          </button>
                        );
                      },
                    },
                  ]
                : []),
            ])}
          />
        </ColumnResize.Provider>
      </div>
      <div className="mc-pager">
        <span>
          共 {rowCount} 条记录
          {table.filtered && ' / 筛选前 ' + (meta?.count ?? source.length) + ' 条'}
          {table.active && (
            <button type="button" className="plain tf-clear" onClick={table.reset}>
              清除列筛选和排序
            </button>
          )}
        </span>
        {resizePage && (
          <select
            aria-label="每页条数"
            value={pageSize}
            onChange={(e) => {
              setPage(0);
              resizePage(Number(e.target.value));
            }}
          >
            {[20, 50, 100].map((size) => (
              <option key={size} value={size}>
                每页 {size} 条
              </option>
            ))}
          </select>
        )}
        {(manual || pageSize !== 20) && (
          <button
            className="plain"
            onClick={() => {
              resizeColumns();
              resizePage?.(20);
            }}
          >
            恢复默认布局
          </button>
        )}
        <Pagination
          size="small"
          current={current + 1}
          pageSize={pageSize}
          hideOnSinglePage
          total={rowCount}
          showSizeChanger={false}
          onChange={(n) => (remote?.setPage ?? setPage)(n - 1)}
        />
      </div>
    </>
  );
}
