import { FilterTable } from '@alds/workbench/filter-table';
import { useEffect, useRef, useState, useMemo } from 'react';
import { PackingLoader } from '@/shared/components/AsyncState';
import { request } from '@/services/httpClient';
import { url } from './center';
import {
  fieldLabel,
  masterValue,
  tableNames,
  identifyingFields,
  type MasterTable,
} from './masterChanges';
import { Icon } from './CenterGrid';

type Event = {
  created_at: string;
  actor?: string;
  kind: MasterTable;
  action: 'create' | 'update' | 'delete';
  business_key: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  version: number;
  source: string;
};
type History = { total: number; items: Event[] };
const actions = { create: '新增', update: '修改', delete: '删除' };
const sources: Record<string, string> = {
  disable: '停用',
  enable: '重新启用',
  restore: '历史恢复',
  import: '批量导入',
  order_dimensions: '订单尺寸补录',
};
function actionLabel(e: Event) {
  if (e.source === 'disable' || e.source === 'enable')
    return e.source === 'disable' ? '移出主表' : '恢复到主表';
  if (e.before && e.after && e.before.enabled !== e.after.enabled)
    return e.after.enabled === '0' ? '停用' : '启用';
  return actions[e.action] ?? e.action;
}
const pageSize = 25;

function changedFields({ before, after, kind }: Event) {
  const keyFields = identifyingFields(kind);
  const fields = new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})]);
  return [...fields].filter(
    (k) => !keyFields.includes(k) && JSON.stringify(before?.[k]) !== JSON.stringify(after?.[k]),
  );
}

const timestamp = (e: Event) => new Date(e.created_at).toLocaleString('zh-CN', { hour12: false });

function Change({ event }: { event: Event }) {
  const { before, after, kind } = event;
  return (
    <tr>
      <td>
        <time dateTime={event.created_at}>{timestamp(event)}</time>
        <small>
          {event.actor && event.actor + ' · '}
          {sources[event.source] ?? '在线维护'} · 版本 {event.version}
        </small>
      </td>
      <td>
        {tableNames[kind] ?? kind}
        <small>{event.business_key}</small>
      </td>
      <td className={'mc-log-' + event.action}>{actionLabel(event)}</td>
      <td>
        {changedFields(event).map((k) => (
          <div key={k}>
            {fieldLabel(kind, k)} {before && <del>{masterValue(k, before[k])}</del>}
            {before && after && ' → '}
            {after && <strong>{masterValue(k, after[k])}</strong>}
          </div>
        ))}
      </td>
    </tr>
  );
}

export function OperationHistory({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [result, setResult] = useState<History>();
  const [error, setError] = useState('');
  const [progress, setProgress] = useState('');
  const [attempt, retry] = useState(0);
  const [query, search] = useState('');
  const [table, selectTable] = useState('');
  const [action, selectAction] = useState('');
  const [period, selectPeriod] = useState('');
  const filterKey = JSON.stringify([query, table, action, period]);
  const visible = useMemo(() => {
    const start = new Date();
    start.setHours(0, 0, 0, 0);
    start.setDate(start.getDate() + 1 - Number(period));
    const needle = query.trim().toLowerCase();
    return (
      result?.items.filter(
        (item) =>
          (!table || item.kind === table) &&
          (!action || actionLabel(item) === action) &&
          (!period || Date.parse(item.created_at) >= start.getTime()) &&
          (!needle ||
            [item.business_key, item.actor, item.before?.name, item.after?.name]
              .join(' ')
              .toLowerCase()
              .includes(needle)),
      ) ?? []
    );
  }, [result, query, table, action, period]);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setError('');
    setProgress('');
    async function load() {
      // Fetch one version of the log before client-side filtering and paging.
      const items: Event[] = [];
      let total: number | undefined;
      do {
        const batch = await request<History>(url + '/logs?limit=200&offset=' + items.length, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (
          (total !== undefined && total !== batch.total) ||
          (batch.total && !batch.items.length)
        ) {
          throw new Error('操作日志有更新，请重新打开查看。');
        }
        total = batch.total;
        items.push(...batch.items);
        setProgress('已加载 ' + items.length + ' / ' + total + ' 条');
      } while (items.length < total);
      setResult({ items, total });
    }
    void load().catch((e) => {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : String(e));
    });
    return () => controller.abort();
  }, [attempt]);
  return (
    <dialog ref={dialog} aria-label="操作日志" onCancel={onClose}>
      <div className="mc-head">
        <h1>操作日志</h1>
        <button className="plain" aria-label="关闭" onClick={onClose}>
          <Icon name="close" />
        </button>
      </div>
      {error ? (
        <div role="alert">
          {error}{' '}
          <button className="plain" onClick={() => retry((n) => n + 1)}>
            重新加载
          </button>
        </div>
      ) : !result?.items.length ? (
        <div className="mc-empty">
          {result ? (
            '暂无操作记录'
          ) : (
            <>
              <PackingLoader label="正在加载操作日志…" />
              <p role="status">{progress}</p>
              <button className="plain" onClick={onClose}>
                取消加载并关闭
              </button>
            </>
          )}
        </div>
      ) : (
        <>
          <div className="mc-filter mc-log-filter">
            <label>
              <input
                type="search"
                aria-label="搜索操作日志"
                placeholder="搜索物料、供应商、箱型或人员"
                value={query}
                onChange={(e) => search(e.target.value)}
              />
            </label>
            <select
              aria-label="日志主数据表"
              value={table}
              onChange={(e) => selectTable(e.target.value)}
            >
              <option value="">全部主数据</option>
              {Object.entries(tableNames).map(([key, value]) => (
                <option key={key} value={key}>
                  {value}
                </option>
              ))}
            </select>
            <select
              aria-label="日志操作类型"
              value={action}
              onChange={(e) => selectAction(e.target.value)}
            >
              <option value="">全部操作</option>
              {[...new Set(result.items.map(actionLabel))].map((value) => (
                <option key={value}>{value}</option>
              ))}
            </select>
            <select
              aria-label="日志时间范围"
              value={period}
              onChange={(e) => selectPeriod(e.target.value)}
            >
              <option value="">全部时间</option>
              <option value="1">今天</option>
              <option value="7">近 7 天</option>
              <option value="30">近 30 天</option>
              <option value="90">近 90 天</option>
            </select>
            <button
              className="plain"
              onClick={() => {
                search('');
                selectTable('');
                selectAction('');
                selectPeriod('');
              }}
            >
              清除查询
            </button>
            <span>默认按时间倒序</span>
          </div>
          <FilterTable
            key={filterKey}
            className="mc-history"
            pageSize={pageSize}
            rows={visible}
            columns={[
              { key: 'created_at', label: '操作时间', read: timestamp },
              {
                key: 'business_key',
                label: '主数据 / 标识',
                read: (e) => [e.business_key, tableNames[e.kind] ?? e.kind],
              },
              { key: 'action', label: '操作', read: actionLabel },
              {
                key: 'details',
                label: '变更内容',
                read: (e) => changedFields(e).map((k) => fieldLabel(e.kind, k)),
              },
            ]}
          >
            {(event, index) => <Change event={event} key={index} />}
          </FilterTable>
        </>
      )}
    </dialog>
  );
}
