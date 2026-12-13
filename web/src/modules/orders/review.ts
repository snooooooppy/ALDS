import { ORDER_COLUMNS } from '@/config/orderColumns';
import type { OrderRow } from '@/services/api';
export type Draft = Omit<OrderRow, 'qty'> & { qty: string };
export type Key = keyof Draft;
export const core: Key[] = [
  'submitter',
  'plan_id',
  'center_id',
  'hospital_name',
  'drug_sap',
  'drug_name',
  'zone_raw',
  'qty',
];
const required: Key[] = [...core.slice(1), 'center_sap', 'unit', 'hospital_city'];
export const defaultHidden = ORDER_COLUMNS.filter((c) => !core.includes(c.key)).map((c) => c.key);
export const labels: Partial<Record<Key, string>> = {
  submitter: '申请人',
  drug_name: '药品名称',
  drug_sap: 'SAP 编码',
  zone_raw: '温区',
};
export function invalid(key: Key, value: string) {
  if (key === 'qty') return !/^[1-9]\d*$/.test(value) || !Number.isSafeInteger(Number(value));
  return required.includes(key) && (!value.trim() || value.trim().length > 128);
}
export function firstError(rows: Draft[]) {
  for (const [i, row] of rows.entries())
    for (const { key, label } of ORDER_COLUMNS)
      if (invalid(key, row[key] ?? ''))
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
