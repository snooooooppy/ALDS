import { useEffect, useMemo, useState } from 'react';
import { reviewOrders, type OrderIssue, type ReviewLine } from '@/services/api';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import { invalid, type Key, type Draft } from './review';

export type Issue = { index: number; key: Key; message: string; master: OrderIssue['master'] };
export function useOrderReview(rows: Draft[], origin: string, suppliers: string[], ready: boolean) {
  const [attempt, retry] = useState(0);
  const [result, setResult] = useState<{
    signature: string;
    issues: OrderIssue[];
    failure?: string;
  }>();
  // Only send the seven fields needed for the same joins used by the solver.
  const lines = useMemo(
    () =>
      rows.map(
        ({
          plan_id,
          center_id,
          center_sap,
          drug_sap,
          unit,
          hospital_city,
          zone_raw,
        }): ReviewLine => ({
          plan_id,
          center_id,
          center_sap,
          drug_sap,
          unit,
          hospital_city,
          zone_raw,
        }),
      ),
    [rows],
  );
  const signature = useMemo(
    () => JSON.stringify([lines, origin, suppliers, attempt]),
    [lines, origin, suppliers, attempt],
  );
  useEffect(() => {
    if (!ready) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      const [draft, city, selected] = JSON.parse(signature) as [ReviewLine[], string, string[]];
      reviewOrders(draft, city, selected, controller.signal)
        .then((issues) => {
          if (!controller.signal.aborted) setResult({ signature, issues });
        })
        .catch((e) => {
          if (!controller.signal.aborted) setResult({ signature, issues: [], failure: String(e) });
        });
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [ready, signature]);
  const current = ready && result?.signature === signature ? result : undefined;
  const problems = useMemo(() => {
    const issues: Issue[] = [];
    const cells = new Map<string, string>();
    function append(issue: Issue) {
      const id = issue.index + ':' + issue.key;
      const prev = cells.get(id);
      cells.set(id, prev ? prev + '；' + issue.message : issue.message);
      issues.push(issue);
    }
    rows.forEach((row, index) => {
      for (const { key } of ORDER_COLUMNS)
        if (invalid(key, row[key] ?? '')) {
          append({
            index,
            key,
            master: null,
            message: key === 'qty' ? '数量必须为正整数' : '不能为空且最多 128 个字符',
          });
        }
    });
    for (const { row, field, message, master } of current?.issues ?? []) {
      const index = row - 1;
      if (rows[index] && !invalid(field, rows[index][field] ?? ''))
        append({ index, key: field, message, master });
    }
    return { issues, cells };
  }, [rows, current]);
  return {
    ...problems,
    hasReviewIssues: !!current?.issues.length,
    checking: ready && !current,
    failure: current?.failure,
    retry: () => retry((v) => v + 1),
    lines,
  };
}
