import { ORDER_COLUMNS, orderKey } from '@/config/orderColumns';
import type { OrderRow, ReviewLine } from '@/services/api';
export type Draft = Omit<OrderRow, 'qty'> & { qty: string };
export type Key = keyof Draft;
export const core: Key[] = [
  'plan_id',
  'center_id',
  'submitter',
  'hospital_name',
  'drug_sap',
  'drug_name',
  'zone_raw',
  'qty',
];
const required: Key[] = [
  ...core.filter((key) => key !== 'submitter'),
  'center_sap',
  'unit',
  'hospital_city',
];
export const defaultHidden = ORDER_COLUMNS.filter((c) => !core.includes(c.key)).map((c) => c.key);
export const labels: Partial<Record<Key, string>> = {
  submitter: '申请人',
  drug_name: '药品名称',
  drug_sap: 'SAP 编码',
  zone_raw: '温区',
};
export function invalid(key: Key, value: string) {
  if (key === 'qty')
    return (
      !/^\d+(?:\.0+)?$/.test(value.trim()) ||
      !Number.isSafeInteger(Number(value)) ||
      Number(value) <= 0
    );
  return required.includes(key) && (!value.trim() || value.trim().length > 128);
}

// Draft rows are immutable. Keep the remote payload stable for edits to unrelated fields.
function reviewLine({
  plan_id,
  center_id,
  center_sap,
  drug_sap,
  unit,
  hospital_city,
  hospital_address,
  arrival_time,
  zone_raw,
}: Draft): ReviewLine {
  return {
    plan_id,
    center_id,
    center_sap,
    drug_sap,
    unit,
    hospital_city,
    hospital_address,
    arrival_time,
    zone_raw,
  };
}

type Projection = { rows: Draft[]; lines: ReviewLine[] };
export function projectDraft(rows: Draft[], previous?: Projection): Projection {
  if (!previous || rows.length !== previous.rows.length)
    return { rows, lines: rows.map(reviewLine) };
  let lines = previous.lines;
  rows.forEach((row, i) => {
    if (row === previous.rows[i]) return;
    const next = reviewLine(row);
    if ((Object.keys(next) as (keyof ReviewLine)[]).every((key) => next[key] === lines[i][key]))
      return;
    if (lines === previous.lines) lines = lines.slice();
    lines[i] = next;
  });
  return { rows, lines };
}

const changedFields = new WeakMap<Draft, { original: OrderRow; keys: Key[] }>();
export function changedKeys(row: Draft, original: OrderRow) {
  const cached = changedFields.get(row);
  if (cached?.original === original) return cached.keys;
  const keys = ORDER_COLUMNS.filter(
    ({ key }) => (row[key] ?? '') !== String(original[key] ?? ''),
  ).map(({ key }) => key);
  changedFields.set(row, { original, keys });
  return keys;
}

const invalidByRow = new WeakMap<Draft, Key[]>();
export function invalidFields(row: Draft) {
  let keys = invalidByRow.get(row);
  if (!keys) {
    keys = ORDER_COLUMNS.filter(({ key }) => invalid(key, row[key] ?? '')).map(({ key }) => key);
    invalidByRow.set(row, keys);
  }
  return keys;
}

export function firstError(rows: Draft[]) {
  for (const [i, row] of rows.entries()) {
    const key = invalidFields(row)[0];
    if (!key) continue;
    const label = ORDER_COLUMNS.find((c) => c.key === key)!.label;
    return {
      index: i,
      key,
      message:
        '第 ' +
        (i + 1) +
        ' 行' +
        label +
        (key === 'qty' ? '必须为正整数' : '不能为空且最多 128 个字符'),
    };
  }
}

// A single flagged line holds the whole ticket, but not other centers with the same plan ID.
export function eligiblePlans(lines: ReviewLine[], issues: { row: number }[]) {
  const tickets = new Map(lines.map((line) => [orderKey(line), line.plan_id.trim()]));
  for (const { row } of issues) {
    const line = lines[row - 1];
    if (line) tickets.delete(orderKey(line));
  }
  return [...tickets.values()];
}
