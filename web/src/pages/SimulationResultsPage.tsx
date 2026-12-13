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
import { StatusBadge } from '@/shared/components/StatusBadge';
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
      <section className="page">
        <EmptyState title="尚未运行模拟" description="请先在参数设置页选择供应商并运行模拟。" />
        <div className="page__actions">
          <button
            type="button"
            className="button button--primary"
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
      <section className="page">
        <ErrorState message={error} onRetry={() => void load()} />
      </section>
    );
  }

  if (!simulation) {
    return (
      <section className="page">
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
      const segment = proposal?.segments[0];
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
    <section className="page">
      <header className="page__header">
        <h1 className="page__title">模拟结果</h1>
        <p className="page__description">
          模拟编号 {simulation.simulation_id.slice(0, 8)} · 供应商{' '}
          {simulation.parameters.suppliers.join('、')} · α {simulation.parameters.alpha} · 起点{' '}
          {simulation.parameters.default_origin_city}
        </p>
        {simulation.expired ? (
          <div className="notice notice--warn">参数或数据已变化，请重新模拟。</div>
        ) : null}
        {simulation.committed ? (
          <div className="notice notice--ok">方案已提交，可前往校验与导出。</div>
        ) : null}
      </header>

      <div className="cost-strip card">
        <span>
          最优 <strong>{cost.best}</strong>
        </span>
        <span>
          当前 <strong>{cost.current}</strong>
        </span>
        <span>
          最差 <strong>{cost.worst}</strong>
        </span>
        <span>
          差额 <strong>{cost.gap}</strong>
        </span>
        <span>
          覆盖 {cost.covered}/{cost.total} 票
        </span>
        <span>无方案 {cost.no_plan} 票</span>
        <span>红级 {cost.blocked} 票</span>
      </div>

      <div className="toolbar card">
        <button type="button" className="button" onClick={selectAll}>
          全选
        </button>
        <button type="button" className="button" onClick={invert}>
          反选
        </button>
        <button type="button" className="button" onClick={selectAnomalies}>
          仅选异常
        </button>
        <button type="button" className="button" onClick={() => setSelectedIds([])}>
          清空
        </button>
        <span className="toolbar__divider" />
        <label className="field field--inline">
          <span className="field__label">批量箱数</span>
          <input
            className="input input--number"
            type="number"
            min={1}
            value={batchCount}
            onChange={(event) => setBatchCount(event.target.value)}
          />
        </label>
        <button
          type="button"
          className="button"
          disabled={busy}
          onClick={() => void runBatch('apply')}
        >
          应用到选中
        </button>
        <button
          type="button"
          className="button button--primary"
          disabled={busy}
          onClick={() => void runBatch('save')}
        >
          批量保存
        </button>
        <span className="toolbar__spacer" />
        <button type="button" className="button" onClick={() => navigate('/validation-export')}>
          校验与导出
        </button>
      </div>

      <div className="table-scroll card">
        <table className="result-table">
          <thead>
            <tr>
              <th>选择</th>
              <th>供应商</th>
              <th>申请人</th>
              <th>订单号</th>
              <th>温区</th>
              <th>箱型</th>
              <th>箱数</th>
              <th>单价</th>
              <th>金额</th>
              <th>状态</th>
              <th>容量来源</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {simulation.orders.map((order, orderIndex) => {
              const proposal = order.proposals.find(
                (item) => item.supplier_id === order.selected_supplier_id,
              );
              const segments = proposal?.segments ?? [];
              const rows = segments.length > 0 ? segments : [null];
              const pending = store.pendingOrders.includes(order.order_id);
              const applicant = applicantByOrder.get(order.order_id) ?? '—';
              return rows.map((segment, index) => (
                <tr
                  key={`${order.order_id}-${index}`}
                  id={index === 0 ? `order-block-${orderIndex}` : undefined}
                  className={pending ? 'row--pending' : undefined}
                >
                  {index === 0 ? (
                    <td rowSpan={rows.length} className="cell--center">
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
                    <td rowSpan={rows.length}>
                      <select
                        className="input"
                        value={order.selected_supplier_id ?? ''}
                        onChange={(event) => void switchSupplier(order, event.target.value)}
                      >
                        {order.proposals.map((item) => (
                          <option key={item.supplier_id} value={item.supplier_id}>
                            {item.supplier_name || item.supplier_id}
                          </option>
                        ))}
                      </select>
                    </td>
                  ) : null}
                  {index === 0 ? <td rowSpan={rows.length}>{applicant}</td> : null}
                  {index === 0 ? (
                    <td rowSpan={rows.length} className="mono">
                      {order.order_id}
                      {pending ? <div className="tag tag--warn">待保存</div> : null}
                    </td>
                  ) : null}
                  <td>{segment?.zone_label || segment?.zone_id || '—'}</td>
                  <td>{segment?.box_id || '—'}</td>
                  <td className="num">{segment?.box_count ?? '—'}</td>
                  <td className="num">{segment?.unit_price ?? '—'}</td>
                  <td className="num">{segment?.amount ?? '—'}</td>
                  {index === 0 ? (
                    <td rowSpan={rows.length}>
                      <StatusBadge kind={order.status.kind}>{order.status.text}</StatusBadge>
                    </td>
                  ) : null}
                  <td>{segment?.capacity_source || segment?.note || '—'}</td>
                  {index === 0 ? (
                    <td rowSpan={rows.length}>
                      <button type="button" className="button" onClick={() => setAdjusting(order)}>
                        调整
                      </button>
                    </td>
                  ) : null}
                </tr>
              ));
            })}
          </tbody>
        </table>
      </div>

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
