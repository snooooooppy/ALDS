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

it('历史测算设置中的推荐策略和多箱开关不再进入编辑草稿', () => {
  const settings = {
    mode: 'enforce_3d',
    alpha: '0.8',
    strategy: 'cost',
    compare_multi_box_cost: false,
  } as CalculationSettings;
  expect(settingsDraft(settings)).toEqual({
    mode: 'enforce_3d',
    alpha: '0.8',
    durationEnabled: false,
    durationRules: [],
    products: [],
    boxes: [],
  });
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

it('关闭后保留多选的供应商和箱型，不混淆同名箱型', () => {
  const duration_limit = {
    enabled: false,
    rules: [
      {
        enabled: true,
        operator: 'le',
        hours: '18.75',
        boxes: [
          { supplier: '甲', box: 'VIP12' },
          { supplier: '乙', box: 'VIP12' },
        ],
      },
    ],
  };
  const draft = settingsDraft({
    alpha: '0.8',
    mode: 'scalar',
    rules: { duration_limit },
  } as CalculationSettings);
  expect(buildRules(draft)?.duration_limit).toEqual(duration_limit);
});
