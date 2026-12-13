import type { OrderResult, SegmentAdjustment } from '@/services/api';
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

export function boxesForZone(orders: OrderResult[], zone: string): string[] {
  const boxes = new Set<string>();
  for (const order of orders) {
    for (const segment of proposalOf(order)?.segments ?? []) {
      if (zone && segment.zone_id !== zone) {
        continue;
      }
      for (const option of segment.box_options ?? []) {
        boxes.add(option.box_id);
      }
      if (segment.box_id && !segment.box_id.includes(',')) {
        boxes.add(segment.box_id);
      }
    }
  }
  return [...boxes].sort();
}
