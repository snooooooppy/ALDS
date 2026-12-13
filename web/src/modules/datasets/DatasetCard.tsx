import { useRef, useState } from 'react';
import {
  clearDataset,
  importDataset,
  previewDataset,
  templateUrl,
  type DatasetPreview,
  type DatasetStatus,
} from '@/services/api';
import { Modal } from '@/shared/components/Modal';

type DatasetCardProps = {
  status: DatasetStatus;
  onChanged: () => void;
  notify: (message: string, tone?: 'info' | 'success' | 'error') => void;
};

export function DatasetCard({ status, onChanged, notify }: DatasetCardProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<DatasetPreview | null>(null);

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

  const openPreview = async () => {
    setBusy(true);
    try {
      setPreview(await previewDataset(status.kind));
    } catch (error) {
      notify(error instanceof Error ? error.message : String(error), 'error');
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
      <h3>{status.label}</h3>
      <p>
        {status.required ? '必需' : '可选'} ·{' '}
        {status.loaded ? `已导入 ${status.row_count} 行` : '未导入'}
      </p>
      <div className="acts">
        <input
          ref={inputRef}
          type="file"
          accept=".csv,.xlsx"
          hidden
          multiple={status.kind === 'quotes'}
          onChange={(event) => void importFiles(event.target.files)}
        />
        <button
          type="button"
          className="btn sm primary"
          disabled={busy}
          onClick={() => inputRef.current?.click()}
        >
          导入
        </button>
        <button
          type="button"
          className="btn sm"
          disabled={!status.loaded || busy}
          onClick={openPreview}
        >
          预览
        </button>
        <a className="btn sm" href={templateUrl(status.kind)} download>
          模板
        </a>
        <button type="button" className="btn sm" disabled={!status.loaded || busy} onClick={clear}>
          清空
        </button>
        <span className={`badge ${status.loaded ? 'ok' : 'warn'}`}>
          {status.loaded ? '就绪' : '缺失'}
        </span>
      </div>
      {preview ? (
        <Modal title={`${status.label} 预览`} onClose={() => setPreview(null)}>
          <p className="hint">
            共 {preview.total} 行，显示前 {preview.rows.length} 行
          </p>
          <div className="tblwrap">
            <table>
              <thead>
                <tr>
                  {preview.columns.map((column) => (
                    <th key={column}>{column}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((row, index) => (
                  <tr key={index}>
                    {row.map((cell, cellIndex) => (
                      <td key={cellIndex}>{cell}</td>
                    ))}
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
