export const defaultCargoColor = '#2858a8';
export const containerEdgeColor = '#0c6b64';

const palette = [
  defaultCargoColor,
  '#d96b27',
  '#1f8a70',
  '#a78bfa',
  '#bf537a',
  '#a3cf4e',
  '#38bdf8',
  '#f59e0b',
];
// Assign one stable color per group across all groups, even when hashes would collide.
export function materialColors(codes: string[]) {
  const ordered = [...new Set(codes)];
  return new Map(
    ordered.map((code, i) => [
      code,
      palette[i] ?? 'hsl(' + Math.round((i * 137.508) % 360) + ',76%,57%)',
    ]),
  );
}
