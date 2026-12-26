import { columns, keys, tabs, type Tab } from './center';

export const tableNames = { ...tabs, cap: '装箱限制', settings: '高级测算设置' };
export type MasterTable = keyof typeof tableNames;
const names: Record<string, string> = {
  max_qty: '单箱数量上限',
  supplier_id: '供应商',
  box_id: '箱型',
  sap_code: '物料编码',
  strategy: '选箱策略',
  alpha: '容积折减系数',
  mode: '预览与校验方式',
  rules: '装箱规则',
  rotations: '允许方向',
  max_above_g: '上方载荷（g）',
  weight_g: '单重（g）',
  max_layers: '叠放层数',
  max_payload_g: '最大载重（g）',
  reserved_height_mm: '顶部预留（mm）',
  max_offset_mm: '重心偏移（mm）',
  duration_limit: '箱型时效限制',
  enabled: '启用状态',
  supplier: '供应商',
  box: '箱型',
  temperature: '温区',
  products: '产品规则',
  boxes: '箱型规则',
  operator: '时效条件',
  hours: '小时数',
  upper: '上限',
  upper_hours: '上限小时数',
};
const modes: Record<string, string> = {
  enforce_3d: '三维强校验',
  shadow_3d: '三维检查',
  preview_3d: '三维预览',
  scalar: '标量模式',
};
const conditions: Record<string, string> = {
  gt: '超过',
  lt: '低于',
  le: '不超过',
  ge: '不低于',
  eq: '等于',
  ne: '不等于',
  between: '区间含两端',
  left_open: '区间仅含上限',
  right_open: '区间仅含下限',
  open: '区间不含两端',
};
export function fieldLabel(kind: MasterTable, key: string) {
  return columns[kind as Tab]?.[key] ?? names[key] ?? key;
}
export function masterValue(key: string, value: unknown): string {
  if (value === null || value === undefined || value === '') return '空';
  if (key === 'enabled') return value === '1' || value === true ? '已启用' : '已停用';
  if (key === 'mode') return modes[String(value)] ?? String(value);
  if (key === 'operator') return conditions[String(value)] ?? String(value);
  if (key === 'strategy' && value === 'cost') return '整票成本优先';
  if (key === 'unit_price') return '¥' + String(value);
  if (Array.isArray(value)) return value.map((v) => masterValue('', v)).join('、') || '无';
  if (typeof value === 'object')
    return (
      Object.entries(value)
        .map(([k, v]) => (names[k] ?? k) + ' ' + masterValue(k, v))
        .join('，') || '无'
    );
  return String(value);
}
export function identifyingFields(kind: MasterTable) {
  if (kind === 'zones') return ['zone_id'];
  if (kind === 'cap') return ['supplier_id', 'box_id', 'sap_code'];
  return keys[kind as Tab] ?? [];
}
