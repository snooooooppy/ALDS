import { PendingOrders } from '@/modules/simulation-results/PendingOrders';
import { strategies } from '@/modules/simulation-results/strategies';
import { BatchToolbar } from '@/modules/simulation-results/BatchToolbar';
import { proposalOf, segmentsOf, rowsOf } from '@/modules/simulation-results/selectors';
import { useEffect, useMemo, useCallback, useState } from 'react';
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
  type BatchResult,
  type OrderResult,
  type SegmentAdjustment,
  type SegmentResult,
  type SimulationResponse,
} from '@/services/api';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { EmptyState, ErrorState, LoadingState } from '@/shared/components/AsyncState';
import { ExportDialog } from './ValidationExportPage';
import { useQuery } from '@tanstack/react-query';
import { zoneStyle, warehouse } from '@/config/warehouse';
import { shipment, recalculate } from '@/services/api';
import { ApiError } from '@/services/apiError';
import { useToast } from '@/shared/hooks/useToast';

export function SimulationResultsPage() {
  const navigate = useNavigate();
  const store = useWorkbenchStore();
  const { showToast } = useToast();
  const [simulation, setSimulation] = useState<SimulationResponse | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [view, setView] = useState<OrderResult | null>(null);
  const [adjusting, setAdjusting] = useState<OrderResult | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const simulationId = store.simulationId;
  const [chosen, setIncluded] = useState<string[] | null>(null);
  const [warnings, setWarnings] = useState<Record<string, string>>({});
  const [onlyAlerts, setOnlyAlerts] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [batchMode, setBatchMode] = useState(false);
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
    void load();
  }, [load]);

  const orders = useMemo(() => simulation?.orders ?? [], [simulation]);
  const shipping = orders.filter((o) =>
    chosen ? chosen.includes(o.order_id) : o.status.complete || o.status.manual_released,
  );
  const summaryQuery = useQuery({
    queryKey: [
      'shipment',
      simulationId,
      simulation?.committed,
      shipping.map((o) => [o.order_id, o.revision, o.draft_id]),
    ],
    enabled: !!simulationId && !!shipping.length && !simulation?.expired,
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

  const applyBatchResult = (result: BatchResult) => {
    const items = result.items ?? [];
    setWarnings((current) => ({
      ...current,
      ...Object.fromEntries(items.filter((item) => item.order).map((item) => [item.order_id, ''])),
    }));
    const updated = new Map(
      items.flatMap((item) => (item.order ? [[item.order_id, item.order] as const] : [])),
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
  const summary = summaryQuery.data;
  const cost = summary?.cost;
  const included = locked && summary ? summary.order_ids : shipping.map((o) => o.order_id);
  const anomaly = (o: OrderResult) =>
    !!warnings[o.order_id] ||
    !o.status.complete ||
    o.status.kind === 'warn' ||
    o.status.kind === 'bad';
  const alerts = orders.filter(anomaly);
  const boxes = summary?.boxes.reduce((n, b) => n + b.count, 0) ?? 0;
  const money = (value?: string | null) => (value == null ? '—' : '¥' + value);
  const confirm = async () => {
    if (locked) {
      setExporting(true);
      return;
    }
    setBusy(true);
    try {
      const batch = await shipment(simulationId, shipping, true);
      setIncluded(batch.order_ids);
      setSimulation({ ...simulation, committed: true, committed_at: batch.committed_at });
      setExporting(true);
    } catch (e) {
      showToast(String(e), 'error');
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
    <section className="portal-page">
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
              {strategies[simulation.parameters.strategy].name} · 整票订单 → 推荐物理箱型 → SAP
              药品明细
            </p>
          </div>
          <button
            className={'portal-btn' + (!onlyAlerts ? ' dark' : '')}
            onClick={() => setOnlyAlerts(false)}
          >
            全部订单 ({orders.length})
          </button>
          <button
            className={'portal-btn' + (onlyAlerts ? ' dark' : '')}
            onClick={() => setOnlyAlerts(true)}
          >
            ⚠ 异常预警 ({alerts.length})
          </button>
          <button className="portal-btn" onClick={() => navigate('/order-verification')}>
            ← 返回修改订单
          </button>
        </header>
        <div className="metrics">
          <div>
            当前已选方案总费用<b>{money(cost?.current)}</b>已勾选 {included.length} /{' '}
            {orders.length} 票订单
          </div>
          <div>
            各单全选最低价方案<b>{money(cost?.comparable ? cost.best : null)}</b>参选承运商报价下限
          </div>
          <div>
            各单全选最高价方案<b>{money(cost?.comparable ? cost.worst : null)}</b>参选承运商报价上限
          </div>
          <div>
            较最高价方案节省差额<b>{money(summary?.comparable_count ? summary.saving : null)}</b>
            可比价订单数：{summary?.comparable_count ?? 0} 票
          </div>
        </div>
      </section>
      <PendingOrders simulation={simulation} />
      <section className="dispatch-panel portal-sheet">
        <div className="portal-line sheet-title">
          <b>装箱与比价明细表</b>
          <small>修改箱型、箱数或切换供应商后，金额联动更新</small>
          {!locked && !changed && !simulation.expired && (
            <button
              className="plain"
              aria-expanded={batchMode}
              onClick={() => setBatchMode(!batchMode)}
            >
              批量调整
            </button>
          )}
          <span className="level-key">整票合并层 物理箱合并层 药品明细层</span>
        </div>
        {batchMode && !locked && (
          <BatchToolbar
            simulationId={simulationId}
            orders={orders}
            selectedIds={selectedIds}
            setSelectedIds={setSelectedIds}
            busy={busy}
            setBusy={setBusy}
            onResult={applyBatchResult}
            reload={load}
          />
        )}
        <div className="portal-scroll">
          <table className="result-table">
            <colgroup>
              {[46, 107, 60, 90, 121, 82, 94, 110, 67, 94, 93, 170, 87, 52, 111].map((width, i) => (
                <col key={i} style={{ width }} />
              ))}
            </colgroup>
            <thead>
              <tr>
                {[
                  '发运',
                  '承运供应商',
                  '申请人',
                  '方案编号',
                  '中心编号',
                  '状态',
                  '整票金额(¥)',
                  '推荐箱型',
                  '箱数',
                  '箱组金额(¥)',
                  'SAP 编码',
                  '药品名称',
                  '温区',
                  '数量',
                  '装箱预览与重算',
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            {orders.map((order, i) => {
              if (onlyAlerts && !anomaly(order)) return null;
              const id = order.order_id,
                proposal = proposalOf(order),
                rows = rowsOf(order),
                total = rows.length,
                pending = !!order.draft_id;
              const segments = new Map(proposal?.segments.map((s) => [s.unit_id, s]));
              return (
                <tbody id={'order-block-' + i} key={id}>
                  {rows.map((row, index) => {
                    const segment = segments.get(row.unit_id);
                    const capacity = segment?.box_options?.find(
                      (o) => o.box_id === segment.box_id,
                    )?.capacity;
                    return (
                      <tr key={index}>
                        {index === 0 && (
                          <>
                            <td rowSpan={total}>
                              <input
                                aria-label={'发运 ' + id}
                                type="checkbox"
                                checked={included.includes(id)}
                                disabled={readOnly}
                                onChange={(e) =>
                                  setIncluded(
                                    e.target.checked
                                      ? [...included, id]
                                      : included.filter((k) => k !== id),
                                  )
                                }
                              />
                              {batchMode && (
                                <label>
                                  批量
                                  <input
                                    aria-label={'批量 ' + id}
                                    type="checkbox"
                                    checked={selectedIds.includes(id)}
                                    onChange={(e) =>
                                      setSelectedIds(
                                        e.target.checked
                                          ? [...selectedIds, id]
                                          : selectedIds.filter((k) => k !== id),
                                      )
                                    }
                                  />
                                </label>
                              )}
                            </td>
                            <td rowSpan={total}>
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
                                  .filter((p) =>
                                    simulation.parameters.suppliers.includes(p.supplier_id),
                                  )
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
                            <td rowSpan={total}>{order.applicant}</td>
                            <td rowSpan={total} className="code">
                              {order.plan_no}
                            </td>
                            <td rowSpan={total} title={id}>
                              {order.center_id}（{order.hospital_name}）
                              <small>目的城市：{order.hospital_city}</small>
                            </td>
                            <td rowSpan={total}>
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
                            <td rowSpan={total} className="order-cost">
                              {money(order.current_amount)}
                              <small>
                                共 {proposal?.segments.reduce((n, s) => n + s.box_count, 0) ?? 0}{' '}
                                箱汇总
                              </small>
                            </td>
                          </>
                        )}
                        {row.row_start === index + 1 &&
                          (segment ? (
                            <>
                              <td className="package" rowSpan={row.row_span}>
                                {segment.editable && segment.box_options?.length ? (
                                  <select
                                    aria-label="推荐箱型"
                                    disabled={readOnly}
                                    value={segment.box_id ?? ''}
                                    onChange={(e) => changeBox(order, segment, e.target.value)}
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
                                {capacity != null && <small>上限 {capacity} 件/箱</small>}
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
                                      if (e.target.value !== String(segment.box_count)) {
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
                        {index === 0 && (
                          <td rowSpan={total} className="order-tools">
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
                                    <button
                                      disabled={readOnly}
                                      onClick={() => void saveOrder(order)}
                                    >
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
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              );
            })}
          </table>
          {onlyAlerts && !alerts.length && <p className="empty">暂无异常订单</p>}
        </div>
      </section>
      <footer className="portal-footer">
        <div>
          <span>
            已选发运：<b>{included.length}</b> 票订单 总箱数：<b>{boxes}</b> 箱 合计预估运费：
            <b>{money(cost?.current)}</b>
          </span>
          {problem && <span role="alert">{problem}</span>}
          <button
            className="portal-btn primary"
            disabled={busy || !!problem || !summary || summaryQuery.isFetching}
            onClick={() => void confirm()}
          >
            {locked ? '下载已确认报表' : '✓ 确认方案并导出模拟结果 / 预约单'}
          </button>
        </div>
      </footer>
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
