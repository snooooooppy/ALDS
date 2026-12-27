import { ORDER_COLUMNS, orderFields, reservedInOrderId } from '@/config/orderColumns';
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
export function fieldError(key: Key, value: string) {
  if (key === 'qty')
    return /^\d+(?:\.0+)?$/.test(value.trim()) &&
      Number.isSafeInteger(Number(value)) &&
      Number(value) > 0
      ? ''
      : '数量必须为正整数';
  if (orderFields.some((field) => field === key) && reservedInOrderId.test(value))
    return '编号不能包含保留字符 |、/ 或 #';
  return required.includes(key) && (!value.trim() || value.trim().length > 128)
    ? '不能为空且最多 128 个字符'
    : '';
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
    keys = ORDER_COLUMNS.filter(({ key }) => fieldError(key, row[key] ?? '')).map(({ key }) => key);
    invalidByRow.set(row, keys);
  }
  return keys;
}
