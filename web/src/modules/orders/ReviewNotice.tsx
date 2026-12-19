import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ORDER_COLUMNS, orderKey } from '@/config/orderColumns';
import { labels, type Draft, type Key } from './review';
import type { Issue } from './useOrderReview';
const masters = { pv: '产品包装尺寸', quotes: '供应商报价', geo: '箱型规格', zones: '运输温区' };
export function ReviewNotice({
  issues,
  rows,
  jump,
  busy,
  checking,
  failure,
  retry,
  missing,
  download,
  dimensionLabel,
  onDimensions,
}: {
  issues: Issue[];
  rows: Draft[];
  jump: (index: number, key: Key) => void;
  busy: boolean;
  checking: boolean;
  failure?: string;
  retry: () => void;
  missing: string[];
  download?: () => void;
  dimensionLabel?: string;
  onDimensions: () => void;
}) {
  const [limit, setLimit] = useState(1);
  const count = new Set(issues.map((i) => orderKey(rows[i.index]))).size;
  return (
    <div
      className={'review-notice' + (issues.length || failure || missing.length ? ' warn' : '')}
      aria-live="polite"
    >
      <div>
        {missing.length > 0 && <Link to="/master-data">请先维护{missing.join('、')}</Link>}
        {failure && (
          <>
            <span>订单核对失败，{failure}</span>
            <button className="plain" onClick={retry}>
              重新校验
            </button>
          </>
        )}
        {issues.length > 0 && (
          <>
            <b>
              {count} 票订单 · {issues.length} 项待处理
            </b>
            {issues.length > 1 && (
              <button className="plain" onClick={() => setLimit(limit === 1 ? 20 : 1)}>
                {limit === 1 ? '展开问题' : '收起问题'}
              </button>
            )}
          </>
        )}
        {dimensionLabel && (
          <button type="button" className="plain" disabled={busy} onClick={onDimensions}>
            {dimensionLabel}
          </button>
        )}
        {download && (
          <button
            className="plain"
            title="导出全部订单的收货信息和主数据匹配问题，包含尚未保存的编辑"
            disabled={busy}
            onClick={download}
          >
            下载待维护清单
          </button>
        )}
        {checking
          ? '正在核对收货信息和主数据…'
          : !failure && !issues.length && !missing.length
            ? '订单字段与主数据校验通过'
            : null}
      </div>
      {issues.slice(0, limit).map(({ index, key, message, master }, i) => {
        const row = rows[index];
        const label = labels[key] ?? ORDER_COLUMNS.find((c) => c.key === key)!.label;
        return (
          <div key={i}>
            <button className="plain issue-target" disabled={busy} onClick={() => jump(index, key)}>
              {row.plan_id || '无方案编号'} · {row.center_id || '无中心编号'} ·{' '}
              {row.center_sap || '无中心 SAP'} · 第 {index + 1} 行「{label}」
            </button>
            <span>{message}</span>
            {master && <Link to={'/master-data#' + master}>维护{masters[master]} ↗</Link>}
          </div>
        );
      })}
      {limit > 1 && issues.length > limit && (
        <button className="plain" onClick={() => setLimit(limit + 20)}>
          再显示 20 项
        </button>
      )}
    </div>
  );
}
