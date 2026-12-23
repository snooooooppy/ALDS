import { enqueueCalculation, jobsKey, waitForCalculation } from '@/services/calculations';
import { usePrivateDraft } from '@/services/usePrivateDraft';
import { account, selection } from '@/services/httpClient';
import { adoptLegacyKey, storageKey } from '@alds/workbench/storage';
import {
  ArrowRightOutlined,
  ControlOutlined,
  DeleteOutlined,
  EnvironmentOutlined,
  ExclamationCircleOutlined,
  FileExcelOutlined,
  FileTextOutlined,
  ProfileOutlined,
  SaveOutlined,
  SlidersOutlined,
  TruckOutlined,
} from '@ant-design/icons';
import { WorkflowPage } from './WorkflowPage';
import { DimensionDialog } from '@/modules/orders/DimensionDialog';
import { ReviewNotice } from '@/modules/orders/ReviewNotice';
import { useOrderReview } from '@/modules/orders/useOrderReview';
import { useState, useEffect, useMemo, useRef, lazy, Suspense } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { create } from 'zustand';
import type { ReviewHandle, Filters } from '@/modules/orders/ReviewGrid';
import { OrderFinder } from '@/modules/orders/OrderFinder';
import { defaultHidden, firstError, projectDraft, type Key } from '@/modules/orders/review';
import { orderKey } from '@/config/orderColumns';
import { ColumnSettingsDialog } from '@/modules/orders/ColumnSettingsDialog';
import { warehouse } from '@/config/warehouse';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import {
  getOrders,
  getDatasets,
  getPreferences,
  savePreferences,
  saveOrders,
  createSimulation,
  exportReview,
  type OrderListResponse,
  type DatasetStatusResponse,
} from '@/services/api';
import {
  EmptyState,
  LoadingState,
  ErrorState,
  PackingLoader,
} from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';

const ReviewGrid = lazy(async () => ({
  default: (await import('@/modules/orders/ReviewGrid')).ReviewGrid,
}));

const showAllKey = storageKey('clinical', 'show-all' + (account.id ? '.' + account.id : ''));

// Keep the draft across route changes, without writing order data to browser storage.
type DraftState = ReturnType<typeof projectDraft> & { key: string; dirty: boolean };
const useDraft = create<DraftState>(() => ({
  key: '',
  ...projectDraft([]),
  dirty: false,
}));
export function SimulationSettingsPage() {
  const client = useQueryClient();
  const activeRun = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      activeRun.current?.abort();
    },
    [],
  );
  const [phase, setPhase] = useState('');
  const store = useWorkbenchStore(),
    navigate = useNavigate(),
    { showToast } = useToast();
  const [data, setData] = useState<DatasetStatusResponse>();
  const [source, setSource] = useState<OrderListResponse>();
  const [suppliers, setSuppliers] = useState<string[]>([]);
  const [hidden, setHidden] = useState<string[]>(defaultHidden);
  const [undo, setUndo] = useState<DraftState>();
  const grid = useRef<ReviewHandle>(null);
  const [columns, setColumns] = useState(false);
  const [sizes, setSizes] = useState(false);
  const [action, setAction] = useState<'refresh' | 'save' | 'download' | 'simulate' | 'columns'>();
  const busy = !!action;
  const [error, setError] = useState('');
  const [attempt, retry] = useState(0);
  const draft = useDraft();
  const { rows, lines, dirty } = draft;
  const payload = useMemo(() => (dirty ? { rows } : null), [dirty, rows]);
  const sync = usePrivateDraft(
    'orders',
    account.id && selection.batch && source && !data?.sample_mode ? String(source.revision) : '',
    payload,
    (restored) => useDraft.setState({ ...projectDraft(restored.rows), dirty: true }),
  );
  const ticketCount = useMemo(() => new Set(lines.map(orderKey)).size, [lines]);
  const [filters, setFilters] = useState<Filters>({});
  const review = useOrderReview(
    rows,
    lines,
    store.origin,
    suppliers,
    !!data && !data.missing.length && !!suppliers.length && !!rows.length,
    !!phase,
  );
  // A new draft or validation result provides a fresh list, even when the issue count is unchanged.
  const [dismissedIssues, setDismissedIssues] = useState<typeof review.issues>();
  const reviewHidden = dismissedIssues === review.issues;
  function reload() {
    setError('');
    setAction('refresh');
    retry((n) => n + 1);
  }
  async function downloadReview() {
    setAction('download');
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
      setAction(undefined);
    }
  }
  function jump(index: number, key: Key) {
    setFilters({});
    if (hidden.includes(key)) setHidden(hidden.filter((k) => k !== key));
    grid.current?.focusCell(index, key);
  }

  useEffect(() => {
    let active = true;
    void Promise.all([getDatasets(), getOrders(), getPreferences()])
      .then(([dataset, orders, prefs]) => {
        if (!active) return;
        if (account.id && dataset.order_summary.revision !== orders.revision)
          throw new Error('订单在载入期间已更新，请重新加载');
        useWorkbenchStore.setState({ sample: dataset.sample_mode });
        const key = dataset.workspace_id + ':' + orders.revision;
        if (key !== useDraft.getState().key)
          useDraft.setState({
            key,
            ...projectDraft(orders.rows.map((r) => ({ ...r, qty: String(r.qty) }))),
            dirty: false,
          });
        const ids = dataset.suppliers;
        const remembered = ids.filter((id) => useWorkbenchStore.getState().suppliers.includes(id));
        setSuppliers(remembered.length ? remembered : ids);
        const saved = prefs.preferences.hidden_order_columns;
        if (
          saved?.length ||
          localStorage.getItem(
            account.id ? showAllKey : adoptLegacyKey(localStorage, showAllKey, 'alds-show-all'),
          ) === '1'
        )
          setHidden(saved ?? []);
        setData(dataset);
        setSource(orders);
        setError('');
      })
      .catch((e) => {
        if (active) setError(String(e));
      })
      .finally(() => {
        if (active) setAction(undefined);
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  if (!source || !data || !rows.length)
    return (
      <WorkflowPage step="review">
        {!source || !data ? (
          error ? (
            <ErrorState message={error} onRetry={reload} />
          ) : (
            <LoadingState label="正在读取订单和发运配置…" />
          )
        ) : (
          <div className="dispatch-panel workflow-empty">
            <EmptyState title="尚未导入订单。" />
            <Link className="workflow-button primary" to="/data-preparation">
              返回发运配置首页导入文件 →
            </Link>
          </div>
        )}
      </WorkflowPage>
    );
  const items = source.dimension_items ?? [];
  const temporaryCount = items.filter((item) => item.temporary).length;
  const needsSizes =
    (!dirty && items.some((item) => !item.temporary)) ||
    review.issues.some((i) => i.master === 'pv');
  const accept = (saved: OrderListResponse) => {
    setSource(saved);
    setUndo(undefined);
    const projection = projectDraft(
      saved.rows.map((r) => ({ ...r, qty: String(r.qty) })),
      draft,
    );
    useDraft.setState({
      key: data.workspace_id + ':' + saved.revision,
      ...projection,
      dirty: false,
    });
    // Reapplying identical temporary dimensions keeps the previous run valid.
    if (saved.revision !== source.revision) useWorkbenchStore.setState({ simulationId: null });
    // Publishing the first product can unblock both draft review and simulation.
    if (data.missing.includes('pv') && saved.product_version !== source.product_version) reload();
    return projection.lines;
  };
  const save = async (run: boolean, openSizes = false, checkLines = lines) => {
    if (activeRun.current) return;
    const problem = firstError(rows);
    if (problem) {
      setError(problem.message);
      jump(problem.index, problem.key);
      return;
    }
    const controller = new AbortController();
    activeRun.current = controller;
    const { signal } = controller;
    setAction(run ? 'simulate' : 'save');
    setError('');
    try {
      if (dirty) {
        setPhase('正在保存订单…');
        await sync.flush();
        const saved = await saveOrders(
          rows.map((r) => ({ ...r, qty: Number(r.qty) })),
          source.revision,
        );
        await sync.clear(String(saved.revision));
        checkLines = accept(saved);
        if (openSizes) {
          if (saved.dimension_items?.length) setSizes(true);
          else showToast('当前订单无需补录尺寸', 'success');
          return;
        }
      }
      if (!run) {
        showToast('订单已保存', 'success');
        return;
      }
      setPhase('正在校验订单…');
      const issues = await review.checkNow(checkLines);
      if (signal.aborted) return;
      if (
        issues.length &&
        !window.confirm(
          '还有 ' + issues.length + ' 项订单或主数据问题，受影响的整票将暂缓。继续测算？',
        )
      ) {
        const first = issues[0];
        jump(first.row - 1, first.field);
        return;
      }
      if (account.id && !data.sample_mode) {
        if (signal.aborted) return;
        setPhase('正在提交测算…');
        const submitted = await enqueueCalculation({
          default_origin_city: store.origin,
          suppliers,
        });
        void client.invalidateQueries({ queryKey: jobsKey });
        const job = await waitForCalculation(submitted, ticketCount, setPhase, signal);
        if (!job || signal.aborted) return;
        void client.invalidateQueries({ queryKey: jobsKey });
        if (job.status !== 'succeeded')
          throw new Error(
            job.message ||
              (job.status === 'cancelled' ? '测算已取消' : '测算未完成，请查看历史记录'),
          );
        if (job.batch !== selection.batch)
          throw new Error('输入已更新，请在历史记录中查看本次结果');
        store.setSimulation(job.id, suppliers, store.origin);
        await navigate('/simulation-results');
        return;
      }
      setPhase('正在装箱与比价 · ' + ticketCount + ' 票');
      const notice = window.setTimeout(() => setPhase('深度分析…'), 3000);
      const result = await createSimulation({
        default_origin_city: store.origin,
        suppliers,
      }).finally(() => window.clearTimeout(notice));
      if (signal.aborted) return;
      client.setQueryData(['new-simulation', result.simulation_id], result);
      store.setSimulation(result.simulation_id, suppliers, store.origin);
      await navigate('/simulation-results');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      activeRun.current = null;
      setAction((current) => (current === 'refresh' ? current : undefined));
      setPhase('');
    }
  };
  const blocked = !suppliers.length || data.missing.length > 0;
  return (
    <WorkflowPage
      step="review"
      meta={
        <>
          <span>
            {source.filename?.toLowerCase().endsWith('.csv') ? (
              <FileTextOutlined aria-hidden />
            ) : (
              <FileExcelOutlined aria-hidden />
            )}
            <b className="workflow-filename" title={source.filename ?? undefined}>
              {source.filename || (data.sample_mode ? '示例发运订单.xlsx' : '当次发运订单')}
            </b>
          </span>
          <span>
            <EnvironmentOutlined aria-hidden />
            始发地：{warehouse(store.origin)}
          </span>
          <span>
            <TruckOutlined aria-hidden />
            参选供应商：{suppliers.join('、') || '未配置'}
          </span>
        </>
      }
      summary={
        <Link className="workflow-button change-dispatch" to="/data-preparation">
          ← 修改始发地/供应商
        </Link>
      }
      footer={
        <>
          {error ? (
            <span role="alert">{error}</span>
          ) : blocked ? (
            <Link to="/master-data">请补齐报价与必需主数据</Link>
          ) : (
            <div className="workflow-counts">
              <span>
                <ProfileOutlined aria-hidden />共 <b>{ticketCount}</b> 票
              </span>
              <span className="calculation-note">
                <SlidersOutlined aria-hidden />
                按已保存的全局设置测算
              </span>
            </div>
          )}
          <button
            className="workflow-button primary order-action"
            disabled={busy || blocked}
            aria-busy={action === 'simulate'}
            onClick={() => void save(true)}
          >
            {action === 'simulate' ? (
              <PackingLoader label={phase} />
            ) : (
              <>
                开始执行测算
                <ArrowRightOutlined aria-hidden />
              </>
            )}
          </button>
        </>
      }
    >
      {sync.panel}
      {source.warnings?.map((w, i) => (
        <div className="notice notice--warn" key={i}>
          {w}
        </div>
      ))}
      <section className="dispatch-panel portal-sheet">
        <div className="sheet-title">
          <h2>当次发运订单明细</h2>
          <small>
            共 {rows.length} 条商品行 ·{' '}
            {action === 'refresh' ? (
              <PackingLoader label="正在更新订单和主数据…" />
            ) : (
              <>按方案编号、中心编号及收货中心 SAP 编号分为 {ticketCount} 票</>
            )}
          </small>
          {reviewHidden && (
            <button
              type="button"
              className="workflow-button notice-reopen"
              autoFocus
              onClick={() => setDismissedIssues(undefined)}
            >
              <ExclamationCircleOutlined aria-hidden />
              查看核对提示
            </button>
          )}
          {Object.keys(filters).length > 0 && (
            <button className="workflow-button subtle" onClick={() => setFilters({})}>
              <DeleteOutlined aria-hidden />
              清除列筛选
            </button>
          )}
          <button className="workflow-button" disabled={busy} onClick={() => setColumns(true)}>
            <ControlOutlined aria-hidden />
            列设置
          </button>
          <button
            className="workflow-button accent order-action"
            disabled={busy}
            aria-busy={action === 'save'}
            onClick={() => void save(false)}
          >
            {action === 'save' ? (
              <PackingLoader label={phase} />
            ) : (
              <>
                <SaveOutlined aria-hidden />
                保存订单{dirty ? ' *' : ''}
              </>
            )}
          </button>
        </div>
        <Suspense fallback={<LoadingState label="正在加载订单表格…" />}>
          <div className="review-toolbar">
            <OrderFinder
              errors={review.issues}
              rows={rows}
              original={source.rows}
              busy={busy}
              undo={
                undo
                  ? () => {
                      if (!undo.dirty) void sync.clear();
                      useDraft.setState(undo);
                      setUndo(undefined);
                      setError('');
                    }
                  : undefined
              }
              jump={jump}
            />
            <ReviewNotice
              {...review}
              hidden={reviewHidden}
              onClose={() => setDismissedIssues(review.issues)}
              dimensionLabel={
                needsSizes || temporaryCount || items.length
                  ? (needsSizes ? '补录尺寸' : '临时尺寸') +
                    (temporaryCount ? ' · 已补 ' + temporaryCount + ' 个物料' : '')
                  : undefined
              }
              onDimensions={() => {
                if (dirty) {
                  if (
                    window.confirm(
                      '需先保存当前订单修改，再按最新物料编码和包装单位补录尺寸。保存并继续？',
                    )
                  )
                    void save(false, true);
                } else if (items.length) setSizes(true);
                else reload();
              }}
              download={review.hasReviewIssues ? downloadReview : undefined}
              downloading={action === 'download'}
              rows={rows}
              jump={jump}
              busy={busy || sizes || columns}
              missing={[
                ...data.missing.map(
                  (kind) => data.datasets.find((d) => d.kind === kind)?.label ?? kind,
                ),
                ...(!suppliers.length && !data.missing.includes('quotes') ? ['供应商报价'] : []),
              ]}
            />
          </div>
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
              if (pasted) sync.paste({ rows: next });
              setUndo(pasted ? draft : undefined);
              if (error) setError('');
              useDraft.setState({ ...projectDraft(next, draft), dirty: true });
            }}
          />
        </Suspense>
      </section>
      {sizes && items.length > 0 && (
        <DimensionDialog
          source={source}
          hasSimulation={!!store.simulationId}
          workspace={data.workspace_id}
          zones={data.temperatures}
          onClose={() => setSizes(false)}
          onSaved={(saved, message, run) => {
            setSizes(false);
            setError('');
            const savedLines = accept(saved);
            showToast(message, 'success');
            if (run) void save(true, false, savedLines);
            else review.retry();
          }}
        />
      )}
      {columns && (
        <ColumnSettingsDialog
          hidden={hidden}
          saving={action === 'columns'}
          onClose={() => setColumns(false)}
          onSave={(next) => {
            setAction('columns');
            void savePreferences(next)
              .then(() => {
                localStorage.setItem(showAllKey, next.length ? '0' : '1');
                setFilters({});
                setHidden(next);
                setColumns(false);
              })
              .catch((e) => showToast(String(e), 'error'))
              .finally(() => setAction(undefined));
          }}
        />
      )}
    </WorkflowPage>
  );
}
