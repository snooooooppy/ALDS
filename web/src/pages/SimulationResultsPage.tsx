import { VirtualOrders } from '@/modules/simulation-results/VirtualOrders';
import { lazy, Suspense } from 'react';
import { Modal } from 'antd';
import { PendingOrders } from '@/modules/simulation-results/PendingOrders';
import { strategies } from '@/modules/simulation-results/strategies';

import './results.css';
import { OrderDetail } from '@/modules/simulation-results/OrderDetail';
import {
  available,
  boxSummary,
  lowest,
  money,
  overload,
  proposalOf,
  segmentsOf,
} from '@/modules/simulation-results/selectors';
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
import { warehouse } from '@/config/warehouse';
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
  const [warnings, setWarnings] = useState<Record<string, ApiError | undefined>>({});
  const [filter, setFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [analysis, showAnalysis] = useState(false);
  const [expanded, expand] = useState(() => new Set<string>());
  function toggle(id: string) {
    expand((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }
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
  const overloads = useMemo(() => new Map(orders.map((o) => [o.order_id, overload(o)])), [orders]);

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
    setWarnings((current) => ({ ...current, [result.order.order_id]: undefined }));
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
        [
          'CAPACITY_EXCEEDED',
          'INFEASIBLE',
          'VOLUME_CAPACITY',
          'UNKNOWN',
          'VALIDATION_FAILED',
          'INVALID_INPUT',
          'ENGINE_ERROR',
        ].includes(caught.code)
      ) {
        setWarnings((current) => ({ ...current, [order.order_id]: caught }));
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
  const needsReview = (o: OrderResult) => {
    const status = proposalOf(o)?.packing_status;
    return !!status && status !== 'FEASIBLE';
  };
  const anomaly = (o: OrderResult) =>
    !!warnings[o.order_id] ||
    !!overloads.get(o.order_id) ||
    needsReview(o) ||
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
      const best = lowest(o);
      if (best == null || o.current_amount == null || Number(o.current_amount) <= Number(best))
        return false;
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
  const allOpen = matches.length > 0 && matches.every((o) => expanded.has(o.order_id));
  const current = included.length ? money(cost?.current) : money('0');
  const saving = summary?.comparable_count ? Number(summary.saving) : null;
  const toggleAll = () => {
    const next = new Set(expanded);
    for (const o of matches) {
      if (allOpen) next.delete(o.order_id);
      else next.add(o.order_id);
    }
    expand(next);
    resetScroll();
  };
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
      <header className="result-bar">
        <div className="cost-strip" aria-busy={isLoading} aria-label="已勾选订单费用">
          <div>
            当前方案总费用<b>{current}</b>
          </div>
          <div>
            最低价方案<b>{money(cost?.comparable ? cost.best : null)}</b>
          </div>
          <div>
            最高价方案<b>{money(cost?.comparable ? cost.worst : null)}</b>
          </div>
          <div
            className={saving != null && saving >= 0 ? 'saving' : ''}
            title="仅统计有可比报价的已选订单"
          >
            较最高价节省
            <b>
              {saving == null
                ? '—'
                : (saving > 0 ? '-' : saving < 0 ? '+' : '') + money(String(Math.abs(saving)))}
            </b>
          </div>
        </div>
        <div className="result-controls">
          <input
            type="search"
            className="compact-search"
            placeholder="搜索订单、药品…"
            aria-label="搜索测算结果"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              resetScroll();
            }}
          />
          <div className="status-switch" role="group" aria-label="状态筛选">
            <button
              aria-pressed={filter === 'all'}
              onClick={() => {
                selectFilter('all');
                setSearch('');
              }}
            >
              全部状态 ({orders.length})
            </button>
            <button aria-pressed={filter === 'alerts'} onClick={() => selectFilter('alerts')}>
              预警 ({alerts.length})
            </button>
          </div>
          <select
            aria-label="筛选测算结果"
            className="compact-select"
            value={filter === 'alerts' ? 'all' : filter}
            onChange={(e) => selectFilter(e.target.value)}
          >
            <option value="all">更多筛选</option>
            <option value="premium">高于最低价</option>
            <option value="modified">人工调整</option>
            <option value="draft">待保存</option>
            <option value="excluded">未选发运</option>
          </select>
          <button className="portal-btn" disabled={!matches.length} onClick={toggleAll}>
            {allOpen ? '收起全部' : '展开全部'}
          </button>
        </div>
      </header>
      <PendingOrders simulation={simulation} />
      <section className="dispatch-panel portal-sheet">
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
              {[
                50,
                '10.5%',
                '9%',
                180,
                undefined,
                104,
                'var(--amount)',
                'var(--boxes)',
                'var(--tools)',
              ].map((width, i) => (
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
            <VirtualOrders scroll={scroll} orders={matches}>
              {(order) => {
                const id = order.order_id,
                  proposal = proposalOf(order),
                  pending = !!order.draft_id,
                  open = expanded.has(id);
                const summaryText = boxSummary(proposal?.segments);
                const quantity = order.rows.reduce((n, row) => n + Number(row.qty), 0);
                const zones = new Set(order.rows.map((r) => r.unit_id)).size;
                const rejection = warnings[id];
                const warning = rejection?.message || overloads.get(id);
                const overloadAlert = rejection
                  ? ['CAPACITY_EXCEEDED', 'VOLUME_CAPACITY'].includes(rejection.code)
                  : !!overloads.get(id);
                const offers = order.proposals.filter((p) =>
                  simulation.parameters.suppliers.includes(p.supplier_id),
                );
                const offerOrder = { ...order, proposals: offers };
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
                          {offers.map((p) => (
                            <option
                              key={p.supplier_id}
                              value={p.supplier_id}
                              disabled={!available(p)}
                            >
                              {p.supplier_name || p.supplier_id}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="applicant" title={order.applicant}>
                        {order.applicant}
                      </td>
                      <td className="code">
                        <button
                          className="plain expand-order"
                          title={order.plan_no || id}
                          aria-label={(open ? '收起明细 ' : '展开明细 ') + id}
                          aria-expanded={open}
                          onClick={() => toggle(id)}
                        >
                          <i aria-hidden="true">▶</i>
                          <span>{order.plan_no || id}</span>
                        </button>
                        <small className="order-qty">
                          共 {quantity.toLocaleString('zh-CN')} 件 · {order.rows.length} 行
                        </small>
                      </td>
                      <td title={id}>
                        <b>
                          {order.center_id} ({order.hospital_name})
                        </b>
                        <small>目的城市：{order.hospital_city}</small>
                      </td>
                      <td>
                        <span
                          title={warning || proposal?.reasons?.join('；')}
                          className={'order-state' + (anomaly(order) ? ' warning' : '')}
                        >
                          {overloadAlert
                            ? '超载预警'
                            : rejection || needsReview(order)
                              ? '装箱待复核'
                              : anomaly(order)
                                ? order.status.text
                                : '正常可发'}
                        </span>
                        {warnings[id] && (
                          <button
                            className="plain"
                            onClick={() => setWarnings((w) => ({ ...w, [id]: undefined }))}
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
                        <b>{money(order.current_amount)}</b>
                        <small>最低 {money(lowest(offerOrder))}</small>
                      </td>

                      <td>
                        <button
                          className="plain"
                          aria-expanded={open}
                          title={summaryText}
                          aria-label={'查看箱组 ' + id}
                          onClick={() => toggle(id)}
                        >
                          {summaryText}
                        </button>
                        {zones > 1 && <small>{zones} 个温区 · 分箱发运</small>}
                      </td>
                      <td className="order-tools">
                        <button
                          disabled={
                            busy ||
                            simulation.expired ||
                            pending ||
                            simulation.parameters.mode === 'scalar'
                          }
                          title={
                            simulation.parameters.mode === 'scalar'
                              ? '标量模式不提供三维预览'
                              : undefined
                          }
                          onClick={() => setView(order)}
                        >
                          3D 预览
                        </button>
                        <button disabled={readOnly || pending} onClick={() => void rerun(order)}>
                          ↻ 单票重算
                        </button>
                      </td>
                    </tr>
                    {open && (
                      <OrderDetail
                        order={offerOrder}
                        readOnly={readOnly}
                        switchTo={(sid) => void switchSupplier(order, sid)}
                        changeBox={(segment, box) => changeBox(order, segment, box)}
                        changeCount={(segment, count) => changeCount(order, segment, count)}
                        actions={
                          !locked && (
                            <>
                              {(!order.status.complete || order.status.manual_released) && (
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
                          )
                        }
                      />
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
            <button className="plain" onClick={() => navigate('/order-verification')}>
              ← 返回
            </button>
            已勾选{' '}
            <b>
              {included.length} / {orders.length}
            </b>{' '}
            票 · {summary ? boxes : '—'} 箱
            <span>
              预计总运费 <b className="num">{current}</b>
            </span>
          </span>
          <span className="run-info" title={warehouse(simulation.parameters.default_origin_city)}>
            {strategies[simulation.parameters.strategy].name} ·{' '}
            {simulation.parameters.suppliers.length} 家承运商{locked ? ' · 已确认锁定' : ''}
          </span>
          <button
            className="plain"
            disabled={!summary || isLoading}
            onClick={() => showAnalysis(true)}
          >
            费用分析
          </button>
          {problem && <span role="alert">{problem}</span>}
          <button
            className="portal-btn primary"
            disabled={busy || !!problem || !summary || isLoading}
            onClick={() => (locked ? setExporting(true) : review(true))}
          >
            {locked ? '下载已确认报表' : '确认方案并导出报表'}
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
