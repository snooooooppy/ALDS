export function warehouse(origin: string) {
  return origin === '苏州'
    ? '苏州市 · 工业园区冷链仓'
    : origin.replace(/市$/, '') + '市 · 分拨中心';
}
export function zoneStyle(value: string) {
  if (/^-|^−/.test(value)) return 'cold';
  if (/^15/.test(value)) return 'ambient';
  return /^2\D/.test(value) ? 'cool' : '';
}
