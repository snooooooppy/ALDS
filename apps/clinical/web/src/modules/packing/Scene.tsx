import { lazy, Suspense } from 'react';
import { LoadingState } from '@/shared/components/AsyncState';
import { containerEdgeColor, defaultCargoColor } from './colors';
import { belowCut, show, type Props } from './sceneModel';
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
    <Suspense fallback={<LoadingState label="正在加载三维视图…" />}>
      <WebGLScene {...p} />
    </Suspense>
  );
}
function FlatScene(p: Props) {
  const { bin } = p;
  const [l, w] = bin.inner_size_mm;
  const gap = Math.max(l, w) * 0.1;
  return (
    <div className="pv-flat">
      <p>三维渲染不可用 · 分层俯视图</p>
      <svg viewBox={[-gap, -gap, l + 2 * gap, w + 2 * gap].join(' ')}>
        <rect
          width={l}
          height={w}
          stroke={containerEdgeColor}
          vectorEffect="non-scaling-stroke"
          fill={p.walls ? '#e9edf0' : 'none'}
        />
        {bin.placements
          .slice(0, p.step)
          .filter((i) => show(i, p) && belowCut(i, bin, p.cut))
          .map((i) => (
            <rect
              key={i.instance_id}
              onClick={() => p.pick(i.instance_id)}
              x={i.position_mm[0]}
              y={w - i.position_mm[1] - i.oriented_size_mm[1]}
              width={i.oriented_size_mm[0]}
              height={i.oriented_size_mm[1]}
              fill={
                i.instance_id === p.selected
                  ? 'orange'
                  : (p.colors.get(i.sap_code) ?? defaultCargoColor)
              }
              stroke="white"
            />
          ))}
      </svg>
    </div>
  );
}
