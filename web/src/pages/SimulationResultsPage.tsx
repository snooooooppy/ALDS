import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import PackingViewer from '@/modules/packing/PackingViewer';
import { PreviewBoundary } from '@/modules/packing/PreviewBoundary';
import { AdjustmentDialog } from '@/modules/simulation-results/AdjustmentDialog';
import {
  batchOperation,
  getSimulation,
  previewAdjustment,
  saveAdjustment,
  type AdjustmentResult,
  type BatchItem,
  type BatchResult,
  type OrderResult,
  type SegmentAdjustment,
  type SegmentResult,
  type SimulationResponse,
} from '@/services/api';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { EmptyState, ErrorState, LoadingState } from '@/shared/components/AsyncState';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { useToast } from '@/shared/hooks/useToast';

const COLUMN_WIDTHS = [44, 84, 68, 108, 152, 68, 84, 88, 84, 52, 72, 104];

function proposalOf(order: OrderResult) {
  return order.proposals.find((proposal) => proposal.supplier_id === order.selected_supplier_id);
}

function segmentsOf(order: OrderResult): SegmentAdjustment[] {
  return (proposalOf(order)?.segments ?? []).map((segment) => ({
    unit_id: segment.unit_id,
    box_id: segment.box_id,
    box_count: segment.box_count,
    unit_price: null,
  }));
}

function rowsOf(order: OrderResult) {
  if ((order.rows ?? []).length > 0) {
    return order.rows;
  }
  const segments = proposalOf(order)?.segments ?? [];
  if (segments.length === 0) {
    return [
      {
        row_start: 1,
        row_span: 1,
        unit_id: order.order_id,
        sap_code: '',
        drug_name: '',
        zone_label: '',
        qty: '',
      },
    ];
  }
  return segments.map((segment, index) => ({
    row_start: index + 1,
    row_span: 1,
    unit_id: segment.unit_id,
    sap_code: '',
    drug_name: '',
    zone_label: segment.zone_label || segment.zone_id || '',
    qty: '',
  }));
}

function boxesForZone(orders: OrderResult[], zone: string): string[] {
  const boxes = new Set<string>();
  for (const order of orders) {
    for (const segment of proposalOf(order)?.segments ?? []) {
      if (zone && segment.zone_id !== zone) {
        continue;
      }
      for (const option of segment.box_options ?? []) {
        boxes.add(option.box_id);
      }
      if (segment.box_id && !segment.box_id.includes(',')) {
        boxes.add(segment.box_id);
      }
    }
  }
  return [...boxes].sort();
}

export function SimulationResultsPage() {
  const navigate = useNavigate();
  const store = useWorkbenchStore();
  const { showToast } = useToast();
  const [simulation, setSimulation] = useState<SimulationResponse | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [view, setView] = useState<OrderResult | null>(null);
  const [adjusting, setAdjusting] = useState<OrderResult | null>(null);
  const [batchSupplier, setBatchSupplier] = useState('');
  const [batchZone, setBatchZone] = useState('');
  const [batchBox, setBatchBox] = useState('');
  const [batchQtyZone, setBatchQtyZone] = useState('');
  const [batchQty, setBatchQty] = useState('1');
  const [report, setReport] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const batchAbort = useRef<AbortController | null>(null);
  const sequences = useRef<Record<string, number>>({});
  const simulationId = store.simulationId;
  const pendingOrders = store.pendingOrders;

  const load = async () => {
    if (!simulationId) {
      return;
    }
    try {
      setSimulation(await getSimulation(simulationId));
      setError('');
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [simulationId]);

  useEffect(() => {
    const first = pendingOrders[0];
    if (!first || !simulation) {
      return;
    }
    const index = simulation.orders.findIndex((order) => order.order_id === first);
    if (index >= 0) {
      const element = document.getElementById(`order-block-${index}`);
      element?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      element?.classList.add('intercept');
      window.setTimeout(() => element?.classList.remove('intercept'), 1600);
    }
  }, [pendingOrders, simulation]);

  const orders = useMemo(() => simulation?.orders ?? [], [simulation]);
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

  if (!simulationId) {
    return (
      <section>
        <header className="top">
          <div>
            <h1>模拟结果</h1>
            <p>尚未运行模拟。</p>
          </div>
        </header>
        <EmptyState title="尚未运行模拟" description="请先在参数设置页选择供应商并运行模拟。" />
        <div className="page__actions">
          <button
            type="button"
            className="btn primary"
            onClick={() => navigate('/simulation-settings')}
          >
            去参数设置
          </button>
        </div>
      </section>
    );
  }

  if (error) {
    return (
      <section>
        <header className="top">
          <div>
            <h1>模拟结果</h1>
          </div>
        </header>
        <ErrorState message={error} onRetry={() => void load()} />
      </section>
    );
  }

  if (!simulation) {
    return (
      <section>
        <header className="top">
          <div>
            <h1>模拟结果</h1>
          </div>
        </header>
        <LoadingState />
      </section>
    );
  }

  const updateFromAdjustment = (result: AdjustmentResult) => {
    setSimulation((current) =>
      current
        ? {
            ...current,
            orders: current.orders.map((order) =>
              order.order_id === result.order.order_id ? result.order : order,
            ),
            cost_summary: result.cost_summary,
            committed: false,
          }
        : current,
    );
  };

  const applyBatchResult = (result: BatchResult) => {
    const items = result.items ?? [];
    const updated = new Map(
      items.filter((item) => item.order).map((item) => [item.order_id, item.order as OrderResult]),
    );
    setSimulation((current) =>
      current
        ? {
            ...current,
            orders: current.orders.map((order) => updated.get(order.order_id) ?? order),
            cost_summary: result.cost_summary,
            committed: false,
          }
        : current,
    );
    for (const item of items) {
      if (item.status === 'applied') {
        store.setPending(item.order_id, true);
      } else if (item.status === 'saved') {
        store.setPending(item.order_id, false);
      }
    }
    const failed = items.filter((item) => item.status === 'failed');
    const label =
      result.mode === 'save'
        ? `成功 ${result.succeeded} 单，失败 ${result.failed} 单，跳过 ${result.skipped} 单`
        : `成功 ${result.succeeded} 单，失败 ${result.failed} 单，跳过 ${result.skipped} 单`;
    setReport(
      label +
        (failed.length
          ? `（失败：${failed
              .slice(0, 3)
              .map((item) => item.order_id)
              .join('、')}）`
          : ''),
    );
    showToast(label, result.failed > 0 ? 'error' : 'success');
  };

  const segmentsFor = (order: OrderResult, mutate?: (segments: SegmentAdjustment[]) => void) => {
    const segments = segmentsOf(order);
    mutate?.(segments);
    return segments;
  };

  const previewOrder = async (order: OrderResult, segments: SegmentAdjustment[]) => {
    const seq = (sequences.current[order.order_id] ?? 0) + 1;
    sequences.current[order.order_id] = seq;
    try {
      const result = await previewAdjustment(simulationId, order.order_id, {
        segments,
        expected_revision: order.revision,
      });
      if (sequences.current[order.order_id] !== seq) {
        return;
      }
      updateFromAdjustment(result);
      store.setPending(order.order_id, true);
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    }
  };

  const changeBox = (order: OrderResult, segment: SegmentResult, boxId: string) => {
    const segments = segmentsFor(order, (items) => {
      const hit = items.find((item) => item.unit_id === segment.unit_id);
      if (hit) {
        hit.box_id = boxId;
      }
    });
    void previewOrder(order, segments);
  };

  const changeCount = (order: OrderResult, segment: SegmentResult, raw: string) => {
    const count = Number(raw);
    if (!Number.isInteger(count) || count <= 0) {
      showToast('箱数必须是正整数', 'error');
      return;
    }
    const segments = segmentsFor(order, (items) => {
      const hit = items.find((item) => item.unit_id === segment.unit_id);
      if (hit) {
        hit.box_count = count;
      }
    });
    void previewOrder(order, segments);
  };

  const saveOrder = async (order: OrderResult) => {
    setBusy(true);
    try {
      const result = await saveAdjustment(simulationId, order.order_id, {
        segments: segmentsOf(order),
        expected_revision: order.revision,
      });
      updateFromAdjustment(result);
      store.setPending(order.order_id, false);
      showToast(`订单 ${order.plan_no || order.order_id} 已保存`, 'success');
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
  };

  const switchSupplier = async (order: OrderResult, supplierId: string) => {
    if (!supplierId || supplierId === order.selected_supplier_id) {
      return;
    }
    try {
      const result = await saveAdjustment(simulationId, order.order_id, {
        segments: [],
        supplier_id: supplierId,
        expected_revision: order.revision,
      });
      updateFromAdjustment(result);
      store.setPending(order.order_id, false);
      showToast('已切换供应商，该票原人工调整已重置', 'success');
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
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
          });
        }
      }
    }
    if (items.length === 0) {
      showToast('所选订单没有可批量处理的温区段', 'error');
      return;
    }
    setBusy(true);
    const controller = new AbortController();
    batchAbort.current = controller;
    try {
      const result = await batchOperation(simulationId, 'apply', items, controller.signal);
      applyBatchResult(result);
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
      batchAbort.current = null;
    }
  };

  const runBatchSave = async () => {
    const targets = batchTargets().filter((order) => pendingOrders.includes(order.order_id));
    if (targets.length === 0) {
      showToast('所选订单没有需要保存的改动', 'error');
      return;
    }
    const items: BatchItem[] = targets.map((order) => ({
      order_id: order.order_id,
      segments: segmentsOf(order),
      supplier_id: null,
      expected_revision: order.revision,
    }));
    setBusy(true);
    const controller = new AbortController();
    batchAbort.current = controller;
    try {
      const result = await batchOperation(simulationId, 'save', items, controller.signal);
      applyBatchResult(result);
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
      batchAbort.current = null;
    }
  };

  const abortBatch = () => {
    batchAbort.current?.abort();
    setReport('已请求中止，当前票完成后停止');
  };

  const savePlanAndGo = async () => {
    const targets = orders.filter((order) => pendingOrders.includes(order.order_id));
    setBusy(true);
    try {
      for (const order of targets) {
        const result = await saveAdjustment(simulationId, order.order_id, {
          segments: segmentsOf(order),
          expected_revision: order.revision,
        });
        updateFromAdjustment(result);
        store.setPending(order.order_id, false);
      }
      store.clearAllPending();
      navigate('/validation-export');
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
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

  const cost = simulation.cost_summary;
  const units = orders.reduce((n, order) => n + (proposalOf(order)?.segments.length ?? 0), 0);
  const complete = orders.filter((order) => order.status.complete).length;
  const manual = orders.filter((order) => order.status.manual_released).length;
  const blocked = orders.filter((order) => order.status.kind === 'bad').length;
  const other = orders.length - complete - manual - blocked;
  const comparable = cost.comparable !== false;
  const gapText = comparable ? cost.gap : '无可比方案';
  const pendingNames = pendingOrders
    .map((oid) => orders.find((order) => order.order_id === oid))
    .filter((order): order is OrderResult => Boolean(order));

  return (
    <section>
      {pendingNames.length > 0 ? (
        <div id="pendBar" style={{ display: 'block' }}>
          <b>还有 {pendingNames.length} 个订单未保存</b>（
          {pendingNames
            .slice(0, 6)
            .map((order) => order.plan_no || order.order_id)
            .join('、')}
          {pendingNames.length > 6 ? '…' : ''}）
          {pendingNames.map((order) => {
            const index = orders.findIndex((item) => item.order_id === order.order_id);
            return (
              <a
                key={order.order_id}
                onClick={() => {
                  const element = document.getElementById(`order-block-${index}`);
                  element?.scrollIntoView({ behavior: 'smooth', block: 'center' });
                  element?.classList.add('intercept');
                  window.setTimeout(() => element?.classList.remove('intercept'), 1600);
                }}
              >
                跳转 {order.plan_no || order.order_id}
              </a>
            );
          })}
        </div>
      ) : null}

      <header className="top">
        <div>
          <h1>模拟结果</h1>
          <p>12 列订单明细逐段改箱型/箱数即时出价，异常票可人工指定；成本汇总由服务端统一计算。</p>
        </div>
        <div className="right" style={{ flexWrap: 'wrap', justifyContent: 'flex-end' }}>
          <span className="pill">模拟 {simulation.simulation_id.slice(0, 8)}</span>
          <span className="pill">供应商 {simulation.parameters.suppliers.join('、')}</span>
          <span className="pill blue">α：{simulation.parameters.alpha}</span>
          {simulation.expired ? <span className="pill">结果已过期</span> : null}
          {simulation.committed ? <span className="pill blue">已提交</span> : null}
          <button type="button" className="btn sm" onClick={() => navigate('/validation-export')}>
            校验与导出
          </button>
        </div>
      </header>

      {simulation.expired ? (
        <div className="notice notice--warn">参数或数据已变化，请重新模拟后再提交或导出。</div>
      ) : null}

      <div className="kpis">
        <div className="kpi">
          <div className="lb">订单</div>
          <div className="vl">{orders.length}</div>
        </div>
        <div className="kpi">
          <div className="lb">发运单元</div>
          <div className="vl">{units}</div>
        </div>
        <div className="kpi">
          <div className="lb">完整方案</div>
          <div className="vl">{complete}</div>
        </div>
        <div className="kpi">
          <div className="lb">人工指定·已计入</div>
          <div className="vl">{manual}</div>
        </div>
        <div className="kpi">
          <div className="lb">红级阻断 / 其他异常</div>
          <div className="vl">
            {blocked} / {other}
          </div>
        </div>
      </div>

      <div className="card" id="blockCard">
        <h2>
          <span className="bar" />
          订单明细
        </h2>
        <p className="hint">
          每个订单一个块，共 12
          列；改「推荐箱型」或「箱数」后金额立即重算，再点「保存订单」逐单保存。异常票点「人工指定」逐温区处理。批量操作：先勾选，再在工具条里改，最后「批量保存」。
        </p>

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
            <button type="button" className="btn sm" disabled={!busy} onClick={abortBatch}>
              中止
            </button>
            <span className="muted">
              勾选订单后可批量修改；「应用」只计算，点「批量保存」才写入。
            </span>
          </div>
          <div className="bbrow">
            <span>批量供应商</span>
            <select
              value={batchSupplier}
              onChange={(event) => setBatchSupplier(event.target.value)}
            >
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

        {orders.length === 0 ? (
          <div className="empty">没有可分配订单</div>
        ) : (
          orders.map((order, orderIndex) => {
            const proposal = proposalOf(order);
            const segmentsByUnit = new Map(
              (proposal?.segments ?? []).map((segment) => [segment.unit_id, segment]),
            );
            const rows = rowsOf(order);
            const totalRows = rows.length;
            const pending = pendingOrders.includes(order.order_id);
            const state = pending
              ? 'dirty'
              : order.status.kind === 'bad'
                ? 'blocked'
                : order.revision > 0
                  ? 'saved'
                  : 'clean';
            const stateTag =
              state === 'dirty'
                ? { text: '已修改未保存', tone: 'warn' }
                : state === 'saved'
                  ? { text: '已保存', tone: 'ok' }
                  : state === 'blocked'
                    ? { text: '箱型/箱数非法', tone: 'bad' }
                    : { text: '未修改', tone: '' };
            const done = order.status.complete || order.status.manual_released;
            const reasons = (proposal?.reasons ?? []).join('；') || '暂无异常说明';
            return (
              <div
                key={order.order_id}
                id={`order-block-${orderIndex}`}
                className={`oblk state-${state}${selectedIds.includes(order.order_id) ? ' picked' : ''}`}
              >
                <div className="obhead">
                  <label className="pickbox" title="选中该票用于批量操作">
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(order.order_id)}
                      onChange={() =>
                        setSelectedIds((current) =>
                          current.includes(order.order_id)
                            ? current.filter((id) => id !== order.order_id)
                            : [...current, order.order_id],
                        )
                      }
                    />
                    选
                  </label>
                  <b title={order.order_id}>订单 {order.plan_no || order.order_id}</b>
                  <StatusBadge kind={order.status.kind}>{order.status.text}</StatusBadge>
                  <span className={`tag${stateTag.tone ? ` ${stateTag.tone}` : ''}`}>
                    {stateTag.text}
                  </span>
                  <span className="sp" />
                  {simulation.parameters.mode !== 'scalar' && (
                    <button
                      className="btn sm"
                      disabled={pending || simulation.expired || busy}
                      title={pending ? '请先保存调整' : '查看已保存方案'}
                      onClick={() => setView(order)}
                    >
                      3D 预览
                    </button>
                  )}
                  {proposal?.packing_status && (
                    <span className="pill">
                      {proposal.packing_status === 'FEASIBLE' ? '三维通过' : '三维待核对'}
                    </span>
                  )}
                  {!done ? (
                    <span className="tipTag" title={reasons}>
                      异常说明
                    </span>
                  ) : null}
                  {!done || order.status.manual_released ? (
                    <button
                      type="button"
                      className="btn primary sm"
                      onClick={() => setAdjusting(order)}
                    >
                      {order.status.manual_released ? '修改人工指定' : '人工指定箱型箱数'}
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className="btn primary sm"
                    disabled={!pending || busy}
                    onClick={() => void saveOrder(order)}
                  >
                    保存订单
                  </button>
                </div>
                <div className="tblwrap">
                  <table className="oblk-tbl">
                    <colgroup>
                      {COLUMN_WIDTHS.map((width, index) => (
                        <col key={index} style={{ width }} />
                      ))}
                    </colgroup>
                    <thead>
                      <tr>
                        <th>选择</th>
                        <th>供应商</th>
                        <th>申请人</th>
                        <th>SAP编码</th>
                        <th>药品名称</th>
                        <th>温区</th>
                        <th>数量</th>
                        <th>状态</th>
                        <th>推荐箱型</th>
                        <th>箱数</th>
                        <th>单箱金额</th>
                        <th>整票金额</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((row, index) => {
                        const segment = segmentsByUnit.get(row.unit_id);
                        const showSegment = segment && row.row_start === index + 1;
                        const span = row.row_span;
                        return (
                          <tr key={`${order.order_id}-${index}`}>
                            {index === 0 ? (
                              <td rowSpan={totalRows} className="cell--center">
                                <input
                                  type="checkbox"
                                  checked={selectedIds.includes(order.order_id)}
                                  onChange={() =>
                                    setSelectedIds((current) =>
                                      current.includes(order.order_id)
                                        ? current.filter((id) => id !== order.order_id)
                                        : [...current, order.order_id],
                                    )
                                  }
                                />
                              </td>
                            ) : null}
                            {index === 0 ? (
                              <td rowSpan={totalRows}>
                                <select
                                  value={order.selected_supplier_id ?? ''}
                                  onChange={(event) =>
                                    void switchSupplier(order, event.target.value)
                                  }
                                >
                                  {order.proposals.map((item) => (
                                    <option key={item.supplier_id} value={item.supplier_id}>
                                      {item.supplier_name || item.supplier_id}
                                    </option>
                                  ))}
                                </select>
                              </td>
                            ) : null}
                            {index === 0 ? (
                              <td rowSpan={totalRows}>{order.applicant || '—'}</td>
                            ) : null}
                            <td>{row.sap_code || '—'}</td>
                            <td>{row.drug_name || '—'}</td>
                            <td>{row.zone_label || '—'}</td>
                            <td className="num">{row.qty || '—'}</td>
                            {index === 0 ? (
                              <td rowSpan={totalRows}>
                                <StatusBadge kind={order.status.kind}>
                                  {order.status.text}
                                </StatusBadge>
                              </td>
                            ) : null}
                            {segment ? (
                              showSegment ? (
                                <>
                                  <td rowSpan={span}>
                                    {segment.editable && (segment.box_options ?? []).length > 0 ? (
                                      <select
                                        value={segment.box_id ?? ''}
                                        onChange={(event) =>
                                          changeBox(order, segment, event.target.value)
                                        }
                                      >
                                        {(segment.box_options ?? []).map((option) => (
                                          <option key={option.box_id} value={option.box_id}>
                                            {option.label || option.box_id}
                                          </option>
                                        ))}
                                      </select>
                                    ) : (
                                      <span className="muted">{segment.box_id || '待指定'}</span>
                                    )}
                                  </td>
                                  <td rowSpan={span} className="num">
                                    {segment.editable ? (
                                      <input
                                        type="number"
                                        min={1}
                                        step={1}
                                        value={segment.box_count}
                                        onChange={(event) =>
                                          changeCount(order, segment, event.target.value)
                                        }
                                      />
                                    ) : (
                                      segment.box_count || '—'
                                    )}
                                  </td>
                                  <td rowSpan={span} className="amt">
                                    {segment.unit_price ?? '—'}
                                  </td>
                                </>
                              ) : null
                            ) : (
                              <>
                                <td className="muted">—</td>
                                <td className="num muted">—</td>
                                <td className="amt muted">—</td>
                              </>
                            )}
                            {index === 0 ? (
                              <td rowSpan={totalRows} className="amt">
                                {order.current_amount ?? '—'}
                              </td>
                            ) : null}
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            );
          })
        )}
      </div>

      <div className="card" id="costCard">
        <h2>
          <span className="bar" />
          成本汇总
        </h2>
        <p className="hint">
          最优/最差按全部可见供应商整票取最低/最高（不随页面勾选变化）；当前方案成本按页面实际选择与人工指定计算。三成本由服务端统一计算，页面与导出同源。
        </p>
        <div className="costgrid">
          <div className="c">
            <div className="lb">最优选择成本</div>
            <div className="vl">{comparable ? cost.best : '无可比方案'}</div>
          </div>
          <div className="c hi">
            <div className="lb">当前方案成本</div>
            <div className="vl">{comparable ? cost.current : '无可比方案'}</div>
          </div>
          <div className="c">
            <div className="lb">最差选择成本</div>
            <div className="vl">{comparable ? cost.worst : '无可比方案'}</div>
          </div>
        </div>
        <div className="row">
          <span className="badge blue">当前与最优差额：{gapText}</span>
          <span className="badge">
            覆盖票数：覆盖 {cost.covered}/{cost.total} 票（含人工指定）
          </span>
          <span className="badge">人工指定：{cost.manual_released} 票</span>
          <span className="badge">无可用方案：{cost.no_plan} 票</span>
          {cost.blocked > 0 ? <span className="badge bad">红级阻断：{cost.blocked} 票</span> : null}
        </div>
      </div>

      <div className="card">
        <div className="row">
          <button
            type="button"
            className="btn primary"
            disabled={busy}
            onClick={() => void savePlanAndGo()}
          >
            保存方案并进入校验与导出
          </button>
          <span className="muted">
            {pendingOrders.length ? `还有 ${pendingOrders.length} 个订单未保存` : '所有修改已保存'}
          </span>
        </div>
      </div>

      {view && (
        <PreviewBoundary onClose={() => setView(null)}>
          <PackingViewer
            order={view}
            rules={simulation.parameters.rules}
            sid={simulation.simulation_id}
            close={() => setView(null)}
          />
        </PreviewBoundary>
      )}
      {adjusting ? (
        <AdjustmentDialog
          simulationId={simulationId}
          order={adjusting}
          onClose={() => setAdjusting(null)}
          onApplied={(result, saved) => {
            updateFromAdjustment(result);
            store.setPending(result.order.order_id, !saved);
            if (saved) {
              setAdjusting(null);
              showToast('已保存该票修改', 'success');
            }
          }}
        />
      ) : null}
    </section>
  );
}
