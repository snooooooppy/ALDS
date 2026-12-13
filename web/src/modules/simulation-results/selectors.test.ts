import { expect, it } from 'vitest';
import type { OrderResult } from '@/services/api';
import { overload } from './selectors';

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
