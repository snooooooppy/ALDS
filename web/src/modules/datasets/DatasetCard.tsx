import { useRef, useState } from 'react';
import {
  clearDataset,
  importDataset,
  templateUrl,
  type DatasetPreview,
  type DatasetStatus,
} from '@/services/api';
import { request } from '@/services/httpClient';
import { Modal } from '@/shared/components/Modal';

type DatasetCardProps = {
  status: DatasetStatus;
  sampleMode?: boolean;
  onChanged: () => void;
  notify: (message: string, tone?: 'info' | 'success' | 'error') => void;
};

export function DatasetCard({ status, sampleMode, onChanged, notify }: DatasetCardProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [preview, setPreview] = useState<DatasetPreview | null>(null);
  const [offset, page] = useState(0);
  const [zones, setZones] = useState<string[]>([]);
  const [edit, setEdit] = useState<{ index: number; values: string[] } | null>(null);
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
      const result = await importDataset(status.kind, Array.from(files));
      notify(`${status.label} 已导入 ${result.imported} 行`, 'success');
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
      const data = await request<DatasetPreview>(
        '/api/v1/datasets/' + status.kind + '/preview?offset=' + start,
      );
      setZones(await request<string[]>('/api/v1/datasets/temperatures'));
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
      await request('/api/v1/datasets/' + status.kind + '/rows/' + (offset + edit.index), {
        method: 'PATCH',
        body: {
          before: preview.rows[edit.index].slice(0, edit.values.length),
          values: edit.values,
        },
      });
      await openPreview(offset);
      onChanged();
      notify('已保存，本次模拟已过期', 'success');
    } catch (e) {
      notify(String(e), 'error');
    } finally {
      setBusy(false);
    }
  };
  const clear = async () => {
    if (!window.confirm(`确认清空「${status.label}」？`)) {
      return;
    }
    setBusy(true);
    try {
      await clearDataset(status.kind);
      notify(`${status.label} 已清空`, 'success');
      onChanged();
    } catch (error) {
      notify(error instanceof Error ? error.message : String(error), 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="dcard">
      <h3>
        {status.label} <span className={`badge${isSample ? ' blue' : ''}`}>{badge}</span>
      </h3>
      <p>
        {{ quotes: 6, geo: 7, pv: 4, cap: 4 }[status.kind as 'quotes' | 'geo' | 'pv' | 'cap']} 列 ·{' '}
        {status.required ? '必需数据' : '可选数据'} ·{' '}
        {status.loaded
          ? `${status.row_count} 行`
          : sampleMode
            ? '仅在本次示例中使用'
            : '上传后自动记忆'}
      </p>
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
      {preview ? (
        <Modal title={`${status.label} 预览`} onClose={() => setPreview(null)}>
          <p className="hint">
            共 {preview.total} 行 · 第 {offset + 1}–{offset + preview.rows.length} 行
            <button
              className="btn sm"
              disabled={!offset || busy || !!edit}
              onClick={() => void openPreview(offset - 200)}
            >
              上一页
            </button>
            <button
              className="btn sm"
              disabled={offset + 200 >= preview.total || busy || !!edit}
              onClick={() => void openPreview(offset + 200)}
            >
              下一页
            </button>
            <a className="btn sm" href={'/api/v1/datasets/' + status.kind + '/export'} download>
              导出全部
            </a>
          </p>
          <div className="tblwrap">
            <table>
              <thead>
                <tr>
                  <th>操作</th>
                  {preview.columns.map((column) => (
                    <th key={column}>{column}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((row, index) => (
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
                        <button
                          className="btn sm"
                          disabled={!!edit || busy}
                          onClick={() =>
                            setEdit({
                              index,
                              values: row.filter((_, k) => !preview.columns[k].includes('自动')),
                            })
                          }
                        >
                          编辑
                        </button>
                      )}
                    </td>
                    {row.map((cell, k) => {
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
                            preview.columns[k] === '适用温区' ? (
                              <select
                                aria-label="适用温区"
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
            </table>
          </div>
        </Modal>
      ) : null}
    </div>
  );
}
