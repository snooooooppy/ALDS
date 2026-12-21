import { SearchOutlined, UndoOutlined } from '@ant-design/icons';
import { useRef, useState } from 'react';
import { useHeaderFilters, type ColumnReader } from '@alds/workbench/table';
import { Pagination } from 'antd';
import zhCN from 'antd/locale/zh_CN';

const pageSize = 20;

export function useRecords<T>(
  source: T[],
  readers: Record<string, ColumnReader<T>>,
  matches: (row: T, query: string) => boolean,
) {
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const viewport = useRef<HTMLDivElement>(null);
  function go(next: number) {
    setPage(next);
    if (viewport.current) viewport.current.scrollTop = 0;
  }
  const query = search.trim().toLowerCase();
  const results = query ? source.filter((row) => matches(row, query)) : source;
  const table = useHeaderFilters(results, readers, () => go(1));
  const total = table.rows.length;
  const current = Math.min(page, Math.max(1, Math.ceil(total / pageSize)));
  function clear() {
    setSearch('');
    table.reset();
  }
  return {
    viewport,
    pageSize,
    header: table.header,
    rows: table.rows.slice((current - 1) * pageSize, current * pageSize),
    clear,
    go,
    searchField: (label: string, placeholder: string) => (
      <label className="records-search">
        <SearchOutlined aria-hidden />
        <input
          type="search"
          aria-label={label}
          placeholder={placeholder}
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            go(1);
          }}
        />
      </label>
    ),
    pager: (
      <div className="records-pager">
        <span role="status">
          {query || table.filtered ? '显示 ' + total + ' / ' : '共 '}
          {source.length} 条
        </span>
        {(query || table.active) && (
          <button className="plain" onClick={clear}>
            <UndoOutlined aria-hidden />
            {table.active ? '清除筛选和排序' : '清空搜索'}
          </button>
        )}
        {total > pageSize && (
          <Pagination
            locale={zhCN.Pagination}
            size="small"
            current={current}
            pageSize={pageSize}
            total={total}
            showSizeChanger={false}
            showLessItems
            onChange={go}
          />
        )}
      </div>
    ),
  };
}
