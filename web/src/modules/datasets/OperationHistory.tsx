import { Pagination } from 'antd';
import { useEffect, useRef, useState } from 'react';
import { PackingLoader } from '@/shared/components/AsyncState';
import { useHeaderFilters } from '@/shared/components/TableFilters';
import { request } from '@/services/httpClient';
import { columns, keys, tabs, url, type Row, type Tab } from './center';
import { Icon } from './CenterGrid';

type Event = {
  created_at: string;
  kind: Tab;
  action: 'create' | 'update' | 'delete';
  business_key: string;
  before: Row | null;
  after: Row | null;
  version: number;
  source: string;
};
type History = { total: number; items: Event[] };
const actions = { create: '新增', update: '修改', delete: '删除' };
const sources: Record<string, string> = { import: '批量导入', order_dimensions: '订单尺寸补录' };
const pageSize = 25;

function changedFields({ before, after, kind }: Event) {
  const keyFields = kind === 'zones' ? ['zone_id'] : keys[kind];
  const fields = new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})]);
  return [...fields].filter((k) => !keyFields?.includes(k) && before?.[k] !== after?.[k]);
}

const timestamp = (e: Event) => new Date(e.created_at).toLocaleString('zh-CN', { hour12: false });

function Change({ event }: { event: Event }) {
  const { before, after, kind } = event;
  return (
    <tr>
      <td>
        <time dateTime={event.created_at}>{timestamp(event)}</time>
        <small>
          {sources[event.source] ?? '在线维护'} · 版本 {event.version}
        </small>
      </td>
      <td>
        {tabs[kind] ?? kind}
        <small>{event.business_key}</small>
      </td>
      <td>{actions[event.action] ?? event.action}</td>
      <td>
        {changedFields(event).map((k) => (
          <div key={k}>
            {columns[kind]?.[k] ?? k} {before && <del>{before[k] || '空'}</del>}
            {before && after && ' → '}
            {after && <strong>{after[k] || '空'}</strong>}
          </div>
        ))}
      </td>
    </tr>
  );
}

export function OperationHistory({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<History>();
  const [error, setError] = useState('');
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setError('');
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
      } while (items.length < total);
      setResult({ items, total });
    }
    void load().catch((e) => {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : String(e));
    });
    return () => controller.abort();
  }, []);
  const table = useHeaderFilters(
    result?.items ?? [],
    {
      created_at: timestamp,
      business_key: (e) => [e.business_key, tabs[e.kind] ?? e.kind],
      action: (e) => actions[e.action] ?? e.action,
      details: (e) => changedFields(e).map((k) => columns[e.kind]?.[k] ?? k),
    },
    () => setPage(1),
  );
  return (
    <dialog ref={dialog} aria-label="操作日志" onCancel={onClose}>
      <div className="mc-head">
        <h1>操作日志</h1>
        <button className="plain" aria-label="关闭" onClick={onClose}>
          <Icon name="close" />
        </button>
      </div>
      {error ? (
        <div role="alert">{error}</div>
      ) : !result?.items.length ? (
        <div className="mc-empty">
          {result ? '暂无操作记录' : <PackingLoader label="正在加载操作日志…" />}
        </div>
      ) : (
        <>
          <div className="mc-scroll">
            <table className="mc-history">
              <thead>
                <tr>
                  <th>{table.header('created_at', '操作时间')}</th>
                  <th>{table.header('business_key', '主数据及业务键')}</th>
                  <th>{table.header('action', '操作')}</th>
                  <th>{table.header('details', '变更内容')}</th>
                </tr>
              </thead>
              <tbody>
                {!table.rows.length && (
                  <tr>
                    <td colSpan={4} className="mc-empty">
                      没有符合条件的记录
                    </td>
                  </tr>
                )}
                {table.rows.slice((page - 1) * pageSize, page * pageSize).map((event, index) => (
                  <Change event={event} key={index} />
                ))}
              </tbody>
            </table>
          </div>
          <div className="mc-pager">
            <span>
              共 {table.rows.length} 条记录
              {table.active && (
                <button className="plain tf-clear" onClick={table.reset}>
                  清除列筛选和排序
                </button>
              )}
            </span>
            <Pagination
              size="small"
              current={page}
              pageSize={pageSize}
              total={table.rows.length}
              hideOnSinglePage
              showSizeChanger={false}
              onChange={setPage}
            />
          </div>
        </>
      )}
    </dialog>
  );
}
