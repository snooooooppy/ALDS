import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { reviewOrders, type OrderIssue } from '@/services/api';
import { eligiblePlans, firstError, invalidFields, projectDraft, type Draft } from './review';
import { useOrderReview } from './useOrderReview';

vi.mock('@/services/api', () => ({ reviewOrders: vi.fn() }));

const row = {
  plan_id: 'P1',
  center_id: 'C',
  center_sap: '01',
  drug_sap: '10',
  drug_name: '物料',
  unit: '盒',
  hospital_city: '上海',
  hospital_address: '晶路 1 号',
  arrival_time: '2026-12-21 08:00',
  hospital_name: '医院',
  zone_raw: '干冰',
  qty: '1',
} as Draft;

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.resetAllMocks();
});

it('rechecks address and arrival time without rebuilding unrelated rows of a 10,000-row draft', () => {
  const initial = projectDraft(
    Array.from({ length: 10000 }, (_, i) => ({ ...row, plan_id: String(i) })),
  );
  const rows = initial.rows.slice();
  const last = rows.length - 1;
  rows[last] = { ...rows[last], submitter: '甲', qty: '0' };
  const edited = projectDraft(rows, initial);
  expect(edited.lines).toBe(initial.lines);
  expect(firstError(edited.rows)).toMatchObject({ index: last, key: 'qty' });
  expect(invalidFields(edited.rows[0])).toBe(invalidFields(initial.rows[0]));
  expect(firstError(initial.rows)).toBeUndefined();
  expect(Object.keys(initial.lines[0]).sort()).toEqual([
    'arrival_time',
    'center_id',
    'center_sap',
    'drug_sap',
    'hospital_address',
    'hospital_city',
    'plan_id',
    'unit',
    'zone_raw',
  ]);
  for (const key of Object.keys(edited.lines[last])) {
    const next = rows.slice();
    next[last] = { ...next[last], [key]: '新值' };
    const changed = projectDraft(next, edited);
    expect(changed.lines).not.toBe(edited.lines);
    expect(changed.lines[0]).toBe(edited.lines[0]);
    expect(changed.lines[last]).toMatchObject({ [key]: '新值' });
  }
});

it('debounces changes, cancels stale requests and keeps valid remote issues during local edits', async () => {
  vi.useFakeTimers();
  let resolveStale!: (issues: OrderIssue[]) => void;
  const stale = new Promise<OrderIssue[]>((resolve) => {
    resolveStale = resolve;
  });
  const issue: OrderIssue = { row: 1, field: 'drug_sap', message: '缺少产品', master: 'pv' };
  const review = vi.mocked(reviewOrders).mockResolvedValue([issue]).mockReturnValueOnce(stale);
  const draft = projectDraft([row]);
  const initialProps = { draft, origin: '苏州', suppliers: ['甲'] };
  const { result, rerender } = renderHook(
    ({ draft, origin, suppliers }) =>
      useOrderReview(draft.rows, draft.lines, origin, suppliers, true),
    { initialProps },
  );
  const advance = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  await advance(249);
  expect(review).not.toHaveBeenCalled();
  await advance(1);
  expect(review).toHaveBeenCalledTimes(1);
  const next = projectDraft([{ ...row, drug_sap: '11' }], draft);
  rerender({ ...initialProps, draft: next });
  expect(review.mock.calls[0][3]?.aborted).toBe(true);
  await advance(100);
  const latest = projectDraft([{ ...row, drug_sap: '12' }], next);
  rerender({ ...initialProps, draft: latest });
  await advance(250);
  expect(review).toHaveBeenCalledTimes(2);
  expect(review.mock.calls[1][0][0].drug_sap).toBe('12');
  await act(async () => resolveStale([]));
  expect(result.current.cells.get('0:drug_sap')).toBe('缺少产品');

  const qtyEdit = projectDraft([{ ...latest.rows[0], qty: '0' }], latest);
  rerender({ ...initialProps, draft: qtyEdit });
  expect(result.current.cells.has('0:qty')).toBe(true);
  expect(result.current.cells.get('0:drug_sap')).toBe('缺少产品');
  await advance(250);
  expect(review).toHaveBeenCalledTimes(2);

  rerender({ ...initialProps, origin: '广州', draft: qtyEdit });
  await advance(250);
  rerender({ suppliers: ['乙'], origin: '广州', draft: qtyEdit });
  await advance(250);
  act(() => result.current.retry());
  await advance(250);
  expect(review).toHaveBeenCalledTimes(5);
});

it('checks normalized saved values before simulation and does not also send the scheduled request', async () => {
  vi.useFakeTimers();
  const review = vi.mocked(reviewOrders).mockResolvedValue([]);
  const draft = projectDraft([{ ...row, drug_sap: ' 10 ' }]);
  const saved = projectDraft([row], draft);
  const suppliers = ['甲'];
  const { result, rerender } = renderHook(
    ({ data, paused }) => useOrderReview(data.rows, data.lines, '苏州', suppliers, true, paused),
    { initialProps: { data: draft, paused: false } },
  );
  const check = result.current.checkNow;
  rerender({ data: saved, paused: true });
  await act(async () => {
    await check(saved.lines);
  });
  rerender({ data: saved, paused: false });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(500);
  });
  expect(review).toHaveBeenCalledTimes(1);
  expect(review.mock.calls[0][0][0].drug_sap).toBe('10');
  expect(result.current.checking).toBe(false);
});

it('演算示意按整票排除待维护行，保留同方案的其他中心', () => {
  const { lines } = projectDraft([
    row,
    { ...row, drug_sap: '11' },
    { ...row, center_id: 'B' },
    { ...row, plan_id: 'P2' },
  ]);
  expect(eligiblePlans(lines, [{ row: 2 }, { row: 2 }])).toEqual(['P1', 'P2']);
  expect(eligiblePlans(lines, [{ row: 1 }, { row: 3 }])).toEqual(['P2']);
});
