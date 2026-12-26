import { expect, it } from 'vitest';
import type { OrderResult } from '@/services/api';
import {
  amountDifference,
  changeMarker,
  groupedLines,
  modified,
  displayOrder,
  initialPackingFilters,
  money,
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

it('显示单价的第三位小数，整票金额仍保留两位', () => {
  expect(money('624.575')).toBe('¥624.575');
  expect(money('1249.15')).toBe('¥1,249.15');
  expect(money('20')).toBe('¥20.00');
});

it('人工调整只看选中方案和首次推荐的差异，恢复后不按版本或草稿号误判', () => {
  const order = ticket(['A'], ['0.1']);
  order.revision = 4;
  order.draft_id = 'preview';
  order.proposals[0].segments[0].manual_changes = { box_count: '1' };
  expect(modified(order)).toBe(false);
  order.manual_changes = { supplier_id: '原供应商' };
  expect(modified(order)).toBe(true);
  order.manual_changes = {};
  const segment = proposalOf(order)!.segments[0];
  segment.manual_changes = { box_id: '28L' };
  expect(modified(order)).toBe(true);
  expect(changeMarker(segment, 'box_id')).toMatchObject({
    'data-manual-change': 'box_id',
    title: '人工调整 · 箱型原为 28L',
  });
  expect(changeMarker(segment, 'unit_price')).toEqual({});
  segment.manual_changes = { unit_price: '123.45' };
  expect(changeMarker(segment, 'unit_price')).toMatchObject({
    title: '人工调整 · 当前箱型合同单价 123.45',
  });
  segment.manual_changes = {};
  expect(modified(order)).toBe(false);
});

it('按可见明细重建箱组，排序后相同温区仍合并且保留原行标识', () => {
  const rows = [
    { unit_id: 'B', index: 4 },
    { unit_id: 'A', index: 2 },
    { unit_id: 'B', index: 3 },
  ];
  expect(groupedLines(rows)).toEqual([
    { row: rows[0], span: 2 },
    { row: rows[2], span: 0 },
    { row: rows[1], span: 1 },
  ]);
  expect(groupedLines(rows.slice(1))).toEqual([
    { row: rows[1], span: 1 },
    { row: rows[2], span: 1 },
  ]);
});

it('预览和可比费用按同一精度计算差额，缺失的价格保留为空', () => {
  expect(money(amountDifference('279.005', '123.45'))).toBe('¥155.555');
  expect(money(amountDifference('0.29', '0.30'))).toBe('-¥0.01');
  expect(money(amountDifference('3500.00', '350'))).toBe('¥3,150.00');
  expect(money(amountDifference('190.00', null))).toBe('—');
});
