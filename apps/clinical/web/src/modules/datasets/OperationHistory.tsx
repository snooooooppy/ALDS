import { FilterTable } from '@alds/workbench/filter-table';
import { useEffect, useRef, useState } from 'react';
import { PackingLoader } from '@/shared/components/AsyncState';
import { request } from '@/services/httpClient';
import { columns, keys, tabs, url, type Row, type Tab } from './center';
import { Icon } from './CenterGrid';

type Event = {
  created_at: string;
  actor?: string;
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
const sources: Record<string, string> = {
  disable: '停用',
  enable: '重新启用',
  restore: '历史恢复',
  import: '批量导入',
  order_dimensions: '订单尺寸补录',
};
const pageSize = 25;

function changedFields({ before, after, kind }: Event) {
  const keyFields = kind === 'zones' ? ['zone_id'] : (keys[kind] ?? []);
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
          {event.actor && event.actor + ' · '}
          {sources[event.source] ?? '在线维护'} · 版本 {event.version}
        </small>
      </td>
      <td>
        {tabs[kind] ?? (String(kind) === 'settings' ? '测算设置' : '装箱限制')}
        <small>{event.business_key}</small>
      </td>
      <td>
        {['disable', 'enable'].includes(event.source)
          ? sources[event.source]
          : (actions[event.action] ?? event.action)}
      </td>
      <td>
        {changedFields(event).map((k) => (
          <div key={k}>
            {columns[kind]?.[k] ?? k}{' '}
            {before && (
              <del>
                {typeof before[k] === 'object' ? JSON.stringify(before[k]) : before[k] || '空'}
              </del>
            )}
            {before && after && ' → '}
            {after && (
              <strong>
                {typeof after[k] === 'object' ? JSON.stringify(after[k]) : after[k] || '空'}
              </strong>
            )}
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
        <FilterTable
          className="mc-history"
          pageSize={pageSize}
          rows={result.items}
          columns={[
            { key: 'created_at', label: '操作时间', read: timestamp },
            {
              key: 'business_key',
              label: '主数据及业务键',
              read: (e) => [e.business_key, tabs[e.kind] ?? e.kind],
            },
            { key: 'action', label: '操作', read: (e) => actions[e.action] ?? e.action },
            {
              key: 'details',
              label: '变更内容',
              read: (e) => changedFields(e).map((k) => columns[e.kind]?.[k] ?? k),
            },
          ]}
        >
          {(event, index) => <Change event={event} key={index} />}
        </FilterTable>
      )}
    </dialog>
  );
}
