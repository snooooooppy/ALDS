import { useState } from 'react';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import { defaultHidden, labels } from './review';
import { Modal } from '@/shared/components/Modal';
import { PackingLoader } from '@/shared/components/AsyncState';

type ColumnSettingsDialogProps = {
  hidden: string[];
  saving: boolean;
  onClose: () => void;
  onSave: (hidden: string[], reset?: boolean) => void;
};

export function ColumnSettingsDialog({
  hidden,
  saving,
  onClose,
  onSave,
}: ColumnSettingsDialogProps) {
  const [reset, setReset] = useState(false);
  const [search, find] = useState('');
  function preset(extra: string[]) {
    setCurrent(new Set(defaultHidden.filter((k) => !extra.includes(k))));
  }
  const matches = ORDER_COLUMNS.filter((c) =>
    (c.label + ' ' + (labels[c.key] ?? '') + ' ' + c.key)
      .toLowerCase()
      .includes(search.trim().toLowerCase()),
  );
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
      title="列显隐设置"
      onClose={() => {
        if (!saving) onClose();
      }}
      footer={
        <button
          type="button"
          className="btn primary order-action"
          disabled={saving || current.size >= ORDER_COLUMNS.length}
          aria-busy={saving}
          onClick={() => onSave(Array.from(current), reset)}
        >
          {saving ? <PackingLoader label="正在保存…" /> : '应用并记住'}
        </button>
      }
    >
      <p className="hint">应用后将列设置保存在本机。隐藏只影响网页展示，导出仍包含全部 35 列。</p>
      <div className="field-presets" inert={saving}>
        <input
          type="search"
          className="compact-search"
          aria-label="查找列"
          placeholder="输入字段名"
          value={search}
          onChange={(e) => find(e.target.value)}
        />
        <button type="button" className="btn sm" onClick={() => setCurrent(new Set())}>
          全显
        </button>
        <button type="button" className="btn sm" onClick={() => setCurrent(new Set(defaultHidden))}>
          核心字段
        </button>
        <button
          type="button"
          className="btn sm"
          onClick={() =>
            preset([
              'hospital_city',
              'hospital_address',
              'receiver',
              'receiver_phone',
              'backup_receiver',
              'backup_contact',
              'arrival_time',
              'special_requirement',
            ])
          }
        >
          收货信息
        </button>
        <button
          type="button"
          className="btn sm"
          onClick={() =>
            preset([
              'submit_time',
              'update_time',
              'creator',
              'updater',
              'creator_dept',
              'unique_value',
              'parent_record',
            ])
          }
        >
          审计信息
        </button>
        <button
          type="button"
          className="btn sm"
          onClick={() => {
            setCurrent(new Set(defaultHidden));
            setReset(true);
          }}
        >
          恢复默认布局
        </button>
        <span className="muted">
          已选 {ORDER_COLUMNS.length - current.size} / {ORDER_COLUMNS.length} 列
        </span>
      </div>
      <div className="colvis" inert={saving}>
        {!matches.length && <p>未找到匹配字段</p>}
        {matches.map((column) => (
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
