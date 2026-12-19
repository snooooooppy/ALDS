import { useMemo, useState, type ReactNode } from 'react';
import { TableFilterHeader } from './TableFilterHeader';

type Scalar = string | number | null | undefined;
export type ColumnReader<T> = (row: T) => Scalar | readonly Scalar[];
type Sort = { key: string; direction: 'ascend' | 'descend' };
type Filters = Record<string, string[]>;

const collator = new Intl.Collator('zh-CN', { numeric: true, sensitivity: 'base' });
function compare(x: string, y: string) {
  if (!x || !y) return Number(!x) - Number(!y);
  if (Number.isFinite(+x) && Number.isFinite(+y)) return Number(x) - Number(y);
  return collator.compare(x, y);
}

function values<T>(column: ColumnReader<T>, row: T): string[] {
  const raw = column(row);
  const list = Array.isArray(raw) ? raw : [raw];
  return list.length ? list.map((v) => String(v ?? '').trim()) : [''];
}

// The source array and row identities never change. Paging and bulk actions use the
// returned rows, while edits, export and shipment decisions use the source records.
export function useHeaderFilters<T>(
  source: T[],
  columns: Record<string, ColumnReader<T>>,
  onChange?: (reason: 'sort' | 'filter' | 'reset') => void,
) {
  const [sort, setSort] = useState<Sort | null>(null);
  const [filters, setFilters] = useState<Filters>({});
  const { rows, filtered, sorted } = useMemo(() => {
    const tests = Object.entries(filters)
      .filter(([key]) => !!columns[key])
      .map(([key, choices]) => ({ column: columns[key], allowed: new Set(choices) }));
    const filtered = tests.length > 0;
    const sorted = !!(sort && columns[sort.key]);
    let rows = filtered
      ? source.filter((row) =>
          tests.every(({ column, allowed }) => values(column, row).some((v) => allowed.has(v))),
        )
      : source;
    if (sorted && sort) {
      const column = columns[sort.key];
      const sign = sort.direction === 'ascend' ? 1 : -1;
      // Cache formatted values before sorting. Empty cells stay last in both directions.
      rows = rows
        .map((row) => ({ row, key: values(column, row)[0] }))
        .sort((a, b) => compare(a.key, b.key) * (a.key && b.key ? sign : 1))
        .map(({ row }) => row);
    }

    return { rows, filtered, sorted };
  }, [source, columns, filters, sort]);

  function clearFilters() {
    setFilters({});
    onChange?.('filter');
  }
  function clearSort() {
    setSort(null);
    onChange?.('sort');
  }
  function reset() {
    setFilters({});
    setSort(null);
    onChange?.('reset');
  }
  function header(key: string, label: ReactNode, name = typeof label === 'string' ? label : key) {
    const column = columns[key];
    if (!column) return label;
    const direction = sort?.key === key ? sort.direction : null;
    return (
      <TableFilterHeader
        key={key}
        label={label}
        name={name}
        direction={direction}
        selected={filters[key] ?? []}
        choices={() => {
          const choices = new Set(filters[key]);
          for (const row of source) for (const value of values(column, row)) choices.add(value);
          return [...choices].sort(compare);
        }}
        onSort={() => {
          setSort(
            direction === 'descend' ? null : { key, direction: direction ? 'descend' : 'ascend' },
          );
          onChange?.('sort');
        }}
        onFilter={(selected) => {
          setFilters((current) => {
            const next = { ...current };
            if (selected.length) next[key] = selected;
            else delete next[key];
            return next;
          });
          onChange?.('filter');
        }}
      />
    );
  }
  return {
    rows,
    header,
    filtered,
    sorted,
    active: filtered || sorted,
    filters,
    sort,
    clearSort,
    clearFilters,
    reset,
  };
}
