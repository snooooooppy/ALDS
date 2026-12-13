import { useState } from 'react';
import {
  previewAdjustment,
  saveAdjustment,
  type AdjustmentResult,
  type OrderResult,
  type SegmentAdjustment,
} from '@/services/api';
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
  const [preview, setPreview] = useState<AdjustmentResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const payload = (): SegmentAdjustment[] =>
    rows.map((row) => ({
      unit_id: row.unitId,
      box_id: row.boxId || null,
      box_count: Number(row.boxCount) || 0,
      unit_price: row.unitPrice.trim() ? row.unitPrice.trim() : null,
    }));

  const run = async (saved: boolean) => {
    setBusy(true);
    setError('');
    try {
      const body = {
        supplier_id: supplier,
        segments: payload(),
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
              setSupplier(event.target.value);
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
      <div className="tblwrap">
        <table>
          <thead>
            <tr>
              <th>温区</th>
              <th>箱型</th>
              <th>箱数</th>
              <th>人工单价（可选）</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={row.unitId}>
                <td>{row.zoneLabel}</td>
                <td>
                  {row.boxOptions.length > 0 ? (
                    <select
                      className="input"
                      value={row.boxId}
                      onChange={(event) =>
                        setRows((current) =>
                          current.map((item, itemIndex) =>
                            itemIndex === index ? { ...item, boxId: event.target.value } : item,
                          ),
                        )
                      }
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
                      className="input"
                      value={row.boxId}
                      onChange={(event) =>
                        setRows((current) =>
                          current.map((item, itemIndex) =>
                            itemIndex === index ? { ...item, boxId: event.target.value } : item,
                          ),
                        )
                      }
                    />
                  )}
                </td>
                <td>
                  <input
                    className="input"
                    type="number"
                    min={1}
                    value={row.boxCount}
                    onChange={(event) =>
                      setRows((current) =>
                        current.map((item, itemIndex) =>
                          itemIndex === index
                            ? { ...item, boxCount: Number(event.target.value) }
                            : item,
                        ),
                      )
                    }
                  />
                </td>
                <td>
                  <input
                    className="input"
                    placeholder="留空按报价"
                    value={row.unitPrice}
                    onChange={(event) =>
                      setRows((current) =>
                        current.map((item, itemIndex) =>
                          itemIndex === index ? { ...item, unitPrice: event.target.value } : item,
                        ),
                      )
                    }
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {error ? <p className="form-error">{error}</p> : null}
      {preview ? (
        <div className="notice">
          预览金额：<strong>{preview.order.current_amount ?? '—'}</strong> · 状态：
          {preview.order.status.text}
          <div className="muted">预览不写入，保存后才生效。</div>
        </div>
      ) : null}
    </Modal>
  );
}
