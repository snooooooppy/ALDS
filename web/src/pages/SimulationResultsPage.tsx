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
import { StatusBadge } from '@/shared/components/StatusBadge';
import { useToast } from '@/shared/hooks/useToast';

const COLUMN_WIDTHS = [44, 84, 68, 108, 152, 68, 84, 88, 84, 52, 72, 104];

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
  const pendingOrders = useMemo(
    () => simulation?.orders.filter((o) => o.draft_id).map((o) => o.order_id) ?? [],
    [simulation],
  );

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

  const savePlanAndGo = async () => {
    const targets = orders.filter((order) => pendingOrders.includes(order.order_id));
    setBusy(true);
    try {
      for (const order of targets) {
        const result = await saveAdjustment(simulationId, order.order_id, {
          segments: [],
          expected_revision: order.revision,
          draft_id: order.draft_id,
        });
        updateFromAdjustment(result);
      }
      navigate('/validation-export');
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
  };

  const cost = simulation.cost_summary;
  const units = orders.reduce((n, order) => n + (proposalOf(order)?.segments.length ?? 0), 0);
  const complete = orders.filter((order) => order.status.complete).length;
  const manual = orders.filter((order) => order.status.manual_released).length;
  const blocked = orders.filter((order) => order.status.kind === 'bad').length;
  const other = orders.length - complete - manual - blocked;
  const comparable = cost.comparable !== false;
  const sameOrders = (cost.orders ?? []).every((o) => (o.current == null) === (o.best == null));
  const gapText = !comparable ? '无可比方案' : sameOrders ? cost.gap : '覆盖订单不同，不可直接比较';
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
          <span className="pill" title={strategies[simulation.parameters.strategy].hint}>
            {strategies[simulation.parameters.strategy].name}
          </span>
          {simulation.parameters.mode === 'enforce_3d' ? (
            <span className="pill blue">三维强校验</span>
          ) : (
            <span className="pill">未启用三维强校验</span>
          )}
          {simulation.committed ? <span className="pill blue">已提交</span> : null}
          <button type="button" className="btn sm" onClick={() => navigate('/validation-export')}>
            校验与导出
          </button>
        </div>
      </header>
      <PendingOrders simulation={simulation} />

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
                      disabled={busy}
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
                  {pending && (
                    <button
                      type="button"
                      className="btn sm"
                      disabled={busy}
                      onClick={() => void discardOrder(order)}
                    >
                      撤销本票修改
                    </button>
                  )}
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
                                  disabled={busy}
                                  value={order.selected_supplier_id ?? ''}
                                  onChange={(event) =>
                                    void switchSupplier(order, event.target.value)
                                  }
                                >
                                  {!order.selected_supplier_id && (
                                    <option disabled value="">
                                      待人工指定
                                    </option>
                                  )}
                                  {order.proposals.map((item) => (
                                    <option
                                      key={item.supplier_id}
                                      value={item.supplier_id}
                                      disabled={!item.under_constraint || item.total_amount == null}
                                    >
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
                                        disabled={busy}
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
                                        disabled={busy}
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
          最优和最差取全部供应商在当前选箱规则下的逐票最低和最高报价，包含未勾选的供应商。当前成本按实际选择计算，含人工指定金额。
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
