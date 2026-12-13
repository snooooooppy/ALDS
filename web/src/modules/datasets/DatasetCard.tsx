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
import { StatusBadge } from '@/shared/components/StatusBadge';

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
    <div className="card dataset-card">
      <div className="dataset-card__head">
        <div>
          <h3 className="dataset-card__title">{status.label}</h3>
          <p className="dataset-card__meta">
            {status.required ? '必需' : '可选'} ·{' '}
            {status.loaded ? `已导入 ${status.row_count} 行` : '未导入'}
          </p>
        </div>
        {status.required ? (
          <StatusBadge kind={status.loaded ? 'ok' : 'warn'}>
            {status.loaded ? '就绪' : '缺失'}
          </StatusBadge>
        ) : null}
      </div>
      <div className="dataset-card__actions">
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
          className="button button--primary"
          disabled={busy}
          onClick={() => inputRef.current?.click()}
        >
          导入
        </button>
        <button
          type="button"
          className="button"
          disabled={!status.loaded || busy}
          onClick={openPreview}
        >
          预览
        </button>
        <a className="button" href={templateUrl(status.kind)} download>
          模板
        </a>
        <button type="button" className="button" disabled={!status.loaded || busy} onClick={clear}>
          清空
        </button>
      </div>
      {preview ? (
        <Modal title={`${status.label} 预览`} onClose={() => setPreview(null)}>
          <p className="dataset-card__meta">
            共 {preview.total} 行，显示前 {preview.rows.length} 行
          </p>
          <div className="table-scroll">
            <table className="data-table">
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
