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
