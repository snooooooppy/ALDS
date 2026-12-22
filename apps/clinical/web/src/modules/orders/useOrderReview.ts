import { useEffect, useMemo, useState } from 'react';
import { reviewOrders, type OrderIssue, type ReviewLine } from '@/services/api';
import { invalidFields, type Key, type Draft } from './review';

export type Issue = { index: number; key: Key; message: string; master: OrderIssue['master'] };
export function useOrderReview(
  rows: Draft[],
  lines: ReviewLine[],
  origin: string,
  suppliers: string[],
  ready: boolean,
  paused = false,
) {
  const [attempt, retry] = useState(0);
  const request = useMemo(
    () => ({ lines, origin, suppliers, attempt }),
    [lines, origin, suppliers, attempt],
  );
  const [result, setResult] = useState<{
    request: typeof request;
    issues: OrderIssue[];
    failure?: string;
  }>();
  const current =
    ready &&
    result?.request.lines === lines &&
    result.request.origin === origin &&
    result.request.suppliers === suppliers &&
    result.request.attempt === attempt
      ? result
      : undefined;

  // An explicit simulation check supersedes the debounced draft request. The
  // saved order can contain normalized values that differ from the live draft.
  async function checkNow(saved: ReviewLine[]) {
    const input = { ...request, lines: saved };
    try {
      const issues = await reviewOrders(saved, origin, suppliers);
      setResult({ request: input, issues });
      return issues;
    } catch (e) {
      setResult({ request: input, issues: [], failure: String(e) });
      throw e;
    }
  }

  useEffect(() => {
    if (!ready || paused || current) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      reviewOrders(request.lines, request.origin, request.suppliers, controller.signal)
        .then((issues) => {
          if (!controller.signal.aborted) setResult({ request, issues });
        })
        .catch((e) => {
          if (!controller.signal.aborted) setResult({ request, issues: [], failure: String(e) });
        });
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [ready, paused, current, request]);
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
      for (const key of invalidFields(row)) {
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
      if (rows[index] && !invalidFields(rows[index]).includes(field))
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
    checkNow,
    lines,
  };
}
