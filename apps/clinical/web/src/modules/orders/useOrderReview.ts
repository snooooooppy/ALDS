import { useEffect, useMemo, useState } from 'react';
import { reviewOrders, type OrderIssue, type ReviewLine } from '@/services/api';
import { type Draft } from './review';
import { describeReview } from './reviewIssues';

export function useOrderReview(
  rows: Draft[],
  lines: ReviewLine[],
  origin: string,
  suppliers: string[],
  ready: boolean,
  paused = false,
  source?: { source_rows?: number[]; warnings?: string[] },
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
  const problems = useMemo(
    () => describeReview(rows, current?.issues ?? [], source),
    [rows, current, source],
  );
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
