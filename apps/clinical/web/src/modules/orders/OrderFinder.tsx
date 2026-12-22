import {
  AimOutlined,
  EditOutlined,
  LeftOutlined,
  RightOutlined,
  SearchOutlined,
  UndoOutlined,
} from '@ant-design/icons';
import { useMemo, useState } from 'react';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import type { OrderRow } from '@/services/api';
import { type Key, type Draft } from './review';

type Cell = { index: number; key: Key };
const changedFields = new WeakMap<Draft, { original: OrderRow; keys: Key[] }>();

// Navigate the original indices so a paste never jumps over rows hidden by a filter.
export function OrderFinder({
  rows,
  errors,
  original,
  jump,
  busy,
  undo,
}: {
  rows: Draft[];
  errors: { index: number; key: Key }[];
  original: OrderRow[];
  jump: (i: number, key: Key) => void;
  busy: boolean;
  undo?: () => void;
}) {
  const [text, find] = useState('');
  const [position, move] = useState({ kind: '', index: -1 });
  const changes = useMemo(() => {
    const changes: Cell[] = [];
    rows.forEach((row, index) => {
      const before = original[index];
      let change = changedFields.get(row);
      if (change?.original !== before) {
        const keys = ORDER_COLUMNS.filter(
          ({ key }) => (row[key] ?? '') !== String(before[key] ?? ''),
        ).map(({ key }) => key);
        change = { original: before, keys };
        changedFields.set(row, change);
      }
      for (const key of change.keys) changes.push({ index, key });
    });
    return changes;
  }, [rows, original]);
  const hits = useMemo(() => {
    const hits: Cell[] = [];
    const needle = text.trim().toLowerCase();
    if (!needle) return hits;
    rows.forEach((row, index) => {
      for (const { key } of ORDER_COLUMNS) {
        const v = row[key] ?? '';
        if (v.toLowerCase().includes(needle)) hits.push({ index, key });
      }
    });
    return hits;
  }, [rows, text]);
  const index = { hits, errors, changes };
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
      <label className="workflow-search">
        <SearchOutlined aria-hidden />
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
      </label>
      {text.trim() && (
        <>
          <output>
            {position.kind === 'hits' && index.hits.length > position.index
              ? position.index + 1 + ' / '
              : ''}
            {index.hits.length} 处
          </output>
          <button
            className="workflow-button subtle"
            disabled={busy || !index.hits.length}
            onClick={() => visit('hits', -1)}
          >
            <LeftOutlined aria-hidden />
            上一处
          </button>
          <button
            className="workflow-button subtle"
            disabled={busy || !index.hits.length}
            onClick={() => visit('hits')}
          >
            下一处
            <RightOutlined aria-hidden />
          </button>
        </>
      )}
      <button
        className="workflow-button subtle"
        disabled={busy || !index.errors.length}
        onClick={() => visit('errors')}
      >
        <AimOutlined aria-hidden />
        定位错误 ({index.errors.length})
      </button>
      <button
        className="workflow-button subtle"
        disabled={busy || !index.changes.length}
        onClick={() => visit('changes')}
      >
        <EditOutlined aria-hidden />
        定位修改 ({index.changes.length})
      </button>
      {undo && (
        <button className="workflow-button subtle" disabled={busy} onClick={undo}>
          <UndoOutlined aria-hidden />
          撤销粘贴
        </button>
      )}
    </div>
  );
}
