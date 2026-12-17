import { useEffect, useRef, type ReactNode } from 'react';
import type { OrderResult, SegmentResult } from '@/services/api';
import {
  available,
  boxLabel,
  money,
  proposalOf,
  rowsOf,
  utilization,
  utilizationText,
} from './selectors';

function CountInput({
  segment,
  readOnly,
  change,
}: {
  segment: SegmentResult;
  readOnly: boolean;
  change: (segment: SegmentResult, value: string) => void;
}) {
  const timer = useRef<number | undefined>(undefined);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => {
    if (!readOnly && input.current) input.current.value = String(segment.box_count);
  }, [segment, readOnly]);
  function submit(field: HTMLInputElement) {
    window.clearTimeout(timer.current);
    if (readOnly || field.value === String(segment.box_count)) return;
    const raw = field.value;
    if (!field.validity.valid || !raw || Number(raw) === segment.box_count)
      field.value = String(segment.box_count);
    if (Number(raw) !== segment.box_count) change(segment, raw);
  }
  return (
    <input
      ref={input}
      aria-label="箱数"
      type="number"
      min={1}
      max={20}
      defaultValue={segment.box_count ?? ''}
      readOnly={readOnly}
      onChange={(e) => {
        const field = e.currentTarget;
        window.clearTimeout(timer.current);
        if (field.value && field.validity.valid)
          timer.current = window.setTimeout(() => submit(field), 300);
      }}
      onKeyDown={(e) => {
        if (e.key === 'Enter') e.currentTarget.blur();
        if (e.key === 'Escape') {
          window.clearTimeout(timer.current);
          e.currentTarget.value = String(segment.box_count);
        }
      }}
      onBlur={(e) => submit(e.currentTarget)}
    />
  );
}

export function OrderDetail({
  order,
  readOnly,
  actions,
  switchTo,
  changeBox,
  changeCount,
}: {
  order: OrderResult;
  readOnly: boolean;
  actions: ReactNode;
  switchTo: (id: string) => void;
  changeBox: (segment: SegmentResult, id: string) => void;
  changeCount: (segment: SegmentResult, count: string) => void;
}) {
  const segments = new Map(proposalOf(order)?.segments.map((s) => [s.unit_id, s]));
  return (
    <tr>
      <td colSpan={9} className="order-detail">
        <div className="detail-body">
          <div className="offer-strip">
            <b>整票报价</b>
            {order.proposals.map((p) => {
              const selected = p.supplier_id === order.selected_supplier_id;
              const priced =
                available(p) ||
                (selected && order.status.manual_released && p.total_amount != null);
              return (
                <button
                  key={p.supplier_id}
                  aria-pressed={selected}
                  title={p.reasons?.join('；')}
                  disabled={readOnly || !priced}
                  onClick={() => switchTo(p.supplier_id)}
                >
                  {p.supplier_name || p.supplier_id}{' '}
                  <span>{priced ? money(p.total_amount) : '不可用'}</span>
                  {selected ? ' · 当前' : ''}
                </button>
              );
            })}
            <div className="detail-actions">{actions}</div>
          </div>
          <table className="box-detail" aria-label={'箱组明细 ' + order.order_id}>
            <colgroup>
              <col style={{ width: '16%' }} />
              <col />
              <col style={{ width: 58 }} />
              <col style={{ width: '12%' }} />
              <col style={{ width: '19%' }} />
              <col style={{ width: 86 }} />
              <col style={{ width: 'var(--amount)' }} />
            </colgroup>
            <thead>
              <tr>
                {['SAP 编码', '药品名称', '数量', '温区', '推荐箱型', '箱数', '箱组金额'].map(
                  (h) => (
                    <th key={h}>{h}</th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {rowsOf(order).map((row, index) => {
                const s = segments.get(row.unit_id);
                const span = row.row_span;
                return (
                  <tr key={row.unit_id + ':' + index}>
                    <td className="code">{row.sap_code}</td>
                    <td className="drug-name" title={row.drug_name}>
                      {row.drug_name}
                    </td>
                    <td className="num">
                      <b>{row.qty}</b>
                    </td>
                    {row.row_start === index + 1 && (
                      <>
                        <td rowSpan={span}>
                          <span className="temp-dot">{row.zone_label || s?.zone_label || '—'}</span>
                          {s && (
                            <small title="该温区货物总体积占箱组有效容积的比例">
                              装载率 {utilizationText(utilization(s))}
                            </small>
                          )}
                        </td>
                        {s ? (
                          <>
                            <td rowSpan={span}>
                              {s.editable && s.box_options?.length ? (
                                <select
                                  aria-label="推荐箱型"
                                  disabled={readOnly}
                                  value={s.box_id ?? ''}
                                  onChange={(e) => changeBox(s, e.target.value)}
                                >
                                  {s.box_options.map((o) => (
                                    <option key={o.box_id} value={o.box_id}>
                                      {o.label || o.box_id}
                                    </option>
                                  ))}
                                </select>
                              ) : s.box_parts?.length ? (
                                boxLabel(s)
                              ) : (
                                s.box_id || '待指定'
                              )}
                            </td>
                            <td className="box-count" rowSpan={span}>
                              {s.editable ? (
                                <CountInput segment={s} readOnly={readOnly} change={changeCount} />
                              ) : (
                                s.box_count
                              )}
                            </td>
                            <td className="num" rowSpan={span}>
                              <b>{money(s.amount)}</b>
                              <small>
                                单价{' '}
                                {s.box_parts?.length
                                  ? s.box_parts.map((p) => money(p.unit_price)).join(' / ')
                                  : money(s.unit_price)}
                              </small>
                            </td>
                          </>
                        ) : (
                          <td colSpan={3} rowSpan={span}>
                            暂无可用箱型
                          </td>
                        )}
                      </>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </td>
    </tr>
  );
}
