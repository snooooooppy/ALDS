import type { Bin } from './sceneModel';

const maxVariants = 10;

function optionsForBin(bin: Bin): Bin[] {
  const layouts = bin.layouts;
  if (!layouts || bin.layout_warning) return [bin];

  function apply(layout: NonNullable<Bin['layouts']>[string]): Bin {
    return {
      ...bin,
      placements: layout.placements,
      metrics: { ...bin.metrics, ...layout.metrics },
    };
  }

  // The server numbers distinct, verified layouts in presentation order.
  // Legacy aliases such as compact and layered may reference the same result.
  const options: Bin[] = [];
  for (let i = 1; i <= maxVariants; i++) {
    const layout = layouts[`variant_${i}`];
    if (layout?.layout_source === 'packvium' && layout.placements.length === bin.placements.length)
      options.push(apply(layout));
  }
  if (options.length) return options;

  // Older bin details only supplied the recomputed and billed coordinates.
  const compact = layouts.compact;
  if (compact?.layout_source !== 'packvium' || compact.placements.length !== bin.placements.length)
    return [bin];
  const same = compact.placements.every((p, i) => {
    const original = bin.placements[i];
    return (
      original.sap_code === p.sap_code &&
      original.oriented_size_mm.every((v, d) => v === p.oriented_size_mm[d]) &&
      original.position_mm.every((v, d) => v === p.position_mm[d])
    );
  });
  return same ? [bin] : [apply(compact), bin];
}

export function previewLayouts(source: Bin[]) {
  const byBox = source.map(optionsForBin);
  const count = Math.max(1, ...byBox.map((options) => options.length));
  // Cycle each carton independently. A carton with only one layout stays put.
  const views = Array.from({ length: count }, (_, i) =>
    byBox.map((options) => options[i % options.length]),
  );
  const fixed = byBox.flatMap((options, i) => (options.length === 1 ? [i + 1] : []));
  let notice = '';
  if (count === 1) notice = '暂无其他可行摆法';
  else if (fixed.length > 4) notice = fixed.length + ' 箱保持不变';
  else if (fixed.length) notice = '第 ' + fixed.join('、') + ' 箱保持不变';
  return { byBox, views, notice };
}

// Each bin retains its own coordinates, step numbers and support graph.
export function timeline(bins: Bin[]) {
  const starts: number[] = [];
  const stops = [0];
  const items = bins.flatMap((bin, box) => {
    const start = stops[stops.length - 1];
    starts.push(start);
    return bin.placements.map((item, i) => {
      if (item.position_mm[2] !== bin.placements[i + 1]?.position_mm[2]) stops.push(start + i + 1);
      return { ...item, box };
    });
  });
  return { starts, stops, items };
}
