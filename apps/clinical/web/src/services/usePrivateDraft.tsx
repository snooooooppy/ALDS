import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { API_PREFIX, request } from './httpClient';

type Copy<T> = {
  base: string;
  revision: number;
  created: string;
  conflict: string;
  payload: T | null;
};

// Serialize writes from this tab; another tab must win or receive a conflict copy.
export function usePrivateDraft<T extends object>(
  kind: 'master' | 'orders',
  base: string,
  payload: T | null,
  restore: (value: T) => void,
) {
  const url = API_PREFIX + '/drafts/' + kind;
  const state = useMemo(
    () => ({
      base,
      url,
      revision: 0,
      preserve: false,
      pasted: null as T | null,
      ready: false,
      pending: null as T | null,
      timer: 0,
      queue: Promise.resolve(),
      failed: false,
    }),
    [url, base],
  );
  const [copies, setCopies] = useState<Copy<T>[]>([]);
  const [notice, setNotice] = useState('');
  const [ready, setReady] = useState(false);
  const restored = useRef(false);

  const enqueue = useCallback(
    (clear = false, nextBase = base) => {
      window.clearTimeout(state.timer);
      if (!base) return Promise.resolve();
      const data = state.pending;
      if (!state.ready || state.failed)
        return Promise.reject(new Error('草稿尚未同步，请核对后再保存'));
      if (!clear && !data) return state.queue;
      state.pending = null;
      state.queue = state.queue
        .then(async () => {
          if (clear && state.preserve) return;
          const saved = await request<{ revision: number }>(url, {
            method: 'PUT',
            body: {
              base: nextBase,
              revision: state.revision,
              preserve: state.preserve,
              payload: clear ? null : data,
            },
          });
          state.revision = saved.revision;
          state.preserve = false;
          setNotice(clear ? '' : '个人草稿已同步');
          setCopies((list) => list.filter((item) => item.conflict));
        })
        .catch((error: unknown) => {
          state.failed = true;
          setNotice(error instanceof Error ? error.message : '草稿同步失败，请保留当前页');
          throw error;
        });
      return state.queue;
    },
    [base, state, url],
  );

  useEffect(() => {
    let active = true;
    setCopies([]);
    setNotice('');
    setReady(false);
    if (!base) return;
    void request<Copy<T>[]>(url)
      .then((items) => {
        if (!active) return;
        const main = items.find((item) => !item.conflict);
        state.revision = main?.revision ?? 0;
        state.preserve = Boolean(main?.payload);
        setCopies(items.filter((item) => item.payload));
        state.ready = true;
        setReady(true);
      })
      .catch(() => {
        if (active) setNotice('无法读取个人草稿，请刷新后重试');
      });
    return () => {
      active = false;
      if (state.pending) void enqueue().catch(() => {});
    };
  }, [state, base, url, enqueue]);

  useEffect(() => {
    if (!base || !ready || !state.ready || state.failed) return;
    window.clearTimeout(state.timer);
    state.pending = payload;
    if (!payload) return;
    if (restored.current || payload === state.pasted) {
      state.pasted = null;
      restored.current = false;
      state.pending = null;
      return;
    }
    setNotice('个人草稿待同步');
    state.timer = window.setTimeout(() => void enqueue().catch(() => {}), 2000);
  }, [state, ready, payload, base, enqueue]);

  function download(value: T) {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(
      new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }),
    );
    link.download = (kind === 'master' ? '主数据' : '订单') + '-个人草稿.json';
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  const main = copies.find((item) => !item.conflict && item.base === base);
  const panel =
    base && (notice || copies.length > 0) ? (
      <div role="status" className="notice">
        {notice}
        {main?.payload && !payload && (
          <button
            type="button"
            className="plain"
            onClick={() => {
              state.preserve = false;
              restored.current = true;
              restore(main.payload!);
              setNotice('已恢复个人草稿，尚未正式保存');
            }}
          >
            恢复上次草稿
          </button>
        )}
        {copies.length > 0 && (
          <details>
            <summary>查看个人草稿及冲突副本（{copies.length}）</summary>
            {copies.map((item) => (
              <button
                className="plain"
                type="button"
                key={item.conflict || 'main'}
                onClick={() => download(item.payload!)}
              >
                {item.conflict ? '冲突副本' : item.base === base ? '个人草稿' : '旧版草稿'} ·{' '}
                {new Date(item.created).toLocaleString()} · 下载
              </button>
            ))}
          </details>
        )}
        {payload && (
          <button type="button" className="plain" onClick={() => download(payload)}>
            下载当前修改
          </button>
        )}
      </div>
    ) : null;
  return {
    panel,
    flush: () => enqueue(),
    clear: (nextBase?: string) => enqueue(true, nextBase).catch(() => {}),
    paste: (data: T) => {
      if (base && state.ready) {
        state.pasted = data;
        state.pending = data;
        void enqueue().catch(() => {});
      }
    },
  };
}
