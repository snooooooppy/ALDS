import { DownloadOutlined } from '@ant-design/icons';
import { Button, Drawer } from 'antd';
import { useState, useRef } from 'react';
import { Link } from 'react-router-dom';
import { ORDER_COLUMNS, orderParts } from '@/config/orderColumns';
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
  onDimensions: (sap?: string, index?: number) => void;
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
  const trigger = useRef<HTMLButtonElement>(null);
  const restoreTrigger = useRef(true);
  const [reason, setReason] = useState('');
  const activeTicket = useRef<Ticket | undefined>(undefined);
  const [limit, setLimit] = useState(30);
  const { total, checking, failure, retry, affected, eligible, invalid, deferred, issues } = review;
  const matches = reason
    ? affected.filter((t) => [...t.problems.values()].some((g) => reasonLabel(g[0]) === reason))
    : affected;
  const counts = open ? reasonCounts(affected) : [];
  const warnings = affected.filter((t) => t.status === 'warning').length;
  const summary = [
    invalid.length && '需修正 ' + invalid.length + ' 票',
    deferred.length && '暂缓 ' + deferred.length + ' 票',
    warnings && '提醒 ' + warnings + ' 票',
  ]
    .filter(Boolean)
    .join('，');
  const targets = new Map<keyof typeof masters, (typeof issues)[number]>();
  for (const ticket of open && maintain ? matches : []) {
    for (const [issue] of ticket.problems.values()) {
      if (issue.master && (!reason || reasonLabel(issue) === reason) && !targets.has(issue.master))
        targets.set(issue.master, issue);
    }
  }
  function maintainFrom(master: keyof typeof masters) {
    const ticket = activeTicket.current;
    const context =
      ticket && matches.includes(ticket)
        ? [...ticket.problems.values()].find(
            ([issue]) => issue.master === master && (!reason || reasonLabel(issue) === reason),
          )?.[0]
        : undefined;
    const target = context ?? targets.get(master);
    if (target) onMaintenance(target.index, target.key);
  }
  function leave() {
    restoreTrigger.current = false;
    setOpen(false);
  }
  const checklist = download && (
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
          <DownloadOutlined aria-hidden /> 下载待维护清单
        </>
      )}
    </button>
  );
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
            {warnings > 0 && <>（其中{category('warning', warnings)}）</>}
          </div>
        )}
        {affected.length > 0 && (
          <button
            className="plain"
            ref={trigger}
            disabled={busy}
            onClick={() => {
              activeTicket.current = undefined;
              restoreTrigger.current = true;
              setOpen(true);
              setLimit(30);
              setReason('');
            }}
          >
            查看问题清单
          </button>
        )}
        {dimensionLabel && (
          <button type="button" className="plain" disabled={busy} onClick={() => onDimensions()}>
            {dimensionLabel}
          </button>
        )}
        {checklist}
      </div>
      <Drawer
        open={open}
        destroyOnHidden
        onClose={() => setOpen(false)}
        afterOpenChange={(visible) => {
          if (!visible && restoreTrigger.current) trigger.current?.focus();
        }}
        title={summary + '，共 ' + issues.length + ' 处问题'}
        size={540}
        rootClassName="order-problems"
        className="issue-drawer"
        focusable={{ focusTriggerAfterClose: false }}
        footer={
          <div className="problem-footer">
            {maintain &&
              [...targets.keys()].map((master) => (
                <Link
                  key={master}
                  to={'/master-data#' + master}
                  state={{ from: '/order-verification' }}
                  onClick={() => maintainFrom(master)}
                >
                  维护{masters[master]} ↗
                </Link>
              ))}
            <Button type="primary" onClick={() => setOpen(false)}>
              返回核对
            </Button>
          </div>
        }
      >
        <div className="problem-body">
          <p>点击行号返回原单，修改后重新核对整票。</p>
          <div className="problem-tools">
            <select
              aria-label="按原因筛选"
              className="compact-select"
              value={reason}
              onChange={(e) => {
                setReason(e.target.value);
                setLimit(30);
              }}
            >
              <option value="">全部原因</option>
              {counts.map(([label, n]) => (
                <option key={label} value={label}>
                  {label}（{n} 票）
                </option>
              ))}
            </select>
            {checklist}
          </div>
          {counts.reduce((sum, [, n]) => sum + n, 0) > affected.length && (
            <p>同一票可能涉及多个原因。</p>
          )}
          {matches.slice(0, limit).map((ticket, i) => {
            const groups = [...ticket.problems.entries()].filter(
              ([, group]) => !reason || reasonLabel(group[0]) === reason,
            );
            const lines = new Set(groups.flatMap(([, group]) => group.map((issue) => issue.index)));
            return (
              <details
                key={ticket.id}
                open={matches.length <= 3 || i === 0}
                onFocusCapture={() => {
                  activeTicket.current = ticket;
                }}
                onPointerDown={() => {
                  activeTicket.current = ticket;
                }}
              >
                <summary>
                  <strong>
                    {orderParts(rows[ticket.rows[0]])
                      .map((x) => x || '未填写')
                      .join(' · ')}
                  </strong>
                  <span className={'review-' + ticket.status}>{statuses[ticket.status]}</span>
                  <span>{lines.size} 行有问题</span>
                </summary>
                {groups.map(([code, group]) => {
                  const { message, key, severity, master } = group[0];
                  const materials =
                    master === 'pv' && group.length > 1
                      ? new Set(group.map(({ index }) => rows[index].drug_sap.trim())).size
                      : 0;
                  const label = labels[key] ?? ORDER_COLUMNS.find((c) => c.key === key)?.label;
                  return (
                    <section key={code}>
                      <b className={'review-' + severity}>
                        {materials ? '缺少 ' + materials + ' 个物料的包装尺寸' : message}
                      </b>
                      {group.map((item) => {
                        const row = rows[item.index];
                        const line = sourceRows?.[item.index] ?? item.index + 1;
                        return (
                          <div className="problem-line" key={item.index}>
                            <button
                              type="button"
                              className="plain issue-target"
                              onClick={() => {
                                leave();
                                jump(item.index, key);
                              }}
                            >
                              第 {line} 行「{label}」
                            </button>
                            <span title={item.message}>
                              {row[key] || '空白'}
                              {key === 'drug_sap' && row.drug_name ? ' · ' + row.drug_name : ''}
                            </span>
                            {item.master === 'pv' && (
                              <button
                                type="button"
                                className="plain"
                                disabled={busy}
                                onClick={() => {
                                  leave();
                                  onDimensions(row.drug_sap.trim(), item.index);
                                }}
                              >
                                {dirty ? '保存订单并补录尺寸' : '补录尺寸'}
                              </button>
                            )}
                          </div>
                        );
                      })}
                    </section>
                  );
                })}
              </details>
            );
          })}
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
