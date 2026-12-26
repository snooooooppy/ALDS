import type { CostSummary, OrderResult } from '@/services/api';
export function proposalOf(order: OrderResult) {
  return order.proposals.find((proposal) => proposal.supplier_id === order.selected_supplier_id);
}

export function validBoxCount(count: number, maximum: number) {
  return Number.isInteger(count) && count > 0 && count <= maximum;
}

export function rowsOf(order: OrderResult): OrderResult['rows'] {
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
        temporary_dimensions: null,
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
    temporary_dimensions: null,
    drug_name: '',
    zone_label: segment.zone_label || segment.zone_id || '',
    qty: '',
  }));
}

const currency = new Intl.NumberFormat('zh-CN', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 3,
});
// API amounts can carry a third decimal place. Subtract at the same precision as the displayed totals.
export function amountDifference(value?: string | null, base?: string | null) {
  if (value == null || base == null) return null;
  return String((Math.round(Number(value) * 1000) - Math.round(Number(base) * 1000)) / 1000);
}

export function money(value?: string | null) {
  if (value == null) return '—';
  return (Number(value) < 0 ? '-¥' : '¥') + currency.format(Math.abs(Number(value)));
}

/** Missing quotes and equal prices must remain distinguishable. */
export function comparisons(cost?: CostSummary) {
  return [
    {
      key: 'pool',
      label: '本轮竞价节省',
      count: cost?.pool_count,
      value: cost?.pool_difference,
      reference: cost?.pool_alternative,
      source: '最低备选价',
    },
  ].map((entry) => ({
    ...entry,
    text: entry.value == null && cost ? '暂无可比报价' : money(entry.value),
    tone: entry.value == null ? 'no-quote' : Number(entry.value) < 0 ? 'above' : 'saving',
  }));
}

export function available(offer: OrderResult['proposals'][number]) {
  return offer.complete && offer.under_constraint && offer.total_amount != null;
}

export function canRecheck(order: OrderResult, offer: OrderResult['proposals'][number]) {
  // Failed packing can be checked against existing tariffs. Missing routes cannot.
  const units = new Set(offer.segments.map((segment) => segment.unit_id));
  return (
    offer.segments.some((s) => s.packing_failure) &&
    order.rows.every((row) => units.has(row.unit_id)) &&
    offer.segments.every((s) => (s.packing_failure ? !!s.box_options?.length : !!s.box_id))
  );
}

export function failureMessage(failure: NonNullable<Segment['packing_failure']>) {
  if (failure.termination === 'time_limit' && !/超时|时限/.test(failure.message))
    return failure.message + '（已达到计算时限）';
  if (failure.termination === 'effort_limit' && !/工作量/.test(failure.message))
    return failure.message + '（已达到计算工作量上限）';
  return failure.message;
}

export function canShip(order: OrderResult) {
  return order.status.complete || order.status.manual_released;
}

type Segment = OrderResult['proposals'][number]['segments'][number];

export function utilization(segment: Segment) {
  const peak = segment.peak_box_utilization;
  if (peak != null && Number.isFinite(peak) && peak >= 0) return peak;
  const value = segment.volume_utilization;
  if (value == null || value.trim() === '') return null;
  const ratio = Number(value);
  return Number.isFinite(ratio) && ratio >= 0 ? ratio : null;
}

const percentage = new Intl.NumberFormat('zh-CN', {
  style: 'percent',
  maximumFractionDigits: 3,
});

export function utilizationText(ratio: number | null) {
  return ratio == null ? '—' : percentage.format(ratio);
}

export function peakUtilization(segments: Segment[] = []) {
  let peak: number | null = null;
  for (const segment of segments) {
    const ratio = utilization(segment);
    if (ratio != null && (peak == null || ratio > peak)) peak = ratio;
  }
  return peak;
}

export const initialPackingFilters = { multipleDrugs: false, multipleBoxes: false, above: '' };

export function validLoadLimit(value: string) {
  const percent = Number(value);
  return percent >= 0 && percent <= 100;
}

export function packingMatches(order: OrderResult, filters: typeof initialPackingFilters) {
  if (filters.multipleDrugs) {
    const codes = new Set(order.rows.map((r) => r.sap_code.trim()).filter(Boolean));
    if (codes.size < 2) return false;
  }
  if (!filters.multipleBoxes && filters.above === '') return true;
  const segments = proposalOf(order)?.segments;
  if (filters.multipleBoxes && (!segments || segments.reduce((n, s) => n + s.box_count, 0) < 2))
    return false;
  if (filters.above !== '') {
    const limit = Number(filters.above) / 100;
    const peak = peakUtilization(segments);
    // Keep equal decimal percentages out even when 90.1 / 100 is just below 0.901.
    if (!validLoadLimit(filters.above) || peak == null || peak - limit <= Number.EPSILON * limit)
      return false;
  }
  return true;
}

export function displayOrder(orders: OrderResult[], alertsFirst: boolean, alerts: Set<string>) {
  return [...orders].sort((a, b) => {
    if (alertsFirst) {
      const priority = Number(alerts.has(b.order_id)) - Number(alerts.has(a.order_id));
      if (priority) return priority;
    }
    return (
      (a.source_order ?? Number.MAX_SAFE_INTEGER) - (b.source_order ?? Number.MAX_SAFE_INTEGER)
    );
  });
}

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

/** Highlight actual changes from the recommendation or quoted rate, including previews. */
export function modified(order: OrderResult) {
  return (
    Object.keys(order.manual_changes ?? {}).length > 0 ||
    !!proposalOf(order)?.segments.some((s) => Object.keys(s.manual_changes ?? {}).length > 0)
  );
}

type Changed = Pick<OrderResult, 'manual_changes'>;
const labels = {
  supplier_id: '承运供应商',
  box_id: '箱型',
  box_count: '箱数',
  zone_id: '温区',
  unit_price: '单价',
};

/** Use the same field keys and original values as the exported workbook. */
export function changeMarker(row: Changed | undefined, field: keyof typeof labels) {
  const from = row?.manual_changes?.[field];
  if (from === undefined) return {};
  const description =
    field === 'unit_price'
      ? '人工调整 · 当前箱型合同单价 ' + (from || '未报价')
      : '人工调整 · ' + labels[field] + '原为 ' + (from || '空');
  return {
    'data-manual-change': field,
    title: description,
    'aria-description': description,
  };
}

/** Keep temperature groups contiguous after filtering or sorting the product rows. */
export function groupedLines<T extends { unit_id: string }>(rows: T[]) {
  const groups = new Map<string, T[]>();
  for (const row of rows) {
    const group = groups.get(row.unit_id);
    if (group) group.push(row);
    else groups.set(row.unit_id, [row]);
  }
  return Array.from(groups.values()).flatMap((group) =>
    group.map((row, index) => ({ row, span: index === 0 ? group.length : 0 })),
  );
}
