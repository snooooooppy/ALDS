import type { Bin, Item } from './Scene';

export const modes = { balanced: '居中均衡', floor: '优先铺底', original: '原始布局' };
export type Mode = keyof typeof modes;

export function selectLayout(bin: Bin, mode: Mode) {
  const large = bin.placements.length > 1000;
  if (!bin.layouts || large)
    return {
      bin,
      mode: 'original' as const,
      notice: large
        ? '单箱超过 1000 件，仅显示原始布局。'
        : '当前箱有额外约束，服务未返回可验证的备选布局。',
    };
  // The server omits redundant coordinates. Centering starts from the best floor layout.
  const variant =
    mode === 'original'
      ? undefined
      : (bin.layouts[mode] ?? (mode === 'balanced' ? bin.layouts.floor : undefined));
  const displayed = variant
    ? { ...bin, placements: variant.placements, metrics: { ...bin.metrics, ...variant.metrics } }
    : { ...bin };
  const sameAs = (other: Item[]) =>
    displayed.placements.every(
      (item, i) =>
        item.instance_id === other[i].instance_id &&
        item.rotation === other[i].rotation &&
        item.position_mm.every((v, d) => v === other[i].position_mm[d]),
    );
  const note =
    mode !== 'original' && sameAs(bin.placements)
      ? '当前摆放与原始布局相同。'
      : mode === 'balanced' && bin.layouts.floor && sameAs(bin.layouts.floor.placements)
        ? '当前摆放与优先铺底相同。'
        : '';
  return { bin: displayed, mode, notice: note };
}
