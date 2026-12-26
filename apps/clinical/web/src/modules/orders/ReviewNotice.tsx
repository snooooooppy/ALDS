import { DownloadOutlined } from '@ant-design/icons';
import { Drawer } from 'antd';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import { PackingLoader } from '@/shared/components/AsyncState';
import { labels, type Draft, type Key } from './review';
import { reasonCounts, reasonLabel, statuses, type Ticket, type Review } from './reviewIssues';

const masters = { pv: '产品包装尺寸', quotes: '供应商报价', geo: '箱型规格', zones: '运输温区' };
type Props = {
  review: Review & { checking: boolean; failure?: string; retry: () => void };
  rows: Draft[];
  sourceRows?: number[];
  jump: (index: number, key: Key) => void;
  busy: boolean;
  missing: string[];
  download?: () => void;
  downloading: boolean;
  dimensionLabel?: string;
  dirty?: boolean;
  badConfig?: boolean;
  onDimensions: (sap?: string) => void;
  maintain: boolean;
  onMaintenance: (index: number, key: Key) => void;
  filter?: Ticket['status'];
  select: (status?: Ticket['status']) => void;
};

export function ReviewNotice({
  review,
  rows,
  sourceRows,
  jump,
  busy,
  missing,
  download,
  downloading,
  dimensionLabel,
  dirty,
  badConfig,
  onDimensions,
  maintain,
  onMaintenance,
  filter,
  select,
}: Props) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState('');
  const [limit, setLimit] = useState(30);
  const { total, checking, failure, retry, affected, eligible, invalid, deferred, issues } = review;
  const matches = reason
    ? affected.filter((t) => [...t.problems.values()].some((g) => reasonLabel(g[0]) === reason))
    : affected;
  const category = (status: Ticket['status'], count: number) => (
    <button
      className={'plain review-' + status}
      type="button"
      disabled={busy || (!count && filter !== status)}
      aria-pressed={filter === status}
      onClick={() => select(filter === status ? undefined : status)}
    >
      {count} 票{statuses[status]}
    </button>
  );
  return (
    <div className="review-notice">
      <div className="review-summary" aria-live="polite">
        {missing.length > 0 ? (
          maintain ? (
            <Link to="/master-data" state={{ from: '/order-verification' }}>
              请先维护{missing.join('、')}
            </Link>
          ) : (
            <span>请联系维护员补齐{missing.join('、')}</span>
          )
        ) : badConfig ? (
          <span>发运配置待更新，暂时无法核对</span>
        ) : failure ? (
          <>
            <span role="alert">订单核对失败，{failure}</span>
            <button className="plain" disabled={busy} onClick={retry}>
              重新校验
            </button>
          </>
        ) : checking ? (
          <PackingLoader label="正在核对收货信息和主数据…" />
        ) : (
          <div className="ticket-breakdown">
            共 {total} 票，{category('ready', eligible.length)}
            {invalid.length > 0 && <>，{category('invalid', invalid.length)}</>}
            {deferred.length > 0 && <>，{category('deferred', deferred.length)}</>}
            {affected.some((t) => t.status === 'warning') && (
              <>，{category('warning', affected.filter((t) => t.status === 'warning').length)}</>
            )}
          </div>
        )}
        {affected.length > 0 && (
          <button
            className="plain"
            disabled={busy}
            onClick={() => {
              setOpen(true);
              setLimit(30);
              setReason('');
            }}
          >
            查看问题
          </button>
        )}
        {dimensionLabel && (
          <button type="button" className="plain" disabled={busy} onClick={() => onDimensions()}>
            {dimensionLabel}
          </button>
        )}
        {download && (
          <button
            className="plain order-action"
            title="下载全部订单的待维护信息，包括尚未保存的修改"
            disabled={busy || downloading}
            aria-busy={downloading}
            onClick={download}
          >
            {downloading ? (
              <PackingLoader label="正在生成清单…" />
            ) : (
              <>
                <DownloadOutlined aria-hidden />
                下载待维护清单
              </>
            )}
          </button>
        )}
      </div>
      <Drawer
        open={open}
        onClose={() => setOpen(false)}
        title={
          '核对问题 · ' +
          affected.length +
          ' 票 / ' +
          new Set(issues.map((i) => i.index)).size +
          ' 行 / ' +
          issues.length +
          ' 项'
        }
        size={520}
        focusable={{ focusTriggerAfterClose: false }}
      >
        <div className="issue-drawer">
          <label>
            按原因筛选{' '}
            <select
              className="compact-select"
              value={reason}
              onChange={(e) => {
                setReason(e.target.value);
                setLimit(30);
              }}
            >
              <option value="">全部问题（{affected.length} 票）</option>
              {reasonCounts(affected).map(([label, n]) => (
                <option key={label} value={label}>
                  {label}（{n} 票）
                </option>
              ))}
            </select>
          </label>
          <p>各原因涉及的订单可能重叠。点击行号定位原单。</p>
          {matches.slice(0, limit).map((ticket, i) => (
            <details key={ticket.id} open={matches.length <= 3 || i === 0}>
              <summary>
                <b className={'review-' + ticket.status}>{statuses[ticket.status]}</b>
                {ticket.id
                  .split('|')
                  .map((x) => x || '未填写')
                  .join(' · ')}
                （{ticket.rows.length} 行）
              </summary>
              {[...ticket.problems.entries()].map(([code, group]) => {
                const { message, key, master, index } = group[0];
                const label = labels[key] ?? ORDER_COLUMNS.find((c) => c.key === key)?.label;
                return (
                  <section key={code}>
                    <b>{message}</b>
                    {group.map((item) => {
                      const row = rows[item.index];
                      return (
                        <div key={item.index}>
                          <button
                            type="button"
                            className="plain issue-target"
                            onClick={() => {
                              setOpen(false);
                              jump(item.index, key);
                            }}
                          >
                            第 {sourceRows?.[item.index] ?? item.index + 1} 行「{label}」
                          </button>
                          <span>
                            {row[key] || '空白'}
                            {key !== 'drug_sap' && row.drug_sap ? ' · ' + row.drug_sap : ''} ·{' '}
                            {row.drug_name}
                          </span>
                        </div>
                      );
                    })}
                    {master === 'pv' && (
                      <button
                        className="plain"
                        onClick={() => {
                          setOpen(false);
                          onDimensions(rows[index].drug_sap.trim());
                        }}
                      >
                        {dirty ? '保存订单并补录尺寸' : '补录尺寸'}
                      </button>
                    )}
                    {master && maintain && (
                      <Link
                        to={'/master-data#' + master}
                        state={{ from: '/order-verification' }}
                        onClick={() => onMaintenance(index, key)}
                      >
                        维护{masters[master]} ↗
                      </Link>
                    )}
                  </section>
                );
              })}
            </details>
          ))}
          {matches.length > limit && (
            <button className="plain" onClick={() => setLimit(limit + 30)}>
              再显示 30 票
            </button>
          )}
        </div>
      </Drawer>
    </div>
  );
}
