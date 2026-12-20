import type { Material, Plane } from 'three';

// Each BoxGeometry face has its own 0..1 UV square. Shade its perimeter in
// screen pixels so all instances share the same draw, depth test and cut plane.
const outline: Material['onBeforeCompile'] = (shader) => {
  shader.vertexShader = '#define USE_UV\n' + shader.vertexShader;
  shader.fragmentShader =
    '#define USE_UV\n' +
    shader.fragmentShader.replace(
      '#include <colorspace_fragment>',
      `#include <colorspace_fragment>
    vec2 footprint = max(fwidth(vUv), vec2(1e-6));
    vec2 edgePx = min(vUv, 1.0 - vUv) / footprint;
    float border = 1.0 - smoothstep(0.0, 0.92, min(edgePx.x, edgePx.y));
    // Fade subpixel faces instead of turning dense stacks solid black.
    border *= 1.0 - smoothstep(0.12, 0.5, max(footprint.x, footprint.y));
    gl_FragColor.rgb = mix(gl_FragColor.rgb, vec3(15., 23., 42.) / 255., 0.9 * border);`,
    );
};

export function CargoMaterial({
  planes,
  lightweight,
  color = 'white',
}: {
  planes?: Plane[];
  lightweight?: boolean;
  color?: string;
}) {
  const props = { color, clippingPlanes: planes, clipShadows: true, onBeforeCompile: outline };
  return lightweight ? (
    <meshLambertMaterial {...props} />
  ) : (
    <meshStandardMaterial {...props} roughness={0.42} metalness={0.08} />
  );
}
