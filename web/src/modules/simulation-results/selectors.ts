import type { CostSummary, OrderResult, SegmentAdjustment } from '@/services/api';
export function proposalOf(order: OrderResult) {
  return order.proposals.find((proposal) => proposal.supplier_id === order.selected_supplier_id);
}

export function segmentsOf(order: OrderResult): SegmentAdjustment[] {
  return (proposalOf(order)?.segments ?? []).map((segment) => ({
    unit_id: segment.unit_id,
    box_id: segment.box_id,
    box_count: segment.box_count,
    unit_price: null,
  }));
}

export function rowsOf(order: OrderResult) {
  if ((order.rows ?? []).length > 0) {
    return order.rows;
  }
  const segments = proposalOf(order)?.segments ?? [];
  if (segments.length === 0) {
    return [
      {
        row_start: 1,
        row_span: 1,
        unit_id: order.order_id,
        sap_code: '',
        drug_name: '',
        zone_label: '',
        qty: '',
      },
    ];
  }
  return segments.map((segment, index) => ({
    row_start: index + 1,
    row_span: 1,
    unit_id: segment.unit_id,
    sap_code: '',
    drug_name: '',
    zone_label: segment.zone_label || segment.zone_id || '',
    qty: '',
  }));
}

export function gapText(cost?: CostSummary) {
  if (!cost?.comparable) return '—';
  if (cost.covered < (cost.orders ?? []).filter((o) => o.best != null).length) return '范围不一致';
  return (Number(cost.gap) > 0 ? '+' : '') + '¥' + cost.gap;
}

const currency = new Intl.NumberFormat('zh-CN', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
export function money(value?: string | null) {
  if (value == null) return '—';
  return (Number(value) < 0 ? '-¥' : '¥') + currency.format(Math.abs(Number(value)));
}

export function available(offer: OrderResult['proposals'][number]) {
  return offer.complete && offer.under_constraint && offer.total_amount != null;
}

export function lowest(order: OrderResult) {
  return order.proposals
    .filter(available)
    .reduce<string | null>(
      (best, p) => (best == null || Number(p.total_amount) < Number(best) ? p.total_amount : best),
      null,
    );
}

type Segment = OrderResult['proposals'][number]['segments'][number];
export function boxLabel(segment: Segment) {
  if (segment.box_parts?.length)
    return segment.box_parts.map((p) => p.box_id + ' × ' + p.count).join(' / ');
  return segment.box_id ? segment.box_id + ' × ' + segment.box_count : '待指定';
}

export function overload(order: OrderResult) {
  const quantities = new Map<string, number>();
  const firstSap = new Map<string, string>();
  const mixed = new Set<string>();
  for (const row of order.rows) {
    if (!firstSap.has(row.unit_id)) firstSap.set(row.unit_id, row.sap_code);
    else if (firstSap.get(row.unit_id) !== row.sap_code) mixed.add(row.unit_id);
    quantities.set(row.unit_id, (quantities.get(row.unit_id) ?? 0) + Number(row.qty));
  }
  for (const segment of proposalOf(order)?.segments ?? []) {
    // A largest-item estimate cannot bound a mixed load. The server checks real SKU limits.
    if (mixed.has(segment.unit_id)) continue;
    const parts = segment.box_parts?.length
      ? segment.box_parts
      : [{ box_id: segment.box_id, count: segment.box_count }];
    let limit = 0;
    for (const part of parts) {
      const capacity = segment.box_options?.find((o) => o.box_id === part.box_id)?.capacity;
      if (capacity == null || !part.count) {
        limit = 0;
        break;
      }
      limit += capacity * part.count;
    }
    const count = quantities.get(segment.unit_id) ?? 0;
    if (limit > 0 && count > limit)
      return (segment.zone_label || '') + ' 共 ' + count + ' 件，超过箱组上限 ' + limit + ' 件。';
  }
  return '';
}

export function boxSummary(segments: Segment[] = []) {
  const counts = new Map<string, number>();
  for (const s of segments) {
    const parts = s.box_parts?.length ? s.box_parts : [{ box_id: s.box_id, count: s.box_count }];
    for (const part of parts) {
      if (part.box_id) counts.set(part.box_id, (counts.get(part.box_id) ?? 0) + part.count);
    }
  }
  return Array.from(counts, ([box, count]) => box + ' × ' + count).join(' / ') || '待指定';
}
