import type { Bin } from './sceneModel';

const maxVariants = 10;

export function previewLayouts(bin: Bin): Bin[] {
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
    if (
      layout?.layout_source === 'packvium' &&
      layout.placements.length === bin.placements.length
    ) {
      if (bin.recommended_mode === `variant_${i}`) options.unshift(apply(layout));
      else options.push(apply(layout));
    }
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

export function timeline(bin: Bin) {
  const stops = [0];
  bin.placements.forEach((item, i) => {
    if (item.position_mm[2] !== bin.placements[i + 1]?.position_mm[2]) stops.push(i + 1);
  });
  return stops;
}
