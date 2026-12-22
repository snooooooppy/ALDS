import {
  ClockCircleOutlined,
  ContainerOutlined,
  DatabaseOutlined,
  DeleteOutlined,
  DownloadOutlined,
  EditOutlined,
  EnvironmentOutlined,
  EyeOutlined,
  HistoryOutlined,
  HomeOutlined,
  InboxOutlined,
  InfoCircleOutlined,
  LockOutlined,
  MedicineBoxOutlined,
  PayCircleOutlined,
  PlusOutlined,
  SaveOutlined,
  ShopOutlined,
  TruckOutlined,
  UndoOutlined,
  UploadOutlined,
} from '@ant-design/icons';
import { DownloadLink } from '@alds/workbench/download';
import { useLayoutEffect, useRef, useState } from 'react';
import type { Version } from './Dispatch';
import { useRecords } from './useRecords';
import './catalog.css';

type Row = Record<string, string>;
type CatalogProps = {
  kind: string;
  rows: Row[];
  columns: Record<string, string[]>;
  version: number;
  locked: boolean;
  changed: boolean;
  onSelect: (kind: string) => void;
  onChange: (rows: Row[]) => void;
  onSave: () => void;
  onReset: () => void;
  templateUrl: string;
  onImport: (file: File) => void;
};

const categoryIcons: Record<string, typeof DatabaseOutlined> = {
  产品: MedicineBoxOutlined,
  仓库: HomeOutlined,
  收货点: EnvironmentOutlined,
  托盘: ContainerOutlined,
  车辆: TruckOutlined,
  温控箱: InboxOutlined,
  供应商: ShopOutlined,
  报价: PayCircleOutlined,
  时效: ClockCircleOutlined,
};
const guidance: Record<string, string> = {
  产品: '尺寸用毫米，重量用克，朝向用英文逗号分隔。零担默认整箱，选「拆箱」时请填写每箱内包装数、内尺寸和内重，并核定朝向和层数。',
  温控箱:
    '尺寸用毫米，重量用克。随车使用须填写适用车温区、随车占位（单层上托）和每箱随车单价，留空不参与随车选箱。',
  报价: '城市组合用英文逗号分隔。加点费从第二点起逐点收取，免费请填 0。冷链车基价和附加费按车计。温控箱按单个目的城市配置，基价和附加费按箱计。',
  车辆: '尺寸用毫米，重量用克。',
  托盘: '尺寸用毫米，重量用克。',
};

function inputMode(key: string) {
  if (key.endsWith('元')) return 'decimal';
  if (/mm$|g$|^(托位|最大层数|每箱内包装数|时效小时)$/.test(key)) return 'numeric';
  return 'text';
}

export function Catalog(props: CatalogProps) {
  const file = useRef<HTMLInputElement>(null);
  const { columns, kind, onSelect } = props;
  const categories = Object.keys(columns);
  return (
    <section className="panel records-panel catalog-panel">
      {!props.locked && (
        <div className="records-tools catalog-import">
          <DownloadLink href={props.templateUrl}>
            <DownloadOutlined aria-hidden />
            下载主数据模板
          </DownloadLink>
          <input
            ref={file}
            hidden
            type="file"
            accept=".xlsx"
            aria-label="选择主数据文件"
            disabled={props.changed}
            onChange={(event) => {
              const selected = event.target.files?.[0];
              event.target.value = '';
              if (selected) props.onImport(selected);
            }}
          />
          <button className="plain" disabled={props.changed} onClick={() => file.current?.click()}>
            <UploadOutlined aria-hidden />
            导入 Excel
          </button>
          <span>同编码整行更新，空白选填项会清空。未列出的记录保留，保存后生效。</span>
        </div>
      )}
      <div role="group" aria-label="切换主数据表" className="catalog-kinds">
        {categories.map((key) => {
          const Icon = categoryIcons[key] ?? DatabaseOutlined;
          return (
            <button key={key} aria-pressed={key === kind} onClick={() => onSelect(key)}>
              <Icon aria-hidden />
              {key}
            </button>
          );
        })}
      </div>
      <select
        className="catalog-select"
        aria-label="主数据类别"
        value={kind}
        onChange={(event) => onSelect(event.target.value)}
      >
        {categories.map((key) => (
          <option key={key}>{key}</option>
        ))}
      </select>
      <CatalogTable key={kind} {...props} />
    </section>
  );
}

function CatalogTable({
  rows,
  kind,
  columns,
  version,
  changed,
  locked,
  onChange,
  onSave,
  onReset,
}: CatalogProps) {
  const keys = columns[kind];
  // Filter and sort against the pre-edit values until the user leaves the row.
  const [editing, setEditing] = useState<{ index: number; row: Row } | null>(null);
  const source = rows.map((row, index) => ({
    index,
    row: editing?.index === index ? editing.row : row,
  }));
  const table = useRecords(
    source,
    Object.fromEntries(keys.map((key) => [key, ({ row }: { row: Row }) => row[key]])),
    ({ row }, query) => keys.some((key) => row[key]?.toLowerCase().includes(query)),
  );
  const added = useRef(false);
  useLayoutEffect(() => {
    if (!added.current) return;
    added.current = false;
    const viewport = table.viewport.current;
    if (viewport) {
      viewport.scrollLeft = 0;
      viewport.querySelector<HTMLInputElement>('tbody tr:last-child input')?.focus();
    }
  }, [rows.length, table.viewport]);
  function add() {
    added.current = true;
    table.clear();
    table.go(Math.floor(rows.length / table.pageSize) + 1);
    onChange([...rows, {}]);
  }
  function jumpToColumn(index: number) {
    const viewport = table.viewport.current;
    const column = viewport?.querySelectorAll('thead th')[index + 1];
    if (!column || !viewport) return;
    if (index === 0) viewport.scrollLeft = 0;
    else column.scrollIntoView({ block: 'nearest', inline: 'center' });
    column.querySelector<HTMLButtonElement>('.tf-sort')?.focus({ preventScroll: true });
  }
  return (
    <>
      <div className="records-tools">
        {table.searchField('搜索主数据', '搜索' + kind + '的所有字段')}
        <span className="catalog-version">
          {locked ? <LockOutlined aria-hidden /> : <DatabaseOutlined aria-hidden />}
          {locked ? '历史快照' : '当前主数据'} V{version}
        </span>
        {keys.length > 6 && (
          <select
            className="catalog-jump"
            aria-label="定位字段"
            value=""
            onChange={(event) => jumpToColumn(Number(event.target.value))}
          >
            <option value="" disabled>
              定位字段
            </option>
            {keys.map((key, index) => (
              <option key={key} value={index}>
                {key}
              </option>
            ))}
          </select>
        )}
        {!locked && (
          <div className="catalog-actions">
            <button className="plain" onClick={add}>
              <PlusOutlined aria-hidden />
              新增一行
            </button>
            <button className="plain" disabled={!changed} onClick={onReset}>
              <UndoOutlined aria-hidden />
              撤销更改
            </button>
            <button className="primary" disabled={!changed} onClick={onSave}>
              <SaveOutlined aria-hidden />
              保存主数据
            </button>
          </div>
        )}
      </div>
      <div className="catalog-help">
        <InfoCircleOutlined aria-hidden />
        <p>
          {locked ? '新建批次可返回当前主数据。' : '初始数据为合成示例，使用前请核实。'}
          {guidance[kind]}
        </p>
      </div>
      <div className="records-scroll" ref={table.viewport}>
        <table aria-label={kind + '主数据'} className="catalog-table">
          <thead>
            <tr>
              <th scope="col" className="catalog-number">
                行
              </th>
              {keys.map((key, i) => (
                <th
                  scope="col"
                  key={key}
                  className={
                    i === 0
                      ? 'catalog-id'
                      : inputMode(key) === 'text'
                        ? undefined
                        : 'catalog-quantity'
                  }
                >
                  {table.header(key, key)}
                </th>
              ))}
              {!locked && (
                <th scope="col" className="catalog-remove">
                  操作
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {table.rows.map(({ index }) => (
              <tr
                key={index}
                onFocus={(event) => {
                  if (!event.currentTarget.contains(event.relatedTarget))
                    setEditing({ index, row: rows[index] });
                }}
                onBlur={(event) => {
                  if (!event.currentTarget.contains(event.relatedTarget)) setEditing(null);
                }}
              >
                <td className="catalog-number">{index + 1}</td>
                {keys.map((key, i) => (
                  <td key={key} className={i === 0 ? 'catalog-id' : undefined}>
                    <input
                      disabled={locked}
                      aria-label={key + ' 第' + (index + 1) + '行'}
                      value={rows[index][key] ?? ''}
                      title={rows[index][key]}
                      inputMode={inputMode(key)}
                      className={
                        ['完整地址', '可承载物料', '城市组合', '客户', '品名'].includes(key)
                          ? 'catalog-long'
                          : undefined
                      }
                      onChange={(event) =>
                        onChange(
                          rows.map((row, j) =>
                            j === index ? { ...row, [key]: event.target.value } : row,
                          ),
                        )
                      }
                    />
                  </td>
                ))}
                {!locked && (
                  <td className="catalog-remove">
                    <button
                      title={'移除第' + (index + 1) + '行'}
                      onClick={() => {
                        setEditing(null);
                        onChange(rows.filter((_, j) => j !== index));
                      }}
                    >
                      <DeleteOutlined aria-hidden />
                      移除
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        {!table.rows.length && (
          <div className="records-empty">
            <DatabaseOutlined aria-hidden />
            {rows.length
              ? '没有符合条件的记录'
              : locked
                ? '此快照暂无记录'
                : '暂无记录，点击「新增一行」开始录入。'}
          </div>
        )}
      </div>
      {table.pager}
    </>
  );
}

export function History({
  history,
  changed,
  onOpen,
}: {
  history: Version[];
  changed: boolean;
  onOpen: (version: Version, readonly: boolean) => void;
}) {
  // Always check the complete, newest-first history before filtering or sorting.
  const seen = new Set<string>();
  const versions = history.map((version) => {
    const readonly = !!version.confirmed || seen.has(version.id);
    seen.add(version.id);
    return {
      ...version,
      readonly,
      status: version.confirmed ? '已确认' : readonly ? '历史草稿' : '草稿',
    };
  });
  const table = useRecords(
    versions,
    {
      name: (v) => v.name,
      day: (v) => v.day,
      period: (v) => v.period,
      revision: (v) => v.revision,
      status: (v) => v.status,
    },
    (v, query) =>
      [v.name, v.day, v.period, v.status, 'V' + v.revision].some((value) =>
        value.toLowerCase().includes(query),
      ),
  );
  if (!history.length)
    return (
      <section className="panel records-panel">
        <div className="records-empty">
          <HistoryOutlined aria-hidden />
          <b>暂无历史版本</b>
          <p>保存草稿或确认批次后，可在这里查看每个版本。</p>
        </div>
      </section>
    );
  return (
    <section className="panel records-panel">
      <div className="records-tools">
        {table.searchField('搜索历史版本', '搜索批次、日期或版本')}
        <span>仅最新未确认草稿可继续编辑</span>
      </div>
      <div className="records-scroll" ref={table.viewport}>
        <table aria-label="批次版本记录" className="history-table">
          <thead>
            <tr>
              <th scope="col">{table.header('name', '批次名称')}</th>
              <th scope="col">{table.header('day', '发货日期')}</th>
              <th scope="col">{table.header('period', '发运时段')}</th>
              <th scope="col">{table.header('revision', '版本')}</th>
              <th scope="col">{table.header('status', '状态')}</th>
              <th scope="col" className="history-action">
                操作
              </th>
            </tr>
          </thead>
          <tbody>
            {table.rows.map((v) => (
              <tr key={v.id + ':' + v.revision}>
                <td>
                  <b>{v.name}</b>
                  <small className="history-summary" aria-hidden>
                    V{v.revision} · {v.status} · {v.day}
                  </small>
                </td>
                <td>{v.day}</td>
                <td>{v.period}</td>
                <td>V{v.revision}</td>
                <td>
                  <span
                    className={
                      'history-state' +
                      (v.confirmed ? ' confirmed' : !v.readonly ? ' editable' : '')
                    }
                  >
                    {v.status}
                  </span>
                </td>
                <td className="history-action">
                  <button
                    className="plain"
                    disabled={changed}
                    onClick={() => onOpen(v, v.readonly)}
                  >
                    {v.readonly ? <EyeOutlined aria-hidden /> : <EditOutlined aria-hidden />}
                    {v.readonly ? '查看快照' : '继续编辑'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!table.rows.length && (
          <div className="records-empty">
            <HistoryOutlined aria-hidden />
            没有符合条件的历史版本
          </div>
        )}
      </div>
      {table.pager}
    </section>
  );
}
