import type { Bin } from './Scene';

export type Mode = 'compact' | 'original';
export const modes = { compact: '摆放方式 1', original: '摆放方式 2' };

export function selectLayout(source: Bin[], preference: Mode) {
  const missing = source.filter((b) => !b.layouts?.compact || b.layout_warning);
  const canToggle = missing.length < source.length;
  const mode = canToggle ? preference : 'original';
  const bins = source.map((b) => {
    const v = b.layouts?.compact;
    return v && !b.layout_warning && mode === 'compact'
      ? { ...b, placements: v.placements, metrics: { ...b.metrics, ...v.metrics } }
      : b;
  });
  const same = source.every((b) =>
    b.layouts?.compact?.placements.every((p, i) => {
      const orig = b.placements[i];
      return (
        orig?.instance_id === p.instance_id &&
        orig.rotation === p.rotation &&
        orig.position_mm.every((v, d) => v === p.position_mm[d])
      );
    }),
  );
  const notice = !canToggle
    ? '未取得方式 1 的有效布局，当前显示方式 2。'
    : missing.length && mode === 'compact'
      ? '第 ' + missing.map((b) => source.indexOf(b) + 1).join('、') + ' 箱暂用方式 2。'
      : same
        ? '两种方式的摆放结果相同。'
        : '';
  return { bins, mode, notice, canToggle };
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
