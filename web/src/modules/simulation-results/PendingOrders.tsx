import { Link } from 'react-router-dom';
import type { SimulationResponse } from '@/services/api';

export function PendingOrders({ simulation }: { simulation: SimulationResponse }) {
  const pending = Object.entries(simulation.pending_orders ?? {});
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
      <Link to="/order-verification">核对订单并下载待维护清单</Link>
      <details>
        <summary>查看待维护订单及原因</summary>
        {pending.map(([id, issues]) => (
          <div key={id}>
            <strong>{id}</strong>
            <ul>
              {issues.map((issue) => (
                <li key={issue}>{issue}</li>
              ))}
            </ul>
          </div>
        ))}
      </details>
    </div>
  );
}
