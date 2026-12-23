import { ask } from '@/shared/components/decision';
import { ImportPreview } from '@alds/workbench/preview';
import { useMemo, useState } from 'react';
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
  const [batch, setBatch] = useState(initial);
  const { added, updated, skipped, changes, errors, merge } = useMemo(
    () => reviewImport(tab, batch, data, saved),
    [tab, batch, data, saved],
  );
  const warning = useMemo(
    () => (tab === 'pv' ? dimensionLossWarning(data.pv, batch) : ''),
    [tab, data.pv, batch],
  );
  const blocked = useMemo(() => pending(tab, batch, data), [tab, batch, data]);
  async function close() {
    if (await ask('关闭将丢弃本次导入预览，继续吗？')) onClose();
  }
  async function apply() {
    if (
      updated &&
      !(await ask('将更新表格中 ' + updated + ' 条同一业务键的记录。请确认已核对变更前后的值。'))
    )
      return;
    onMerge(merge());
  }
  return (
    <ImportPreview
      title={tabs[tab]}
      rows={batch}
      rowKey={(row) => row.id}
      onClose={close}
      closeIcon={<Icon name="close" />}
      warning={warning}
      summary={
        <>
          {filename} · 共 {batch.length} 条，新增 {added} 条，更新 {updated} 条，跳过 {skipped} 条，
          {errors.size} 行待修正
        </>
      }
      instructions={
        errors.size
          ? '请修正红框中的内容。文件内有冲突时，请修改或移除冲突行。'
          : '点击保存后生效，未列出的记录保留。待补记录不能参与测算。'
      }
      filters={[
        {
          value: 'errors',
          label: `待修正及冲突（${errors.size}）`,
          matches: (r) => errors.has(r.id),
        },
        {
          value: '更新',
          label: `查看差异（${updated}）`,
          matches: (r) => changes.get(r.id)?.action === '更新',
        },
        {
          value: '新增',
          label: `新增（${added}）`,
          matches: (r) => changes.get(r.id)?.action === '新增',
        },
        {
          value: '跳过',
          label: `跳过（${skipped}）`,
          matches: (r) => changes.get(r.id)?.action === '跳过',
        },
        { value: 'blocked', label: `待补（${blocked.size}）`, matches: (r) => blocked.has(r.id) },
      ]}
      actions={
        <>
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
        </>
      }
    >
      {(visible) => (
        <CenterGrid
          preview={changes}
          tab={tab}
          rows={visible}
          data={data}
          errors={errors}
          blocked={blocked}
          change={(row, k, v) => setBatch(batch.map((r) => (r === row ? { ...r, [k]: v } : r)))}
          remove={(rows) => setBatch(batch.filter((r) => !rows.includes(r)))}
        />
      )}
    </ImportPreview>
  );
}
