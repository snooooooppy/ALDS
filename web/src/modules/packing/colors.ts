const palette = [
  '#15bee8',
  '#d48239',
  '#28a48f',
  '#a78bfa',
  '#bf537a',
  '#a3cf4e',
  '#38bdf8',
  '#f59e0b',
];
// Assign one stable color per SAP across all groups, even when hashes would collide.
export function materialColors(codes: string[]) {
  const ordered = [...new Set(codes)];
  return new Map(
    ordered.map((code, i) => [
      code,
      palette[i] ?? 'hsl(' + Math.round((i * 137.508) % 360) + ',76%,57%)',
    ]),
  );
}
