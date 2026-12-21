import { useEffect, useMemo, useRef, useState } from 'react';
import { CenterGrid, Icon } from './CenterGrid';
import { dimensionLossWarning, pending, tabs, type Row, type Tab, type Tables } from './center';
import { reviewImport } from './importDraft';

export function ImportReview({
  filename,
  initial,
  tab,
  data,
  saved,
  onClose,
  onMerge,
}: {
  filename: string;
  initial: Row[];
  tab: Tab;
  data: Tables;
  saved: Tables;
  onClose: () => void;
  onMerge: (rows: Row[]) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [batch, setBatch] = useState(initial);
  const [filter, setFilter] = useState('');
  const [editing, setEditing] = useState('');
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  const { added, updated, skipped, changes, errors, merge } = useMemo(
    () => reviewImport(tab, batch, data, saved),
    [tab, batch, data, saved],
  );
  const warning = useMemo(
    () => (tab === 'pv' ? dimensionLossWarning(data.pv, batch) : ''),
    [tab, data.pv, batch],
  );
  const blocked = useMemo(() => pending(tab, batch, data), [tab, batch, data]);
  const visible = batch.filter(
    (row) =>
      !filter ||
      row.id === editing ||
      (filter === 'errors'
        ? errors.has(row.id)
        : filter === 'blocked'
          ? blocked.has(row.id)
          : changes.get(row.id)?.action === filter),
  );
  function close() {
    if (window.confirm('关闭将丢弃本次导入预览，继续吗？')) onClose();
  }
  function apply() {
    if (
      updated &&
      !window.confirm('将更新草稿中 ' + updated + ' 条同一业务键的记录。请确认已核对变更前后的值。')
    )
      return;
    onMerge(merge());
  }
  return (
    <dialog
      ref={dialog}
      aria-label="批量导入预览"
      onFocus={(e) => setEditing((e.target as HTMLElement).closest('tr')?.dataset.rowKey ?? '')}
      onBlur={() => setEditing('')}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <div className="mc-head">
        <div>
          <h1>批量导入预览 · {tabs[tab]}</h1>
          {warning && (
            <p role="alert" className="mc-dimension-warning">
              {warning}
            </p>
          )}
          <p>
            {filename} · 共 {batch.length} 条，新增 {added} 条，更新 {updated} 条，跳过 {skipped}{' '}
            条，{errors.size} 行待修正
          </p>
        </div>
        <button className="plain" aria-label="关闭" onClick={close}>
          <Icon name="close" />
        </button>
      </div>
      <div className="mc-filter">
        {errors.size
          ? '请修正红框中的内容。文件内有冲突时，请修改或移除冲突行。'
          : '仅合并到草稿，未列出的记录保留。待补记录不能参与测算。'}
        <select
          aria-label="筛选导入结果"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        >
          <option value="">全部记录</option>
          <option value="errors">待修正及冲突（{errors.size}）</option>
          <option value="更新">查看差异（{updated}）</option>
          <option value="新增">新增（{added}）</option>
          <option value="跳过">跳过（{skipped}）</option>
          <option value="blocked">待补（{blocked.size}）</option>
        </select>
      </div>
      <CenterGrid
        key={filter}
        preview={changes}
        tab={tab}
        rows={visible}
        data={data}
        errors={errors}
        blocked={blocked}
        change={(row, k, v) => setBatch(batch.map((r) => (r === row ? { ...r, [k]: v } : r)))}
        remove={(rows) => setBatch(batch.filter((r) => !rows.includes(r)))}
      />
      <div className="mc-tools">
        <button className="portal-btn" onClick={close}>
          取消
        </button>
        <button
          className="portal-btn primary"
          disabled={!!errors.size || !(added + updated)}
          onClick={apply}
        >
          导入 {added + updated} 条记录
        </button>
      </div>
    </dialog>
  );
}
