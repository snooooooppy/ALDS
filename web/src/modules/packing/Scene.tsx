import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei';
import type { OrbitControls as Controls } from 'three-stdlib';
import { useLayoutEffect, useMemo, useRef } from 'react';
import { BoxGeometry, Color, InstancedMesh, Mesh, Object3D, Plane, Vector3 } from 'three';

import type { PackingBin as Bin, PackingItem as Item } from '@/services/api';
export type { Bin, Item };
type Vec = Item['position_mm'];
type Props = {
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

const views: Record<string, Vec> = {
  等轴: [1.2, 1, 1.45],
  正视: [0, 0, 1],
  侧视: [1, 0, 0],
  俯视: [0, 1, 0.0001],
};
// Place cartons along the screen-right direction of each preset. They share
// one scale and floor, even when their actual dimensions differ.
function arrange(bins: Bin[], view: string) {
  const axis = new Vector3(...views[view.split(':')[0]]).normalize();
  const right = new Vector3(axis.z, 0, -axis.x).normalize();
  const up = new Vector3().crossVectors(axis, right);
  const unit = Math.max(...bins.flatMap((b) => b.inner_size_mm));
  const height = Math.max(...bins.map((b) => b.inner_size_mm[2])) / unit;
  const gap = unit * 0.24;
  const widths = bins.map(
    ({ inner_size_mm: [x, y] }) => Math.abs(right.x) * x + Math.abs(right.z) * y,
  );
  const total = widths.reduce((a, b) => a + b, 0) + gap * (bins.length - 1);
  let left = -total / 2;
  const boxes = bins.map((bin, i) => {
    const h = bin.inner_size_mm[2];
    const center = (left + widths[i] / 2) / unit;
    left += widths[i] + gap;
    const position: Vec = [right.x * center, (h / unit - height) / 2, right.z * center];
    return { position, scale: 1000 / unit, bin };
  });
  return { boxes, axis, up, right, unit };
}
function Camera({ layout, count }: { layout: ReturnType<typeof arrange>; count: number }) {
  const controls = useRef<Controls>(null);
  const { camera, invalidate, size, setDpr } = useThree();
  useLayoutEffect(() => {
    const { axis, up, right, boxes, unit } = layout;
    const tan = Math.tan((39 * Math.PI) / 360);
    const aspect = size.width / Math.max(1, size.height);
    let distance = 0;
    for (const { bin, position } of boxes) {
      const [w, d, h] = bin.inner_size_mm;
      for (const x of [-w, w])
        for (const y of [-h, h])
          for (const z of [-d, d]) {
            const point = new Vector3(x, y, z)
              .multiplyScalar(0.5 / unit)
              .add(new Vector3(...position));
            const fit = Math.max(Math.abs(point.dot(up)), Math.abs(point.dot(right)) / aspect);
            distance = Math.max(distance, point.dot(axis) + fit / tan);
          }
    }
    distance *= boxes.length > 1 ? 1.32 : 1.52;
    if (controls.current) {
      controls.current.target.set(0, 0, 0);
      controls.current.maxDistance = Math.max(9, distance * 3);
    }
    camera.far = Math.max(40, distance * 5);
    camera.position.copy(axis).multiplyScalar(distance);
    camera.lookAt(0, 0, 0);
    camera.updateProjectionMatrix();
    controls.current?.update();
    invalidate();
  }, [camera, layout, invalidate, size.height, size.width]);
  return (
    <OrbitControls
      ref={controls}
      onStart={() => {
        setDpr(count >= 1000 ? 0.6 : 0.85);
        invalidate();
      }}
      onEnd={() => {
        setDpr(Math.min(devicePixelRatio, 1.6));
        invalidate();
      }}
      makeDefault
      enableDamping={false}
      minDistance={0.3}
    />
  );
}
function pos([x, y, z]: Vec, [l, w, h]: Vec, [a, b, c]: Vec): Vec {
  return [(x + l / 2 - a / 2) / 1000, (z + h / 2 - c / 2) / 1000, (b / 2 - y - w / 2) / 1000];
}
function scale([l, w, h]: Vec): Vec {
  return [l / 1000, h / 1000, w / 1000];
}
function Loading({ item, bin, duration }: { item: Item; bin: Bin; duration: number }) {
  const mesh = useRef<Mesh>(null);
  const start = useRef(performance.now());
  const target = pos(item.position_mm, item.oriented_size_mm, bin.inner_size_mm);
  useFrame(({ invalidate }) => {
    const t = Math.min(1, (performance.now() - start.current) / (duration * 0.75));
    if (mesh.current)
      mesh.current.position.y =
        target[1] + ((1 - t) ** 2 * (bin.inner_size_mm[2] + item.oriented_size_mm[2])) / 1000;
    if (t < 1) invalidate();
  });
  return (
    <mesh ref={mesh} position={target} scale={scale(item.oriented_size_mm)}>
      <boxGeometry />
      <meshStandardMaterial color="#f7aa30" />
    </mesh>
  );
}
function show(i: Item, p: Pick<Props, 'layer' | 'sku' | 'isolate'>) {
  return (
    (!p.isolate || !p.sku || p.sku === i.sap_code) &&
    (!p.layer || Number(p.layer) === i.position_mm[2])
  );
}
type BoxProps = Props & { bin: Bin; position: Vec; factor: number };
function Contents(p: BoxProps) {
  const { bin, step, playing, pick } = p;
  const { placements: items, inner_size_mm: size } = bin;
  const ref = useRef<InstancedMesh>(null);
  const current = items[step - 1];
  const invalidate = useThree((s) => s.invalidate);
  const plane = useMemo(
    () => [
      new Plane(
        new Vector3(0, -1, 0),
        p.position[1] + ((p.cut / 100 - 0.5) * size[2] * p.factor) / 1000,
      ),
    ],
    [p.cut, size, p.factor, p.position],
  );
  useLayoutEffect(() => {
    const mesh = ref.current!;
    const obj = new Object3D();
    items.forEach((i, k) => {
      obj.position.set(...pos(i.position_mm, i.oriented_size_mm, size));
      obj.scale
        .set(...scale(i.oriented_size_mm))
        .multiplyScalar(show(i, { layer: p.layer, sku: p.sku, isolate: p.isolate }) ? 0.986 : 0);
      obj.updateMatrix();
      mesh.setMatrixAt(k, obj.matrix);
      const color = new Color(
        i.instance_id === p.selected ? '#ffb12e' : (p.colors.get(i.sap_code) ?? '#15bee8'),
      );
      if (p.sku && p.sku !== i.sap_code) color.lerp(new Color('#bac6d1'), 0.85);
      mesh.setColorAt(k, color);
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    mesh.boundingSphere = null;
    invalidate();
  }, [items, size, p.sku, p.isolate, p.selected, p.layer, p.colors, invalidate]);
  useLayoutEffect(() => {
    ref.current!.count = playing ? Math.max(0, step - 1) : step;
    ref.current!.boundingSphere = null;
    invalidate();
  }, [step, playing, invalidate]);
  const geom = useMemo(() => new BoxGeometry(...scale(size)), [size]);
  useLayoutEffect(() => () => geom.dispose(), [geom]);
  return (
    <group position={p.position} scale={p.factor}>
      <lineSegments>
        <edgesGeometry args={[geom]} />
        <lineBasicMaterial color="#74d5ff" />
      </lineSegments>
      {p.walls && (
        <mesh geometry={geom}>
          <meshBasicMaterial color="#43cbed" transparent opacity={0.055} depthWrite={false} />
        </mesh>
      )}
      <instancedMesh
        ref={ref}
        args={[undefined, undefined, items.length]}
        frustumCulled={false}
        onClick={(e) => {
          if (
            e.instanceId === undefined ||
            e.delta > 4 ||
            (p.cut < 100 && e.point.y > plane[0].constant)
          )
            return;
          e.stopPropagation();
          pick(items[e.instanceId].instance_id);
        }}
      >
        <boxGeometry />
        <meshLambertMaterial clippingPlanes={p.cut === 100 ? [] : plane} />
      </instancedMesh>
      {playing && current && show(current, p) && p.cut === 100 && (
        <Loading key={current.instance_id} item={current} bin={bin} duration={p.duration} />
      )}
      {p.cog && bin.metrics.center_of_gravity_mm && (
        <mesh position={pos(bin.metrics.center_of_gravity_mm, [0, 0, 0], size)} renderOrder={5}>
          <sphereGeometry args={[Math.max(...size) / 48000, 20, 20]} />
          <meshBasicMaterial color="#ed374f" depthTest={false} />
        </mesh>
      )}
    </group>
  );
}
let webGL: boolean | undefined;
function hasWebGL() {
  if (webGL === undefined) {
    const context = document.createElement('canvas').getContext('webgl2');
    webGL = !!context;
    context?.getExtension('WEBGL_lose_context')?.loseContext();
  }
  return webGL;
}
function Labels({
  layout,
  labels,
}: {
  layout: ReturnType<typeof arrange>;
  labels: { current: (HTMLButtonElement | null)[] };
}) {
  const point = useMemo(() => new Vector3(), []);
  useFrame(({ camera, size }) => {
    layout.boxes.forEach(({ position, bin }, i) => {
      const el = labels.current[i];
      if (!el) return;
      point.set(...position);
      point.y += bin.inner_size_mm[2] / (2 * layout.unit);
      point.project(camera);
      el.hidden = Math.abs(point.z) > 1;
      el.style.transform = `translate3d(${((1 + point.x) * size.width) / 2}px,${((1 - point.y) * size.height) / 2}px,0) translate(-50%, -125%)`;
    });
  });
  return null;
}

export default function Scene(p: Props) {
  const labels = useRef<(HTMLButtonElement | null)[]>([]);
  const gpu = hasWebGL();
  // Camera framing depends on carton sizes, not the selected placement mode.
  const layout = useMemo(() => arrange(p.originals, p.view), [p.originals, p.view]);
  const count = p.bins.reduce((sum, b) => sum + b.placements.length, 0);
  function props(index: number, bin: Bin) {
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
  if (!gpu) {
    const gap = layout.unit * 0.18;
    const width = p.bins.reduce((sum, b) => sum + b.inner_size_mm[0] + gap, 0) - gap;
    const depth = Math.max(...p.bins.map((b) => b.inner_size_mm[1]));
    let left = 0;
    return (
      <div className="pv-flat">
        <p>WebGL2 不可用 · 分层俯视图</p>
        <svg viewBox={[-gap / 2, -gap, width + gap, depth + gap * 1.5].join(' ')}>
          {p.bins.map((bin, index) => {
            const [l, w, h] = bin.inner_size_mm;
            const b = props(index, bin);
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
  return (
    <>
      <Canvas
        frameloop="demand"
        dpr={[1, 1.6]}
        camera={{ fov: 39, near: 0.01, far: 40 }}
        gl={{ antialias: count < 1000, localClippingEnabled: true }}
        onPointerMissed={() => p.pick('')}
      >
        {p.bins.length > 1 && <Labels layout={layout} labels={labels} />}
        <Camera layout={layout} count={count} />
        <gridHelper
          args={[6, 30, '#334155', '#202d42']}
          position={[
            0,
            -Math.max(...p.bins.map((b) => b.inner_size_mm[2])) / (2 * layout.unit) - 0.004,
            0,
          ]}
        />
        <hemisphereLight intensity={1.3} groundColor="#7ca4d2" />
        <directionalLight position={[0, 8, 2]} intensity={3.6} />
        {layout.boxes.map(({ position, scale }, i) => (
          <Contents
            key={p.bins[i].bin_id}
            {...props(i, p.bins[i])}
            position={position}
            factor={scale}
          />
        ))}
      </Canvas>
      {p.bins.length > 1 &&
        p.bins.map((b, i) => (
          <button
            key={b.bin_id}
            ref={(el) => {
              labels.current[i] = el;
            }}
            className={'pv-label' + (p.box === i ? ' current' : '')}
            aria-label={`查看箱号 ${i + 1} 明细`}
            onClick={() => p.setBox(i)}
          >
            第 {i + 1} 箱 · {b.box_type}
          </button>
        ))}
    </>
  );
}
