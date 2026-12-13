import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei';
import { useLayoutEffect, useMemo, useRef } from 'react';
import { BoxGeometry, Color, InstancedMesh, Mesh, Object3D, Plane, Vector3 } from 'three';

type Vec = [number, number, number];
export type Item = {
  instance_id: string;
  supported_by?: string[];
  sap_code: string;
  position_mm: Vec;
  oriented_size_mm: Vec;
  rotation: string;
  step: number;
};
export type Bin = {
  bin_id: string;
  box_type: string;
  unit_price: string | null;
  billing_volume_l: string;
  temperature: string;
  inner_size_mm: Vec;
  layouts?: Record<string, { placements: Item[]; metrics: Partial<Bin['metrics']> }>;
  placements: Item[];
  checks: Record<string, string>;
  metrics: {
    floor_count?: number;
    floor_ratio?: number;
    height_mm?: number;
    offset_mm?: number;
    center_height_mm?: number;
    packed_count: number;
    geometric_utilization: number;
    effective_utilization: number;
    center_of_gravity_mm?: Vec;
    packed_weight_g?: number;
  };
};
type Props = {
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
import { tint } from './colors';
const views: Record<string, Vec> = {
  等轴: [1.2, 1, 1.45],
  正视: [0, 0, 1],
  侧视: [1, 0, 0],
  俯视: [0, 1, 0.0001],
};
function Camera({ view, count }: { view: string; count: number }) {
  const { camera, invalidate, size, setDpr } = useThree();
  useLayoutEffect(() => {
    camera.position
      .set(...views[view.split(':')[0]])
      .normalize()
      .multiplyScalar(2.98 * Math.max(1, size.height / size.width));
    camera.lookAt(0, 0, 0);
    camera.updateProjectionMatrix();
    invalidate();
  }, [camera, view, invalidate, size.height, size.width]);
  return (
    <OrbitControls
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
      maxDistance={9}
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
function Contents(p: Props) {
  const { bin, step, playing, pick } = p;
  const { placements: items, inner_size_mm: size } = bin;
  const ref = useRef<InstancedMesh>(null);
  const current = items[step - 1];
  const invalidate = useThree((s) => s.invalidate);
  const plane = useMemo(
    () => [new Plane(new Vector3(0, -1, 0), ((p.cut / 100 - 0.5) * size[2]) / 1000)],
    [p.cut, size],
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
      const color = new Color(i.instance_id === p.selected ? '#ffb12e' : tint(i.sap_code));
      if (p.sku && p.sku !== i.sap_code) color.lerp(new Color('#bac6d1'), 0.85);
      mesh.setColorAt(k, color);
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    mesh.boundingSphere = null;
    invalidate();
  }, [items, size, p.sku, p.isolate, p.selected, p.layer, invalidate]);
  useLayoutEffect(() => {
    ref.current!.count = playing ? Math.max(0, step - 1) : step;
    ref.current!.boundingSphere = null;
    invalidate();
  }, [step, playing, invalidate]);
  const geom = useMemo(() => new BoxGeometry(...scale(size)), [size]);
  useLayoutEffect(() => () => geom.dispose(), [geom]);
  return (
    <group scale={1000 / Math.max(...size)}>
      <lineSegments>
        <edgesGeometry args={[geom]} />
        <lineBasicMaterial color="#536d87" />
      </lineSegments>
      {p.walls && (
        <mesh geometry={geom}>
          <meshBasicMaterial color="#4c90ad" transparent opacity={0.065} depthWrite={false} />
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
            e.point.y > (plane[0].constant * 1000) / Math.max(...size)
          )
            return;
          e.stopPropagation();
          pick(items[e.instanceId].instance_id);
        }}
      >
        <boxGeometry />
        <meshLambertMaterial
          clippingPlanes={
            p.cut === 100
              ? []
              : plane.map((a) => new Plane(a.normal, (a.constant * 1000) / Math.max(...size)))
          }
        />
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
export default function Scene(p: Props) {
  const gpu = hasWebGL();
  const [l, w, h] = p.bin.inner_size_mm;
  if (!gpu)
    return (
      <div className="pv-flat">
        <p>WebGL2 不可用 · 分层俯视图</p>
        <svg viewBox={'0 0 ' + l + ' ' + w}>
          {p.bin.placements
            .slice(0, p.step)
            .filter((i) => show(i, p) && i.position_mm[2] < (h * p.cut) / 100)
            .map((i) => (
              <rect
                key={i.instance_id}
                onClick={() => p.pick(i.instance_id)}
                x={i.position_mm[0]}
                y={w - i.position_mm[1] - i.oriented_size_mm[1]}
                width={i.oriented_size_mm[0]}
                height={i.oriented_size_mm[1]}
                fill={i.instance_id === p.selected ? 'orange' : tint(i.sap_code)}
                stroke="white"
              />
            ))}
        </svg>
      </div>
    );
  return (
    <Canvas
      frameloop="demand"
      dpr={[1, 1.6]}
      camera={{ fov: 39, near: 0.01, far: 40 }}
      gl={{ antialias: p.bin.placements.length < 1000, localClippingEnabled: true }}
      onPointerMissed={() => p.pick('')}
    >
      <Camera view={p.view} count={p.bin.placements.length} />
      <hemisphereLight intensity={1.65} groundColor="#c2d4e2" />
      <directionalLight position={[3, 6, 4]} intensity={2.3} />
      <Contents {...p} />
    </Canvas>
  );
}
