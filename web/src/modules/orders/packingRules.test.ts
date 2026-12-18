import { expect, it } from 'vitest';
import type { CalculationSettings } from '@/services/api';
import { buildRules, settingsDraft, type RuleDraft } from './packingRules';

const product: RuleDraft['products'][number] = {
  sap: ' 001 ',
  directions: ['XYZ'],
  weight: '',
  above: '0',
  layers: '1',
};
const box = { supplier: 'A', box: 'B', zone: '冷藏', payload: '100', height: '', offset: '0' };

it('旧设置默认关闭多箱比价，其他策略也保留已保存的开关', () => {
  const legacy = { alpha: '0.8', mode: 'enforce_3d', strategy: 'cost' } as CalculationSettings;
  expect(settingsDraft(legacy).compare_multi_box_cost).toBe(false);
  for (const strategy of ['boxes', 'cost', 'balanced'] as const) {
    const draft = settingsDraft({ ...legacy, strategy, compare_multi_box_cost: true });
    expect(draft.compare_multi_box_cost).toBe(true);
  }
});

it('保留编码前导零，区分未设限和零载荷', () => {
  const result = buildRules({ products: [product], boxes: [box] });
  expect(result).toMatchObject({
    products: { '001': { weight_g: null, max_above_g: 0, max_layers: 1 } },
    boxes: [{ max_payload_g: 100, reserved_height_mm: 0, max_offset_mm: 0 }],
  });
});
it('拒绝重复的产品和箱型规则', () => {
  expect(() => buildRules({ products: [product, { ...product, sap: '001' }], boxes: [] })).toThrow(
    '不重复',
  );
  expect(() => buildRules({ products: [], boxes: [box, { ...box, box: ' B ' }] })).toThrow(
    '组合已存在',
  );
});
it('拒绝空方向、零单重及非整数预留高度', () => {
  expect(() => buildRules({ products: [{ ...product, directions: [] }], boxes: [] })).toThrow(
    '允许方向',
  );
  expect(() => buildRules({ products: [{ ...product, weight: '0' }], boxes: [] })).toThrow('单重');
  expect(() => buildRules({ products: [], boxes: [{ ...box, height: '1.5' }] })).toThrow(
    '顶部预留',
  );
});
