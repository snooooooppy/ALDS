import { useRef, useState, type ReactNode } from 'react';
import { Dropdown } from 'antd';
import { CaretDownFilled, CaretUpFilled, FilterFilled } from '@ant-design/icons';
import './tableFilters.css';

type Props = {
  label: ReactNode;
  name: string;
  sortName?: string;
  direction: 'ascend' | 'descend' | null;
  selected: string[];
  choices: () => string[];
  onSort: () => void;
  onFilter: (values: string[]) => void;
};

const display = (value: string) => value || '（空白）';
const chunk = 100;

export function TableFilterHeader({
  label,
  name,
  sortName = name,
  direction,
  selected,
  choices,
  onSort,
  onFilter,
}: Props) {
  const [options, setOptions] = useState<string[] | null>(null);
  const [draft, setDraft] = useState(new Set<string>());
  const [query, search] = useState('');
  const [limit, more] = useState(chunk);
  const trigger = useRef<HTMLButtonElement>(null);
  const text = query.trim().toLocaleLowerCase();
  const matches = text
    ? options?.filter((v) => display(v).toLocaleLowerCase().includes(text))
    : options;

  const close = (apply = true) => {
    setOptions(null);
    if (apply && (draft.size !== selected.length || selected.some((v) => !draft.has(v)))) {
      onFilter([...draft]);
    }
  };
  const state = direction === 'ascend' ? '升序' : direction === 'descend' ? '降序' : '未排序';
  return (
    <span className="tf-column">
      <button
        type="button"
        className="tf-sort"
        aria-label={
          (sortName !== name && typeof label === 'string' ? label + '，' : '') +
          '按' +
          sortName +
          '排序'
        }
        title={sortName + ' · ' + state}
        onClick={onSort}
      >
        <span>{label}</span>
        <span className="tf-carets" aria-hidden="true">
          <CaretUpFilled className={direction === 'ascend' ? 'tf-on' : ''} />
          <CaretDownFilled className={direction === 'descend' ? 'tf-on' : ''} />
        </span>
      </button>
      <Dropdown
        trigger={['click']}
        destroyOnHidden
        placement="bottomRight"
        open={!!options}
        getPopupContainer={(node) => node.closest('dialog') ?? document.body}
        onOpenChange={(open) => {
          if (!open) return close();
          search('');
          more(chunk);
          setDraft(new Set(selected));
          setOptions(choices());
        }}
        popupRender={() => (
          <div
            className="tf-menu ant-table-filter-dropdown"
            role="group"
            aria-label={name + '筛选选项'}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                e.preventDefault();
                e.stopPropagation();
                close(false);
                trigger.current?.focus();
              }
            }}
          >
            {(options?.length ?? 0) > 8 && (
              <input
                className="tf-search"
                type="search"
                value={query}
                placeholder="搜索筛选项"
                aria-label={'搜索' + name}
                onChange={(e) => {
                  search(e.target.value);
                  more(chunk);
                }}
              />
            )}
            <div
              className="tf-values"
              key={query}
              onScroll={(e) => {
                const node = e.currentTarget;
                if (node.scrollTop + node.clientHeight >= node.scrollHeight - 30)
                  more((n) => n + chunk);
              }}
            >
              {matches?.slice(0, limit).map((value) => (
                <label key={value} className={draft.has(value) ? 'tf-checked' : ''}>
                  <input
                    type="checkbox"
                    checked={draft.has(value)}
                    onChange={(e) => {
                      const next = new Set(draft);
                      if (e.target.checked) next.add(value);
                      else next.delete(value);
                      setDraft(next);
                    }}
                  />
                  <span>{display(value)}</span>
                </label>
              ))}
              {matches && matches.length > limit && (
                <button type="button" onClick={() => more((n) => n + chunk)}>
                  查看更多
                </button>
              )}
              {!matches?.length && <div className="tf-empty">暂无匹配项</div>}
            </div>
            <div className="tf-actions">
              <button type="button" onClick={() => setDraft(new Set())} disabled={!draft.size}>
                重置
              </button>
              <button type="button" onClick={() => close()}>
                确定
              </button>
            </div>
          </div>
        )}
      >
        <button
          ref={trigger}
          type="button"
          aria-label={'筛选' + name}
          aria-expanded={!!options}
          aria-pressed={!!selected.length}
          className="tf-filter ant-table-filter-trigger"
          title={selected.length ? '已选 ' + selected.length + ' 项' : '筛选'}
        >
          <FilterFilled aria-hidden />
        </button>
      </Dropdown>
    </span>
  );
}
