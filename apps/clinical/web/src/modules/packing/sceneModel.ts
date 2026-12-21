import type { PackingBin as Bin, PackingItem as Item } from '@/services/api';
import { show as visible, type Bin as Container } from '@alds/packing/model';
export { originalSize, belowCut } from '@alds/packing/model';
export type { Bin, Item };
export function toScene(bin: Bin): Container {
  return {
    inner_size_mm: bin.inner_size_mm,
    metrics: { center_of_gravity_mm: bin.metrics.center_of_gravity_mm },
    placements: bin.placements.map(
      ({ instance_id, sap_code, rotation, position_mm, oriented_size_mm }) => ({
        instance_id,
        group: sap_code,
        rotation,
        position_mm,
        oriented_size_mm,
      }),
    ),
  };
}
export function show(
  item: Item,
  { sku, ...filters }: { sku: string; isolate: boolean; layer: string },
) {
  return visible({ ...item, group: item.sap_code }, { ...filters, highlight: sku });
}
