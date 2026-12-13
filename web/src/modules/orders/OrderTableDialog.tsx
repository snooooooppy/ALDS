import { useState, useEffect } from 'react';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import { getTemperatures, type OrderRow } from '@/services/api';
import { Modal } from '@/shared/components/Modal';

type OrderTableDialogProps = {
  rows: OrderRow[];
  hidden: string[];
  onClose: () => void;
  onSave: (rows: OrderRow[]) => void;
  onOpenColumns: () => void;
};

export function OrderTableDialog({
  rows,
  hidden,
  onClose,
  onSave,
  onOpenColumns,
}: OrderTableDialogProps) {
  const [zones, setZones] = useState<string[]>([]);
  useEffect(() => {
    void getTemperatures()
      .then(setZones)
      .catch(() => setZones([]));
  }, []);
  const visible = ORDER_COLUMNS.filter((column) => !hidden.includes(column.key));
  // Retain every field even when the user reorders or hides columns mid-edit.
  const [draft, setDraft] = useState(() => rows.map((row) => ({ ...row, qty: String(row.qty) })));
  const change = (rowIndex: number, key: keyof OrderRow, value: string) => {
    setDraft((current) =>
      current.map((row, index) => (index === rowIndex ? { ...row, [key]: value } : row)),
    );
  };
  const submit = () => onSave(draft.map((row) => ({ ...row, qty: Number(row.qty) })));

  return (
    <Modal
      title="待分析订单信息 · 在线编辑（35 列全可编辑）"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onOpenColumns}>
            列设置
          </button>
          <button type="button" className="btn primary" onClick={submit}>
            保存订单
          </button>
        </>
      }
    >
      <p className="hint">
        全部 {ORDER_COLUMNS.length} 列均可输入并保存；当前显示 {visible.length}{' '}
        列（可在「列设置」调整）。
      </p>
      <datalist id="order-zones">
        {zones.map((t) => (
          <option key={t} value={t} />
        ))}
      </datalist>
      <div className="tblwrap" style={{ maxHeight: '58vh' }}>
        <table>
          <thead>
            <tr>
              <th>行</th>
              {visible.map((column) => (
                <th key={column.key}>{column.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((_row, rowIndex) => (
              <tr key={rowIndex}>
                <td>{rowIndex + 1}</td>
                {visible.map((column) => (
                  <td key={column.key}>
                    <input
                      list={column.key === 'zone_raw' ? 'order-zones' : undefined}
                      className="input"
                      style={{ minWidth: 130 }}
                      value={draft[rowIndex]?.[column.key] ?? ''}
                      onChange={(event) => change(rowIndex, column.key, event.target.value)}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Modal>
  );
}
