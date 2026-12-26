import { useEffect, useState, useRef, useCallback } from 'react';
import { request } from '@/services/httpClient';
import { url, type Row, type QuoteChanges } from './center';

type Criteria = {
  filters: Record<string, string[]>;
  sort: { key: string; direction: 'ascend' | 'descend' } | null;
};
export type Page = {
  page: number;
  total: number;
  count: number;
  blocked: number;
  indices: Record<string, number>;
  rows: Row[];
  choices: Record<string, string[]>;
};
type Params = {
  revision: string;
  page_size: number;
  search: string;
  supplier: string;
  zone: string;
  state: string;
  changes: QuoteChanges;
  geo?: Row[];
  errors: string[];
};
const empty: Criteria = { filters: {}, sort: null };

export function useQuotePage(params: Params | null, editing: string, workspace: string) {
  const [page, setPage] = useState(0);
  const [criteria, setCriteria] = useState(empty);
  const [result, setResult] = useState<Page>();
  const [failure, setFailure] = useState('');
  const [loading, setLoading] = useState(false);
  const [retry, setRetry] = useState(0);
  const [selection, select] = useState<Row[]>([]);
  const bulk = useRef<AbortController | null>(null);
  const enabled = !!params;
  const scope = JSON.stringify([params?.search, params?.zone, params?.supplier, params?.state]);
  const previous = useRef(scope);
  const body = JSON.stringify({ ...params, ...criteria, page, keep_positions: true });
  useEffect(() => {
    if (previous.current !== scope) {
      previous.current = scope;
      setPage(0);
      select([]);
    }
    if (!enabled) setCriteria(empty);
  }, [scope, enabled]);
  useEffect(
    () => () => {
      bulk.current?.abort();
      bulk.current = null;
    },
    [body],
  );
  const fetchPage = useCallback(
    (body: string, signal?: AbortSignal, all = false) => {
      return request<Page>(url + '/page', {
        method: 'POST',
        headers: { 'X-ALDS-Workspace': workspace },
        signal,
        body: { ...JSON.parse(body), all_selected: all },
        timeoutMs: all ? 120000 : 15000,
      });
    },
    [workspace],
  );

  useEffect(() => {
    if (!enabled || editing) {
      setLoading(false);
      return;
    }
    const ctrl = new AbortController();
    setLoading(true);
    const timer = setTimeout(() => {
      void fetchPage(body, ctrl.signal)
        .then((response) => {
          if (ctrl.signal.aborted) return;
          setResult(response);
          setPage(response.page);
          setFailure('');
        })
        .catch((e: unknown) => {
          if (!ctrl.signal.aborted) setFailure(String(e));
        })
        .finally(() => {
          if (!ctrl.signal.aborted) setLoading(false);
        });
    }, 120);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [body, enabled, editing, retry, fetchPage]);
  function reset() {
    setPage(0);
    setCriteria(empty);
    select([]);
  }
  async function selectAll() {
    bulk.current?.abort();
    const controller = new AbortController();
    bulk.current = controller;
    setLoading(true);
    try {
      const response = await fetchPage(body, controller.signal, true);
      if (controller.signal.aborted) return;
      select(
        response.rows.concat(params?.changes.added.filter((r) => r.id in response.indices) ?? []),
      );
    } catch (e) {
      if (!controller.signal.aborted) setFailure(String(e));
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }
  return {
    result,
    loading: enabled && loading,
    failure: enabled ? failure : '',
    acceptRevision: () => {
      bulk.current?.abort();
      select([]);
      setResult(undefined);
      setRetry((n) => n + 1);
    },
    retry: () => setRetry((n) => n + 1),
    reset,
    grid: {
      result,
      selection,
      select,
      selectAll,
      setPage,
      criteria,
      change: (next: Criteria, sort = false) => {
        setPage(0);
        setCriteria(next);
        if (!sort) select([]);
      },
    },
  };
}
export type RemoteGrid = ReturnType<typeof useQuotePage>['grid'];
