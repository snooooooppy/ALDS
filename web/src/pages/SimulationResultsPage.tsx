import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { orderKey } from '@/config/orderColumns';
import { AdjustmentDialog } from '@/modules/simulation-results/AdjustmentDialog';
import {
  batchOperation,
  getOrders,
  getSimulation,
  saveAdjustment,
  type AdjustmentResult,
  type OrderResult,
  type OrderRow,
  type SimulationResponse,
} from '@/services/api';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { EmptyState, ErrorState, LoadingState } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';

export function SimulationResultsPage() {
  const navigate = useNavigate();
  const store = useWorkbenchStore();
  const { showToast } = useToast();
  const [simulation, setSimulation] = useState<SimulationResponse | null>(null);
  const [orders, setOrders] = useState<OrderRow[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [batchCount, setBatchCount] = useState('1');
  const [adjusting, setAdjusting] = useState<OrderResult | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const simulationId = store.simulationId;

  const load = async () => {
    if (!simulationId) {
      return;
    }
    try {
      const [simulationResponse, orderResponse] = await Promise.all([
        getSimulation(simulationId),
        getOrders(),
      ]);
      setSimulation(simulationResponse);
      setOrders(orderResponse.rows);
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
    const first = store.pendingOrders[0];
    if (!first || !simulation) {
      return;
    }
    const index = simulation.orders.findIndex((order) => order.order_id === first);
    if (index >= 0) {
      document
        .getElementById(`order-block-${index}`)
        ?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [store.pendingOrders, simulation]);

  const applicantByOrder = useMemo(
    () =>
      new Map(
        orders.map((row) => [orderKey(row as unknown as Record<string, unknown>), row.submitter]),
      ),
    [orders],
  );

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

  const selectAll = () => setSelectedIds(simulation.orders.map((order) => order.order_id));
  const invert = () =>
    setSelectedIds((current) =>
      simulation.orders.map((order) => order.order_id).filter((id) => !current.includes(id)),
    );
  const selectAnomalies = () =>
    setSelectedIds(
      simulation.orders
        .filter((order) => !order.status.complete && !order.status.manual_released)
        .map((order) => order.order_id),
    );

  const buildBatchItems = (targets: OrderResult[], count: number) =>
    targets.map((order) => {
      const proposal = order.proposals.find(
        (item) => item.supplier_id === order.selected_supplier_id,
      );
      const segment = (proposal?.segments ?? [])[0];
      if (!segment) {
        throw new Error(`订单 ${order.order_id} 没有可调整的温区段`);
      }
      return {
        order_id: order.order_id,
        segments: [
          {
            unit_id: segment.unit_id,
            box_id: segment.box_id ?? null,
            box_count: count,
            unit_price: null,
          },
        ],
        expected_revision: order.revision,
        supplier_id: null,
      };
    });

  const runBatch = async (mode: 'apply' | 'save') => {
    const targets = simulation.orders.filter((order) => selectedIds.includes(order.order_id));
    if (targets.length === 0) {
      showToast('请先选择订单', 'error');
      return;
    }
    const count = Number(batchCount);
    if (!Number.isInteger(count) || count <= 0) {
      showToast('箱数必须是正整数', 'error');
      return;
    }
    setBusy(true);
    try {
      const items = buildBatchItems(targets, count);
      const result = await batchOperation(simulationId, mode, items);
      showToast(
        `成功 ${result.succeeded} · 失败 ${result.failed} · 跳过 ${result.skipped}`,
        result.failed > 0 ? 'error' : 'success',
      );
      if (mode === 'save') {
        targets.forEach((order) => store.setPending(order.order_id, false));
      }
      setSelectedIds([]);
      await load();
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
      await saveAdjustment(simulationId, order.order_id, {
        segments: [],
        supplier_id: supplierId,
        expected_revision: order.revision,
      });
      showToast('已切换供应商', 'success');
      await load();
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    }
  };

  const onApplied = async (result: AdjustmentResult, saved: boolean) => {
    store.setPending(result.order.order_id, !saved);
    if (saved) {
      setAdjusting(null);
      showToast('已保存该票修改', 'success');
      await load();
    }
  };

  const cost = simulation.cost_summary;

  return (
    <section>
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
          <span className="pill">无方案 {cost.no_plan} 票</span>
          <span className="pill">红级 {cost.blocked} 票</span>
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
          <div className="lb">最优</div>
          <div className="vl">{cost.best}</div>
        </div>
        <div className="kpi">
          <div className="lb">当前</div>
          <div className="vl">{cost.current}</div>
        </div>
        <div className="kpi">
          <div className="lb">最差</div>
          <div className="vl">{cost.worst}</div>
        </div>
        <div className="kpi">
          <div className="lb">差额</div>
          <div className="vl">{cost.gap}</div>
        </div>
        <div className="kpi">
          <div className="lb">覆盖</div>
          <div className="vl">
            {cost.covered}/{cost.total}
          </div>
        </div>
      </div>

      <div id="batchBar">
        <div className="bbrow">
          <button type="button" className="btn sm" onClick={selectAll}>
            全选
          </button>
          <button type="button" className="btn sm" onClick={invert}>
            反选
          </button>
          <button type="button" className="btn sm" onClick={selectAnomalies}>
            仅选异常
          </button>
          <button type="button" className="btn sm" onClick={() => setSelectedIds([])}>
            清空
          </button>
          <span className="bbsep" />
          <label className="pickbox">
            批量箱数
            <input
              type="number"
              min={1}
              value={batchCount}
              onChange={(event) => setBatchCount(event.target.value)}
            />
          </label>
          <button
            type="button"
            className="btn sm"
            disabled={busy}
            onClick={() => void runBatch('apply')}
          >
            应用到选中
          </button>
          <button
            type="button"
            className="btn sm primary"
            disabled={busy}
            onClick={() => void runBatch('save')}
          >
            批量保存
          </button>
          <span className="sp" />
          <span className="muted">已选 {selectedIds.length} 票</span>
        </div>
      </div>

      {simulation.orders.map((order, orderIndex) => {
        const proposal = order.proposals.find(
          (item) => item.supplier_id === order.selected_supplier_id,
        );
        const segments = proposal?.segments ?? [];
        const pending = store.pendingOrders.includes(order.order_id);
        const applicant = applicantByOrder.get(order.order_id) ?? '—';
        const tone = order.status.kind === 'default' ? '' : order.status.kind;
        return (
          <div
            key={order.order_id}
            id={`order-block-${orderIndex}`}
            className={`oblk${pending ? ' state-dirty' : ''}`}
          >
            <div className="obhead">
              <label className="pickbox">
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
                选择
              </label>
              <b>订单 {order.order_id}</b>
              <span className={`badge${tone ? ` ${tone}` : ''}`}>{order.status.text}</span>
              {pending ? <span className="tag warn">待保存</span> : null}
              <span className="muted">申请人：{applicant}</span>
              <span className="sp" />
              <select
                value={order.selected_supplier_id ?? ''}
                onChange={(event) => void switchSupplier(order, event.target.value)}
              >
                {order.proposals.map((item) => (
                  <option key={item.supplier_id} value={item.supplier_id}>
                    {item.supplier_name || item.supplier_id}
                  </option>
                ))}
              </select>
              <span className="badge blue">金额 {order.current_amount ?? '—'}</span>
              <button type="button" className="btn sm" onClick={() => setAdjusting(order)}>
                调整
              </button>
            </div>
            <div className="tblwrap" style={{ border: 0, borderRadius: 0 }}>
              <table className="oblk-tbl">
                <thead>
                  <tr>
                    <th>温区</th>
                    <th>箱型</th>
                    <th>箱数</th>
                    <th>单价</th>
                    <th>金额</th>
                    <th>容量来源</th>
                    <th>备注</th>
                  </tr>
                </thead>
                <tbody>
                  {segments.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="muted">
                        该订单暂无可计价的温区段
                      </td>
                    </tr>
                  ) : (
                    segments.map((segment, index) => (
                      <tr key={`${order.order_id}-${index}`}>
                        <td>{segment.zone_label || segment.zone_id || '—'}</td>
                        <td>{segment.box_id || '—'}</td>
                        <td className="num">{segment.box_count ?? '—'}</td>
                        <td className="num">{segment.unit_price ?? '—'}</td>
                        <td className="num">{segment.amount ?? '—'}</td>
                        <td>{segment.capacity_source || '—'}</td>
                        <td>{segment.note || '—'}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}

      {adjusting ? (
        <AdjustmentDialog
          simulationId={simulationId}
          order={adjusting}
          onClose={() => setAdjusting(null)}
          onApplied={(result, saved) => void onApplied(result, saved)}
        />
      ) : null}
    </section>
  );
}
