import { ResizableTable, ResizeHeader } from '@alds/workbench/resizable-table';
import { useHeaderFilters } from '@alds/workbench/table';
import { useEffect, useRef, type ReactNode } from 'react';
import { Popover } from 'antd';
import { DownOutlined } from '@ant-design/icons';
import { account } from '@/services/httpClient';
import type { OrderResult, SegmentResult } from '@/services/api';
import {
  available,
  boxLabel,
  canRecheck,
  changeMarker,
  failureMessage,
  groupedLines,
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
      max={segment.max_box_count}
      title={`此温区可指定 1 至 ${segment.max_box_count} 箱`}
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
  locked,
  actions,
  recheck,
  switchTo,
  changeBox,
  changeCount,
}: {
  order: OrderResult;
  readOnly: boolean;
  locked: boolean;
  actions: ReactNode;
  recheck: (supplier: string) => void;
  switchTo: (id: string) => void;
  changeBox: (segment: SegmentResult, id: string) => void;
  changeCount: (segment: SegmentResult, count: string) => void;
}) {
  const segments = new Map(proposalOf(order)?.segments.map((s) => [s.unit_id, s]));
  const lines = rowsOf(order).map((row, index) => ({
    ...row,
    index,
    segment: segments.get(row.unit_id),
  }));
  const table = useHeaderFilters(lines, {
    sap: (r) => r.sap_code,
    drug: (r) => r.drug_name,
    qty: (r) => (r.qty ? Number(r.qty) : null),
    zone: (r) => r.zone_label || r.segment?.zone_label,
    box: ({ segment }) =>
      segment?.box_parts?.length ? segment.box_parts.map((b) => b.box_id) : segment?.box_id,
    count: (r) => r.segment?.box_count,
    amount: (r) => (r.segment?.amount == null ? null : Number(r.segment.amount)),
  });
  const offers = order.proposals
    .map((p) => {
      const selected = p.supplier_id === order.selected_supplier_id;
      const priced =
        available(p) || (selected && order.status.manual_released && p.total_amount != null);
      return { p, selected, price: priced ? Number(p.total_amount) : Infinity };
    })
    .sort((a, b) => a.price - b.price);
  const lowest = offers[0]?.price;
  const pending = !order.selected_supplier_id && offers.some(({ p }) => canRecheck(order, p));
  return (
    <tr>
      <td colSpan={8} className="order-detail">
        <div className="detail-body">
          <div className="offer-strip">
            <b title="竞价池内各家方案的整票费用。箱型和箱数可能不同。">整票比价</b>
            {offers.map(({ p, selected, price }) => {
              const priced = Number.isFinite(price);
              // Packing failures are detailed by zone below. Present unavailable
              // offers as information, so the only action is the explicit recheck.
              const packingFailed = p.segments.some((segment) => segment.packing_failure);
              const reason = packingFailed
                ? '装箱未通过'
                : p.reasons?.join('；') ||
                  (p.total_amount == null ? '缺少整票报价' : '不满足发运条件');
              const content = (
                <>
                  {selected && <span className="current-carrier">当前</span>}
                  {p.supplier_name || p.supplier_id}
                  <strong>{priced ? money(p.total_amount) : '不可用'}</strong>
                  {!priced && <span className="unavailable-offer">{reason}</span>}
                  {priced && p.segments.some((s) => s.manual_price) && <span>含人工价</span>}
                  {priced &&
                    (price === lowest ? (
                      <span className="lowest">
                        {selected && order.minimum_cost_confirmed
                          ? '整票最低价已确认'
                          : '已报价方案中最低'}
                      </span>
                    ) : (
                      <span title="与最低可用整票报价相比">+{money(String(price - lowest))}</span>
                    ))}
                </>
              );
              if (!priced || locked)
                return (
                  <span key={p.supplier_id} className="carrier-offer" data-current={selected}>
                    {content}
                  </span>
                );
              return (
                <button
                  key={p.supplier_id}
                  className="carrier-offer"
                  aria-pressed={selected}
                  title={p.reasons?.join('；')}
                  disabled={readOnly}
                  onClick={() => switchTo(p.supplier_id)}
                >
                  {content}
                </button>
              );
            })}
            <div className="detail-actions">{actions}</div>
          </div>
          {order.cost_review_reason && (
            <p role="note">已推荐可装入的方案。{order.cost_review_reason}。</p>
          )}
          {offers.map(({ p }) => {
            const failed = p.segments.filter((segment) => segment.packing_failure);
            if (!failed.length) return null;
            return (
              <div className="packing-failures" key={p.supplier_id}>
                <b>{p.supplier_name || p.supplier_id}</b>
                <div>
                  {failed.map((s) => (
                    <div key={s.unit_id}>
                      {s.zone_label || s.zone_id} · {failureMessage(s.packing_failure!)}
                    </div>
                  ))}
                </div>
                {!locked && order.selected_supplier_id && canRecheck(order, p) && (
                  <button
                    type="button"
                    className="plain"
                    disabled={readOnly}
                    aria-label={'指定箱型复核 ' + (p.supplier_name || p.supplier_id)}
                    onClick={() => recheck(p.supplier_id)}
                  >
                    指定箱型复核
                  </button>
                )}
              </div>
            );
          })}
          {table.filtered && (
            <div className="detail-filter-note">
              显示 {table.rows.length} / {lines.length} 行，箱数与金额按完整箱组计算。
              <button type="button" className="plain" onClick={table.clearFilters}>
                清空明细筛选
              </button>
            </div>
          )}
          <div className="column-scroll">
            <ResizableTable
              initialWidths={[170, undefined, 88, 228, 88, 'var(--amount)']}
              storageKey={'alds:clinical:detail.' + (account.id || 'local')}
              className="box-detail"
              aria-label={'箱组明细 ' + order.order_id}
            >
              <thead>
                <tr>
                  <ResizeHeader>{table.header('sap', 'SAP 编码')}</ResizeHeader>
                  <ResizeHeader>
                    <div className="drug-header">
                      {table.header('drug', '药品名称')} / {table.header('zone', '温区')}
                    </div>
                  </ResizeHeader>
                  <ResizeHeader className="align-end">{table.header('qty', '数量')}</ResizeHeader>
                  <ResizeHeader>{table.header('box', '推荐箱型')}</ResizeHeader>
                  <ResizeHeader className="align-center">
                    {table.header('count', '箱数')}
                  </ResizeHeader>
                  <ResizeHeader className="align-end">
                    {table.header('amount', '箱组金额')}
                  </ResizeHeader>
                </tr>
              </thead>
              <tbody>
                {groupedLines(table.rows).map(({ row, span }) => {
                  const s = row.segment;
                  const size = row.temporary_dimensions;
                  const unitPrice = s?.box_parts?.length
                    ? s.box_parts.map((p) => money(p.unit_price)).join(' / ')
                    : money(s?.unit_price);
                  return (
                    <tr key={row.unit_id + ':' + row.index}>
                      <td className="code">
                        {row.sap_code}
                        {size && (
                          <small className="temporary-size" title="仅用于本批次，未写入产品主数据">
                            临时尺寸 {size.length_mm} × {size.width_mm} × {size.height_mm} mm
                          </small>
                        )}
                      </td>
                      <td>
                        <div className="drug-name">
                          <Popover
                            trigger={['hover', 'focus', 'click']}
                            title={row.sap_code}
                            content={<div className="drug-full-name">{row.drug_name}</div>}
                          >
                            <button
                              className="plain drug-trigger"
                              type="button"
                              title={row.drug_name}
                            >
                              {row.drug_name}
                            </button>
                          </Popover>
                          <span className="temp-dot" {...changeMarker(s, 'zone_id')}>
                            {row.zone_label || s?.zone_label || '—'}
                          </span>
                        </div>
                      </td>
                      <td className="num">
                        <b>{row.qty}</b>
                      </td>
                      {span > 0 &&
                        (s ? (
                          <>
                            <td
                              rowSpan={span}
                              title={
                                s.minimum_cost_confirmed == null
                                  ? undefined
                                  : s.minimum_cost_confirmed
                                    ? '本温区最低价已确认'
                                    : '本温区最低价未确认'
                              }
                              {...changeMarker(s, 'box_id')}
                            >
                              <div className="box-model">
                                {!locked && s.editable && s.box_options?.length ? (
                                  <div className="box-select">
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
                                    <DownOutlined aria-hidden />
                                  </div>
                                ) : s.box_parts?.length ? (
                                  boxLabel(s)
                                ) : (
                                  s.box_id || '待指定'
                                )}
                                {order.rows.length > 1 && (
                                  <small title="该温区货物总体积占箱组有效容积的比例">
                                    装载率 {utilizationText(utilization(s))}
                                  </small>
                                )}
                              </div>
                            </td>
                            <td
                              className="box-count"
                              rowSpan={span}
                              {...changeMarker(s, 'box_count')}
                            >
                              {!locked && s.editable ? (
                                <CountInput segment={s} readOnly={readOnly} change={changeCount} />
                              ) : (
                                s.box_count
                              )}
                            </td>
                            <td className="num" rowSpan={span} title={'单价 ' + unitPrice}>
                              {s.manual_price && (
                                <small {...changeMarker(s, 'unit_price')}>单价 {unitPrice}</small>
                              )}
                              <b>{money(s.amount)}</b>
                            </td>
                          </>
                        ) : (
                          <td colSpan={3} rowSpan={span}>
                            {pending ? '待复核装箱方案' : '暂无可用箱型'}
                          </td>
                        ))}
                    </tr>
                  );
                })}
              </tbody>
            </ResizableTable>
          </div>
        </div>
      </td>
    </tr>
  );
}
