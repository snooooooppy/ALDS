import { useState } from 'react';
import { ORDER_COLUMNS } from '@/config/orderColumns';
import type { OrderRow } from '@/services/api';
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
  const visible = ORDER_COLUMNS.filter((column) => !hidden.includes(column.key));
  const [draft, setDraft] = useState<string[][]>(() =>
    rows.map((row) =>
      visible.map((column) =>
        String((row as unknown as Record<string, unknown>)[column.key] ?? ''),
      ),
    ),
  );

  const change = (rowIndex: number, columnIndex: number, value: string) => {
    setDraft((current) =>
      current.map((cells, index) =>
        index === rowIndex
          ? cells.map((cell, cellIndex) => (cellIndex === columnIndex ? value : cell))
          : cells,
      ),
    );
  };

  const submit = () => {
    const next = rows.map((row, rowIndex) => {
      const payload = { ...(row as unknown as Record<string, unknown>) } as Record<string, unknown>;
      visible.forEach((column, columnIndex) => {
        payload[column.key] =
          column.key === 'qty'
            ? Number(draft[rowIndex]?.[columnIndex] || 0)
            : (draft[rowIndex]?.[columnIndex] ?? '');
      });
      return payload as unknown as OrderRow;
    });
    onSave(next);
  };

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
                {visible.map((column, columnIndex) => (
                  <td key={column.key}>
                    <input
                      className="input"
                      style={{ minWidth: 130 }}
                      value={draft[rowIndex]?.[columnIndex] ?? ''}
                      onChange={(event) => change(rowIndex, columnIndex, event.target.value)}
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
