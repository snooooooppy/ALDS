import { describeReview, reasonCounts, ticketChanges } from './reviewIssues';
import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { reviewOrders, type OrderIssue } from '@/services/api';
import { invalidFields, projectDraft, type Draft } from './review';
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
  expect(describeReview(edited.rows, []).issues).toMatchObject([{ index: last, key: 'qty' }]);
  expect(invalidFields(edited.rows[0])).toBe(invalidFields(initial.rows[0]));
  expect(describeReview(initial.rows, []).issues).toEqual([]);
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
  const rows = [
    row,
    { ...row, drug_sap: '11' },
    { ...row, center_id: 'B' },
    { ...row, plan_id: 'P2' },
  ];
  const eligible = (...positions: number[]) =>
    describeReview(
      rows,
      positions.map((row) => ({
        row,
        field: 'drug_sap',
        message: '缺少产品',
        master: 'pv',
      })),
    ).eligible.map((ticket) => ticket.id);
  expect(eligible(2, 2)).toEqual(['P1|B|01', 'P2|C|01']);
  expect(eligible(1, 3)).toEqual(['P2|C|01']);
});

it('按整票计数并保留所有冲突行，必改错误优先，提醒不扣票', () => {
  const rows = Array.from({ length: 82 }, (_, i) => ({ ...row, plan_id: 'P' + (i % 40) }));
  const issues: OrderIssue[] = [
    { row: 1, field: 'hospital_address', message: '收货地址冲突', master: null },
    { row: 41, field: 'hospital_address', message: '收货地址冲突', master: null },
    { row: 2, field: 'drug_sap', message: '尺寸缺失', master: 'pv' },
    { row: 3, field: 'arrival_time', message: '到货时间冲突', master: null },
    { row: 43, field: 'arrival_time', message: '到货时间冲突', master: null },
  ];
  const reviewed = describeReview(rows, issues);
  expect(reviewed.deferred).toHaveLength(3);
  expect(reviewed.eligible).toHaveLength(37);
  expect(reviewed.affected).toHaveLength(3);
  expect(reviewed.issues).toHaveLength(5);
  expect(reviewed.affected[0].problems.size).toBe(1);
  expect(reviewed.byRow[80]).toBe(reviewed.byRow[0]);
  rows[40] = { ...rows[40], hospital_city: '厦门' };
  rows[41] = { ...rows[41], qty: '0' };
  const changed = describeReview(rows, issues, { warnings: ['第 5 行备用联系方式待复核'] });
  expect(changed.invalid).toHaveLength(2);
  expect(changed.deferred).toHaveLength(1);
  expect(changed.eligible).toHaveLength(37);
  expect(changed.byRow[3].status).toBe('warning');
});

it('含分隔符的票号逐字段标红，不与另一票合并，纠正后恢复原有编号', () => {
  const rows = [
    { ...row, plan_id: 'A|B', center_id: 'C' },
    { ...row, plan_id: 'A', center_id: 'B|C' },
    { ...row, center_sap: '0/1' },
    { ...row, center_sap: '0#1' },
    { ...row, plan_id: ' A ', hospital_address: '1/2 #3 | 4' },
  ];
  const review = describeReview(rows, [
    { row: 1, field: 'drug_sap', message: '缺少产品', master: 'pv' },
  ]);
  expect(review.total).toBe(5);
  expect(review.invalid).toHaveLength(4);
  expect(review.eligible.map((ticket) => ticket.id)).toEqual(['A|C|01']);
  for (const cell of ['0:plan_id', '1:center_id', '2:center_sap', '3:center_sap'])
    expect(review.cells.get(cell)).toContain('保留字符');
  expect(review.byRow[0].rows).toEqual([0]);
  expect(review.byRow[1].rows).toEqual([1]);
  const fixed = describeReview([{ ...rows[0], plan_id: 'A' }, rows[4]], []);
  expect(fixed.invalid).toHaveLength(0);
  expect(fixed.byRow[0]).toBe(fixed.byRow[1]);
  expect(fixed.eligible[0].id).toBe('A|C|01');
});

it('提交前逐票对比，票数相同但换票也需要复核', () => {
  const rows = [
    { ...row, plan_id: 'A' },
    { ...row, plan_id: 'B' },
  ];
  const issue: OrderIssue = { row: 1, field: 'drug_sap', message: '缺少产品', master: 'pv' };
  const before = describeReview(rows, [issue]);
  const after = describeReview(rows, [{ ...issue, row: 2 }]);
  expect(ticketChanges(before.eligible, after.eligible)).toEqual({
    removed: ['B|C|01'],
    added: ['A|C|01'],
  });
});

it('公式结果缺失标出源行和表名，数量只计一个必改问题，补齐即可解除', () => {
  const source = {
    source_rows: [109],
    warnings: ['工作表「出库」第 109 行「数量（不拆盒发货）」公式结果不可读取，请核实'],
  };
  const draft = describeReview([{ ...row, qty: '' }], [], source);
  expect(draft.issues).toHaveLength(1);
  expect(draft.issues[0].severity).toBe('invalid');
  expect(draft.cells.get('0:qty')).toContain('出库');
  expect(describeReview([{ ...row, qty: '12' }], [], source).issues).toHaveLength(0);
});

it('按票合并同类缺尺寸问题，保留每个物料的原单位置，暂缓原因排除一般提醒', () => {
  const rows = [row, { ...row, drug_sap: '11' }];
  const review = describeReview(
    rows,
    [
      { row: 1, field: 'drug_sap', message: '缺少产品尺寸 10', master: 'pv' },
      { row: 2, field: 'drug_sap', message: '缺少产品尺寸 11', master: 'pv' },
    ],
    { source_rows: [80, 81], warnings: ['第 81 行备用联系方式待复核'] },
  );
  expect(review.affected).toHaveLength(1);
  expect(review.deferred).toHaveLength(1);
  const groups = [...review.deferred[0].problems.values()];
  expect(groups).toHaveLength(2);
  expect(groups[0].map(({ index }) => index)).toEqual([0, 1]);
  expect(review.cells.get('1:drug_sap')).toBe('缺少产品尺寸 11');
  expect(reasonCounts(review.deferred, 'deferred')).toEqual([['缺少尺寸', 1]]);
  expect(reasonCounts(review.affected)).toEqual([
    ['缺少尺寸', 1],
    ['提醒核实', 1],
  ]);
});
