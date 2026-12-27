import type { CalculationSettings } from '@/services/api';
import { API_PREFIX, request } from '@/services/httpClient';

export const tabs = {
  pv: '产品包装尺寸',
  geo: '箱型规格',
  quotes: '供应商报价',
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
  quote_count?: number;
  quote_refs?: [string, string, string, number][];
};
export const kinds = Object.keys(tabs) as Tab[];
export const columns: Record<Tab, Row> = {
  quotes: {
    supplier_id: '供应商',
    origin_city: '起始城市',
    dest_city: '目的城市',
    temperature: '运输温区',
    box_id: '箱型',
    unit_price: '价格（元/箱）',
    duration_hours: '时效（h）',
  },
  geo: {
    supplier_id: '供应商',
    box_id: '箱型',
    inner_l_mm: '长（mm）',
    inner_w_mm: '宽（mm）',
    inner_h_mm: '高（mm）',
    temperature: '适用温区',
    volume: '有效容积（L）',
    enabled: '启用状态',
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
    zone_id: '温区编码',
    temperature: '温区标签',
    name: '温区名称',
    low: '温度下限（℃）',
    high: '温度上限（℃）',
    note: '防混装隔离说明',
    enabled: '启用状态',
  },
};

export const keys: Record<Tab, string[]> = {
  pv: ['sap_code'],
  geo: ['supplier_id', 'box_id', 'temperature'],
  quotes: ['supplier_id', 'origin_city', 'dest_city', 'temperature', 'box_id'],
  zones: ['temperature'],
};
export const url = API_PREFIX + '/master';

// Local row IDs and calculated volumes never enter the business data or audit trail.
export function serialize(data: Tables, imported: WeakSet<Row>) {
  const rows = {} as Tables;
  const imported_keys: Partial<Record<Tab, string[]>> = {};
  for (const tab of kinds) {
    const fields = Object.keys(columns[tab]).filter((k) => k !== 'volume');
    rows[tab] = data[tab].map((r) => Object.fromEntries(fields.map((k) => [k, r[k] ?? ''])));
    const list = data[tab].filter((r) => imported.has(r)).map((r) => identity(tab, r));
    if (list.length) imported_keys[tab] = list;
  }
  return { data: rows, imported_keys };
}

export async function snapshot(
  base?: Snapshot,
  data?: Tables,
  settings?: CalculationSettings,
  imported = new WeakSet<Row>(),
  changes?: QuoteChanges,
) {
  const tables = data && serialize(data, imported);
  const changedTables =
    base && data && tables
      ? Object.fromEntries(
          kinds
            .filter((k) => k !== 'quotes' && data[k] !== base.data[k])
            .map((k) => [k, tables.data[k]]),
        )
      : undefined;
  const result = await request<Snapshot>(
    url,
    base
      ? {
          method: 'PUT',
          timeoutMs: 120000,
          headers: { 'X-ALDS-Workspace': base.workspace, 'X-ALDS-Page': '1' },
          body: {
            revision: base.revision,
            settings,
            ...tables,
            ...(changes && tables ? { quote_changes: changes, data: changedTables } : {}),
          },
        }
      : { headers: { 'X-ALDS-Page': '1' } },
  );
  for (const k of kinds) result.data[k].forEach((r, i) => (r.id = k + i));
  return result;
}

const dimensions = {
  geo: ['inner_l_mm', 'inner_w_mm', 'inner_h_mm'],
  pv: ['length_mm', 'width_mm', 'height_mm'],
};
export function size(r: Row) {
  const values = dimensions.geo.map((k) => r[k]);
  return values.every((v) => +v > 0) ? values.join(' × ') + ' mm' : '待补有效内尺寸';
}
export function volume(r: Row, tab: Tab) {
  if (tab !== 'pv' && tab !== 'geo') return '—';
  const liters = dimensions[tab].reduce((v, k) => v * Number(r[k]), 1) / 1e6;
  return liters > 0 ? liters.toLocaleString('en-US', { maximumFractionDigits: 12 }) : '—';
}
export function blank(tab: Tab, r: Row = {}): Row {
  const row: Row = { ...r, id: crypto.getRandomValues(new Uint32Array(4)).join('-') };
  if (tab === 'zones' || tab === 'geo') row.enabled ??= '1';
  return row;
}
export async function preview(tab: Tab, file: File, signal: AbortSignal) {
  const form = new FormData();
  form.append('file', file);
  const rows = await request<Row[]>(url + '/' + tab + '/preview', {
    method: 'POST',
    body: form,
    signal,
  });
  return rows.map((r) => blank(tab, r));
}
export const numeric = (k: string) =>
  k.endsWith('_mm') ||
  k === 'duration_hours' ||
  ['unit_price', 'low', 'high', 'volume'].includes(k);
export const active = (data: Tables) => [
  ...new Set(
    data.zones
      .filter((z) => z.enabled === '1')
      .map((z) => z.temperature?.trim())
      .filter(Boolean),
  ),
];
export const suppliers = (data: Tables) =>
  [
    ...new Set(
      data.geo
        .filter((b) => b.enabled !== '0')
        .map((r) => r.supplier_id?.trim())
        .filter(Boolean),
    ),
  ].sort();

export function identity(tab: Tab, row: Row) {
  return JSON.stringify(
    keys[tab].map((k) => {
      const value = row[k]?.trim() ?? '';
      return k.endsWith('_city') && value.length > 2 ? value.replace(/市$/, '') : value;
    }),
  );
}

function missingDimensions(tab: 'pv' | 'geo', row: Row) {
  return dimensions[tab].some((k) => !(+row[k] > 0));
}

// Compare by SAP, since imported rows and recreated rows get new local IDs.
export function dimensionLossWarning(before: Row[], after: Row[]) {
  const complete = new Set(
    before
      .filter((r) => r.sap_code?.trim() && !missingDimensions('pv', r))
      .map((r) => r.sap_code.trim()),
  );
  const lost = new Set(
    after
      .filter((r) => missingDimensions('pv', r) && complete.has(r.sap_code?.trim()))
      .map((r) => r.sap_code.trim()),
  );
  if (!lost.size) return '';
  const examples = [...lost].slice(0, 5).join('、');
  return `${lost.size} 个 SAP 的有效尺寸将被零值或空值覆盖（${examples}${lost.size > 5 ? ' 等' : ''}）。相关商品需补齐尺寸后才能测算。`;
}

// A draft can be saved with missing business data. Only fully eligible rows can be used for packing.
export function pending(tab: Tab, rows: Row[], data: Tables) {
  const blocked = new Map<string, string>();
  if (tab === 'zones') return blocked;
  if (tab !== 'quotes') {
    for (const r of rows) {
      if (tab === 'geo' && r.enabled === '0') continue;
      if (missingDimensions(tab, r)) blocked.set(r.id, '待补尺寸');
    }
    return blocked;
  }
  const boxes = new Map(data.geo.map((b) => [identity('geo', b), b]));
  for (const r of rows) {
    const box = boxes.get(identity('geo', r));
    const reasons: string[] = [];
    if (!(+r.duration_hours > 0)) reasons.push('待补时效');
    if (!box) reasons.push('待补箱型');
    else if (box.enabled === '0') reasons.push('箱型已停用');
    else if (missingDimensions('geo', box)) reasons.push('箱型待补尺寸');
    if (reasons.length) blocked.set(r.id, reasons.join('，'));
  }
  return blocked;
}

export function calculationStatus(
  tab: Tab,
  r: Row,
  errors: Map<string, Row>,
  blocked: Map<string, string>,
) {
  if (tab === 'geo' && r.enabled === '0') return '不参与';
  if (errors.has(r.id)) return '待修正';
  return blocked.get(r.id) ?? '可用';
}

export function enabledLabel(row: Row, original?: Row) {
  const changed = original && original.enabled !== row.enabled;
  return (changed ? '待' : '已') + (row.enabled === '1' ? '启用' : '停用');
}

export function removalAction(tab: Tab, row: Row, personal: boolean, preview = false) {
  if (preview) return '从本次导入移除';
  if (!row.id.startsWith(tab)) return '删除新增行';
  if (!personal) return '删除';
  if (tab === 'zones' || tab === 'geo') return null;
  return '停用';
}

export function zoneReferences(data: Tables, refs?: Snapshot['quote_refs'], known: Row[] = []) {
  const counts = new Map<string, number>();
  const add = (temperature: string, n: number) => {
    const zone = temperature?.trim();
    if (zone) counts.set(zone, (counts.get(zone) ?? 0) + n);
  };
  for (const rows of [data.pv, data.geo, data.quotes]) for (const r of rows) add(r.temperature, 1);
  if (refs) {
    for (const [, , temperature, n] of refs) add(temperature, n);
    for (const row of known) add(row.temperature, -1);
  }
  return counts;
}

export function referenceWarning(
  tab: Tab,
  rows: Row[],
  data: Tables,
  refs?: Snapshot['quote_refs'],
  known: Row[] = [],
) {
  // Only touched rows are present in a paged draft. Subtract their original
  // references from the published totals before counting draft replacements.
  function quoteCount(matches: (r: Row) => boolean) {
    const changed = data.quotes.filter(matches).length;
    if (!refs) return changed;
    return (
      changed -
      known.filter(matches).length +
      refs.reduce(
        (sum, [supplier_id, box_id, temperature, n]) =>
          sum + (matches({ supplier_id, box_id, temperature }) ? n : 0),
        0,
      )
    );
  }
  if (tab === 'geo') {
    const ids = new Set(rows.map((r) => identity('geo', r)));
    const count = quoteCount((q) => ids.has(identity('geo', q)));
    if (count) return '所选箱型正被供应商报价引用，共 ' + count + ' 条。请先调整相关报价。';
  }
  if (tab === 'zones') {
    const zones = new Set(rows.map((r) => r.temperature?.trim()).filter(Boolean));
    const links = zoneReferences(data, refs, known);
    const count = [...zones].reduce((n, z) => n + (links.get(z) ?? 0), 0);
    if (count) return '所选温区被 ' + count + ' 条箱型、报价或物料记录引用，请先解除引用。';
  }
  return '';
}

export function issues(
  tab: Tab,
  rows: Row[],
  data: Tables,
  { importing = false, saved = data }: { importing?: boolean; saved?: Tables } = {},
) {
  const missingDurations = new Set(
    tab === 'quotes'
      ? saved.quotes.filter((q) => !q.duration_hours?.trim()).map((q) => identity('quotes', q))
      : [],
  );
  const errors = new Map<string, Row>(),
    seen = new Map<string, string>(),
    zones = new Set(active(data));
  for (const r of rows) {
    const e: Row = {};
    const id = identity(tab, r);
    for (const k of Object.keys(columns[tab])) {
      const v = r[k]?.trim() ?? '';
      if (k === 'volume' || k === 'zone_id') continue;
      if (!v) {
        if (k.endsWith('_mm')) continue;
        if (k === 'duration_hours' && missingDurations.has(id)) continue;
        if (
          tab === 'zones' &&
          (k === 'note' ||
            (r.temperature?.trim() === '干冰' &&
              ['low', 'high'].includes(k) &&
              !r.low?.trim() &&
              !r.high?.trim()))
        )
          continue;
        e[k] = '必填项';
        continue;
      }
      if (v.length > 256) e[k] = '最多 256 个字符';
      else if (numeric(k) && (!/^-?\d+(\.\d{1,32})?$/.test(v) || !Number.isFinite(+v)))
        e[k] = '请输入有效数字';
      else if (k.endsWith('_mm') && (+v < 0 || +v > 100000 || !/^[0-9]+(\.\d{1,2}0*)?$/.test(v)))
        e[k] = '须为非负数，最多两位小数且不超过 100000';
      else if (k === 'duration_hours' && (+v <= 0 || +v > 1e12))
        e[k] = '时效须大于 0 且不超过 10¹²';
      else if (k === 'unit_price' && (+v <= 0 || +v > 1e12)) e[k] = '金额须大于 0 且不超过 10¹²';
      else if (k === 'unit_price' && !/^\d+(\.\d{1,3}0*)?$/.test(v))
        e[k] = '价格最多保留三位小数，请修正';
      else if (k === 'temperature' && tab === 'zones' && /[|,"]/.test(v))
        e[k] = '标签不能含竖线、英文逗号或双引号';
      else if (['supplier_id', 'sap_code', 'box_id'].includes(k) && v === '*') e[k] = '标识符无效';
      else if (k === 'box_id' && v.includes(',')) e[k] = '不能包含英文逗号';
      else if (k === 'high' && +v <= +r.low) e[k] = '上限须大于下限';
      else if (k === 'temperature' && tab !== 'zones' && !zones.has(v)) e[k] = '请选择已启用温区';
      else if (k.endsWith('_city') && /(省|自治区)$/.test(v)) e[k] = '请填写具体城市';
      else if (k === 'enabled' && !['1', '0'].includes(v)) e[k] = '请选择启用或停用';
      else if (['supplier_id', 'sap_code', 'box_id'].includes(k) && v.length > 128)
        e[k] = '最多 128 个字符';
    }
    if (!importing && keys[tab].every((k) => r[k]?.trim())) {
      const previous = seen.get(id);
      if (previous) {
        const field = keys[tab].at(-1)!;
        e[field] ??= '业务键重复';
        errors.set(previous, { [field]: '业务键重复', ...errors.get(previous) });
      }
      seen.set(id, r.id);
    }
    if (Object.keys(e).length) errors.set(r.id, e);
  }
  return errors;
}

export type QuoteChanges = { edits: Record<string, Row | null>; added: Row[] };
export function quoteChanges(original: Row[], current: Row[], dirty: Set<string>): QuoteChanges {
  const rows = new Map(current.map((r) => [r.id, r]));
  const edits: QuoteChanges['edits'] = {};
  for (const r of original)
    if (!rows.has(r.id) || dirty.has(r.id)) edits[r.id] = rows.get(r.id) ?? null;
  return { edits, added: current.filter((r) => !r.id.startsWith('quotes')) };
}
