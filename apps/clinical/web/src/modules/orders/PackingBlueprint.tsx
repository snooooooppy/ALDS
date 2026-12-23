import { memo, useId } from 'react';

const palettes = [
  ['#dbeafe', '#93c5fd', '#60a5fa', '#3b82f6', '#2563eb', '#1d4ed8'],
  ['#e0f2fe', '#7dd3fc', '#38bdf8', '#0ea5e9', '#0284c7', '#0369a1'],
  ['#d1fae5', '#6ee7b7', '#34d399', '#10b981', '#059669', '#047857'],
  ['#e0e7ff', '#a5b4fc', '#818cf8', '#6366f1', '#4f46e5', '#4338ca'],
];

// Illustrative layout, ordered back to front: x, y, z, width, depth, height, palette.
const parcels = [
  [0, 0, 0, 2, 2, 1.45, 0],
  [2, 0, 0, 2, 2, 1.45, 1],
  [0, 2, 0, 2, 2, 1.15, 2],
  [2, 2, 0, 2, 2, 1.15, 0],
  [0, 0, 1.45, 4, 1.85, 1.05, 3],
  [0, 2, 1.15, 1.9, 2, 1.25, 1],
  [2, 2, 1.15, 2, 1.9, 0.9, 2],
];

function iso(x: number, y: number, z: number) {
  return (156 + (x - y) * 24.5).toFixed(1) + ',' + (128 + (x + y) * 13.8 - z * 28).toFixed(1);
}

export const PackingBlueprint = memo(function PackingBlueprint({ active }: { active: boolean }) {
  const id = useId();
  return (
    <div className="packing-blueprint" aria-hidden="true">
      <span>ISO-30°</span>
      <svg
        className="packing-stack"
        data-active={active}
        viewBox="0 0 320 275"
        fill="none"
        strokeLinejoin="round"
      >
        <defs>
          {palettes.map((colors, i) =>
            [0, 1, 2].map((face) => (
              <linearGradient
                key={i + '-' + face}
                id={id + i + '-' + face}
                x2={face === 0 ? 1 : 0}
                y2="1"
              >
                <stop stopColor={colors[face * 2]} />
                <stop offset="1" stopColor={colors[face * 2 + 1]} />
              </linearGradient>
            )),
          )}
        </defs>
        <path
          d="M58 183.2 156 128 254 183.2 156 238.4Z"
          fill="#eff6ff"
          style={{ filter: 'drop-shadow(0 8px 6px #0f172a18)' }}
        />
        <g stroke="#06f" strokeOpacity=".2" strokeWidth=".7">
          {[1, 2, 3].map((i) => (
            <path key={i} d={`M${iso(i, 0, 0)}L${iso(i, 4, 0)}M${iso(0, i, 0)}L${iso(4, i, 0)}`} />
          ))}
        </g>
        <path stroke="#94a3b8" strokeDasharray="3 4" d="M58 183.2 156 128 254 183.2M156 128V38.4" />
        <g className="packing-load">
          {parcels.map(([x, y, z, w, d, h, color], i) => {
            const l = x + 0.065,
              r = x + w - 0.065,
              b = y + 0.065,
              f = y + d - 0.065,
              t = z + h - 0.03,
              m = y + d / 2;
            const left = iso(l, f, t),
              front = iso(r, f, t),
              right = iso(r, b, t),
              base = iso(r, f, z + 0.02);
            const paint = (face: number) => 'url(#' + id + color + '-' + face + ')';
            return (
              <g
                key={i}
                className="packing-parcel"
                style={{
                  animationDelay: '500ms',
                  animationTimingFunction: `linear(0, 0 ${i * 5.6}%, .58 ${i * 5.6 + 4}%, .88 ${i * 5.6 + 8}%, .985 ${i * 5.6 + 12}%, 1 ${i * 5.6 + 16}%, 1)`,
                }}
                stroke={palettes[color][4]}
                strokeWidth=".75"
                strokeOpacity=".55"
              >
                <polygon
                  points={[left, front, base, iso(l, f, z + 0.02)].join(' ')}
                  fill={paint(1)}
                />
                <polygon
                  points={[right, front, base, iso(r, b, z + 0.02)].join(' ')}
                  fill={paint(2)}
                />
                <polygon points={[iso(l, b, t), right, front, left].join(' ')} fill={paint(0)} />
                <polygon
                  points={[
                    iso(l + 0.12, m - 0.14, t),
                    iso(r - 0.12, m - 0.14, t),
                    iso(r - 0.12, m + 0.14, t),
                    iso(l + 0.12, m + 0.14, t),
                  ].join(' ')}
                  fill="white"
                  opacity=".5"
                  stroke="none"
                />
                <path
                  d={`M${left}L${front}L${right}M${front}L${base}`}
                  stroke="white"
                  strokeOpacity=".85"
                  strokeWidth="1"
                />
              </g>
            );
          })}
        </g>
        <g stroke="#06f" strokeWidth="1.35">
          <path
            className="packing-wire"
            pathLength="1"
            strokeOpacity=".68"
            d="M156 38.4 254 93.6 156 148.8 58 93.6ZM58 93.6V183.2L156 238.4 254 183.2V93.6M156 238.4V148.8"
          />
          {[
            [156, 38.4],
            [254, 93.6],
            [156, 148.8],
            [58, 93.6],
          ].map(([x, y]) => (
            <circle key={y + '-' + x} cx={x} cy={y} r="2.5" fill="white" />
          ))}
        </g>
        <g className="packing-dimensions" fill="#506782" fontFamily="monospace" fontSize="12">
          <path
            d="M267 94v89m-4 0h8M263 94h8M52 194l98 55m12 0 98-55"
            stroke="#94a3b8"
            fill="none"
          />
          <text x="274" y="143">
            H
          </text>
          <text x="91" y="234">
            L
          </text>
          <text x="214" y="234">
            W
          </text>
        </g>
      </svg>
      <span>三维堆叠示意</span>
    </div>
  );
});
