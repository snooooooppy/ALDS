import { Link } from 'react-router-dom';
import { useHeaderFilters } from '@/shared/components/TableFilters';
import type { SimulationResponse } from '@/services/api';

export function PendingOrders({ simulation }: { simulation: SimulationResponse }) {
  const pending = Object.entries(simulation.pending_orders ?? {});
  const table = useHeaderFilters(pending, {
    order: ([id]) => id,
    issue: ([, issues]) => issues,
  });
  if (!pending.length) return null;
  const included = simulation.orders.length;

  return (
    <div className="notice notice--warn">
      <strong>
        共 {included + pending.length} 票，本次模拟纳入 {included} 票，{pending.length} 票待维护
      </strong>
      <p>
        待维护订单整票暂缓，不计入运费和预约单。确认发运后，模拟结果的“异常内容”仍保留本批待维护记录。
      </p>
      <Link to="/master-data">维护主数据</Link> ·{' '}
      <Link to="/order-verification">返回核对补录尺寸</Link>（可下载待维护清单）
      <details>
        <summary>查看待维护订单及原因</summary>
        {table.filtered && (
          <button type="button" className="plain" onClick={table.clearFilters}>
            清空待维护筛选
          </button>
        )}
        <div className="tblwrap pending-orders">
          <table>
            <thead>
              <tr>
                <th>{table.header('order', '订单号')}</th>
                <th>{table.header('issue', '待维护原因')}</th>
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
          </table>
        </div>
      </details>
    </div>
  );
}
