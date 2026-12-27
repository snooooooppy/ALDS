export function eta(value: number | null) {
  return value ? value + ' 小时' : '时效未齐';
}
export function money(value: string | null) {
  return value === null ? '不可比' : '¥ ' + value;
}
