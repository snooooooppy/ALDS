import { ask } from '@/shared/components/decision';
import { ResizableTable, ResizeHeader } from '@alds/workbench/resizable-table';
import { useRef, useState } from 'react';
import {
  clearDataset,
  addDatasetRow,
  deleteDatasetRow,
  datasetExportUrl,
  previewDataset,
  editDataset,
  getTemperatures,
  importDataset,
  templateUrl,
  type DatasetPreview,
  type DatasetStatus,
} from '@/services/api';

import { useHeaderFilters, type ColumnReader } from '@alds/workbench/table';
import { Modal } from '@/shared/components/Modal';

const isTemperature = (label: string) => ['适用温区', '运输温区', '默认存储温区'].includes(label);
const optionalFields = ['长（mm）', '宽（mm）', '高（mm）'];

type DatasetCardProps = {
  status: DatasetStatus;
  workspace: string;
  sampleMode?: boolean;
  onChanged: () => void;
  notify: (message: string, tone?: 'info' | 'success' | 'error') => void;
};

export function DatasetCard({
  workspace,
  status,
  sampleMode,
  onChanged,
  notify,
}: DatasetCardProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState<string[] | null>(null);
  const [dragging, setDragging] = useState(false);
  const [preview, setPreview] = useState<DatasetPreview | null>(null);
  const [start, page] = useState(0);
  const [zones, setZones] = useState<string[]>([]);
  const [edit, setEdit] = useState<{ index: number; values: string[] } | null>(null);
  const readers: Record<string, ColumnReader<number>> = {};
  preview?.columns.forEach((column, k) => {
    readers[column] = (i) => preview.rows[i][k];
  });
  const table = useHeaderFilters(preview?.rows.map((_, i) => i) ?? [], readers, () => page(0));
  const pageSize = preview?.page_size ?? 200;
  const offset = Math.min(
    start,
    Math.max(0, Math.floor((table.rows.length - 1) / pageSize) * pageSize),
  );
  const visible = table.rows.slice(offset, offset + pageSize);
  const isSample = status.source === '内置示例';
  const badge = status.loaded
    ? isSample
      ? '示例数据'
      : sampleMode
        ? '临时数据'
        : '已记忆'
    : '未载入';

  const importFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) {
      return;
    }
    setBusy(true);
    try {
      const result = await importDataset(status.kind, Array.from(files), workspace);
      const added = result.added_temperatures ?? [];
      const message = added.length
        ? `，已新增 ${added.length} 个温区（${added.slice(0, 4).join('、')}${added.length > 4 ? ' 等' : ''}）`
        : '';
      const warnings = result.warnings?.length ? `。${result.warnings.join('；')}` : '';
      notify(`${status.label} 已导入 ${result.imported} 行${message}${warnings}`, 'success');
      onChanged();
    } catch (error) {
      notify(error instanceof Error ? error.message : String(error), 'error');
    } finally {
      setBusy(false);
      if (inputRef.current) {
        inputRef.current.value = '';
      }
    }
  };

  const openPreview = async (start = 0) => {
    setBusy(true);
    try {
      const data = await previewDataset(status.kind, 0);
      // Filter the complete snapshot, never just the page on screen.
      while (data.rows.length < data.total) {
        const next = await previewDataset(status.kind, data.rows.length);
        if (next.version !== data.version || !next.rows.length)
          throw new Error('数据已变化，请重新打开预览');
        data.rows.push(...next.rows);
      }
      setZones(await getTemperatures());
      setEdit(null);
      page(start);
      setPreview(data);
    } catch (error) {
      notify(error instanceof Error ? error.message : String(error), 'error');
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    if (!edit || !preview) return;
    setBusy(true);
    try {
      await editDataset(preview, edit.index, 0, edit.values, workspace);
      await openPreview(offset);
      onChanged();
      notify('已保存，本次模拟已过期', 'success');
    } catch (e) {
      notify(String(e), 'error');
    } finally {
      setBusy(false);
    }
  };
  const startAdding = async () => {
    setBusy(true);
    try {
      if (status.columns.some(isTemperature)) setZones(await getTemperatures());
      setDraft(status.columns.map(() => ''));
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), 'error');
    } finally {
      setBusy(false);
    }
  };
  const add = async () => {
    if (!draft) return;
    setBusy(true);
    try {
      await addDatasetRow(status, draft, workspace);
      setDraft(null);
      onChanged();
      notify(status.label + '已新增一行，请重新模拟', 'success');
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), 'error');
    } finally {
      setBusy(false);
    }
  };
  const remove = async (index: number) => {
    if (!preview || !(await ask('确认删除「' + status.label + '」第 ' + (index + 1) + ' 行？')))
      return;
    setBusy(true);
    try {
      await deleteDatasetRow(preview, index, 0, workspace);
      if (preview.total === 1) setPreview(null);
      else await openPreview(offset);
      onChanged();
      notify('记录已删除，请重新模拟', 'success');
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), 'error');
    } finally {
      setBusy(false);
    }
  };
  const clear = async () => {
    if (!(await ask(`确认清空「${status.label}」？`))) {
      return;
    }
    setBusy(true);
    try {
      await clearDataset(status.kind, workspace);
      notify(`${status.label} 已清空`, 'success');
      onChanged();
    } catch (error) {
      notify(error instanceof Error ? error.message : String(error), 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="dcard" id={status.kind}>
      <h3>
        {status.label} <span className={`badge${isSample ? ' blue' : ''}`}>{badge}</span>
      </h3>
      <p>
        {status.columns.length} 列 · {status.required ? '必需数据' : '可选数据'} ·{' '}
        {status.loaded
          ? `${status.row_count} 行`
          : sampleMode
            ? '仅在本次示例中使用'
            : '上传后自动记忆'}
      </p>
      {status.kind === 'quotes' && (
        <div className="hint">
          请使用已启用的运输温区。供应商、箱型和温区须匹配箱型规格，时效以小时填写。
        </div>
      )}
      <div className="files">
        {status.loaded ? (
          <div className="file">
            <span className="fn" title={status.source ?? ''}>
              {status.source || '已导入'}
            </span>
            <span className={`badge ${isSample ? 'blue' : 'ok'}`}>{badge}</span>
            <span className="muted">{status.row_count}行</span>
          </div>
        ) : (
          <div className="muted">暂无文件</div>
        )}
      </div>
      <input
        ref={inputRef}
        type="file"
        accept=".csv,.xlsx"
        hidden
        multiple={status.kind === 'quotes'}
        onChange={(event) => void importFiles(event.target.files)}
      />
      <div
        className={`drop${dragging ? ' over' : ''}`}
        onClick={() => inputRef.current?.click()}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          void importFiles(event.dataTransfer.files);
        }}
      >
        拖入文件或点击选择{status.kind === 'quotes' ? '（可多选）' : ''}
      </div>
      <div className="acts" style={{ marginTop: '10px' }}>
        <button
          type="button"
          className="btn sm"
          disabled={busy}
          onClick={() => inputRef.current?.click()}
        >
          选择文件
        </button>
        <button type="button" className="btn sm" disabled={busy} onClick={() => void startAdding()}>
          新增记录
        </button>
        <a className="btn sm" href={templateUrl(status.kind)} download>
          下载模板
        </a>
        <button
          type="button"
          className="btn sm"
          disabled={!status.loaded || busy}
          onClick={() => void openPreview()}
        >
          在线查看
        </button>
        <button type="button" className="btn sm" disabled={!status.loaded || busy} onClick={clear}>
          清空本模块
        </button>
      </div>
      {draft && (
        <Modal
          title={'新增' + status.label}
          onClose={() => {
            if (!busy) setDraft(null);
          }}
          footer={
            <button
              className="btn primary"
              disabled={
                busy ||
                draft.some((v, i) => !v.trim() && !optionalFields.includes(status.columns[i]))
              }
              onClick={() => void add()}
            >
              保存新增
            </button>
          }
        >
          <div className="grid2">
            {status.columns.map((label, index) => {
              const change = (value: string) =>
                setDraft(draft.map((v, i) => (i === index ? value : v)));
              return (
                <label className="field" key={label}>
                  <span className="field__label">{label}</span>
                  {isTemperature(label) ? (
                    <select
                      className="input"
                      value={draft[index]}
                      onChange={(e) => change(e.target.value)}
                    >
                      <option value="" disabled>
                        请选择温区
                      </option>
                      {zones.map((zone) => (
                        <option key={zone}>{zone}</option>
                      ))}
                    </select>
                  ) : (
                    <input
                      className="input"
                      value={draft[index]}
                      maxLength={256}
                      onChange={(e) => change(e.target.value)}
                    />
                  )}
                </label>
              );
            })}
          </div>
        </Modal>
      )}
      {preview ? (
        <Modal
          title={`${status.label} 预览`}
          onClose={() => {
            table.reset();
            setPreview(null);
          }}
        >
          <p className="hint">
            共 {table.rows.length} 行
            {visible.length > 0 && (
              <>
                {' '}
                · 第 {offset + 1}–{offset + visible.length} 行
              </>
            )}
            {table.active && (
              <button type="button" className="btn sm" disabled={!!edit} onClick={table.reset}>
                清除列筛选和排序
              </button>
            )}
            <button
              className="btn sm"
              disabled={!offset || busy || !!edit}
              onClick={() => page(offset - pageSize)}
            >
              上一页
            </button>
            <button
              className="btn sm"
              disabled={offset + pageSize >= table.rows.length || busy || !!edit}
              onClick={() => page(offset + pageSize)}
            >
              下一页
            </button>
            <a className="btn sm" href={datasetExportUrl(status.kind)} download>
              导出全部
            </a>
          </p>
          <div className="tblwrap">
            <ResizableTable scopeKey={status.kind}>
              <thead inert={busy || !!edit}>
                <tr>
                  <ResizeHeader>操作</ResizeHeader>
                  {preview.columns.map((column) => (
                    <ResizeHeader key={column}>{table.header(column, column)}</ResizeHeader>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visible.map((index) => (
                  <tr key={index}>
                    <td>
                      {edit?.index === index ? (
                        <>
                          <button className="btn sm" disabled={busy} onClick={() => void save()}>
                            保存
                          </button>
                          <button className="btn sm" onClick={() => setEdit(null)}>
                            取消
                          </button>
                        </>
                      ) : (
                        <>
                          <button
                            className="btn sm"
                            disabled={!!edit || busy}
                            onClick={() =>
                              setEdit({
                                index,
                                values: preview.rows[index].filter(
                                  (_, k) => !preview.columns[k].includes('自动'),
                                ),
                              })
                            }
                          >
                            编辑
                          </button>
                          <button
                            className="btn sm"
                            disabled={!!edit || busy}
                            onClick={() => void remove(index)}
                          >
                            删除
                          </button>
                        </>
                      )}
                    </td>
                    {preview.rows[index].map((cell, k) => {
                      const change = (v: string) => {
                        if (edit)
                          setEdit({
                            ...edit,
                            values: edit.values.map((old, i) => (i === k ? v : old)),
                          });
                      };
                      return (
                        <td key={k}>
                          {edit?.index === index && k < edit.values.length ? (
                            isTemperature(preview.columns[k]) ? (
                              <select
                                aria-label={preview.columns[k]}
                                value={edit.values[k]}
                                onChange={(e) => change(e.target.value)}
                              >
                                {zones.map((t) => (
                                  <option key={t}>{t}</option>
                                ))}
                              </select>
                            ) : (
                              <input
                                aria-label={preview.columns[k]}
                                style={{ width: 110 }}
                                value={edit.values[k]}
                                onChange={(e) => change(e.target.value)}
                              />
                            )
                          ) : (
                            cell
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </ResizableTable>
          </div>
        </Modal>
      ) : null}
    </div>
  );
}
