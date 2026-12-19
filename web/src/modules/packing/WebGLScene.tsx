import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei';
import type { OrbitControls as Controls } from 'three-stdlib';
import { useLayoutEffect, useMemo, useRef } from 'react';
import { BoxGeometry, Color, InstancedMesh, Mesh, Object3D, Plane, Vector3 } from 'three';

import { belowCut, show, type Props, type Bin, type Item } from './sceneModel';
type Vec = Item['position_mm'];
const views: Record<string, Vec> = {
  等轴: [1.2, 1, 1.45],
  正视: [0, 0, 1],
  侧视: [1, 0, 0],
  俯视: [0, 1, 0.0001],
};
function arrange(size: Vec, view: string) {
  const axis = new Vector3(...views[view.split(':')[0]]).normalize();
  const right = new Vector3(axis.z, 0, -axis.x).normalize();
  const up = new Vector3().crossVectors(axis, right);
  return { axis, up, right, unit: Math.max(...size), dimensions: size };
}
function Camera({ layout, count }: { layout: ReturnType<typeof arrange>; count: number }) {
  const controls = useRef<Controls>(null);
  const { camera, invalidate, size, setDpr } = useThree();
  useLayoutEffect(() => {
    const { axis, up, right, dimensions, unit } = layout;
    const tan = Math.tan((39 * Math.PI) / 360);
    const aspect = size.width / Math.max(1, size.height);
    let distance = 0;
    const [w, d, h] = dimensions;
    for (const x of [-w, w])
      for (const y of [-h, h])
        for (const z of [-d, d]) {
          const point = new Vector3(x, y, z).multiplyScalar(0.5 / unit);
          const fit = Math.max(Math.abs(point.dot(up)), Math.abs(point.dot(right)) / aspect);
          distance = Math.max(distance, point.dot(axis) + fit / tan);
        }
    distance *= 1.52;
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
type BoxProps = Props & { factor: number };
function Contents(p: BoxProps) {
  const { bin, step, playing, pick } = p;
  const { placements: items, inner_size_mm: size } = bin;
  const ref = useRef<InstancedMesh>(null);
  const current = items[step - 1];
  const invalidate = useThree((s) => s.invalidate);
  const plane = useMemo(
    () => [new Plane(new Vector3(0, -1, 0), ((p.cut / 100 - 0.5) * size[2] * p.factor) / 1000)],
    [p.cut, size, p.factor],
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
    <group scale={p.factor}>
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
            !show(items[e.instanceId], p) ||
            !belowCut(items[e.instanceId], bin, p.cut) ||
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
export default function WebGLScene(p: Props) {
  const dimensions = p.bin.inner_size_mm;
  const layout = useMemo(() => arrange(dimensions, p.view), [dimensions, p.view]);
  const count = p.bin.placements.length;
  return (
    <Canvas
      frameloop="demand"
      dpr={[1, 1.6]}
      camera={{ fov: 39, near: 0.01, far: 40 }}
      gl={{ antialias: count < 1000, localClippingEnabled: true }}
      onPointerMissed={() => p.pick('')}
    >
      <Camera layout={layout} count={count} />
      <gridHelper
        args={[6, 30, '#334155', '#202d42']}
        position={[0, -dimensions[2] / (2 * layout.unit) - 0.004, 0]}
      />
      <hemisphereLight intensity={1.3} groundColor="#7ca4d2" />
      <directionalLight position={[0, 8, 2]} intensity={3.6} />
      <Contents {...p} factor={1000 / layout.unit} />
    </Canvas>
  );
}
