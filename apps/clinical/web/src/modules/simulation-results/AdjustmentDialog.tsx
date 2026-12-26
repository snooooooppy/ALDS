import { ResizableTable, ResizeHeader } from '@alds/workbench/resizable-table';
import { type ReactNode, useLayoutEffect, useState } from 'react';
import { ask } from '@/shared/components/decision';
import {
  previewAdjustment,
  saveAdjustment,
  type AdjustmentResult,
  type OrderResult,
  type SegmentAdjustment,
} from '@/services/api';
import { useHeaderFilters } from '@alds/workbench/table';
import {
  amountDifference,
  boxLabel,
  canRecheck,
  changeMarker,
  failureMessage,
  money,
  validBoxCount,
} from './selectors';
import { Modal } from '@/shared/components/Modal';
import { PackingLoader } from '@/shared/components/AsyncState';
import './adjustment.css';

function AdjustmentFields({
  multiple,
  contractOnly,
  children,
}: {
  multiple: boolean;
  contractOnly: boolean;
  children: ReactNode;
}) {
  return multiple ? (
    <ResizableTable scopeKey={String(contractOnly)} className="adjustment-grid">
      {children}
    </ResizableTable>
  ) : (
    <table className="adjustment-grid single">{children}</table>
  );
}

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
  baseAmount?: string | null;
  selection?: { count: number; total?: string };
  onClose: () => void;
  onApplied: (result: AdjustmentResult, saved: boolean) => void;
};

export function AdjustmentDialog({
  simulationId,
  order,
  reviewSupplier,
  baseAmount,
  selection,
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
  const [currentOrder, setCurrentOrder] = useState(order);
  const [preview, setPreview] = useState(!!order.draft_id);
  const [activity, setActivity] = useState('');
  const busy = !!activity;
  const [error, setError] = useState('');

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
    setPreview(false);
    if (patch.boxId !== undefined && patch.boxId !== row.boxId) patch.unitPrice = '';
    setRows((current) => current.map((r) => (r.unitId === row.unitId ? { ...r, ...patch } : r)));
  }

  // Each accepted preview carries a fresh draft token. Only submit additional changes.
  const updates: SegmentAdjustment[] = [];
  for (const row of rows) {
    const original = segments.get(row.unitId);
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
  const switchTo = supplier === currentOrder.selected_supplier_id ? undefined : supplier;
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
        expected_revision: currentOrder.revision,
        draft_id: currentOrder.draft_id,
      };
      const result = saved
        ? await saveAdjustment(simulationId, order.order_id, body)
        : await previewAdjustment(simulationId, order.order_id, body);
      onApplied(result, saved);
      if (!saved) {
        setCurrentOrder(result.order);
        setPreview(true);
        setRows(rowsFor(result.order, supplier));
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setActivity('');
    }
  };

  const canSave = !busy && !!rows.length && !incomplete && (changed || !!currentOrder.draft_id);
  useLayoutEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if ((!e.ctrlKey && !e.metaKey) || e.key.toLowerCase() !== 's' || e.isComposing) return;
      e.preventDefault();
      if (canSave) void run(true);
    }
    window.addEventListener('keydown', shortcut, true);
    return () => window.removeEventListener('keydown', shortcut, true);
  });

  const multiple = rows.length > 1;
  const header = (key: 'zone' | 'box' | 'price' | 'count', title: string) =>
    multiple ? (
      <ResizeHeader>{table.header(key, title)}</ResizeHeader>
    ) : (
      <th scope="col">{title}</th>
    );
  const proposal = currentOrder.proposals.find((o) => o.supplier_id === supplier);
  const prefix = `${order.plan_no}|${order.center_id}|`;
  const centerSap = order.order_id.startsWith(prefix) ? order.order_id.slice(prefix.length) : '';
  const amount = currentOrder.current_amount;
  const delta = amountDifference(amount, baseAmount);
  return (
    <Modal
      className="adjustment-dialog"
      busy={busy}
      title={`调整订单 ${order.plan_no || order.order_id}`}
      onClose={async () => {
        if (
          !busy &&
          (!changed || (await ask('放弃本次尚未预览的输入？已通过的预览仍可在结果页继续调整。')))
        )
          onClose();
      }}
      footer={
        <div className="adjustment-actions">
          {busy ? (
            <PackingLoader className="adjustment-progress" label={activity} />
          ) : (
            <span aria-live="polite">
              {selection ? (
                <>
                  已选 {selection.count} 票 · {preview ? '预览合计' : '当前合计'}{' '}
                  {selection.total ?? '待汇总'}
                </>
              ) : (
                '本票未勾选，不计入已选合计'
              )}
            </span>
          )}
          <button
            type="button"
            className="btn"
            disabled={busy || !rows.length || incomplete || !changed}
            onClick={() => void run(false)}
          >
            预览
          </button>
          <button
            type="button"
            className="btn primary"
            disabled={!canSave}
            onClick={() => void run(true)}
          >
            保存本票调整
          </button>
        </div>
      }
    >
      <div className="adjustment-context">
        {order.center_id && (
          <span>
            中心编号 <b>{order.center_id}</b>
          </span>
        )}
        {centerSap && (
          <span>
            收货中心 SAP 编号 <b>{centerSap}</b>
          </span>
        )}
        {!reviewing && (
          <span>
            供应商 <b>{proposal?.supplier_name || supplier}</b>
          </span>
        )}
      </div>
      {reviewing && available.length > 0 && (
        <label>
          人工指定供应商
          <select
            className="input"
            value={supplier}
            disabled={busy || !!currentOrder.draft_id}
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
      {(mixed || reviewing) && (
        <p className="hint">
          {reviewing &&
            '请为未装箱的温区选择箱型。Packvium 将复核指定组合，保存后整票切换至该供应商并按合同价结算。'}
          {mixed && '本票按合同价结算。混合箱型的温区保留原组合，其他温区可同时调整箱型与箱数。'}
        </p>
      )}
      {table.filtered && (
        <div className="detail-filter-note">
          显示 {table.rows.length} / {rows.length} 个温区，保存时包含已隐藏的修改。
          <button type="button" className="plain" onClick={table.clearFilters}>
            清空筛选
          </button>
        </div>
      )}
      <div className="tblwrap">
        <AdjustmentFields multiple={multiple} contractOnly={contractOnly}>
          <thead>
            <tr>
              {header('zone', '温区')}
              {header('box', '箱型')}
              {header('count', '箱数')}
              {!contractOnly && header('price', '人工单价（元/箱）')}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row) => {
              const segment = segments.get(row.unitId);
              if (segment?.box_parts?.length) {
                return (
                  <tr key={row.unitId}>
                    <td data-label="温区">{row.zoneLabel}</td>
                    <td data-label="箱型">{boxLabel(segment)}（只读）</td>
                    <td data-label="箱数">{segment.box_count}</td>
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
                  <td data-label="温区" {...changeMarker(segment, 'zone_id')}>
                    {row.zoneLabel}
                    {segment?.packing_failure && (
                      <div className="packing-issue">{failureMessage(segment.packing_failure)}</div>
                    )}
                  </td>
                  <td data-label="箱型" {...changeMarker(segment, 'box_id')}>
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
                  <td data-label="箱数" {...changeMarker(segment, 'box_count')}>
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
                    {segment && <small>1 至 {segment.max_box_count} 箱</small>}
                  </td>
                  {!contractOnly && (
                    <td data-label="人工单价（元/箱）" {...changeMarker(segment, 'unit_price')}>
                      <input
                        className="input"
                        inputMode="decimal"
                        disabled={busy}
                        aria-label={'人工单价 ' + row.zoneLabel}
                        placeholder="留空按报价"
                        value={row.unitPrice}
                        onChange={(event) => edit(row, { unitPrice: event.target.value })}
                      />
                      <div className="contract-price">
                        {row.boxId === segment?.box_id
                          ? '合同单价 ' +
                            money(
                              segment.manual_price
                                ? segment.manual_changes?.unit_price
                                : segment.unit_price,
                            )
                          : '预览后获取新合同价'}
                        <button
                          className="plain"
                          disabled={busy || !row.unitPrice}
                          onClick={() => edit(row, { unitPrice: '' })}
                        >
                          恢复合同价
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </AdjustmentFields>
      </div>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {preview && (
        <section className="notice price-preview" aria-live="polite">
          <header>
            <strong>整票费用预览</strong>
            <span>未保存</span>
          </header>
          <dl>
            <div>
              <dt>调整前</dt>
              <dd>{money(baseAmount)}</dd>
            </div>
            <div>
              <dt>预览金额</dt>
              <dd>{money(amount)}</dd>
            </div>
            <div>
              <dt>整票变化</dt>
              <dd data-direction={!Number(delta) ? undefined : Number(delta) > 0 ? 'up' : 'down'}>
                {Number(delta) > 0 ? '+' : ''}
                {money(delta)}
              </dd>
            </div>
          </dl>
          <small>{currentOrder.status.text} · 关闭后可在结果页查看 3D 预览，保存后生效。</small>
        </section>
      )}
      <p className="hint">
        每箱至少装 1 件。{!contractOnly && '人工单价仅本票生效，最多两位小数，留空使用合同价。'}
      </p>
    </Modal>
  );
}
