import { useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from 'react';
import { batchOperation, type BatchItem, type BatchResult, type OrderResult } from '@/services/api';
import { useToast } from '@/shared/hooks/useToast';
import { proposalOf, boxesForZone } from './selectors';

type Props = {
  simulationId: string;
  orders: OrderResult[];
  selectedIds: string[];
  setSelectedIds: Dispatch<SetStateAction<string[]>>;
  busy: boolean;
  setBusy: (value: boolean) => void;
  onResult: (result: BatchResult) => void;
  reload: () => Promise<void>;
};
export function BatchToolbar({
  simulationId,
  orders,
  selectedIds,
  setSelectedIds,
  busy,
  setBusy,
  onResult,
  reload,
}: Props) {
  const { showToast } = useToast();
  const batchAbort = useRef<AbortController | null>(null);
  const [running, setRunning] = useState(false);
  useEffect(() => () => batchAbort.current?.abort(), []);
  const [batchSupplier, setBatchSupplier] = useState('');
  const [batchZone, setBatchZone] = useState('');
  const [batchBox, setBatchBox] = useState('');
  const [batchQtyZone, setBatchQtyZone] = useState('');
  const [batchQty, setBatchQty] = useState('1');
  const [report, setReport] = useState('');
  const zones = useMemo(() => {
    const map = new Map<string, string>();
    for (const order of orders) {
      for (const segment of proposalOf(order)?.segments ?? []) {
        if (segment.zone_id) {
          map.set(segment.zone_id, segment.zone_label || segment.zone_id);
        }
      }
    }
    return [...map.entries()].map(([zone_id, label]) => ({ zone_id, label }));
  }, [orders]);
  const batchBoxes = useMemo(() => boxesForZone(orders, batchZone), [orders, batchZone]);
  const supplierOptions = useMemo(
    () =>
      [
        ...new Set(orders.flatMap((order) => order.proposals.map((item) => item.supplier_id))),
      ].sort(),
    [orders],
  );

  useEffect(() => {
    if (batchBox && !batchBoxes.includes(batchBox)) {
      setBatchBox(batchBoxes[0] ?? '');
    } else if (!batchBox && batchBoxes.length > 0) {
      setBatchBox(batchBoxes[0]);
    }
  }, [batchBoxes, batchBox]);

  const execute = async (mode: 'apply' | 'save', items: BatchItem[]) => {
    setBusy(true);
    setRunning(true);
    const controller = new AbortController();
    batchAbort.current = controller;
    try {
      const result = await batchOperation(simulationId, mode, items, controller.signal);
      onResult(result);
      if (result.items?.some((item) => item.status === 'skipped')) await reload();
      const itemsDone = result.items ?? [];
      const failed = itemsDone.filter((item) => item.status === 'failed');
      const label = `成功 ${result.succeeded} 单，失败 ${result.failed} 单，跳过 ${result.skipped} 单`;
      setReport(
        label +
          (failed.length
            ? `（失败：${failed
                .slice(0, 3)
                .map((item) => item.order_id)
                .join('、')}）`
            : ''),
      );
      showToast(label, result.failed || result.skipped ? 'error' : 'success');
    } catch (caught) {
      await reload();
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
      setRunning(false);
      batchAbort.current = null;
    }
  };
  const batchTargets = () => orders.filter((order) => selectedIds.includes(order.order_id));

  const buildSegments = (order: OrderResult, mode: 'box' | 'qty', zone: string) => {
    const targets = (proposalOf(order)?.segments ?? []).filter(
      (segment) =>
        segment.editable &&
        !(segment.box_id ?? '').includes(',') &&
        (!zone || segment.zone_id === zone),
    );
    if (targets.length === 0) {
      return null;
    }
    return targets.map((segment) => ({
      unit_id: segment.unit_id,
      box_id: mode === 'box' ? batchBox : segment.box_id,
      box_count: mode === 'qty' ? Number(batchQty) : segment.box_count,
      unit_price: null,
    }));
  };

  const runBatchApply = async (mode: 'sup' | 'box' | 'qty') => {
    const targets = batchTargets();
    if (targets.length === 0) {
      showToast('请先勾选要批量处理的订单', 'error');
      return;
    }
    if (mode === 'sup' && !batchSupplier) {
      showToast('请选择要批量切换的供应商', 'error');
      return;
    }
    if (mode === 'box' && !batchBox) {
      showToast('请选择要批量应用的箱型', 'error');
      return;
    }
    if (mode === 'qty' && (!Number.isInteger(Number(batchQty)) || Number(batchQty) <= 0)) {
      showToast('批量箱数必须是正整数', 'error');
      return;
    }
    let items: BatchItem[] = [];
    if (mode === 'sup') {
      items = targets.map((order) => ({
        order_id: order.order_id,
        segments: [],
        supplier_id: batchSupplier,
        expected_revision: order.revision,
        draft_id: order.draft_id,
      }));
    } else {
      for (const order of targets) {
        const segments = buildSegments(order, mode, mode === 'qty' ? batchQtyZone : batchZone);
        if (segments) {
          items.push({
            order_id: order.order_id,
            segments,
            supplier_id: null,
            expected_revision: order.revision,
            draft_id: order.draft_id,
          });
        }
      }
    }
    if (items.length === 0) {
      showToast('所选订单没有可批量处理的温区段', 'error');
      return;
    }
    await execute('apply', items);
  };
  const runBatchSave = async () => {
    const targets = batchTargets().filter((order) => order.draft_id);
    if (targets.length === 0) {
      showToast('所选订单没有需要保存的改动', 'error');
      return;
    }
    const items: BatchItem[] = targets.map((order) => ({
      order_id: order.order_id,
      segments: [],
      supplier_id: null,
      expected_revision: order.revision,
      draft_id: order.draft_id,
    }));
    await execute('save', items);
  };
  const abortBatch = () => {
    batchAbort.current?.abort();
    setReport('已请求中止，当前票完成后停止');
  };

  const selectAll = () => setSelectedIds(orders.map((order) => order.order_id));
  const invert = () =>
    setSelectedIds(orders.map((order) => order.order_id).filter((id) => !selectedIds.includes(id)));
  const selectAnomalies = () =>
    setSelectedIds(
      orders
        .filter((order) => !order.status.complete && !order.status.manual_released)
        .map((order) => order.order_id),
    );

  return (
    <div id="batchBar">
      <div className="bbrow">
        <b>
          已选 {selectedIds.length} / 共 {orders.length} 单
        </b>
        <button type="button" className="btn sm" onClick={selectAll}>
          全选
        </button>
        <button type="button" className="btn sm" onClick={invert}>
          反选
        </button>
        <button type="button" className="btn sm" onClick={selectAnomalies}>
          仅选异常票
        </button>
        <button type="button" className="btn sm" onClick={() => setSelectedIds([])}>
          清空选择
        </button>
        <button
          type="button"
          className="btn primary sm"
          disabled={busy}
          onClick={() => void runBatchSave()}
        >
          批量保存
        </button>
        <button type="button" className="btn sm" disabled={!running} onClick={abortBatch}>
          中止
        </button>
        <span className="muted">勾选订单后可批量修改；「应用」只计算，点「批量保存」才写入。</span>
      </div>
      <div className="bbrow">
        <span>批量供应商</span>
        <select value={batchSupplier} onChange={(event) => setBatchSupplier(event.target.value)}>
          <option value="">请选择…</option>
          {supplierOptions.map((supplier) => (
            <option key={supplier} value={supplier}>
              {supplier}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="btn sm"
          disabled={busy}
          onClick={() => void runBatchApply('sup')}
        >
          应用
        </button>
        <span className="bbsep" />
        <span>批量箱型</span>
        <select value={batchZone} onChange={(event) => setBatchZone(event.target.value)}>
          <option value="">全部温区</option>
          {zones.map((zone) => (
            <option key={zone.zone_id} value={zone.zone_id}>
              {zone.label}
            </option>
          ))}
        </select>
        <select value={batchBox} onChange={(event) => setBatchBox(event.target.value)}>
          {batchBoxes.length === 0 ? <option value="">（无候选箱型）</option> : null}
          {batchBoxes.map((box) => (
            <option key={box} value={box}>
              {box}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="btn sm"
          disabled={busy}
          onClick={() => void runBatchApply('box')}
        >
          应用
        </button>
        <span className="bbsep" />
        <span>批量箱数</span>
        <select value={batchQtyZone} onChange={(event) => setBatchQtyZone(event.target.value)}>
          <option value="">全部温区</option>
          {zones.map((zone) => (
            <option key={zone.zone_id} value={zone.zone_id}>
              {zone.label}
            </option>
          ))}
        </select>
        <input
          type="number"
          min={1}
          value={batchQty}
          style={{ width: 86 }}
          onChange={(event) => setBatchQty(event.target.value)}
        />
        <button
          type="button"
          className="btn sm"
          disabled={busy}
          onClick={() => void runBatchApply('qty')}
        >
          应用
        </button>
        <span className="muted">{report}</span>
      </div>
    </div>
  );
}
