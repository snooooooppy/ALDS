import { useRef } from 'react';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import { zoneStyle } from '@/config/warehouse';
import type { OrderRow } from '@/services/api';
import { useToast } from '@/shared/hooks/useToast';
import { type Draft, type Key, core, labels, invalid, defaultHidden } from './review';
export function ReviewGrid({
  rows,
  original,
  hidden,
  zones,
  update,
  busy,
}: {
  rows: Draft[];
  original: OrderRow[];
  hidden: string[];
  zones: string[];
  update: (rows: Draft[]) => void;
  busy: boolean;
}) {
  const { showToast } = useToast();
  const grid = useRef<HTMLTableElement>(null);
  const before = useRef('');
  const fields = [...core, ...defaultHidden].filter((k) => !hidden.includes(k));
  function set(i: number, k: Key, v: string) {
    const copy = rows.slice();
    copy[i] = { ...rows[i], [k]: v };
    update(copy);
  }
  const combined = fields.includes('hospital_name') && fields.includes('center_id');
  function cell(i: number, key: Key) {
    const j = fields.indexOf(key);
    const row = rows[i],
      value = row[key];
    const label = labels[key] ?? ORDER_COLUMNS.find((c) => c.key === key)!.label;
    return (
      <input
        key={key}
        disabled={busy}
        aria-label={'第 ' + (i + 1) + ' 行' + label}
        title={label + ' · ' + value}
        className={
          'review-input ' +
          key +
          ' ' +
          (key === 'zone_raw' ? zoneStyle(value) : '') +
          (value !== String(original[i][key]) ? ' edited' : '')
        }
        aria-invalid={invalid(key, value)}
        value={value}
        list={key === 'zone_raw' ? 'zones' : undefined}
        inputMode={key === 'qty' ? 'numeric' : 'text'}
        onChange={(e) => set(i, key, e.target.value)}
        onFocus={(e) => {
          before.current = value;
          e.target.select();
        }}
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing) return;
          if (e.key === 'Escape') {
            set(i, key, before.current);
            e.currentTarget.blur();
          }
          if (e.key === 'Enter') {
            e.preventDefault();
            const next =
              grid.current?.querySelectorAll('input')[
                (i + (e.shiftKey ? -1 : 1)) * fields.length + j
              ];
            if (next) next.focus();
            else e.currentTarget.blur();
          }
        }}
        onPaste={(e) => {
          const text = e.clipboardData
            .getData('text/plain')
            .replace(/\r\n?/g, '\n')
            .replace(/\n$/, '');
          if (!/[\t\n]/.test(text)) return;
          e.preventDefault();
          const matrix = text.split('\n').map((line) => line.split('\t'));
          if (
            i + matrix.length > rows.length ||
            matrix.some((line) => line.length + j > fields.length)
          ) {
            showToast('粘贴范围超过当前可见列或订单行数', 'error');
            return;
          }
          const copy = rows.slice();
          matrix.forEach((line, r) => {
            const next = { ...rows[i + r] };
            line.forEach((v, c) => {
              next[fields[j + c]] = v;
            });
            copy[i + r] = next;
          });
          update(copy);
        }}
      />
    );
  }
  const columns = fields.filter((k) => !combined || k !== 'hospital_name');
  return (
    <div className="portal-scroll">
      <datalist id="zones">
        {zones.map((z) => (
          <option key={z} value={z} />
        ))}
      </datalist>
      <table
        ref={grid}
        className="review-table"
        style={{ minWidth: Math.max(980, columns.length * 147) }}
      >
        <thead>
          <tr>
            <th style={{ width: 48 }}>行</th>
            {columns.map((k) => (
              <th
                key={k}
                style={{
                  width: (
                    {
                      center_id: combined ? 216 : 132,
                      drug_name: 203,
                      qty: 92,
                      submitter: 114,
                      zone_raw: 128,
                    } as Partial<Record<Key, number>>
                  )[k],
                }}
              >
                {labels[k] ?? ORDER_COLUMNS.find((c) => c.key === k)?.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((_, i) => (
            <tr key={i}>
              <td>{i + 1}</td>
              {columns.map((k) => (
                <td key={k}>
                  {combined && k === 'center_id' ? (
                    <div className="center-fields">
                      {cell(i, k)}（{cell(i, 'hospital_name')}）
                    </div>
                  ) : (
                    cell(i, k)
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
