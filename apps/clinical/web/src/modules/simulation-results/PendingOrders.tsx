import { ResizableTable, ResizeHeader } from '@alds/workbench/resizable-table';
import { memo, useMemo, useState } from 'react';
import { ExclamationCircleFilled } from '@ant-design/icons';
import { useHeaderFilters } from '@alds/workbench/table';
import { canShip } from './selectors';
import type { OrderResult, SimulationResponse } from '@/services/api';
import '@/shared/components/notice.css';

type Props = {
  pending: SimulationResponse['pending_orders'];
  count: number;
  archivedRemaining?: OrderResult[];
  hidden?: boolean;
  onClose?: () => void;
};

export const PendingOrders = memo(function PendingOrders({
  pending,
  count,
  archivedRemaining,
  hidden,
  onClose,
}: Props) {
  const [open, setOpen] = useState(false);
  const rows = useMemo(() => {
    if (!open) return [];
    const items: [string, string[]][] = Object.entries(pending ?? {});
    for (const order of archivedRemaining ?? []) {
      items.push([order.order_id, [canShip(order) ? '主动未选' : '复核未通过']]);
    }
    return items;
  }, [pending, archivedRemaining, open]);
  const remaining = count + (archivedRemaining?.length ?? 0);
  const breakdown = useMemo(() => {
    if (!archivedRemaining) return '';
    const excluded = archivedRemaining.filter(canShip).length;
    const failed = archivedRemaining.length - excluded;
    return [
      excluded && excluded + ' 票主动未选',
      failed && failed + ' 票复核未通过',
      count && count + ' 票暂缓',
    ]
      .filter(Boolean)
      .join('、');
  }, [archivedRemaining, count]);
  const table = useHeaderFilters(rows, {
    order: ([id]) => id,
    issue: ([, issues]) => issues,
  });
  if (!remaining || hidden) return null;

  return (
    <div className="notice notice--warn pending-notice">
      <div className="pending-summary">
        <strong>
          <ExclamationCircleFilled aria-hidden />
          {archivedRemaining ? remaining + ' 票未发运' : count + ' 票待维护，整票暂缓'}
        </strong>
        <p>
          {archivedRemaining
            ? breakdown + '。可下载剩余订单，重新上传后另建任务。'
            : '不计入本次运费和预约单。确认后可下载剩余订单，补齐后重新上传。'}
        </p>
      </div>
      {onClose && (
        <button
          type="button"
          className="notice-close"
          aria-label="关闭待维护提示"
          onClick={() => {
            setOpen(false);
            onClose();
          }}
        >
          ×
        </button>
      )}

      <details onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary>{archivedRemaining ? '查看未发运原因' : '查看待维护订单及原因'}</summary>
        {open && table.filtered && (
          <button type="button" className="plain" onClick={table.clearFilters}>
            清空原因筛选
          </button>
        )}
        {open && (
          <div className="tblwrap pending-orders">
            <ResizableTable>
              <thead>
                <tr>
                  <ResizeHeader>{table.header('order', '订单号')}</ResizeHeader>
                  <ResizeHeader>
                    {table.header('issue', archivedRemaining ? '未发运原因' : '待维护原因')}
                  </ResizeHeader>
                </tr>
              </thead>
              <tbody>
                {table.rows.map(([id, issues]) => (
                  <tr key={id}>
                    <td>{id}</td>
                    <td>
                      {issues.map((issue) => (
                        <div key={issue}>{issue}</div>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </ResizableTable>
          </div>
        )}
      </details>
    </div>
  );
});
