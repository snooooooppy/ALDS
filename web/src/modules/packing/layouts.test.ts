import { expect, it } from 'vitest';
import { previewLayouts, timeline } from './layouts';
import type { Bin, Item } from './sceneModel';

const item: Item = {
  instance_id: '1-1',
  sap_code: 'A',
  rotation: 'XYZ',
  oriented_size_mm: [20, 20, 20],
  position_mm: [0, 0, 0],
  supported_by: ['FLOOR'],
  step: 1,
};
const original: Bin = {
  bin_id: '1',
  box_type: 'B',
  engine: 'Packvium 1.13.0',
  inner_size_mm: [100, 100, 100],
  temperature: 'T',
  revision: 1,
  schema_version: '1.1',
  sequence_mode: 'verified_loading',
  billing_volume_l: '1',
  unit_price: null,
  checks: {},
  placements: [item],
  metrics: {
    packed_count: 1,
    packed_volume_l: 0.008,
    geometric_utilization: 0.008,
    effective_utilization: 0.008,
  },
};
const compact = {
  layout_source: 'packvium',
  placements: [{ ...item, position_mm: [40, 40, 0] } satisfies Item],
  metrics: { offset_mm: 0 },
};

it('缺少有效重算布局时原样显示正式结果', () => {
  const bins: Bin[] = [
    original,
    { ...original, layouts: { compact }, layout_warning: '超时' },
    { ...original, layouts: { compact: { ...compact, layout_source: 'legacy' } } },
    { ...original, layouts: { variant_1: { ...compact, layout_source: 'legacy' } } },
    { ...original, layouts: { variant_1: { ...compact, placements: [] } } },
    { ...original, layouts: { compact: { ...compact, placements: original.placements } } },
  ];
  for (const bin of bins) {
    const result = previewLayouts([bin]);
    expect(result.views).toHaveLength(1);
    expect(result.views[0][0]).toBe(bin);
    expect(result.notice).toContain('暂无其他可行摆法');
  }
});

it('兼容旧版 compact 及正式坐标切换，保留原有计费指标', () => {
  const first = { ...original, layouts: { compact } };
  const { views } = previewLayouts([first]);
  expect(views[0][0].placements).toBe(compact.placements);
  expect(views[0][0].metrics).toEqual({ ...original.metrics, ...compact.metrics });
  expect(views[1][0]).toBe(first);
});

it('仅收到一种有效方式时保留它，不再追加正式坐标或兼容别名', () => {
  const { views, notice } = previewLayouts([
    { ...original, layouts: { compact, variant_1: compact } },
  ]);
  expect(views).toHaveLength(1);
  expect(views[0][0].placements).toBe(compact.placements);
  expect(notice).toContain('暂无其他可行摆法');
});

it('按编号顺序展示最多十种方式，不依赖键顺序', () => {
  const layouts = Object.fromEntries(
    Array.from({ length: 11 }, (_, i) => [
      'variant_' + (11 - i),
      { ...compact, placements: [{ ...item, position_mm: [11 - i, 0, 0] } satisfies Item] },
    ]),
  );
  const { views } = previewLayouts([{ ...original, layouts }]);
  expect(views.map(([bin]) => bin.placements[0].position_mm[0])).toEqual([
    1, 2, 3, 4, 5, 6, 7, 8, 9, 10,
  ]);
});

it('按方式最多的箱体切换，多种方式的箱体独立循环，其余不动', () => {
  const two = { variant_1: compact, variant_2: { ...compact, placements: original.placements } };
  const third = { ...compact, placements: [{ ...item, position_mm: [20, 40, 0] } satisfies Item] };
  const fixed = { ...original, bin_id: '3' };
  const { views, byBox, notice } = previewLayouts([
    { ...original, layouts: two },
    { ...original, bin_id: '2', layouts: { ...two, variant_3: third } },
    fixed,
  ]);
  expect(views).toHaveLength(3);
  expect(views[1][0]).toBe(byBox[0][1]);
  expect(views[2][0]).toBe(byBox[0][0]);
  expect(views[2][1].placements).toBe(third.placements);
  expect(views.every((bins) => bins[2] === fixed)).toBe(true);
  expect(notice).toContain('第 3 箱');
});

it('切换方式同步更新层数、播放节点、支撑关系和逐件清单', () => {
  const second = { ...item, instance_id: '1-2', step: 2 };
  const flat = [item, { ...second, position_mm: [20, 0, 0] } satisfies Item];
  const stacked = [
    item,
    { ...second, position_mm: [0, 0, 20], supported_by: ['1-1'] } satisfies Item,
  ];
  const layouts = {
    variant_1: { ...compact, placements: flat, metrics: { layer_count: 1 } },
    variant_2: { ...compact, placements: stacked, metrics: { layer_count: 2 } },
  };
  const { views } = previewLayouts([{ ...original, placements: flat, layouts }]);
  expect(views.map(([bin]) => bin.metrics.layer_count)).toEqual([1, 2]);
  expect(timeline(views[0]).stops).toEqual([0, 2]);
  const { stops, items } = timeline(views[1]);
  expect(stops).toEqual([0, 1, 2]);
  expect(items[1]).toEqual({ ...stacked[1], box: 0 });
});
