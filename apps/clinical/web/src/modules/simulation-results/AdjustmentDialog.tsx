import { ResizableTable, ResizeHeader } from '@alds/workbench/resizable-table';
import { useState } from 'react';
import {
  previewAdjustment,
  saveAdjustment,
  type AdjustmentResult,
  type OrderResult,
  type SegmentAdjustment,
} from '@/services/api';
import { useHeaderFilters } from '@alds/workbench/table';
import { boxLabel, canRecheck, changeMarker, failureMessage, validBoxCount } from './selectors';
import { Modal } from '@/shared/components/Modal';
import { PackingLoader } from '@/shared/components/AsyncState';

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
  reviewSupplier?: string;
  onClose: () => void;
  onApplied: (result: AdjustmentResult, saved: boolean) => void;
};

export function AdjustmentDialog({
  simulationId,
  order,
  reviewSupplier,
  onClose,
  onApplied,
}: AdjustmentDialogProps) {
  const unitCount = new Set(order.rows.map((r) => r.unit_id)).size;
  const available = order.proposals.filter((p) => canRecheck(order, p));
  const reviewing = !!reviewSupplier || !order.selected_supplier_id;
  const [supplier, setSupplier] = useState(
    reviewSupplier ?? order.selected_supplier_id ?? available[0]?.supplier_id,
  );
  const rowsFor = (source: OrderResult, id?: string): Row[] =>
    (
      source.proposals.find((p) => p.supplier_id === id && p.segments.length === unitCount)
        ?.segments ?? []
    ).map((segment) => ({
      unitId: segment.unit_id,
      zoneLabel: segment.zone_label || segment.zone_id || '—',
      boxId: segment.box_id ?? '',
      boxCount: segment.packing_failure ? 1 : segment.box_count,
      unitPrice: segment.manual_price ? (segment.unit_price ?? '') : '',
      boxOptions: segment.box_options ?? [],
    }));
  const [rows, setRows] = useState<Row[]>(() => rowsFor(order, supplier));
  const [editing, setEditing] = useState<Row | null>(null);
  const [preview, setPreview] = useState<AdjustmentResult | null>(null);
  const [activity, setActivity] = useState('');
  const busy = !!activity;
  const [error, setError] = useState('');

  const currentOrder = preview?.order ?? order;
  const segments = new Map(
    currentOrder.proposals
      .find((p) => p.supplier_id === supplier)
      ?.segments.map((s) => [s.unit_id, s]),
  );
  const mixed = [...segments.values()].some((s) => s.box_parts?.length);
  const contractOnly = reviewing || mixed;
  const incomplete = rows.some((row) => !row.boxId);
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
    setPreview(null);
    setRows((current) => current.map((r) => (r.unitId === row.unitId ? { ...r, ...patch } : r)));
  }

  // A preview is transient. Save the full delta against the persisted order.
  const originals = new Map(
    order.proposals.find((p) => p.supplier_id === supplier)?.segments.map((s) => [s.unit_id, s]),
  );
  const updates: SegmentAdjustment[] = [];
  for (const row of rows) {
    const original = originals.get(row.unitId);
    if (!original || original.box_parts?.length) continue;
    const price = contractOnly ? null : row.unitPrice.trim() || null;
    if (
      row.boxId === (original.box_id ?? '') &&
      row.boxCount === original.box_count &&
      price === (original.manual_price ? original.unit_price : null)
    )
      continue;
    updates.push({
      unit_id: row.unitId,
      box_id: row.boxId || null,
      box_count: row.boxCount,
      unit_price: price,
      reset_price: !contractOnly && !price && !!original.manual_price,
    });
  }
  const switchTo = supplier === order.selected_supplier_id ? undefined : supplier;
  const changed = !!switchTo || updates.length > 0;

  const run = async (saved: boolean) => {
    for (const update of updates) {
      const segment = segments.get(update.unit_id);
      if (segment && !validBoxCount(update.box_count ?? 0, segment.max_box_count)) {
        setError(
          `${segment.zone_label || segment.zone_id} 箱数须为 1 至 ${segment.max_box_count} 的整数`,
        );
        return;
      }
    }
    setActivity(saved ? '正在保存调整' : '正在测算调整方案');
    setError('');
    try {
      const body = {
        supplier_id: switchTo,
        segments: updates,
        expected_revision: order.revision,
        draft_id: order.draft_id,
      };
      const result = saved
        ? await saveAdjustment(simulationId, order.order_id, body)
        : await previewAdjustment(simulationId, order.order_id, body);
      if (saved) {
        onApplied(result, true);
      } else {
        setPreview(result);
        setRows(rowsFor(result.order, supplier));
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setActivity('');
    }
  };

  return (
    <Modal
      title={`调整订单 ${order.order_id}`}
      onClose={onClose}
      footer={
        <div className="adjustment-actions">
          {busy && <PackingLoader className="adjustment-progress" label={activity} />}
          <button
            type="button"
            className="btn sm"
            disabled={busy || !rows.length || incomplete || !changed}
            onClick={() => void run(false)}
          >
            预览
          </button>
          <button
            type="button"
            className="btn sm primary"
            disabled={busy || !rows.length || incomplete || (!changed && !currentOrder.draft_id)}
            onClick={() => void run(true)}
          >
            保存
          </button>
        </div>
      }
    >
      {reviewing && available.length > 0 && (
        <label>
          人工指定供应商
          <select
            className="input"
            value={supplier}
            disabled={busy || !!preview}
            onChange={(event) => {
              setError('');
              setSupplier(event.target.value);
              table.reset();
              setRows(rowsFor(currentOrder, event.target.value));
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
      <p className="hint">
        每个温区至少指定 1 箱，最多与该温区商品件数相同，每箱都须使用。
        {reviewing &&
          '请为未装箱的温区选择箱型。Packvium 将复核指定组合，保存后整票切换至该供应商并按合同价结算。'}
        {mixed && '本票按合同价结算。混合箱型的温区保留原组合，其他温区可同时调整箱型与箱数。'}
        {!contractOnly && '人工单价仅本票生效，最多两位小数。清空后按合同报价。'}
      </p>
      {table.filtered && (
        <div className="detail-filter-note">
          显示 {table.rows.length} / {rows.length} 个温区，保存时包含已隐藏的修改。
          <button type="button" className="plain" onClick={table.clearFilters}>
            清空筛选
          </button>
        </div>
      )}
      <div className="tblwrap">
        <ResizableTable scopeKey={String(contractOnly)} className="adjustment-grid">
          <thead>
            <tr>
              <ResizeHeader>{table.header('zone', '温区')}</ResizeHeader>
              <ResizeHeader>{table.header('box', '箱型')}</ResizeHeader>
              <ResizeHeader>{table.header('count', '箱数')}</ResizeHeader>
              {!contractOnly && (
                <ResizeHeader>{table.header('price', '人工单价（可选）')}</ResizeHeader>
              )}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row) => {
              const segment = segments.get(row.unitId);
              if (segment?.box_parts?.length) {
                return (
                  <tr key={row.unitId}>
                    <td>{row.zoneLabel}</td>
                    <td>{boxLabel(segment)}（只读）</td>
                    <td>{segment.box_count}</td>
                  </tr>
                );
              }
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
                  <td {...changeMarker(segment, 'zone_id')}>
                    {row.zoneLabel}
                    {segment?.packing_failure && (
                      <div className="packing-issue">{failureMessage(segment.packing_failure)}</div>
                    )}
                  </td>
                  <td {...changeMarker(segment, 'box_id')}>
                    {row.boxOptions.length > 0 ? (
                      <select
                        {...boxProps}
                        onChange={(event) => edit(row, { boxId: event.target.value })}
                      >
                        {!row.boxId && (
                          <option value="" disabled>
                            请选择箱型
                          </option>
                        )}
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
                      max={segment?.max_box_count}
                      title={`此温区可指定 1 至 ${segment?.max_box_count} 箱`}
                      disabled={busy}
                      aria-label={'箱数 ' + row.zoneLabel}
                      value={row.boxCount}
                      onChange={(event) => edit(row, { boxCount: Number(event.target.value) })}
                    />
                  </td>
                  {!contractOnly && (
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
                  )}
                </tr>
              );
            })}
          </tbody>
        </ResizableTable>
      </div>
      {error ? <p className="form-error">{error}</p> : null}
      {preview ? (
        <div className="notice">
          预览金额：<strong>{preview.order.current_amount ?? '—'}</strong> · 状态：
          {preview.order.status.text}
          <div className="muted">仅预览，保存后生效。</div>
        </div>
      ) : null}
    </Modal>
  );
}
