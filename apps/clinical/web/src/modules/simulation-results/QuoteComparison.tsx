import type { CostSummary } from '@/services/api';
import { PackingLoader } from '@/shared/components/AsyncState';
import { comparisons, money } from './selectors';

export type AnalysisScope = 'all' | 'comparable' | 'unavailable';

export function CostStrip({
  cost,
  total,
  loading,
  selected,
  boxes,
  preview,
  failure,
  analyze,
  retry,
}: {
  cost?: CostSummary;
  total: string;
  loading: boolean;
  selected: number;
  boxes?: number;
  preview: boolean;
  failure: boolean;
  analyze: (scope: AnalysisScope) => void;
  retry: () => void;
}) {
  const [pool] = comparisons(cost);
  const ready = !loading && !failure;
  const comparable = pool.count ?? 0;
  return (
    <div className="cost-strip" aria-busy={loading} aria-label="已勾选订单费用">
      <div>
        当前方案费用{preview && <em>预览</em>}
        <b>
          {loading ? (
            <PackingLoader className="cost-progress" label="正在汇总" />
          ) : failure ? (
            '读取失败'
          ) : (
            total
          )}
        </b>
        {ready && (
          <small>
            已选 {selected} 票，共 {boxes ?? '—'} 箱
          </small>
        )}
        {failure && (
          <button className="plain" onClick={retry}>
            重试汇总
          </button>
        )}
      </div>
      <div
        className={ready ? pool.tone : 'no-quote'}
        title="本轮其他参选供应商最低有效整票合同价减去执行费，仅统计有备选报价的票。"
      >
        本轮竞价节省{preview && <em>预览</em>}
        <b>{!ready ? '—' : selected ? pool.text : '未选择发运订单'}</b>
        {ready && selected > 0 && (
          <small>
            {pool.tone === 'above' && '高于备选价 · '}
            <button className="plain" onClick={() => analyze('comparable')}>
              {comparable} 票可比
            </button>
            {' · '}
            <button className="plain" onClick={() => analyze('unavailable')}>
              {selected - comparable} 票不可比
            </button>
          </small>
        )}
      </div>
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
      <small>仅统计有有效备选报价的已勾选订单。</small>
    </div>
  );
}
