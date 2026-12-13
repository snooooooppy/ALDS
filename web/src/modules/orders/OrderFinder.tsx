import { useMemo, useState } from 'react';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import type { OrderRow } from '@/services/api';
import { invalid, type Key, type Draft } from './review';

// Navigate the original indices so a paste never jumps over rows hidden by a filter.
export function OrderFinder({
  rows,
  original,
  jump,
  busy,
  undo,
}: {
  rows: Draft[];
  original: OrderRow[];
  jump: (i: number, key: Key) => void;
  busy: boolean;
  undo?: () => void;
}) {
  const [text, find] = useState('');
  const [position, move] = useState({ kind: '', index: -1 });
  const index = useMemo(() => {
    const hits: { index: number; key: Key }[] = [],
      errors: typeof hits = [],
      changes: typeof hits = [];
    const needle = text.trim().toLowerCase();
    rows.forEach((row, index) => {
      for (const { key } of ORDER_COLUMNS) {
        const v = row[key] ?? '';
        if (needle && v.toLowerCase().includes(needle)) hits.push({ index, key });
        if (invalid(key, v)) errors.push({ index, key });
        if (v !== String(original[index][key] ?? '')) changes.push({ index, key });
      }
    });
    return { hits, errors, changes };
  }, [rows, original, text]);
  function visit(kind: keyof typeof index, step = 1) {
    const cells = index[kind];
    if (!cells.length) return;
    const i =
      position.kind === kind
        ? (position.index + cells.length + step) % cells.length
        : step === 1
          ? 0
          : cells.length - 1;
    move({ kind, index: i });
    jump(cells[i].index, cells[i].key);
  }
  return (
    <div className="order-finder">
      <input
        type="search"
        aria-label="在订单中查找"
        className="compact-search"
        placeholder="查找方案、中心、药品等字段"
        value={text}
        onChange={(e) => {
          find(e.target.value);
          move({ kind: '', index: -1 });
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.nativeEvent.isComposing && !busy)
            visit('hits', e.shiftKey ? -1 : 1);
        }}
      />
      {text.trim() && (
        <>
          <output>
            {position.kind === 'hits' && index.hits.length > position.index
              ? position.index + 1 + ' / '
              : ''}
            {index.hits.length} 处
          </output>
          <button
            className="plain"
            disabled={busy || !index.hits.length}
            onClick={() => visit('hits', -1)}
          >
            上一处
          </button>
          <button
            className="plain"
            disabled={busy || !index.hits.length}
            onClick={() => visit('hits')}
          >
            下一处
          </button>
        </>
      )}
      <button
        className="plain"
        disabled={busy || !index.errors.length}
        onClick={() => visit('errors')}
      >
        定位错误 ({index.errors.length})
      </button>
      <button
        className="plain"
        disabled={busy || !index.changes.length}
        onClick={() => visit('changes')}
      >
        定位修改 ({index.changes.length})
      </button>
      {undo && (
        <button className="plain" disabled={busy} onClick={undo}>
          撤销粘贴
        </button>
      )}
    </div>
  );
}
