import { ReviewNotice } from '@/modules/orders/ReviewNotice';
import { useOrderReview } from '@/modules/orders/useOrderReview';
import { useState, useEffect, useRef, lazy, Suspense } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { create } from 'zustand';
import type { ReviewHandle, Filters } from '@/modules/orders/ReviewGrid';
import { OrderFinder } from '@/modules/orders/OrderFinder';
import { defaultHidden, firstError, type Draft, type Key } from '@/modules/orders/review';
import { ColumnSettingsDialog } from '@/modules/orders/ColumnSettingsDialog';
import { warehouse } from '@/config/warehouse';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import {
  getOrders,
  getDatasets,
  getPreferences,
  savePreferences,
  saveOrders,
  getSuppliers,
  createSimulation,
  exportReview,
  reviewOrders,
  type OrderListResponse,
  type DatasetStatusResponse,
} from '@/services/api';
import { LoadingState, ErrorState } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';

const ReviewGrid = lazy(async () => ({
  default: (await import('@/modules/orders/ReviewGrid')).ReviewGrid,
}));

// Keep the draft across route changes, without writing order data to browser storage.
const useDraft = create<{ key: string; rows: Draft[]; dirty: boolean }>(() => ({
  key: '',
  rows: [],
  dirty: false,
}));
export function SimulationSettingsPage() {
  const client = useQueryClient();
  const [phase, setPhase] = useState('');
  const store = useWorkbenchStore(),
    navigate = useNavigate(),
    { showToast } = useToast();
  const [data, setData] = useState<DatasetStatusResponse>();
  const [source, setSource] = useState<OrderListResponse>();
  const [suppliers, setSuppliers] = useState<string[]>([]);
  const [hidden, setHidden] = useState<string[]>(defaultHidden);
  const [undo, setUndo] = useState<{ rows: Draft[]; dirty: boolean }>();
  const grid = useRef<ReviewHandle>(null);
  const [columns, setColumns] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [attempt, retry] = useState(0);
  const { rows, dirty } = useDraft();
  const [filters, setFilters] = useState<Filters>({});
  const review = useOrderReview(
    rows,
    store.origin,
    suppliers,
    !!data && !data.missing.length && !!suppliers.length && !!rows.length,
  );
  async function downloadReview() {
    setBusy(true);
    try {
      const file = await exportReview(review.lines, store.origin, suppliers);
      const link = document.createElement('a');
      link.href = URL.createObjectURL(file);
      link.download = (data?.sample_mode ? '示例-' : '') + '待维护清单.xlsx';
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (e) {
      showToast(e instanceof Error ? e.message : String(e), 'error');
    } finally {
      setBusy(false);
    }
  }
  function jump(index: number, key: Key) {
    setFilters({});
    if (hidden.includes(key)) setHidden(hidden.filter((k) => k !== key));
    grid.current?.focusCell(index, key);
  }

  useEffect(() => {
    let active = true;
    void Promise.all([getDatasets(), getOrders(), getSuppliers(), getPreferences()])
      .then(([dataset, orders, ids, prefs]) => {
        if (!active) return;
        useWorkbenchStore.setState({ sample: dataset.sample_mode });
        const key = dataset.workspace_id + ':' + orders.revision;
        if (key !== useDraft.getState().key)
          useDraft.setState({
            key,
            rows: orders.rows.map((r) => ({ ...r, qty: String(r.qty) })),
            dirty: false,
          });
        const remembered = ids.filter((id) => useWorkbenchStore.getState().suppliers.includes(id));
        setSuppliers(remembered.length ? remembered : ids);
        const saved = prefs.preferences.hidden_order_columns;
        if (saved?.length || localStorage.getItem('alds-show-all') === '1') setHidden(saved ?? []);
        setData(dataset);
        setSource(orders);
        setError('');
      })
      .catch((e) => {
        if (active) setError(String(e));
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  if (!source || !data)
    return error ? (
      <ErrorState message={error} onRetry={() => retry(attempt + 1)} />
    ) : (
      <LoadingState />
    );
  if (!rows.length)
    return (
      <section className="dispatch-panel">
        <h1>订单明细核对</h1>
        <p>
          尚未导入订单。<Link to="/data-preparation">返回发运配置首页导入文件 →</Link>
        </p>
      </section>
    );
  const save = async (run: boolean) => {
    const problem = firstError(rows);
    if (problem) {
      setError(problem.message);
      jump(problem.index, problem.key);
      return;
    }
    setBusy(true);
    setError('');
    try {
      if (dirty) {
        setPhase('正在保存订单…');
        const saved = await saveOrders(
          rows.map((r) => ({ ...r, qty: Number(r.qty) })),
          source.revision,
        );
        setSource(saved);
        setUndo(undefined);
        useDraft.setState({
          key: data.workspace_id + ':' + saved.revision,
          rows: saved.rows.map((r) => ({ ...r, qty: String(r.qty) })),
          dirty: false,
        });
        useWorkbenchStore.setState({ simulationId: null });
      }
      if (!run) {
        showToast('订单已保存', 'success');
        return;
      }
      setPhase('正在校验订单…');
      const issues = await reviewOrders(review.lines, store.origin, suppliers);
      if (
        issues.length &&
        !window.confirm(
          '还有 ' + issues.length + ' 项主数据问题，部分订单可能无法参与测算。继续测算？',
        )
      ) {
        const first = issues[0];
        jump(first.row - 1, first.field);
        return;
      }
      setPhase('正在装箱与比价 · ' + ticketCount + ' 票');
      const result = await createSimulation({
        default_origin_city: store.origin,
        suppliers,
      });
      client.setQueryData(['new-simulation', result.simulation_id], result);
      store.setSimulation(result.simulation_id, suppliers, store.origin);
      navigate('/simulation-results');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
      setPhase('');
    }
  };
  const ticketCount = new Set(
    rows.map((r) => [r.plan_id, r.center_id, r.center_sap].map((k) => k.trim()).join('|')),
  ).size;
  const blocked = !suppliers.length || data.missing.length > 0;
  return (
    <section className="portal-page">
      <div className="dispatch-panel portal-line file-info">
        <strong>{source.filename?.toLowerCase().endsWith('.csv') ? 'CSV' : 'XLS'}</strong>
        <div>
          <b>{source.filename || (data.sample_mode ? '示例发运订单.xlsx' : '当次发运订单')}</b>{' '}
          <span className="tag-ok">共 {rows.length} 条商品行</span>
          <p>
            始发地：<b>{warehouse(store.origin)}</b> · 参选供应商：
            <b>{suppliers.join('、') || '未配置'}</b>
          </p>
        </div>
        <Link className="portal-btn" to="/data-preparation">
          ← 修改始发地/供应商
        </Link>
      </div>
      {source.warnings?.map((w, i) => (
        <div className="notice notice--warn" key={i}>
          {w}
        </div>
      ))}
      <section className="dispatch-panel portal-sheet">
        <div className="portal-line sheet-title">
          <b>当次发运订单明细</b>
          <small>按方案编号、中心编号及收货中心 SAP 编号分为 {ticketCount} 票</small>
          {Object.keys(filters).length > 0 && (
            <button className="plain" onClick={() => setFilters({})}>
              清除列筛选
            </button>
          )}
          <button className="plain" onClick={() => setColumns(true)}>
            列设置
          </button>
          <button className="plain" disabled={busy} onClick={() => void save(false)}>
            保存订单{dirty ? ' *' : ''}
          </button>
        </div>
        <ReviewNotice
          {...review}
          download={review.hasReviewIssues ? downloadReview : undefined}
          rows={rows}
          jump={jump}
          busy={busy}
          missing={[
            ...data.missing.map(
              (kind) => data.datasets.find((d) => d.kind === kind)?.label ?? kind,
            ),
            ...(!suppliers.length && !data.missing.includes('quotes') ? ['供应商报价'] : []),
          ]}
        />
        <OrderFinder
          errors={review.issues}
          rows={rows}
          original={source.rows}
          busy={busy}
          undo={
            undo
              ? () => {
                  useDraft.setState(undo);
                  setUndo(undefined);
                  setError('');
                }
              : undefined
          }
          jump={jump}
        />
        <Suspense fallback={<LoadingState />}>
          <ReviewGrid
            ref={grid}
            filters={filters}
            setFilters={setFilters}
            cells={review.cells}
            rows={rows}
            original={source.rows}
            hidden={hidden}
            zones={data.temperatures}
            busy={busy}
            update={(next, pasted) => {
              setUndo(pasted ? { rows, dirty } : undefined);
              if (error) setError('');
              useDraft.setState({ rows: next, dirty: true });
            }}
          />
        </Suspense>
      </section>
      {columns && (
        <ColumnSettingsDialog
          hidden={hidden}
          onClose={() => setColumns(false)}
          onSave={(next) => {
            void savePreferences(next)
              .then(() => {
                localStorage.setItem('alds-show-all', next.length ? '0' : '1');
                setFilters({});
                setHidden(next);
                setColumns(false);
              })
              .catch((e) => showToast(String(e), 'error'));
          }}
        />
      )}
      <footer className="portal-footer">
        <div>
          {error ? (
            <span role="alert">{error}</span>
          ) : blocked ? (
            <Link to="/master-data">请补齐报价与必需主数据</Link>
          ) : (
            <span>共 {ticketCount} 票 · 按已保存的全局设置测算</span>
          )}
          <button
            className="portal-btn primary"
            disabled={busy || blocked}
            onClick={() => void save(true)}
          >
            {busy ? phase || '处理中…' : '开始执行测算 →'}
          </button>
        </div>
      </footer>
    </section>
  );
}
