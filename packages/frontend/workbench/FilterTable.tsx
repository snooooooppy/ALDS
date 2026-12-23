import { ResizableTable, ResizeHeader } from './ResizableTable';
import { Pagination } from 'antd';
import { useState, type ReactNode } from 'react';
import { useHeaderFilters, type ColumnReader } from './TableFilters';

type Props<T> = {
  rows: T[];
  columns: { key: string; label: string; read: ColumnReader<T> }[];
  className?: string;
  pageSize: number;
  children: (row: T, index: number) => ReactNode;
};

export function FilterTable<T>({ rows, columns, className, pageSize, children }: Props<T>) {
  const [page, setPage] = useState(1);
  const readers = Object.fromEntries(columns.map((c) => [c.key, c.read]));
  const table = useHeaderFilters(rows, readers, () => setPage(1));
  const current = Math.min(page, Math.max(1, Math.ceil(table.rows.length / pageSize)));
  return (
    <>
      <div className="mc-scroll">
        <ResizableTable className={className}>
          <thead>
            <tr>
              {columns.map(({ key, label }) => (
                <ResizeHeader key={key}>{table.header(key, label)}</ResizeHeader>
              ))}
            </tr>
          </thead>
          <tbody>
            {!table.rows.length && (
              <tr>
                <td colSpan={columns.length} className="mc-empty">
                  没有符合条件的记录
                </td>
              </tr>
            )}
            {table.rows.slice((current - 1) * pageSize, current * pageSize).map(children)}
          </tbody>
        </ResizableTable>
      </div>
      <div className="mc-pager">
        <span>
          共 {table.rows.length} 条记录
          {table.active && (
            <button type="button" className="plain tf-clear" onClick={table.reset}>
              清除列筛选和排序
            </button>
          )}
        </span>
        {table.rows.length > pageSize && (
          <Pagination
            size="small"
            current={current}
            pageSize={pageSize}
            total={table.rows.length}
            showSizeChanger={false}
            onChange={setPage}
          />
        )}
      </div>
    </>
  );
}
