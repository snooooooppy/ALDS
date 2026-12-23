import { ResizableTable, ResizeHeader } from '@alds/workbench/resizable-table';
import { memo, useMemo, useState } from 'react';
import { ExclamationCircleFilled } from '@ant-design/icons';
import { Link } from 'react-router-dom';
import { useHeaderFilters } from '@alds/workbench/table';
import type { SimulationResponse } from '@/services/api';
import '@/shared/components/notice.css';

type Props = {
  pending: SimulationResponse['pending_orders'];
  count: number;
  included: number;
  hidden?: boolean;
  onClose?: () => void;
};

export const PendingOrders = memo(function PendingOrders({
  pending,
  count,
  included,
  hidden,
  onClose,
}: Props) {
  const [open, setOpen] = useState(false);
  const rows = useMemo(() => (open && pending ? Object.entries(pending) : []), [pending, open]);
  const table = useHeaderFilters(rows, {
    order: ([id]) => id,
    issue: ([, issues]) => issues,
  });
  if (!count || hidden) return null;

  return (
    <div className="notice notice--warn pending-notice">
      <div className="pending-summary">
        <strong>
          <ExclamationCircleFilled aria-hidden />共 {included + count} 票，本次模拟纳入 {included}{' '}
          票，{count} 票待维护
        </strong>
        <p>
          待维护订单整票暂缓，不计入运费和预约单。确认发运后，模拟结果的“异常内容”仍保留本批待维护记录。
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

      <Link to="/master-data">维护主数据</Link>
      <span>
        <Link to="/order-verification">返回核对收货信息或补录尺寸</Link>（可下载待维护清单）
      </span>
      <details onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary>查看待维护订单及原因</summary>
        {open && table.filtered && (
          <button type="button" className="plain" onClick={table.clearFilters}>
            清空待维护筛选
          </button>
        )}
        {open && (
          <div className="tblwrap pending-orders">
            <ResizableTable>
              <thead>
                <tr>
                  <ResizeHeader>{table.header('order', '订单号')}</ResizeHeader>
                  <ResizeHeader>{table.header('issue', '待维护原因')}</ResizeHeader>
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
