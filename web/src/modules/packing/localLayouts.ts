import type { Bin, Item } from './Scene';
import type { SimulationParameters } from '@/services/api';

type Vec = Item['position_mm'];
const grid = (v: number) => Math.round(v * 100);
const top = (item: Item) => grid(item.position_mm[2]) + grid(item.oriented_size_mm[2]);

// Keep each orientation fixed. Each stack is contained within one disjoint floor rectangle.
function onFloor(bin: Bin): Item[] {
  const [width, depth, height] = bin.inner_size_mm.map(grid);
  const columns: Item[] = [],
    placed: Item[] = [],
    remaining: Item[] = [];
  let x = 0,
    y = 0,
    rowDepth = 0;
  const sorted = [...bin.placements].sort(
    (a, b) =>
      b.oriented_size_mm[1] - a.oriented_size_mm[1] ||
      b.oriented_size_mm[0] - a.oriented_size_mm[0],
  );
  for (const item of sorted) {
    const [w, d] = item.oriented_size_mm.map(grid);
    const wrap = x + w > width;
    if (y + (wrap ? rowDepth : 0) + d > depth) {
      remaining.push(item);
      continue;
    }
    if (wrap) {
      y += rowDepth;
      x = rowDepth = 0;
    }
    const next: Item = {
      ...item,
      position_mm: [x / 100, y / 100, 0],
      supported_by: ['FLOOR'],
      step: placed.length + 1,
    };
    placed.push(next);
    columns.push(next);
    x += w;
    rowDepth = Math.max(rowDepth, d);
  }
  if (columns.length <= bin.placements.filter((i) => i.position_mm[2] === 0).length)
    return bin.placements;
  for (const item of remaining) {
    const [w, d, h] = item.oriented_size_mm.map(grid);
    let index = -1;
    for (const [j, base] of columns.entries()) {
      if (
        grid(base.oriented_size_mm[0]) >= w &&
        grid(base.oriented_size_mm[1]) >= d &&
        top(base) + h <= height &&
        (index < 0 || top(base) < top(columns[index]))
      )
        index = j;
    }
    if (index < 0) return bin.placements;
    const base = columns[index];
    const next: Item = {
      ...item,
      position_mm: [base.position_mm[0], base.position_mm[1], top(base) / 100],
      supported_by: [base.instance_id],
      step: placed.length + 1,
    };
    placed.push(next);
    columns[index] = next;
  }
  return placed;
}

function center(items: Item[]) {
  const sum = [0, 0, 0];
  let total = 0;
  for (const item of items) {
    const size = item.oriented_size_mm;
    const volume = size[0] * size[1] * size[2];
    total += volume;
    for (let d = 0; d < 3; d++) sum[d] += volume * (item.position_mm[d] + size[d] / 2);
  }
  return sum.map((value) => value / total);
}

export function withPreviewLayouts(bin: Bin, rules: SimulationParameters['rules']): Bin {
  if (
    bin.recommended_mode !== undefined ||
    bin.layouts ||
    !bin.placements.length ||
    bin.placements.length > 1000
  )
    return bin;
  // An original placement alone cannot certify a new arrangement under custom constraints.
  if (
    rules?.boxes?.length ||
    Object.keys(rules?.products ?? {}).length ||
    bin.metrics.center_of_gravity_mm ||
    bin.checks.center_of_gravity === 'PASS'
  )
    return bin;
  const [w, d] = bin.inner_size_mm;
  function metrics(items: Item[]) {
    const base = items.filter((i) => i.position_mm[2] === 0);
    const [x, y, z] = center(items);
    return {
      floor_count: base.length,
      floor_ratio:
        base.reduce((a, i) => a + i.oriented_size_mm[0] * i.oriented_size_mm[1], 0) / (w * d),
      height_mm: Math.max(...items.map(top)) / 100,
      offset_mm: Math.hypot(x - w / 2, y - d / 2),
      center_height_mm: z,
    };
  }
  const floor = onFloor(bin);
  const c = center(floor);
  const shift = [w, d].map((extent, axis) => {
    const low = Math.min(...floor.map((i) => grid(i.position_mm[axis])));
    const high = Math.max(
      ...floor.map((i) => grid(i.position_mm[axis]) + grid(i.oriented_size_mm[axis])),
    );
    return Math.max(-low, Math.min(grid(extent) - high, grid(extent / 2 - c[axis])));
  });
  const balanced = floor.map((item) => {
    const [x, y, z] = item.position_mm;
    const position_mm: Vec = [(grid(x) + shift[0]) / 100, (grid(y) + shift[1]) / 100, z];
    return { ...item, position_mm };
  });
  return {
    ...bin,
    metrics: { ...bin.metrics, ...metrics(bin.placements) },
    layouts: {
      floor: { placements: floor, metrics: metrics(floor) },
      balanced: { placements: balanced, metrics: metrics(balanced) },
    },
  };
}
