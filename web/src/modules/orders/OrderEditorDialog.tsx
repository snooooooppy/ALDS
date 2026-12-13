import { useState } from 'react';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import type { OrderRow } from '@/services/api';
import { Modal } from '@/shared/components/Modal';

type OrderEditorDialogProps = {
  row: OrderRow;
  onClose: () => void;
  onSubmit: (row: OrderRow) => void;
};

export function OrderEditorDialog({ row, onClose, onSubmit }: OrderEditorDialogProps) {
  const [draft, setDraft] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      ORDER_COLUMNS.map((column) => [
        column.key,
        String((row as unknown as Record<string, unknown>)[column.key] ?? ''),
      ]),
    ),
  );

  const submit = () => {
    const payload = { ...(row as unknown as Record<string, unknown>) };
    for (const column of ORDER_COLUMNS) {
      payload[column.key] =
        column.key === 'qty' ? Number(draft[column.key] || 0) : draft[column.key];
    }
    onSubmit(payload as unknown as OrderRow);
  };

  return (
    <Modal
      title="编辑订单"
      onClose={onClose}
      footer={
        <button type="button" className="button button--primary" onClick={submit}>
          保存
        </button>
      }
    >
      <div className="form-grid">
        {ORDER_COLUMNS.map((column) => (
          <label key={column.key} className="field">
            <span className="field__label">{column.label}</span>
            <input
              className="input"
              value={draft[column.key] ?? ''}
              onChange={(event) =>
                setDraft((current) => ({ ...current, [column.key]: event.target.value }))
              }
            />
          </label>
        ))}
      </div>
    </Modal>
  );
}
