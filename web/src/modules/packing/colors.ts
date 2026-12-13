const palette = [
  '#247bad',
  '#d48239',
  '#28a48f',
  '#7967bb',
  '#bf537a',
  '#657f39',
  '#4487da',
  '#9c694a',
];
export function tint(s: string) {
  return palette[
    Array.from(s).reduce((h, c) => (31 * h + c.charCodeAt(0)) >>> 0, 0) % palette.length
  ];
}
