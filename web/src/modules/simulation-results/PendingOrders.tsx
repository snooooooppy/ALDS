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
      <p>待维护订单整票暂缓，费用汇总和预约单仅包含本次纳入的订单。补齐后请重新模拟。</p>
      <Link to="/master-data">维护主数据</Link> · <Link to="/data-preparation">核对订单</Link>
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
