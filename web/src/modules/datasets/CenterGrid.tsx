import { Table, Pagination, type TableColumnsType } from 'antd';
import { useState } from 'react';
import { zoneStyle } from '@/config/warehouse';
import { active, columns, numeric, size, volume, type Row, type Tab, type Tables } from './center';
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

type Props = {
  tab: Tab;
  rows: Row[];
  data: Tables;
  errors: Map<string, Row>;
  dirty: Set<string>;
  change: (r: Row, k: string, v: string) => void;
  remove: (r: Row) => void;
  preview?: boolean;
};
export function CenterGrid({ tab, rows, data, errors, dirty, change, remove, preview }: Props) {
  const [page, setPage] = useState(0);
  const pageSize = tab === 'pv' && !preview ? 200 : 20;
  const total = Math.max(1, Math.ceil(rows.length / pageSize)),
    current = Math.min(page, total - 1);
  const labels = columns[tab],
    zones = active(data),
    boxes = new Map(data.geo.map((b) => [b.box_ref, size(b)]));
  function field(r: Row, k: string, index: number) {
    const v = r[k] ?? '',
      set = (value: string) => change(r, k, value);
    const props = {
      'aria-label': labels[k] + ' 第' + index + '行',
      'aria-invalid': !!errors.get(r.id)?.[k],
    };
    const tone = v === '干冰' ? 'cold' : zoneStyle(v) || 'neutral';
    if (k === 'volume') return <output>{volume(r, tab)}</output>;
    if (k === 'enabled' && ['0', '1'].includes(v))
      return (
        <button
          type="button"
          role="switch"
          aria-checked={v === '1'}
          {...props}
          onClick={() => set(v === '1' ? '0' : '1')}
        >
          <i />
          {v === '1' ? '启用' : '停用'}
        </button>
      );
    if ((k === 'temperature' && tab !== 'zones') || k === 'box_ref' || k === 'enabled') {
      const options =
        k === 'temperature'
          ? zones.map((t) => [t, t])
          : k === 'enabled'
            ? [
                ['1', '启用'],
                ['0', '停用'],
              ]
            : data.geo
                .filter((b) => b.temperature && b.temperature === r.temperature)
                .map((b) => [b.box_ref, size(b)]);
      const legacy = k === 'box_ref' && r.volume_range && !r.box_ref;
      const linked = r.links
        ?.split(',')
        .map((ref) => boxes.get(ref))
        .filter(Boolean)
        .join('、');
      const hint = legacy
        ? linked || '原计价 ' + r.volume_range + ' L'
        : k === 'box_ref' && !options.length
          ? '暂无匹配箱型'
          : '请选择';
      return (
        <select
          {...props}
          title={
            legacy
              ? '原计价 ' + r.volume_range + ' L ' + (linked ?? '')
              : v && k === 'box_ref'
                ? boxes.get(v)
                : v
          }
          className={k === 'temperature' && v ? 'zone ' + tone : legacy && !linked ? 'legacy' : ''}
          value={v}
          onChange={(e) => set(e.target.value)}
        >
          <option value="" disabled>
            {hint}
          </option>
          {v && !options.some(([a]) => a === v) && (
            <option value={v} disabled>
              {k === 'box_ref' ? (boxes.get(v) ?? v) : v}
            </option>
          )}
          {options.map(([a, b]) => (
            <option key={a} value={a}>
              {b}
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
        onBlur={() => {
          if (k === 'unit_price' && /^\d+(\.\d{1,2})?$/.test(v)) set(Number(v).toFixed(2));
        }}
      />
    );
  }

  const serial = (i: number) => current * pageSize + i + 1;
  const fields: TableColumnsType<Row> = Object.entries(labels).map(([k, title]) => ({
    key: k,
    title,
    className: numeric(k) ? 'num' : k,
    onCell: (r) => ({ className: errors.get(r.id)?.[k] ? 'invalid' : '' }),
    render: (_, r, i) => {
      const err = errors.get(r.id)?.[k];
      return (
        <>
          {field(r, k, serial(i))}
          {err && <small>{err}</small>}
        </>
      );
    },
  }));
  return (
    <>
      <div className="mc-scroll" key={current} tabIndex={0} role="region" aria-label="主数据表格">
        <Table<Row>
          rowKey="id"
          className={'mc-table ' + tab}
          tableLayout="fixed"
          size="small"
          pagination={false}
          rowClassName={(r) => (dirty.has(r.id) ? 'changed' : '')}
          dataSource={rows.slice(current * pageSize, (current + 1) * pageSize)}
          locale={{
            emptyText:
              data[tab].length || preview
                ? '没有符合条件的记录'
                : '暂无记录，可新增一行或批量导入 Excel',
          }}
          columns={[
            { title: '#', key: 'index', width: 50, render: (_, __, i) => serial(i) },
            ...fields,
            {
              title: '操作',
              key: 'actions',
              width: 66,
              render: (_, r, i) => (
                <button
                  title="删除"
                  aria-label={'删除第' + serial(i) + '行'}
                  className="mc-delete"
                  onClick={() => remove(r)}
                >
                  <Icon name="trash" />
                </button>
              ),
            },
          ]}
        />
      </div>
      <div className="mc-pager">
        <span>共 {rows.length} 条记录</span>
        <Pagination
          size="small"
          current={current + 1}
          pageSize={pageSize}
          hideOnSinglePage
          total={rows.length}
          showSizeChanger={false}
          onChange={(n) => setPage(n - 1)}
        />
      </div>
    </>
  );
}
