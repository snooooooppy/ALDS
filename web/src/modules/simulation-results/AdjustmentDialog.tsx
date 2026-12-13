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
  const selected = order.proposals.find(
    (proposal) => proposal.supplier_id === order.selected_supplier_id,
  );
  const [rows, setRows] = useState<Row[]>(
    (selected?.segments ?? []).map((segment) => ({
      unitId: segment.unit_id,
      zoneLabel: segment.zone_label || segment.zone_id || '—',
      boxId: segment.box_id ?? '',
      boxCount: segment.box_count,
      unitPrice: order.status.manual_released ? (segment.unit_price ?? '') : '',
      boxOptions: segment.box_options ?? [],
    })),
  );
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
      const body = { segments: payload(), expected_revision: order.revision };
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
          <button type="button" className="btn sm" disabled={busy} onClick={() => void run(false)}>
            预览
          </button>
          <button
            type="button"
            className="btn sm primary"
            disabled={busy}
            onClick={() => void run(true)}
          >
            保存
          </button>
        </>
      }
    >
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
