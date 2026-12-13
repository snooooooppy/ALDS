import { lazy, Suspense } from 'react';
import { boxProps, show, type Props } from './sceneModel';
export type { Bin, Item } from './sceneModel';
let webGL: boolean | undefined;
function hasWebGL() {
  if (webGL === undefined) {
    const context = document.createElement('canvas').getContext('webgl2');
    webGL = !!context;
    context?.getExtension('WEBGL_lose_context')?.loseContext();
  }
  return webGL;
}

// Keep playback and inspection usable even when a packaged update removes the old chunk.
const WebGLScene = lazy(() => import('./WebGLScene').catch(() => ({ default: FlatScene })));
export default function Scene(p: Props) {
  if (!hasWebGL()) return <FlatScene {...p} />;
  return (
    <Suspense fallback={<p className="pv-message">加载三维视图…</p>}>
      <WebGLScene {...p} />
    </Suspense>
  );
}
function FlatScene(p: Props) {
  const gap = Math.max(...p.bins.flatMap((b) => b.inner_size_mm)) * 0.18;
  const width = p.bins.reduce((sum, b) => sum + b.inner_size_mm[0] + gap, 0) - gap;
  const depth = Math.max(...p.bins.map((b) => b.inner_size_mm[1]));
  let left = 0;
  return (
    <div className="pv-flat">
      <p>三维渲染不可用 · 分层俯视图</p>
      <svg viewBox={[-gap / 2, -gap, width + gap, depth + gap * 1.5].join(' ')}>
        {p.bins.map((bin, index) => {
          const [l, w, h] = bin.inner_size_mm;
          const b = boxProps(p, index, bin);
          const x = left;
          left += l + gap;
          return (
            <g key={bin.bin_id} transform={`translate(${x} ${(depth - w) / 2})`}>
              <text x={l / 2} y={-gap / 4} fontSize={gap / 4} textAnchor="middle">
                第 {index + 1} 箱 · {bin.box_type}
              </text>
              <rect width={l} height={w} stroke="#74d5ff" fill={p.walls ? '#e5edf4' : 'none'} />
              {bin.placements
                .slice(0, b.step)
                .filter((i) => show(i, b) && i.position_mm[2] < (h * p.cut) / 100)
                .map((i) => (
                  <rect
                    key={i.instance_id}
                    onClick={() => b.pick(i.instance_id)}
                    x={i.position_mm[0]}
                    y={w - i.position_mm[1] - i.oriented_size_mm[1]}
                    width={i.oriented_size_mm[0]}
                    height={i.oriented_size_mm[1]}
                    fill={
                      i.instance_id === b.selected
                        ? 'orange'
                        : (p.colors.get(i.sap_code) ?? '#15bee8')
                    }
                    stroke="white"
                  />
                ))}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
