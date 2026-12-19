import type { CostSummary } from '@/services/api';
import { PackingLoader } from '@/shared/components/AsyncState';
import { comparisons, money } from './selectors';

export function CostStrip({
  cost,
  total,
  loading,
}: {
  cost?: CostSummary;
  total: string;
  loading: boolean;
}) {
  return (
    <div className="cost-strip" aria-busy={loading} aria-label="已勾选订单费用">
      <div title="按已勾选订单的当前方案汇总，包含人工调整。">
        当前方案费用：
        <b>{loading ? <PackingLoader className="cost-progress" label="正在汇总" /> : total}</b>
      </div>
      {comparisons(cost).map((m) => (
        <div
          key={m.key}
          className={m.tone}
          title={
            m.reference == null
              ? undefined
              : m.source +
                '合计 ' +
                money(m.reference) +
                '，仅含可比票。点击「费用分析」查看计算口径。'
          }
        >
          {m.label}：<b>{m.text}</b>
        </div>
      ))}
    </div>
  );
}

export function ReferenceTotals({ cost }: { cost: CostSummary }) {
  return (
    <div className="reference-totals">
      {comparisons(cost).map((m) => (
        <div key={m.key} className="dispatch-row">
          <span>
            {m.label}（{m.count} 票可比）
            {m.reference != null && (
              <small>
                {m.source}合计 {money(m.reference)}
              </small>
            )}
          </span>
          <b>{m.text}</b>
        </div>
      ))}
      <small>两项差额分别按可比订单计算，参照不同，不可相加。</small>
    </div>
  );
}
