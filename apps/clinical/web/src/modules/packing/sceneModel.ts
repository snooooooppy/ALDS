import type { PackingBin as Bin, PackingItem as Item } from '@/services/api';
export type { Bin, Item };

export type Props = {
  colors: Map<string, string>;
  bin: Bin;
  step: number;
  playing: boolean;
  duration: number;
  selected: string;
  pick: (v: string) => void;
  sku: string;
  isolate: boolean;
  cut: number;
  layer: string;
  walls: boolean;
  view: string;
  cog: boolean;
};

export function show(i: Item, p: Pick<Props, 'layer' | 'sku' | 'isolate'>) {
  return (
    (!p.isolate || !p.sku || p.sku === i.sap_code) &&
    (!p.layer || Number(p.layer) === i.position_mm[2])
  );
}
// Positions and oriented dimensions belong to the frozen placement, including
// any temporary dimensions. Never look up today's master data for a past bill.
export function originalSize(item: Item) {
  return [...'XYZ'].map((axis) => item.oriented_size_mm[item.rotation.indexOf(axis)]);
}

export function belowCut(item: Item, bin: Bin, cut: number) {
  return item.position_mm[2] < (bin.inner_size_mm[2] * cut) / 100;
}
