import type { CalculationSettings } from '@/services/api';
import { API_PREFIX, request } from '@/services/httpClient';
export const tabs = {
  quotes: '供应商报价',
  geo: '箱型规格',
  pv: '产品包装尺寸',
  zones: '运输温区',
};
export type Tab = keyof typeof tabs;
export type Row = Record<string, string>;
export type Tables = Record<Tab, Row[]>;
export type BoxOption = { supplier: string; box: string; temperature: string };
export type Snapshot = {
  settings: CalculationSettings;
  box_options: BoxOption[];
  revision: string;
  workspace: string;
  sample: boolean;
  data: Tables;
};
export const kinds = Object.keys(tabs) as Tab[];
export const columns: Record<Tab, Row> = {
  quotes: {
    supplier_id: '物流承运商',
    origin_city: '起始城市',
    dest_city: '目的城市',
    temperature: '运输温区',
    box_ref: '箱型规格',
    unit_price: '价格（元）',
  },
  geo: {
    inner_l_mm: '长（mm）',
    inner_w_mm: '宽（mm）',
    inner_h_mm: '高（mm）',
    temperature: '适用温区',
    volume: '理论容积（L）',
  },
  pv: {
    sap_code: '物料编码',
    name: '药品/物料名称',
    temperature: '默认存储温区',
    length_mm: '长（mm）',
    width_mm: '宽（mm）',
    height_mm: '高（mm）',
    volume: '单件体积（L）',
  },
  zones: {
    temperature: '温区标签',
    name: '温区名称',
    low: '温度下限（℃）',
    high: '温度上限（℃）',
    note: '防混装隔离说明',
    enabled: '是否启用',
  },
};
export const url = API_PREFIX + '/master';
export async function snapshot(base?: Snapshot, data?: Tables, settings?: CalculationSettings) {
  const result = await request<Snapshot>(
    url,
    base
      ? {
          method: 'PUT',
          headers: { 'X-ALDS-Workspace': base.workspace },
          body: { revision: base.revision, data, settings },
        }
      : {},
  );
  for (const k of kinds) result.data[k].forEach((r, i) => (r.id = k + i));
  for (const row of result.data.quotes) row.unit_price = Number(row.unit_price).toFixed(2);
  return result;
}
export function size(r: Row) {
  return [r.inner_l_mm, r.inner_w_mm, r.inner_h_mm].join(' × ') + ' mm';
}
export function volume(r: Row, tab: Tab) {
  const dims = Object.keys(columns[tab]).filter((k) => k.endsWith('_mm'));
  const liters = dims.reduce((v, k) => v * Number(r[k]), 1) / 1e6;
  return liters > 0
    ? Number(liters.toPrecision(6)).toLocaleString('en-US', { maximumFractionDigits: 12 })
    : '—';
}
function normalize(s: string) {
  return s.replace(/\s|mm/gi, '').replace(/[xX*＊]/g, '×');
}
export function blank(tab: Tab, r: Row = {}, boxes: Row[] = []): Row {
  const id = crypto.randomUUID();
  const row: Row = { enabled: '1', ...r, id };
  if (tab === 'geo') row.box_ref = id;
  if (tab === 'quotes' && r.box_ref)
    row.box_ref =
      boxes.find(
        (b) => b.temperature === r.temperature && normalize(size(b)) === normalize(r.box_ref),
      )?.box_ref ?? r.box_ref;
  return row;
}
export async function preview(tab: Tab, file: File, boxes: Row[]) {
  const form = new FormData();
  form.append('file', file);
  return (await request<Row[]>(url + '/' + tab + '/preview', { method: 'POST', body: form })).map(
    (r) => blank(tab, r, boxes),
  );
}
export const numeric = (k: string) =>
  k.endsWith('_mm') || ['unit_price', 'low', 'high', 'volume'].includes(k);
export const active = (data: Tables) =>
  data.zones
    .filter((z) => z.enabled === '1')
    .map((z) => z.temperature)
    .filter(Boolean);
export function references(q: Row) {
  return q.box_ref ? [q.box_ref] : (q.links?.split(',').filter(Boolean) ?? []);
}
export function issues(
  tab: Tab,
  rows: Row[],
  data: Tables,
  original: Map<string, Row>,
  importing = false,
) {
  const errors = new Map<string, Row>(),
    seen = new Set<string>(),
    zones = new Set(active(data));
  const boxes = new Map(data.geo.map((r) => [r.box_ref, r.temperature]));
  const routes = new Set<string>();
  const ordered = importing
    ? [...data[tab], ...rows]
    : [
        ...rows.filter((r) => original.get(r.id) === r),
        ...rows.filter((r) => original.get(r.id) !== r),
      ];
  for (const r of ordered) {
    const e: Row = {},
      old = original.get(r.id);
    for (const k of Object.keys(columns[tab])) {
      const v = r[k]?.trim() ?? '';
      if (k === 'volume' || (k === 'box_ref' && r.volume_range && !v && !old?.box_ref)) continue;
      if (!v) {
        if (
          tab === 'pv' &&
          old &&
          !old[k] &&
          old.sap_code === r.sap_code &&
          ['name', 'temperature'].includes(k)
        )
          continue;
        e[k] =
          k === 'box_ref' && r.temperature && !data.geo.some((b) => b.temperature === r.temperature)
            ? '请先维护对应温区的箱型'
            : '必填项';
        continue;
      }
      if (numeric(k) && (!/^-?\d+(\.\d+)?$/.test(v) || !Number.isFinite(+v)))
        e[k] = '请输入有效数字';
      else if (k.endsWith('_mm') && (+v <= 0 || +v > 100000 || !/^[0-9]+(\.\d{1,2})?$/.test(v)))
        e[k] = '须为正数，最多两位小数且不超过 100000';
      else if (k === 'unit_price' && (!/^\d+(\.\d{1,2})?$/.test(v) || +v > 1e12))
        e[k] = '非负金额，最多两位小数';
      else if (k === 'temperature' && tab === 'zones' && /[|,"]/.test(v))
        e[k] = '标签不能含竖线、英文逗号或双引号';
      else if (k === 'supplier_id' && v === '*') e[k] = '请填写实际承运商名称';
      else if (k === 'high' && +v <= +r.low) e[k] = '上限须大于下限';
      else if (k === 'temperature' && tab !== 'zones' && !zones.has(v)) e[k] = '请选择已启用温区';
      else if (k === 'box_ref' && boxes.get(v) !== r.temperature) e[k] = '请选择该温区的箱型';
      else if (k.endsWith('_city') && /(省|自治区)$/.test(v)) e[k] = '请填写具体城市';
      else if (k === 'enabled' && !['1', '0'].includes(v)) e[k] = '请选择启用或停用';
      else if (['supplier_id', 'sap_code'].includes(k) && v.length > 128) e[k] = '最多 128 个字符';
    }
    const keys = {
      quotes: ['supplier_id', 'origin_city', 'dest_city', 'temperature', 'box_ref'],
      geo: ['temperature', 'inner_l_mm', 'inner_w_mm', 'inner_h_mm'],
      pv: ['sap_code'],
      zones: ['temperature'],
    }[tab];
    const identity = JSON.stringify(
      keys.map((k) =>
        k === 'box_ref' && !r[k]
          ? r.volume_range
          : numeric(k)
            ? +r[k]
            : r[k]?.trim().replace(k.endsWith('_city') ? /市$/ : /$/, ''),
      ),
    );
    if (tab === 'quotes') {
      for (const ref of references(r)) {
        const route = JSON.stringify([
          r.supplier_id,
          r.temperature,
          r.origin_city?.replace(/市$/, ''),
          r.dest_city?.replace(/市$/, ''),
          ref,
        ]);
        if (routes.has(route)) e.box_ref = '该线路已有相同箱型报价';
        routes.add(route);
      }
    }
    if (seen.has(identity) && !Object.keys(e).length) e[keys.at(-1)!] = '与已有记录重复';
    seen.add(identity);
    if (Object.keys(e).length) errors.set(r.id, e);
  }
  if (importing) for (const r of data[tab]) errors.delete(r.id);
  return errors;
}
