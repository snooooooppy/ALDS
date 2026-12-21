export type OrderLine = Record<string, string>;
export function unresolved(row: OrderLine) {
  return row.核对 !== '是' || !!row.问题;
}
