import { useState } from 'react';
import {
  previewAdjustment,
  saveAdjustment,
  type AdjustmentResult,
  type OrderResult,
  type SegmentAdjustment,
} from '@/services/api';
import { useHeaderFilters } from '@/shared/components/TableFilters';
import { changeMarker } from './selectors';
import { Modal } from '@/shared/components/Modal';

type Row = {
  unitId: string;
  zoneLabel: string;
  boxId: string;
  boxCount: number;
  unitPrice: string;
  boxOptions: { box_id: string; label: string }[];
};

type AdjustmentDialogProps = {
  simulationId: string;
  order: OrderResult;
  onClose: () => void;
  onApplied: (result: AdjustmentResult, saved: boolean) => void;
};

export function AdjustmentDialog({
  simulationId,
  order,
  onClose,
  onApplied,
}: AdjustmentDialogProps) {
  const available = order.proposals.filter(
    (p) =>
      p.segments.length > 0 && p.segments.length === new Set(order.rows.map((r) => r.unit_id)).size,
  );
  const [supplier, setSupplier] = useState(order.selected_supplier_id ?? available[0]?.supplier_id);
  const rowsFor = (id?: string): Row[] =>
    (available.find((p) => p.supplier_id === id)?.segments ?? []).map((segment) => ({
      unitId: segment.unit_id,
      zoneLabel: segment.zone_label || segment.zone_id || '—',
      boxId: segment.box_id ?? '',
      boxCount: segment.box_count,
      unitPrice: segment.manual_price ? (segment.unit_price ?? '') : '',
      boxOptions: segment.box_options ?? [],
    }));
  const [rows, setRows] = useState<Row[]>(() => rowsFor(supplier));
  const [editing, setEditing] = useState<Row | null>(null);
  const [preview, setPreview] = useState<AdjustmentResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const [changed, setChanged] = useState(false);
  const currentOrder = preview?.order ?? order;
  const segments = new Map(
    currentOrder.proposals
      .find((p) => p.supplier_id === supplier)
      ?.segments.map((s) => [s.unit_id, s]),
  );
  // Keep a filtered input visible through the last keystroke, even when the new
  // value no longer matches the price, count or box filter.
  const stable = (row: Row) => (editing?.unitId === row.unitId ? editing : row);
  const table = useHeaderFilters(rows, {
    zone: (row) => row.zoneLabel,
    box: (row) => {
      const { boxOptions, boxId } = stable(row);
      return boxOptions.find((o) => o.box_id === boxId)?.label || boxId;
    },
    count: (row) => stable(row).boxCount,
    price: (row) => {
      const price = stable(row).unitPrice.trim();
      return price ? Number(price) : null;
    },
  });

  function edit(row: Row, patch: Partial<Row>) {
    setError('');
    setChanged(true);
    setRows((current) => current.map((r) => (r.unitId === row.unitId ? { ...r, ...patch } : r)));
  }

  const payload = (): SegmentAdjustment[] =>
    rows.map((row) => ({
      unit_id: row.unitId,
      box_id: row.boxId || null,
      box_count: Number(row.boxCount) || 0,
      unit_price: row.unitPrice.trim() || null,
      reset_price: !row.unitPrice.trim() && !!segments.get(row.unitId)?.manual_price,
    }));

  const run = async (saved: boolean) => {
    setBusy(true);
    setError('');
    try {
      const body = {
        supplier_id: supplier === currentOrder.selected_supplier_id ? undefined : supplier,
        segments: saved && preview && !changed ? [] : payload(),
        expected_revision: order.revision,
        draft_id: preview?.order.draft_id ?? order.draft_id,
      };
      const result = saved
        ? await saveAdjustment(simulationId, order.order_id, body)
        : await previewAdjustment(simulationId, order.order_id, body);
      if (saved) {
        onApplied(result, true);
      } else {
        setPreview(result);
        setChanged(false);
        onApplied(result, false);
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title={`调整订单 ${order.order_id}`}
      onClose={onClose}
      footer={
        <>
          <button
            type="button"
            className="btn sm"
            disabled={busy || !rows.length}
            onClick={() => void run(false)}
          >
            预览
          </button>
          <button
            type="button"
            className="btn sm primary"
            disabled={busy || !rows.length}
            onClick={() => void run(true)}
          >
            保存
          </button>
        </>
      }
    >
      {!order.selected_supplier_id && available.length > 0 && (
        <label>
          人工指定供应商
          <select
            className="input"
            value={supplier}
            disabled={busy}
            onChange={(event) => {
              setChanged(true);
              setError('');
              setSupplier(event.target.value);
              table.reset();
              setRows(rowsFor(event.target.value));
            }}
          >
            {available.map((item) => (
              <option key={item.supplier_id} value={item.supplier_id}>
                {item.supplier_name || item.supplier_id}
              </option>
            ))}
          </select>
        </label>
      )}
      {rows.length === 0 ? <p className="hint">该订单暂无可调整的温区段。</p> : null}
      <p className="hint">人工单价仅本票生效，最多两位小数。清空后按合同报价。</p>
      {table.filtered && (
        <div className="detail-filter-note">
          显示 {table.rows.length} / {rows.length} 个温区，保存时包含全部温区。
          <button type="button" className="plain" onClick={table.clearFilters}>
            清空筛选
          </button>
        </div>
      )}
      <div className="tblwrap">
        <table className="adjustment-grid">
          <thead>
            <tr>
              <th>{table.header('zone', '温区')}</th>
              <th>{table.header('box', '箱型')}</th>
              <th>{table.header('count', '箱数')}</th>
              <th>{table.header('price', '人工单价（可选）')}</th>
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row) => {
              const segment = segments.get(row.unitId);
              const boxProps = {
                className: 'input',
                'aria-label': '箱型 ' + row.zoneLabel,
                disabled: busy,
                value: row.boxId,
              };
              return (
                <tr
                  key={row.unitId}
                  onFocus={() => setEditing(row)}
                  onBlur={() => setEditing(null)}
                >
                  <td {...changeMarker(segment, 'zone_id')}>{row.zoneLabel}</td>
                  <td {...changeMarker(segment, 'box_id')}>
                    {row.boxOptions.length > 0 ? (
                      <select
                        {...boxProps}
                        onChange={(event) => edit(row, { boxId: event.target.value })}
                      >
                        {!row.boxOptions.some((option) => option.box_id === row.boxId) &&
                        row.boxId ? (
                          <option value={row.boxId}>{row.boxId}</option>
                        ) : null}
                        {row.boxOptions.map((option) => (
                          <option key={option.box_id} value={option.box_id}>
                            {option.label || option.box_id}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        {...boxProps}
                        onChange={(event) => edit(row, { boxId: event.target.value })}
                      />
                    )}
                  </td>
                  <td {...changeMarker(segment, 'box_count')}>
                    <input
                      className="input"
                      type="number"
                      min={1}
                      disabled={busy}
                      aria-label={'箱数 ' + row.zoneLabel}
                      value={row.boxCount}
                      onChange={(event) => edit(row, { boxCount: Number(event.target.value) })}
                    />
                  </td>
                  <td {...changeMarker(segment, 'unit_price')}>
                    <input
                      className="input"
                      inputMode="decimal"
                      disabled={busy}
                      aria-label={'人工单价 ' + row.zoneLabel}
                      placeholder="留空按报价"
                      value={row.unitPrice}
                      onChange={(event) => edit(row, { unitPrice: event.target.value })}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {error ? <p className="form-error">{error}</p> : null}
      {preview && !changed ? (
        <div className="notice">
          预览金额：<strong>{preview.order.current_amount ?? '—'}</strong> · 状态：
          {preview.order.status.text}
          <div className="muted">当前为预览草稿，保存后生效。</div>
        </div>
      ) : null}
    </Modal>
  );
}
