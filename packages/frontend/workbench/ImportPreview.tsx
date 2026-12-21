import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react';

type Props<T> = {
  title: string;
  rows: T[];
  rowKey: (row: T) => string;
  filters: { value: string; label: string; matches: (row: T) => boolean }[];
  initialFilter?: string;
  onFilterChange?: (filter: string) => void;
  summary: ReactNode;
  warning?: ReactNode;
  instructions: ReactNode;
  closeIcon?: ReactNode;
  onClose: () => void;
  actions: ReactNode;
  children: (visible: T[]) => ReactNode;
};

export function ImportPreview<T>({
  title,
  rows,
  rowKey,
  filters,
  initialFilter,
  onFilterChange,
  summary,
  warning,
  instructions,
  closeIcon,
  onClose,
  actions,
  children,
}: Props<T>) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [filter, setFilter] = useState(initialFilter ?? '');
  const [editing, setEditing] = useState('');
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  const active = filters.find((option) => option.value === filter);
  // A correction can remove a row from this view. Keep its editor alive until blur.
  const visible = active
    ? rows.filter((row) => rowKey(row) === editing || active.matches(row))
    : rows;
  return (
    <dialog
      ref={dialog}
      aria-label="批量导入预览"
      onFocus={(e) => setEditing((e.target as HTMLElement).closest('tr')?.dataset.rowKey ?? '')}
      onBlur={() => setEditing('')}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      <div className="mc-head">
        <div>
          <h1>批量导入预览 · {title}</h1>
          {warning && (
            <p role="alert" className="mc-dimension-warning">
              {warning}
            </p>
          )}
          <p>{summary}</p>
        </div>
        <button type="button" className="plain" aria-label="关闭" onClick={onClose}>
          {closeIcon ?? '×'}
        </button>
      </div>
      <div className="mc-filter">
        {instructions}
        <select
          aria-label="筛选导入结果"
          value={active?.value ?? ''}
          onChange={(e) => {
            setFilter(e.target.value);
            onFilterChange?.(e.target.value);
          }}
        >
          <option value="">全部记录</option>
          {filters.map(({ value, label }) => (
            <option value={value} key={value}>
              {label}
            </option>
          ))}
        </select>
      </div>
      <Fragment key={filter}>{children(visible)}</Fragment>
      <div className="mc-tools">{actions}</div>
    </dialog>
  );
}
