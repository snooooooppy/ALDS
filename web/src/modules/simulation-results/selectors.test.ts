import { expect, it } from 'vitest';
import type { OrderResult } from '@/services/api';
import {
  displayOrder,
  initialPackingFilters,
  overload,
  packingMatches,
  peakUtilization,
  proposalOf,
  utilizationText,
} from './selectors';

it('按发运单元区分混装、同一 SAP 多行及独立温区', () => {
  const segment = {
    unit_id: 'A',
    box_id: '12L',
    box_count: 1,
    box_options: [{ box_id: '12L', capacity: 23 }],
  };
  const order = {
    selected_supplier_id: 'S',
    proposals: [
      {
        supplier_id: 'S',
        packing_status: 'FEASIBLE',
        segments: [segment, { ...segment, unit_id: 'B' }],
      },
    ],
    rows: [
      { unit_id: 'A', sap_code: 'CN04-IBI310019', qty: '4' },
      { unit_id: 'A', sap_code: 'CN04-IBI310020', qty: '24' },
      { unit_id: 'B', sap_code: 'X', qty: '23' },
    ],
  } as OrderResult;
  expect(overload(order)).toBe('');
  order.rows[2].qty = '24';
  expect(overload(order)).toContain('24 件');
  order.rows[2].qty = '23';
  order.rows[1].sap_code = order.rows[0].sap_code;
  expect(overload(order)).toContain('28 件');
});

function ticket(saps: string[], ratios: (string | null)[]) {
  return {
    selected_supplier_id: 'current',
    proposals: [
      { supplier_id: 'other', segments: [{ box_count: 5, volume_utilization: '0.99' }] },
      {
        supplier_id: 'current',
        segments: ratios.map((ratio) => ({ box_count: 1, volume_utilization: ratio })),
      },
    ],
    rows: saps.map((sap_code) => ({ sap_code })),
  } as OrderResult;
}

it('多药按不同 SAP 计数，多箱按选定承运商的全部温区计数', () => {
  const multiDrug = { ...initialPackingFilters, multipleDrugs: true };
  const multiBox = { ...initialPackingFilters, multipleBoxes: true };
  const repeated = ticket(['A', 'A', ''], ['0.2']);
  expect(packingMatches(repeated, multiDrug)).toBe(false);
  expect(packingMatches(repeated, multiBox)).toBe(false);
  proposalOf(repeated)!.segments[0].box_count = 2;
  expect(packingMatches(repeated, multiBox)).toBe(true);
  const mixed = ticket(['A', 'B'], ['0.2', '0.95']);
  expect(packingMatches(mixed, { ...multiDrug, multipleBoxes: true, above: '90' })).toBe(true);
  mixed.selected_supplier_id = 'other';
  expect(packingMatches(mixed, { ...multiDrug, multipleBoxes: true, above: '95' })).toBe(true);
});

it('装载率按当前方案各温区的最高原值严格比较，未知值不会变为零', () => {
  const above90 = { ...initialPackingFilters, above: '90' };
  expect(packingMatches(ticket(['A'], ['0.4', '0.90']), above90)).toBe(false);
  expect(packingMatches(ticket(['A'], ['0.901']), { ...above90, above: '90.1' })).toBe(false);
  expect(packingMatches(ticket(['A'], ['0.900001', '0.2']), above90)).toBe(true);
  const empty = ticket(['A'], [null, '']);
  const peak = () => peakUtilization(proposalOf(empty)?.segments);
  expect(packingMatches(empty, above90)).toBe(false);
  expect(packingMatches(empty, initialPackingFilters)).toBe(true);
  expect(utilizationText(peak())).toBe('—');
  proposalOf(empty)!.segments[1].volume_utilization = '0';
  expect(utilizationText(peak())).toBe('0%');
  expect(utilizationText(0.9512)).toBe('95.12%');
});

it('异常优先时组内保留导入顺序，恢复排序不改变原测算结果', () => {
  const source = ['C', 'D', 'B', 'A'].map((order_id) => ({
    order_id,
    source_order: 'ABCD'.indexOf(order_id),
  })) as OrderResult[];
  const alerts = new Set(['C', 'B']);
  const ordered = displayOrder(source, true, alerts);
  const ids = (rows: OrderResult[]) => rows.map((o) => o.order_id).join('');
  expect(ids(ordered)).toBe('BCAD');
  expect(ids(displayOrder(ordered, false, alerts))).toBe('ABCD');
  expect(ids(source)).toBe('CDBA');
  expect(
    displayOrder([ticket(['A'], []), ticket(['B'], [])], false, alerts)[0].rows[0].sap_code,
  ).toBe('A');
});
