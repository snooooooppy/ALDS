import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { Edges, OrbitControls } from '@react-three/drei';
import type { OrbitControls as Controls } from 'three-stdlib';
import { useLayoutEffect, useMemo, useRef } from 'react';
import {
  BackSide,
  BoxGeometry,
  Color,
  InstancedMesh,
  type Material,
  Mesh,
  Object3D,
  PCFShadowMap,
  Plane,
  Vector3,
} from 'three';

import { CargoMaterial } from './CargoMaterial';
import { containerEdgeColor, defaultCargoColor } from './colors';
import { belowCut, show, type Props, type Bin, type Item } from './sceneModel';
type Vec = Item['position_mm'];
const fov = 45;
const largeBatch = 1000;
const maxShadowItems = 200;
// Without MSAA, a 1 CSS px edge can fall between samples at 0.6 DPR.
// Rasterize a wider strip and blend only the one-pixel stroke's coverage.
const smoothThinEdges: Material['onBeforeCompile'] = (shader) => {
  shader.vertexShader = shader.vertexShader.replace(
    'offset *= linewidth;',
    'offset *= 3.0 * linewidth;',
  );
  shader.fragmentShader = shader.fragmentShader.replace(
    'float alpha = opacity;',
    `float pixel = max(length(vec2(dFdx(vUv.x), dFdy(vUv.x))), 1e-6);
    float dist = length(vec2(vUv.x, max(abs(vUv.y) - 1.0, 0.0)));
    float radius = 1.0 / 3.0;
    float alpha = opacity * clamp((radius - dist) / pixel + 0.5, 0.0, min(1.0, 2.0 * radius / pixel));`,
  );
};
const views: Record<string, Vec> = {
  等轴: [1, 0.85, 1.2],
  正视: [0, 0.22, 1.4],
  侧视: [1.4, 0.22, 0],
  俯视: [0, 1.8, 0.14],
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
  const { width, height } = size;
  useLayoutEffect(() => {
    const { axis, up, right, dimensions, unit } = layout;
    const tan = Math.tan((fov * Math.PI) / 360);
    if (!width || !height) return;
    const aspect = width / height;
    // Leave room for the overlay, including its wrapped text in the narrow drawer.
    const top = Math.min(width < 540 ? 128 : 100, height / 3);
    const bottom = Math.min(top, height * 0.1);
    const usableHeight = (height - top - bottom) / height;
    let distance = 0;
    const [w, d, h] = dimensions;
    for (const x of [-w, w])
      for (const y of [-h, h])
        for (const z of [-d, d]) {
          const point = new Vector3(x, y, z).multiplyScalar(0.5 / unit);
          const vertical = Math.abs(point.dot(up));
          const fit = Math.max(vertical, Math.abs(point.dot(right)) / aspect);
          const depth = point.dot(axis);
          distance = Math.max(
            distance,
            (depth + fit / tan) * 1.32,
            depth + vertical / (tan * usableHeight),
          );
        }
    if (controls.current) {
      controls.current.target.set(0, 0, 0);
      controls.current.maxDistance = Math.max(9, distance * 3);
    }
    camera.far = Math.max(40, distance * 5);
    camera.position.copy(axis).multiplyScalar(distance);
    camera.lookAt(0, 0, 0);
    camera.setViewOffset(width, height, 0, (bottom - top) / 2, width, height);
    controls.current?.update();
    invalidate();
  }, [camera, layout, invalidate, height, width]);
  return (
    <OrbitControls
      ref={controls}
      onStart={() => {
        setDpr(count >= largeBatch ? 0.6 : 0.85);
        invalidate();
      }}
      onEnd={() => {
        setDpr(Math.min(devicePixelRatio, 1.6));
        invalidate();
      }}
      makeDefault
      enableDamping={count < largeBatch}
      dampingFactor={0.08}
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
    <mesh
      ref={mesh}
      position={target}
      scale={scale(item.oriented_size_mm)}
      castShadow
      receiveShadow
    >
      <boxGeometry />
      <CargoMaterial color="#f7aa30" />
    </mesh>
  );
}
type BoxProps = Props & { factor: number };
function Contents(p: BoxProps) {
  const { bin, step, playing, pick } = p;
  const { placements: items, inner_size_mm: size } = bin;
  const ref = useRef<InstancedMesh>(null);
  const current = items[step - 1];
  const falling = playing && current && show(current, p) && p.cut === 100;
  const settled = falling ? step - 1 : step;
  const invalidate = useThree((s) => s.invalidate);
  const shadowMap = useThree((s) => s.gl.shadowMap);
  const planes = useMemo(
    () =>
      p.cut === 100
        ? []
        : [new Plane(new Vector3(0, -1, 0), ((p.cut / 100 - 0.5) * size[2] * p.factor) / 1000)],
    [p.cut, size, p.factor],
  );
  // The light is fixed. Orbiting, zooming and damping can reuse the last map.
  useLayoutEffect(() => {
    shadowMap.needsUpdate = true;
    invalidate();
  }, [shadowMap, items, settled, playing, planes, p.layer, p.isolate, p.highlight, invalidate]);
  useLayoutEffect(() => {
    const mesh = ref.current!;
    const obj = new Object3D();
    items.forEach((i, k) => {
      obj.position.set(...pos(i.position_mm, i.oriented_size_mm, size));
      obj.scale
        .set(...scale(i.oriented_size_mm))
        .multiplyScalar(
          show(i, { layer: p.layer, highlight: p.highlight, isolate: p.isolate }) ? 0.999 : 0,
        );
      obj.updateMatrix();
      mesh.setMatrixAt(k, obj.matrix);
      const color = new Color(
        i.instance_id === p.selected ? '#ffb12e' : (p.colors.get(i.group) ?? defaultCargoColor),
      );
      if (p.highlight && p.highlight !== i.group) color.lerp(new Color('#bac6d1'), 0.85);
      mesh.setColorAt(k, color);
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    mesh.boundingSphere = null;
    invalidate();
  }, [items, size, p.highlight, p.isolate, p.selected, p.layer, p.colors, invalidate]);
  useLayoutEffect(() => {
    ref.current!.count = settled;
    ref.current!.boundingSphere = null;
    invalidate();
  }, [settled, items, invalidate]);
  const selected = p.selected && items.find((item) => item.instance_id === p.selected);
  const geom = useMemo(() => new BoxGeometry(), []);
  useLayoutEffect(() => () => geom.dispose(), [geom]);
  return (
    <group scale={p.factor}>
      {/* Screen-space width stays in CSS pixels when dragging lowers the canvas DPR. */}
      <Edges
        geometry={geom}
        scale={scale(size)}
        color={containerEdgeColor}
        lineWidth={1}
        {...(items.length >= largeBatch && {
          transparent: true,
          depthWrite: false,
          onBeforeCompile: smoothThinEdges,
        })}
      />
      {p.walls && (
        <mesh geometry={geom} scale={scale(size)}>
          <meshStandardMaterial
            color="#b9c5cf"
            transparent
            opacity={0.2}
            roughness={0.15}
            metalness={0.05}
            side={BackSide}
            depthWrite={false}
          />
        </mesh>
      )}
      <instancedMesh
        ref={ref}
        args={[geom, undefined, items.length]}
        frustumCulled={false}
        castShadow
        receiveShadow
        onClick={(e) => {
          if (
            e.instanceId === undefined ||
            e.delta > 4 ||
            !show(items[e.instanceId], p) ||
            !belowCut(items[e.instanceId], bin, p.cut) ||
            (planes.length > 0 && e.point.y > planes[0].constant)
          )
            return;
          e.stopPropagation();
          pick(items[e.instanceId].instance_id);
        }}
      >
        <CargoMaterial planes={planes} lightweight={items.length >= largeBatch} />
      </instancedMesh>
      {selected && (
        <lineSegments
          position={pos(selected.position_mm, selected.oriented_size_mm, size)}
          scale={new Vector3(...scale(selected.oriented_size_mm)).multiplyScalar(1.02)}
        >
          <edgesGeometry args={[geom]} />
          <lineBasicMaterial color="#0284a6" clippingPlanes={planes} />
        </lineSegments>
      )}
      {falling && (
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
  // The longest side occupies one world unit, regardless of the carton dimensions.
  const floor = -dimensions[2] / (2 * layout.unit);
  const shadows = count <= maxShadowItems;
  return (
    <Canvas
      frameloop="demand"
      flat
      shadows={shadows ? { type: PCFShadowMap, autoUpdate: p.playing } : false}
      dpr={[1, 1.6]}
      camera={{ fov, near: 0.01, far: 40 }}
      gl={{ antialias: count < largeBatch, localClippingEnabled: true }}
      onPointerMissed={() => p.pick('')}
    >
      <Camera key={p.view} layout={layout} count={count} />
      <gridHelper args={[2, 40, '#8a99a8', '#d4dce2']} position={[0, floor - 0.001, 0]} />
      {shadows && (
        <mesh position={[0, floor - 0.002, 0]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
          <planeGeometry args={[4, 4]} />
          <shadowMaterial opacity={0.14} depthWrite={false} />
        </mesh>
      )}
      <ambientLight intensity={0.76} />
      <directionalLight
        position={[1.4, 2.2, 1.1]}
        intensity={3.24}
        castShadow={shadows}
        shadow-mapSize={[2048, 2048]}
        shadow-bias={-0.0005}
        shadow-radius={2}
      >
        <orthographicCamera attach="shadow-camera" args={[-1.4, 1.4, 1.4, -1.4, 0.01, 6]} />
      </directionalLight>
      <pointLight color="#6366f1" position={[-1, 0.9, -1]} intensity={2.3} distance={4} />
      <Contents {...p} factor={1000 / layout.unit} />
    </Canvas>
  );
}
