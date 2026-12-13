import { VirtualOrders } from '@/modules/simulation-results/VirtualOrders';
import { lazy, Suspense } from 'react';
import { Button, Modal } from 'antd';
import { PendingOrders } from '@/modules/simulation-results/PendingOrders';
import { strategies } from '@/modules/simulation-results/strategies';

import { gapText, proposalOf, segmentsOf, rowsOf } from '@/modules/simulation-results/selectors';
import { useRef, useEffect, useMemo, useCallback, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import PackingViewer from '@/modules/packing/PackingViewer';
import { PreviewBoundary } from '@/modules/packing/PreviewBoundary';
import { AdjustmentDialog } from '@/modules/simulation-results/AdjustmentDialog';
import {
  getSimulation,
  discardAdjustment,
  previewAdjustment,
  saveAdjustment,
  type AdjustmentResult,
  type OrderResult,
  type SegmentAdjustment,
  type SegmentResult,
  type Shipment,
  type SimulationResponse,
} from '@/services/api';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { EmptyState, ErrorState, LoadingState } from '@/shared/components/AsyncState';
import { ExportDialog } from './ValidationExportPage';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { zoneStyle, warehouse } from '@/config/warehouse';
import { shipment, recalculate } from '@/services/api';
import { ApiError } from '@/services/apiError';
import { useToast } from '@/shared/hooks/useToast';

const CostAnalysis = lazy(() =>
  import('@/modules/simulation-results/CostAnalysis').catch(() => ({
    default: () => (
      <ErrorState message="图表加载失败，请检查本地服务。可关闭此窗口继续核对订单。" />
    ),
  })),
);
export function SimulationResultsPage() {
  const navigate = useNavigate();
  const store = useWorkbenchStore();
  const { showToast } = useToast();
  const client = useQueryClient();
  const simulationId = store.simulationId;
  const [fresh] = useState(() =>
    client.getQueryData<SimulationResponse>(['new-simulation', simulationId]),
  );
  const [simulation, setSimulation] = useState<SimulationResponse | null>(fresh ?? null);

  const [view, setView] = useState<OrderResult | null>(null);
  const [adjusting, setAdjusting] = useState<OrderResult | null>(null);
  const [error, setError] = useState('');
  const [reviewError, setReviewError] = useState('');
  const [busy, setBusy] = useState(false);

  const [chosen, setIncluded] = useState<string[] | null>(null);
  const [warnings, setWarnings] = useState<Record<string, string>>({});
  const [filter, setFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [analysis, showAnalysis] = useState(false);
  const [expanded, expand] = useState<string | null>(null);
  const [reviewing, review] = useState(false);
  const [confirmed, setConfirmed] = useState<Shipment>();
  const scroll = useRef<HTMLDivElement>(null);
  function resetScroll() {
    scroll.current?.scrollTo({ top: 0 });
  }
  function selectFilter(value: string) {
    setFilter(value);
    resetScroll();
  }

  const [exporting, setExporting] = useState(false);

  const load = useCallback(async () => {
    if (!simulationId) {
      return;
    }
    try {
      setSimulation(await getSimulation(simulationId));
      setError('');
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  }, [simulationId]);

  useEffect(() => {
    if (fresh && fresh.simulation_id === simulationId) {
      client.removeQueries({ queryKey: ['new-simulation', simulationId], exact: true });
    } else void load();
  }, [client, fresh, simulationId, load]);

  const orders = useMemo(() => simulation?.orders ?? [], [simulation]);
  const shipping = useMemo(() => {
    const ids = chosen && new Set(chosen);
    return orders.filter((o) =>
      ids ? ids.has(o.order_id) : o.status.complete || o.status.manual_released,
    );
  }, [orders, chosen]);
  const costs = useMemo(
    () => new Map(simulation?.cost_summary.orders?.map((o) => [o.order_id, o])),
    [simulation],
  );

  const summaryQuery = useQuery({
    queryKey: [
      'shipment',
      simulationId,
      simulation?.committed,
      shipping.map((o) => [o.order_id, o.revision, o.draft_id]),
    ],
    refetchOnWindowFocus: false,
    enabled: !confirmed && !!simulationId && !!shipping.length && !simulation?.expired,
    queryFn: () => shipment(simulationId!, shipping),
    retry: false,
  });
  if (!simulationId) {
    return (
      <section>
        <header className="top">
          <div>
            <h1>模拟结果</h1>
            <p>尚未运行模拟。</p>
          </div>
        </header>
        <EmptyState title="尚未运行模拟" description="请先在订单核对页运行测算。" />
        <div className="page__actions">
          <button
            type="button"
            className="btn primary"
            onClick={() => navigate('/simulation-settings')}
          >
            去核对订单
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
    setWarnings((current) => ({ ...current, [result.order.order_id]: '' }));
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

  const segmentsFor = (order: OrderResult, mutate?: (segments: SegmentAdjustment[]) => void) => {
    const segments = segmentsOf(order);
    mutate?.(segments);
    return segments;
  };

  const previewOrder = async (order: OrderResult, segments: SegmentAdjustment[]) => {
    setBusy(true);
    try {
      const result = await previewAdjustment(simulationId, order.order_id, {
        segments,
        expected_revision: order.revision,
        draft_id: order.draft_id,
      });
      updateFromAdjustment(result);
    } catch (caught) {
      if (
        caught instanceof ApiError &&
        ['CAPACITY_EXCEEDED', 'INFEASIBLE', 'VOLUME_CAPACITY', 'N_BOXES_INVALID'].includes(
          caught.code,
        )
      ) {
        setWarnings((current) => ({ ...current, [order.order_id]: caught.message }));
      }

      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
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
    if (!Number.isInteger(count) || count <= 0 || count > 20) {
      showToast('箱数须为 1 至 20 的整数', 'error');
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

  const discardOrder = async (order: OrderResult) => {
    if (!order.draft_id) return;
    setBusy(true);
    try {
      updateFromAdjustment(
        await discardAdjustment(simulationId, order.order_id, {
          expected_revision: order.revision,
          draft_id: order.draft_id,
        }),
      );
      showToast('已恢复本票上次保存的方案', 'success');
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
  };

  const saveOrder = async (order: OrderResult) => {
    setBusy(true);
    try {
      const result = await saveAdjustment(simulationId, order.order_id, {
        segments: [],
        expected_revision: order.revision,
        draft_id: order.draft_id,
      });
      updateFromAdjustment(result);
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
    setBusy(true);
    try {
      const result = await saveAdjustment(simulationId, order.order_id, {
        segments: [],
        supplier_id: supplierId,
        expected_revision: order.revision,
        draft_id: order.draft_id,
      });
      updateFromAdjustment(result);
      showToast('已切换供应商并保存该票', 'success');
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
  };

  const locked = simulation.committed;
  const changed =
    store.origin !== simulation.parameters.default_origin_city ||
    (store.suppliers.length > 0 &&
      (store.suppliers.length !== simulation.parameters.suppliers.length ||
        store.suppliers.some((id) => !simulation.parameters.suppliers.includes(id))));
  const readOnly = busy || simulation.expired || locked || changed;
  const summary = confirmed ?? summaryQuery.data;
  const cost = summary?.cost;
  const included = locked && summary ? summary.order_ids : shipping.map((o) => o.order_id);
  const anomaly = (o: OrderResult) =>
    !!warnings[o.order_id] ||
    !o.status.complete ||
    o.status.kind === 'warn' ||
    o.status.kind === 'bad';
  const includedSet = new Set(included);
  const alerts = orders.filter(anomaly);
  const manual = (o: OrderResult) =>
    o.selection_source === 'manual' ||
    o.status.manual_released ||
    o.proposals.some(
      (p) => p.supplier_id === o.selected_supplier_id && p.segments.some((s) => s.manual_price),
    );
  const modified = (o: OrderResult) => o.revision > 0 || manual(o);
  const needle = search.trim().toLowerCase();
  const matches = orders.filter((o) => {
    if (filter === 'alerts' && !anomaly(o)) return false;
    if (filter === 'draft' && !o.draft_id) return false;
    if (filter === 'modified' && !modified(o)) return false;
    if (filter === 'excluded' && includedSet.has(o.order_id)) return false;
    if (filter === 'premium') {
      const c = costs.get(o.order_id);
      if (c?.best == null || c.current == null || Number(c.current) <= Number(c.best)) return false;
    }
    return (
      !needle ||
      [
        o.order_id,
        o.plan_no,
        o.hospital_name,
        o.hospital_city,
        o.applicant,
        o.selected_supplier_id,
      ].some((v) => v?.toLowerCase().includes(needle)) ||
      o.rows.some(
        (r) =>
          r.sap_code.toLowerCase().includes(needle) || r.drug_name.toLowerCase().includes(needle),
      )
    );
  });
  const pendingCount = Object.keys(simulation.pending_orders ?? {}).length;
  const isLoading = summaryQuery.isFetching && !confirmed;

  const boxes = summary?.boxes.reduce((n, b) => n + b.count, 0) ?? 0;
  const money = (value?: string | null) => (value == null ? '—' : '¥' + value);
  const confirm = async () => {
    if (locked) {
      setExporting(true);
      return;
    }
    setBusy(true);
    try {
      setReviewError('');
      const batch = await shipment(simulationId, shipping, true);
      setConfirmed(batch);
      review(false);
      setIncluded(batch.order_ids);
      setSimulation({ ...simulation, committed: true, committed_at: batch.committed_at });
      setExporting(true);
    } catch (e) {
      setReviewError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const rerun = async (order: OrderResult) => {
    setBusy(true);
    try {
      updateFromAdjustment(await recalculate(simulationId, order));
      showToast('本票已重新测算', 'success');
    } catch (e) {
      showToast(String(e), 'error');
    } finally {
      setBusy(false);
    }
  };
  const problem =
    simulation.expired || (changed && !locked)
      ? '数据已更新，请返回核对页重新测算'
      : !included.length
        ? '请选择发运订单'
        : summaryQuery.error
          ? String(summaryQuery.error)
          : shipping.some((o) => warnings[o.order_id])
            ? '调整未生效，请重算或保留原值'
            : shipping.some((o) => o.draft_id)
              ? '请先保存或撤销订单调整'
              : shipping.some((o) => !o.status.complete && !o.status.manual_released)
                ? '所选订单存在未解决的异常'
                : '';
  return (
    <section className="portal-page decision">
      <section className="dispatch-panel">
        <header className="portal-line">
          <div>
            <h1>
              智能选箱与多供应商比价测算结果{' '}
              <span className={locked ? 'tag-ok' : 'zone cool'}>
                {locked ? '已确认锁定' : '可交互调整'}
              </span>
            </h1>
            <p>
              始发地：{warehouse(simulation.parameters.default_origin_city)} ·{' '}
              {strategies[simulation.parameters.strategy].name} ·{' '}
              {simulation.parameters.suppliers.length} 家承运商
            </p>
          </div>
          <button
            className={'portal-btn' + (filter === 'all' ? ' dark' : '')}
            onClick={() => {
              setSearch('');
              selectFilter('all');
            }}
          >
            全部订单 ({orders.length})
          </button>
          <button
            className={'portal-btn' + (filter === 'alerts' ? ' dark' : '')}
            onClick={() => selectFilter('alerts')}
          >
            异常预警 ({alerts.length})
          </button>
          <button className="portal-btn" onClick={() => navigate('/order-verification')}>
            ← 返回修改订单
          </button>
        </header>
        <div className="metrics" aria-busy={isLoading}>
          <div>
            当前发运费用<b>{isLoading ? '汇总中…' : money(cost?.current)}</b>已勾选{' '}
            {included.length} / {orders.length} 票订单
          </div>
          <div className={Number(cost?.gap) > 0 ? 'premium' : ''}>
            与最低价差额<b>{isLoading ? '汇总中…' : gapText(cost)}</b>
            {cost?.comparable ? '按已选范围计算' : '等待有效报价'}
          </div>
          <div>
            逐票最低价合计<b>{money(cost?.comparable ? cost.best : null)}</b>逐票最高价{' '}
            {money(cost?.comparable ? cost.worst : null)}
          </div>
          <div>
            发运箱数<b>{summary ? boxes + ' 箱' : '—'}</b>可比价{' '}
            {summary ? summary.comparable_count + ' 票' : '—'}
          </div>
        </div>
      </section>
      <PendingOrders simulation={simulation} />
      <section className="dispatch-panel portal-sheet">
        <div className="portal-line sheet-title">
          <b>装箱与比价</b>
          <input
            type="search"
            className="compact-search"
            placeholder="方案、中心、医院、药品或承运商"
            aria-label="搜索测算结果"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              resetScroll();
            }}
          />
          <select
            aria-label="筛选测算结果"
            className="compact-select"
            value={filter}
            onChange={(e) => selectFilter(e.target.value)}
          >
            <option value="all">全部状态</option>
            <option value="alerts">异常预警</option>
            <option value="premium">高于最低价</option>
            <option value="modified">人工调整</option>
            <option value="draft">待保存</option>
            <option value="excluded">未选发运</option>
          </select>
          <small>共 {matches.length} 票 · 筛选不改变发运范围</small>
          <Button
            style={{ marginLeft: 'auto' }}
            disabled={!summary || isLoading}
            onClick={() => showAnalysis(true)}
          >
            费用分析
          </Button>
        </div>
        <Modal
          open={analysis}
          title={'费用分析 · 已选 ' + included.length + ' 票'}
          width={820}
          footer={null}
          destroyOnHidden
          onCancel={() => showAnalysis(false)}
        >
          {analysis && summary && (
            <Suspense fallback={<LoadingState />}>
              <CostAnalysis batch={summary} orders={orders} />
            </Suspense>
          )}
        </Modal>
        <div className="portal-scroll decision-scroll" ref={scroll}>
          <table className="result-table">
            <colgroup>
              {[55, 151, 110, 118, 194, 106, 123, 121, 208].map((width, i) => (
                <col key={i} style={{ width }} />
              ))}
            </colgroup>
            <thead>
              <tr>
                {[
                  '发运',
                  '承运供应商',
                  '申请人',
                  '方案 / 明细',
                  '收货中心',
                  '状态',
                  '整票金额',
                  '箱型 / 箱数',
                  '操作',
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <VirtualOrders expanded={expanded} scroll={scroll} orders={matches}>
              {(order) => {
                const id = order.order_id,
                  proposal = proposalOf(order),
                  pending = !!order.draft_id,
                  open = expanded === id;
                const segments = new Map(proposal?.segments.map((s) => [s.unit_id, s]));
                return (
                  <>
                    <tr>
                      <td>
                        <input
                          aria-label={'发运 ' + id}
                          type="checkbox"
                          checked={includedSet.has(id)}
                          disabled={readOnly}
                          onChange={(e) =>
                            setIncluded(
                              e.target.checked
                                ? [...included, id]
                                : included.filter((k) => k !== id),
                            )
                          }
                        />
                      </td>
                      <td>
                        <select
                          aria-label={'承运供应商 ' + id}
                          disabled={readOnly}
                          value={order.selected_supplier_id ?? ''}
                          onChange={(e) => void switchSupplier(order, e.target.value)}
                        >
                          {!order.selected_supplier_id && (
                            <option value="" disabled>
                              待指定
                            </option>
                          )}
                          {order.proposals
                            .filter((p) => simulation.parameters.suppliers.includes(p.supplier_id))
                            .map((p) => (
                              <option
                                key={p.supplier_id}
                                value={p.supplier_id}
                                disabled={!p.under_constraint || p.total_amount == null}
                              >
                                {p.supplier_name || p.supplier_id}
                              </option>
                            ))}
                        </select>
                      </td>
                      <td>{order.applicant}</td>
                      <td className="code">
                        <button
                          className="plain expand-order"
                          aria-label={(open ? '收起明细 ' : '展开明细 ') + id}
                          aria-expanded={open}
                          onClick={() => expand(open ? null : id)}
                        >
                          {open ? '▾' : '▸'} {order.plan_no || id}
                        </button>
                      </td>
                      <td title={id}>
                        {order.center_id}（{order.hospital_name}）
                        <small>目的城市：{order.hospital_city}</small>
                      </td>
                      <td>
                        <span
                          title={warnings[id] || proposal?.reasons?.join('；')}
                          className={anomaly(order) ? 'tag-warn' : 'tag-ok'}
                        >
                          {warnings[id]
                            ? '超载预警'
                            : anomaly(order)
                              ? order.status.text
                              : '● 正常可发'}
                        </span>
                        {warnings[id] && (
                          <button
                            className="plain"
                            onClick={() => setWarnings((w) => ({ ...w, [id]: '' }))}
                          >
                            保留原值
                          </button>
                        )}
                        {pending ? (
                          <small>已修改未保存</small>
                        ) : order.revision > 0 ? (
                          <small>已保存</small>
                        ) : null}
                      </td>
                      <td className="order-cost">
                        {money(order.current_amount)}
                        <small>最低 {money(costs.get(id)?.best)}</small>
                      </td>

                      <td>
                        <button
                          className="plain"
                          aria-expanded={open}
                          aria-label={'查看箱组 ' + id}
                          onClick={() => expand(open ? null : id)}
                        >
                          {proposal?.segments
                            .map((s) => s.box_id + ' × ' + s.box_count)
                            .join('、') || '待指定'}
                        </button>
                      </td>
                      <td className="order-tools">
                        {simulation.parameters.mode !== 'scalar' && (
                          <button
                            disabled={busy || simulation.expired || pending}
                            onClick={() => setView(order)}
                          >
                            3D 预览
                          </button>
                        )}
                        {!locked && (
                          <>
                            <button
                              disabled={readOnly || pending}
                              onClick={() => void rerun(order)}
                            >
                              ↻ 单票重算
                            </button>
                            {(anomaly(order) || order.status.manual_released) && (
                              <button disabled={readOnly} onClick={() => setAdjusting(order)}>
                                人工指定
                              </button>
                            )}
                            {pending && (
                              <>
                                <button disabled={readOnly} onClick={() => void saveOrder(order)}>
                                  保存订单
                                </button>
                                <button
                                  disabled={readOnly}
                                  onClick={() => void discardOrder(order)}
                                >
                                  撤销本票修改
                                </button>
                              </>
                            )}
                          </>
                        )}
                      </td>
                    </tr>
                    {open && (
                      <tr>
                        <td colSpan={9} className="order-detail">
                          <div className="offer-strip">
                            <b>整票报价</b>
                            {order.proposals.map((p) => (
                              <span
                                key={p.supplier_id}
                                className={
                                  p.supplier_id === order.selected_supplier_id ? 'chosen-offer' : ''
                                }
                              >
                                {p.supplier_name || p.supplier_id}{' '}
                                {p.complete && p.under_constraint
                                  ? money(p.total_amount)
                                  : '不可用'}
                                {p.supplier_id === order.selected_supplier_id ? ' · 当前' : ''}
                              </span>
                            ))}
                          </div>
                          <table className="box-detail">
                            <thead>
                              <tr>
                                {[
                                  '推荐箱型',
                                  '箱数',
                                  '箱组金额',
                                  'SAP 编码',
                                  '药品名称',
                                  '温区',
                                  '数量',
                                ].map((label) => (
                                  <th key={label}>{label}</th>
                                ))}
                              </tr>
                            </thead>
                            <tbody>
                              {rowsOf(order).map((row, index) => {
                                const segment = segments.get(row.unit_id);
                                const capacity = segment?.box_options?.find(
                                  (o) => o.box_id === segment.box_id,
                                )?.capacity;
                                return (
                                  <tr key={index}>
                                    {row.row_start === index + 1 &&
                                      (segment ? (
                                        <>
                                          <td className="package" rowSpan={row.row_span}>
                                            {segment.editable && segment.box_options?.length ? (
                                              <select
                                                aria-label="推荐箱型"
                                                disabled={readOnly}
                                                value={segment.box_id ?? ''}
                                                onChange={(e) =>
                                                  changeBox(order, segment, e.target.value)
                                                }
                                              >
                                                {segment.box_options.map((o) => (
                                                  <option key={o.box_id} value={o.box_id}>
                                                    {o.label || o.box_id}
                                                  </option>
                                                ))}
                                              </select>
                                            ) : (
                                              segment.box_id || '待指定'
                                            )}
                                            {capacity != null && (
                                              <small>上限 {capacity} 件/箱</small>
                                            )}
                                          </td>
                                          <td className="package" rowSpan={row.row_span}>
                                            {segment.editable ? (
                                              <input
                                                key={segment.box_count + ':' + order.draft_id}
                                                aria-label="箱数"
                                                type="number"
                                                min={1}
                                                max={20}
                                                defaultValue={segment.box_count}
                                                disabled={readOnly}
                                                onKeyDown={(e) => {
                                                  if (e.key === 'Enter') e.currentTarget.blur();
                                                }}
                                                onBlur={(e) => {
                                                  if (
                                                    e.target.value !== String(segment.box_count)
                                                  ) {
                                                    changeCount(order, segment, e.target.value);
                                                    e.target.value = String(segment.box_count);
                                                  }
                                                }}
                                              />
                                            ) : (
                                              segment.box_count
                                            )}
                                          </td>
                                          <td className="package num" rowSpan={row.row_span}>
                                            <b>{money(segment.amount)}</b>
                                            <small>单价 {money(segment.unit_price)}</small>
                                          </td>
                                        </>
                                      ) : (
                                        <td colSpan={3} rowSpan={row.row_span}>
                                          暂无可用箱型
                                        </td>
                                      ))}
                                    <td className="code">{row.sap_code}</td>
                                    <td>{row.drug_name}</td>
                                    <td>
                                      <span className={'zone ' + zoneStyle(row.zone_label)}>
                                        {row.zone_label}
                                      </span>
                                    </td>
                                    <td className="num">{row.qty}</td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </td>
                      </tr>
                    )}
                  </>
                );
              }}
            </VirtualOrders>
          </table>
          {!matches.length && (
            <div className="empty">
              没有匹配的订单{' '}
              <button
                className="plain"
                onClick={() => {
                  setSearch('');
                  selectFilter('all');
                }}
              >
                显示全部
              </button>
            </div>
          )}
        </div>
      </section>
      <footer className="portal-footer">
        <div>
          <span>
            已选发运：<b>{included.length}</b> 票订单 总箱数：<b>{summary ? boxes : '—'}</b> 箱
            合计预估运费：
            <b>{money(cost?.current)}</b>
          </span>
          {problem && <span role="alert">{problem}</span>}
          <button
            className="portal-btn primary"
            disabled={busy || !!problem || !summary || isLoading}
            onClick={() => (locked ? setExporting(true) : review(true))}
          >
            {locked ? '下载已确认报表' : '复核发运方案 →'}
          </button>
        </div>
      </footer>
      {reviewing && summary && !locked && (
        <ExportDialog
          batch={summary}
          close={() => {
            setReviewError('');
            review(false);
          }}
          review={{
            error: reviewError || problem,
            excluded: orders.filter((o) => !includedSet.has(o.order_id)),
            pending: pendingCount,
            manual: shipping.filter(modified).length,
            scalar: simulation.parameters.mode !== 'enforce_3d',
            busy,
            disabled: !!problem || isLoading,
            confirm: () => void confirm(),
          }}
        />
      )}
      {exporting && summary?.committed_at && (
        <ExportDialog batch={summary} close={() => setExporting(false)} />
      )}
      {view && (
        <PreviewBoundary onClose={() => setView(null)}>
          <PackingViewer order={view} sid={simulation.simulation_id} close={() => setView(null)} />
        </PreviewBoundary>
      )}
      {adjusting ? (
        <AdjustmentDialog
          simulationId={simulationId}
          order={adjusting}
          onClose={() => setAdjusting(null)}
          onApplied={(result, saved) => {
            updateFromAdjustment(result);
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
