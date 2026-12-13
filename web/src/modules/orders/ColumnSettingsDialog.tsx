import { useState } from 'react';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import { Modal } from '@/shared/components/Modal';

type ColumnSettingsDialogProps = {
  hidden: string[];
  onClose: () => void;
  onSave: (hidden: string[]) => void;
};

export function ColumnSettingsDialog({ hidden, onClose, onSave }: ColumnSettingsDialogProps) {
  const [current, setCurrent] = useState<Set<string>>(() => new Set(hidden));

  const toggle = (key: string) => {
    setCurrent((previous) => {
      const next = new Set(previous);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });
  };

  return (
    <Modal
      title="列显隐设置（默认全显）"
      onClose={onClose}
      footer={
        <button type="button" className="btn primary" onClick={() => onSave(Array.from(current))}>
          应用并记住
        </button>
      }
    >
      <p className="hint">
        勾选即时生效并记住在本机浏览器；隐藏只影响网页展示，导出恒为 35 列全量。
      </p>
      <div className="row">
        <button type="button" className="btn sm" onClick={() => setCurrent(new Set())}>
          全显
        </button>
        <button
          type="button"
          className="btn sm"
          onClick={() => setCurrent(new Set(ORDER_COLUMNS.map((column) => column.key)))}
        >
          全隐
        </button>
        <span className="muted">共 {ORDER_COLUMNS.length} 列</span>
      </div>
      <div className="colvis">
        {ORDER_COLUMNS.map((column) => (
          <label key={column.key}>
            <input
              type="checkbox"
              checked={!current.has(column.key)}
              onChange={() => toggle(column.key)}
            />
            {column.label}
          </label>
        ))}
      </div>
    </Modal>
  );
}
