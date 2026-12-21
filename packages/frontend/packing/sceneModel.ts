import type { ReactNode } from 'react';
export type Vec = [number, number, number];
export type Item = {
  instance_id: string;
  group: string;
  rotation: string;
  position_mm: Vec;
  oriented_size_mm: Vec;
};
export type Bin = {
  inner_size_mm: Vec;
  placements: Item[];
  metrics: { center_of_gravity_mm?: Vec | null };
};
export type Props = {
  loading?: ReactNode;

  colors: Map<string, string>;
  bin: Bin;
  step: number;
  playing: boolean;
  duration: number;
  selected: string;
  pick: (v: string) => void;
  highlight: string;
  isolate: boolean;
  cut: number;
  layer: string;
  walls: boolean;
  view: string;
  cog: boolean;
};

export function show(i: Item, p: Pick<Props, 'layer' | 'highlight' | 'isolate'>) {
  return (
    (!p.isolate || !p.highlight || p.highlight === i.group) &&
    (!p.layer || Number(p.layer) === i.position_mm[2])
  );
}
// Positions and oriented dimensions belong to the frozen placement, including
// any temporary dimensions. Never look up today's master data for a past bill.
export function originalSize(item: Pick<Item, 'rotation' | 'oriented_size_mm'>) {
  return [...'XYZ'].map((axis) => item.oriented_size_mm[item.rotation.indexOf(axis)]);
}

export function belowCut(
  item: Pick<Item, 'position_mm'>,
  bin: Pick<Bin, 'inner_size_mm'>,
  cut: number,
) {
  return item.position_mm[2] < (bin.inner_size_mm[2] * cut) / 100;
}
