import { useEffect, useState } from 'react';
import { durationLimit, isInterval, type RuleDraft } from '@/modules/orders/packingRules';
import { checkImpact, impactText, type ImpactSource, type Summary } from './impact';
type Rows = NonNullable<RuleDraft['durationRules']>;
export function ImpactPreview({ rows, source }: { rows: Rows; source: ImpactSource }) {
  const [state, setState] = useState<{
    rows: Rows;
    source: ImpactSource;
    summary?: Summary;
    error?: string;
  }>();
  const ready =
    rows.length > 0 &&
    rows.every(
      (r) =>
        r?.boxes?.length &&
        Number(r.hours) > 0 &&
        (!isInterval(r.operator) || Number(r.upper) > Number(r.hours)),
    );
  useEffect(() => {
    if (!ready) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      void checkImpact(
        source,
        durationLimit({ durationEnabled: true, durationRules: rows }),
        controller.signal,
      )
        .then((summary) => {
          if (!controller.signal.aborted) setState({ rows, source, summary });
        })
        .catch((e: unknown) => {
          if (!controller.signal.aborted)
            setState({ rows, source, error: e instanceof Error ? e.message : '预览失败' });
        });
    }, 350);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [ready, rows, source]);
  const latest = state?.rows === rows && state.source === source ? state : undefined;
  const summary = latest?.summary;
  return (
    <div className="mc-impact" role="status">
      <b>影响预览</b>{' '}
      {summary ? (
        <>
          {impactText(summary)}。线路按供应商、起止城市和温区区分。
          {summary.warnings.length > 0 && (
            <div className="risk">
              {summary.warnings[0]}
              {summary.warnings.length > 1 && (
                <details>
                  <summary>另有 {summary.warnings.length - 1} 项提醒</summary>
                  {summary.warnings.slice(1).map((warning, i) => (
                    <div key={i}>{warning}</div>
                  ))}
                </details>
              )}
            </div>
          )}
          {summary.blocked > 0 && (
            <details>
              <summary>查看无可用箱型的线路（列出前 3 条）</summary>
              {summary.examples.map((route, i) => (
                <div key={i}>{route}</div>
              ))}
            </details>
          )}
        </>
      ) : !ready ? (
        '填好时效和箱型后自动预览'
      ) : (
        (latest?.error ?? '正在核对有效报价…')
      )}
    </div>
  );
}
