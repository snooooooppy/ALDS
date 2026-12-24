import type { CalculationSettings, SimulationParameters } from '@/services/api';
export const defaultRotations = ['XYZ', 'YXZ', 'XZY', 'ZXY'] as const;
export const rotations = [...defaultRotations, 'YZX', 'ZYX'] as const;
type Orientation = (typeof rotations)[number];
type Product = {
  sap: string;
  directions: Orientation[];
  weight: string;
  above: string;
  layers: string;
};
type Box = {
  supplier: string;
  box: string;
  zone: string;
  payload: string;
  height: string;
  offset: string;
};
export type RuleDraft = {
  durationEnabled?: boolean;
  durationRules?: {
    enabled: boolean;
    operator: 'gt' | 'ge' | 'eq' | 'ne' | 'lt' | 'le';
    hours: string;
    boxes: string[];
  }[];
  products: Product[];
  boxes: Box[];
};
function amount(text: string, label: string, min: number) {
  if (!text.trim()) return null;
  const n = Number(text);
  if (!Number.isSafeInteger(n) || n < min) throw new Error(label + '须为不小于 ' + min + ' 的整数');
  return n;
}
export function buildRules(draft: RuleDraft): SimulationParameters['rules'] {
  const seen = new Set<string>();
  const products = Object.fromEntries(
    draft.products.map((r, i) => {
      const sap = r.sap.trim(),
        name = '产品规则 ' + (i + 1) + ' · ';
      if (!sap || seen.has(sap)) throw new Error(name + '请填写不重复的 SAP 编码');
      if (!r.directions.length) throw new Error(name + '请至少选择一个允许方向');
      seen.add(sap);
      return [
        sap,
        {
          rotations: r.directions,
          weight_g: amount(r.weight, name + '单重', 1),
          max_above_g: amount(r.above, name + '上方载荷', 0),
          max_layers: amount(r.layers, name + '最大层位', 1),
        },
      ] as const;
    }),
  );
  const keys = new Set<string>();
  const boxes = draft.boxes.map((r, i) => {
    const name = '箱型规则 ' + (i + 1) + ' · ',
      box = r.box.trim();
    const key = JSON.stringify([r.supplier, box, r.zone]);
    if (!box || !r.zone || !r.supplier) throw new Error(name + '请补全承运商、箱型和温区');
    if (keys.has(key)) throw new Error(name + '该承运商、箱型与温区组合已存在');
    keys.add(key);
    return {
      supplier: r.supplier,
      box,
      temperature: r.zone,
      max_payload_g: amount(r.payload, name + '最大载重', 1),
      reserved_height_mm: amount(r.height, name + '顶部预留', 0) ?? 0,
      max_offset_mm: amount(r.offset, name + '重心偏移', 0),
    };
  });
  const rules = (draft.durationRules ?? []).map((row) => ({
    ...row,
    boxes: row.boxes.map((key) => {
      const [supplier, box] = JSON.parse(key) as [string, string];
      return { supplier, box };
    }),
  }));
  return {
    duration_limit: { enabled: draft.durationEnabled ?? false, rules },
    products,
    boxes,
  };
}

export type SettingsDraft = RuleDraft & Pick<CalculationSettings, 'mode'> & { alpha: string };
export function settingsDraft({ alpha, mode, rules }: CalculationSettings): SettingsDraft {
  return {
    alpha: String(alpha),
    durationEnabled: rules?.duration_limit?.enabled ?? false,
    durationRules: (rules?.duration_limit?.rules ?? []).map((row) => ({
      enabled: row.enabled ?? true,
      operator: row.operator,
      hours: String(row.hours),
      boxes: row.boxes.map(({ supplier, box }) => JSON.stringify([supplier, box])),
    })),
    mode,
    products: Object.entries(rules?.products ?? {}).map(([sap, r]) => ({
      sap,
      directions: r.rotations,
      weight: String(r.weight_g ?? ''),
      above: String(r.max_above_g ?? ''),
      layers: String(r.max_layers ?? ''),
    })),
    boxes: (rules?.boxes ?? []).map((r) => ({
      supplier: r.supplier,
      box: r.box,
      zone: r.temperature,
      payload: String(r.max_payload_g ?? ''),
      height: String(r.reserved_height_mm || ''),
      offset: String(r.max_offset_mm ?? ''),
    })),
  };
}
