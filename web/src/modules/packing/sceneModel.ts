import type { PackingBin as Bin, PackingItem as Item } from '@/services/api';
export type { Bin, Item };

export type Props = {
  colors: Map<string, string>;
  bins: Bin[];
  originals: Bin[];
  box: number;
  starts: number[];
  setBox: (b: number) => void;
  step: number;
  playing: boolean;
  duration: number;
  selected: string;
  pick: (v: string, index?: number) => void;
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
export function boxProps(p: Props, index: number, bin: Bin) {
  const local = p.step - p.starts[index];
  return {
    ...p,
    bin,
    step: Math.max(0, Math.min(local, bin.placements.length)),
    playing: p.playing && local > 0 && local <= bin.placements.length,
    layer: index === p.box ? p.layer : '',
    selected: index === p.box ? p.selected : '',
    pick: (id: string) => {
      p.setBox(index);
      p.pick(id, index);
    },
  };
}
