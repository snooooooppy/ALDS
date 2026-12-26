import { useState, useEffect, useRef, useMemo, lazy, Suspense } from 'react';
import { Navigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import {
  ArrowRightOutlined,
  ControlOutlined,
  DeleteOutlined,
  EnvironmentOutlined,
  FileExcelOutlined,
  FileTextOutlined,
  LockOutlined,
  SaveOutlined,
  UndoOutlined,
  TruckOutlined,
} from '@ant-design/icons';
import { adoptLegacyKey, storageKey } from '@alds/workbench/storage';
import { WorkflowPage } from './WorkflowPage';
import { CalculationProgress } from '@/modules/orders/CalculationProgress';
import { calculationFailure, isRecoverable, useCalculation } from '@/modules/orders/useCalculation';
import { batchCalculation, enqueueCalculation, jobsKey } from '@/services/calculations';
import { account, selection } from '@/services/httpClient';
import { ApiError } from '@/services/apiError';
import { DimensionDialog } from '@/modules/orders/DimensionDialog';
import { DispatchSettings } from '@/modules/orders/DispatchSettings';
import { confirmReview } from '@/modules/orders/confirmReview';
import { ReviewNotice } from '@/modules/orders/ReviewNotice';
import { useOrderReview } from '@/modules/orders/useOrderReview';
import { describeReview, type Ticket } from '@/modules/orders/reviewIssues';
import type { ReviewHandle, Filters, Sort } from '@/modules/orders/ReviewGrid';
import { OrderFinder } from '@/modules/orders/OrderFinder';
import { changedKeys, defaultHidden, projectDraft, type Key } from '@/modules/orders/review';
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
import { LoadingState, ErrorState, PackingLoader } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';
import { useLeaveGuard } from '@/shared/hooks/useLeaveGuard';
import './order-review.css';

const ReviewGrid = lazy(async () => ({
  default: (await import('@/modules/orders/ReviewGrid')).ReviewGrid,
}));

const showAllKey = storageKey('clinical', 'show-all' + (account.id ? '.' + account.id : ''));
type DraftState = ReturnType<typeof projectDraft>;
function project(saved: OrderListResponse, previous?: DraftState): DraftState {
  return projectDraft(
    saved.rows.map((r) => ({ ...r, qty: String(r.qty) })),
    previous,
  );
}
type Category = { status: Ticket['status']; visible: Set<number> };
function choose(status: Ticket['status'], tickets: Ticket[]): Category {
  return {
    status,
    visible: new Set(
      tickets.flatMap((ticket, index) =>
        ticket.status === status || (status === 'ready' && ticket.status === 'warning')
          ? [index]
          : [],
      ),
    ),
  };
}
type ReturnState = {
  batch: string;
  workspace: string;
  filename: string;
  filters: Filters;
  sort?: Sort;
  category?: Category;
  index: number;
  key: Key;
};
let returning: ReturnState | undefined;
function matchesFilters(row: DraftState['rows'][number], filters: Filters) {
  return (Object.keys(filters) as Key[]).every((key) =>
    filters[key]?.includes((row[key] ?? '').trim()),
  );
}

export function SimulationSettingsPage() {
  const client = useQueryClient();
  const activeRun = useRef<AbortController | null>(null);
  const calculation = useCalculation();
  const { error, setError, observe } = calculation;
  const { showToast } = useToast();
  const [data, setData] = useState<DatasetStatusResponse>();
  const [source, setSource] = useState<OrderListResponse>();
  const [suppliers, setSuppliers] = useState<string[]>([]);
  const [origin, setOrigin] = useState('苏州');
  const [hidden, setHidden] = useState<string[]>(defaultHidden);
  const [undo, setUndo] = useState<{ previous: DraftState; pasted: boolean }>();
  const grid = useRef<ReviewHandle>(null);
  const [columns, setColumns] = useState(false);
  const [settings, setSettings] = useState(false);
  const [sizes, setSizes] = useState<string>();
  const [action, setAction] = useState<'refresh' | 'save' | 'simulate' | 'columns'>();
  const [downloading, setDownloading] = useState(false);
  const [phase, setPhase] = useState('');
  const [stage, setStage] = useState(0);
  const [plans, setPlans] = useState<string[]>([]);
  const [attempt, retry] = useState(0);
  const [draft, setDraft] = useState<DraftState>(() => projectDraft([]));
  const [savedDispatch, setSavedDispatch] = useState({ origin: '苏州', suppliers: [] as string[] });
  const { rows, lines } = draft;
  const dirty = useMemo(
    () =>
      !!source &&
      (origin !== savedDispatch.origin ||
        suppliers.length !== savedDispatch.suppliers.length ||
        suppliers.some((id) => !savedDispatch.suppliers.includes(id)) ||
        rows.some((row, index) => changedKeys(row, source.rows[index]).length > 0)),
    [rows, source, origin, suppliers, savedDispatch],
  );
  const [sort, setSort] = useState<Sort>();
  const [filters, setFilters] = useState<Filters>({});
  const [category, setCategory] = useState<Category>();
  const [restore, setRestore] = useState<Pick<ReturnState, 'index' | 'key' | 'category'>>();
  const dimensionOrigin = useRef<number | undefined>(undefined);
  function closeDimensions() {
    setSizes(undefined);
    const index = dimensionOrigin.current;
    dimensionOrigin.current = undefined;
    if (index == null || !rows[index]) return;
    if (!matchesFilters(rows[index], filters)) setFilters({});
    setHidden((keys) => keys.filter((key) => key !== 'drug_sap'));
    setRestore({ index, key: 'drug_sap', category });
  }
  const busy = !!action || calculation.active;
  const expiredSuppliers = suppliers.filter((s) => !data?.suppliers.includes(s));
  const badConfig = !suppliers.length || !!expiredSuppliers.length;
  const ready = !!data && !data.missing.length && !badConfig && !!rows.length;
  const review = useOrderReview(
    rows,
    lines,
    origin,
    suppliers,
    ready,
    busy || sizes !== undefined,
    source,
  );

  useEffect(() => {
    if (!category || dirty || !ready || review.checking || review.failure || busy) return;
    const next = choose(category.status, review.byRow);
    const previous = category.visible;
    if (restore?.category === category && !next.visible.has(restore.index)) {
      // A corrected ticket no longer belongs to the selected problem group.
      setCategory(undefined);
      setRestore({ ...restore, category: undefined });
      showToast('原单已不在该问题分类中，已解除分类筛选并定位原行');
      return;
    }
    if (previous.size === next.visible.size && [...previous].every((i) => next.visible.has(i)))
      return;
    setCategory(next);
    if ([...previous].some((i) => !next.visible.has(i))) showToast('复核后部分订单已移出当前筛选');
  }, [
    category,
    restore,
    dirty,
    ready,
    review.checking,
    review.failure,
    review.byRow,
    busy,
    showToast,
  ]);
  function reload() {
    setError('');
    setAction('refresh');
    retry((n) => n + 1);
  }
  function clearFilters() {
    setFilters({});
    setCategory(undefined);
  }
  function jump(index: number, key: Key) {
    if (category && !category.visible.has(index)) setCategory(undefined);
    if (!matchesFilters(rows[index], filters)) setFilters({});
    if (hidden.includes(key)) setHidden(hidden.filter((k) => k !== key));
    grid.current?.focusCell(index, key);
  }
  async function downloadReview() {
    setDownloading(true);
    try {
      const file = await exportReview(review.lines, origin, suppliers);
      const link = document.createElement('a');
      link.href = URL.createObjectURL(file);
      link.download = (data?.sample_mode ? '示例-' : '') + '待维护清单.xlsx';
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (e) {
      showToast(e instanceof Error ? e.message : String(e), 'error');
    } finally {
      setDownloading(false);
    }
  }
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    void Promise.all([getDatasets(), getOrders(), getPreferences()])
      .then(async ([dataset, orders, prefs]) => {
        if (signal.aborted) return;
        if (account.id && dataset.order_summary.revision !== orders.revision)
          throw new Error('订单在载入期间已更新，请重新加载');
        const job =
          account.id && !dataset.sample_mode && selection.batch
            ? await batchCalculation(selection.batch, signal)
            : undefined;
        if (signal.aborted) return;
        if (job && isRecoverable(job)) observe(job);
        else setError(job ? calculationFailure(job) : '');
        useWorkbenchStore.setState({ sample: dataset.sample_mode });
        setDraft(project(orders));
        setUndo(undefined);
        const store = useWorkbenchStore.getState();
        const useLocal = dataset.sample_mode || !account.id;
        const configured = orders.suppliers?.length
          ? orders.suppliers
          : useLocal
            ? store.suppliers
            : [];
        const selected = configured.length ? configured : dataset.suppliers;
        const city = useLocal && !orders.suppliers?.length ? store.origin : orders.origin || '苏州';
        setSuppliers(selected);
        setOrigin(city);
        setSavedDispatch({ origin: city, suppliers: selected });
        const saved = prefs.preferences.hidden_order_columns;
        let nextHidden =
          saved?.length ||
          localStorage.getItem(
            account.id ? showAllKey : adoptLegacyKey(localStorage, showAllKey, 'alds-show-all'),
          ) === '1'
            ? (saved ?? [])
            : defaultHidden;
        if (
          returning?.workspace === dataset.workspace_id &&
          returning?.batch === selection.batch &&
          returning.filename === orders.filename
        ) {
          const original = orders.rows[returning.index];
          if (
            original &&
            matchesFilters({ ...original, qty: String(original.qty) }, returning.filters)
          )
            setFilters(returning.filters);
          setSort(returning.sort);
          setCategory(returning.category);
          setRestore(returning);
          nextHidden = nextHidden.filter((key) => key !== returning?.key);
          returning = undefined;
        }
        setHidden(nextHidden);
        setData(dataset);
        setSource(orders);
      })
      .catch((e) => {
        if (!signal.aborted) setError(String(e));
      })
      .finally(() => {
        if (!signal.aborted) setAction(undefined);
      });
    return () => {
      controller.abort();
      activeRun.current?.abort();
    };
  }, [attempt, observe, setError]);

  function undoEdit() {
    if (!undo || busy) return;
    setDraft(undo.previous);
    setUndo(undefined);
    setError('');
  }
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (
        e.isComposing ||
        e.defaultPrevented ||
        e.shiftKey ||
        !(e.ctrlKey || e.metaKey) ||
        e.key.toLowerCase() !== 'z' ||
        !undo ||
        !dirty ||
        busy ||
        columns ||
        sizes !== undefined ||
        settings
      )
        return;
      e.preventDefault();
      undoEdit();
    }
    document.addEventListener('keydown', shortcut, true);
    return () => document.removeEventListener('keydown', shortcut, true);
  });

  function accept(saved: OrderListResponse) {
    setSource(saved);
    setSavedDispatch({ origin, suppliers });
    setUndo(undefined);
    const next = project(saved, draft);
    setDraft(next);
    if (saved.revision !== source?.revision) useWorkbenchStore.setState({ simulationId: null });
    if (data?.missing.includes('pv') && saved.product_version !== source?.product_version) reload();
    return next;
  }

  async function save(run = false, dimension?: string) {
    if (activeRun.current || busy || !source || !data || settings || columns || sizes !== undefined)
      return false;
    if (run) {
      const problem = review.issues.find((i) => i.severity === 'invalid');
      if (problem) {
        setError(
          '第 ' +
            (source.source_rows?.[problem.index] ?? problem.index + 1) +
            ' 行' +
            problem.message,
        );
        jump(problem.index, problem.key);
        return false;
      }
      if (!ready || review.checking || review.failure || !review.eligible.length) return false;
    }
    const controller = new AbortController();
    activeRun.current = controller;
    const { signal } = controller;
    setStage(0);
    setPlans([]);
    setAction(run ? 'simulate' : 'save');
    setError('');
    try {
      let saved = source;
      let current = draft;
      if (dirty) {
        setPhase('正在保存订单…');
        if (account.id && !data.sample_mode) {
          const latest = await getDatasets();
          if (signal.aborted) return false;
          if (latest.order_summary.revision !== source.revision)
            throw new Error('订单或临时尺寸已变化，请重新加载并核对');
          if (latest.master_revision !== data.master_revision) {
            setData(latest);
            review.retry();
          }
        }
        saved = await saveOrders(rows, source.revision, origin, suppliers);
        if (signal.aborted) return false;
        current = accept(saved);
      }
      if (!run) {
        if (dimension !== undefined) {
          if (saved.dimension_items?.length) setSizes(dimension);
          else review.retry();
        } else {
          const moved =
            dirty &&
            Object.keys(filters).length > 0 &&
            current.rows.some((row, i) => {
              if (category && !category.visible.has(i)) return false;
              const old = source.rows[i];
              return (
                matchesFilters({ ...old, qty: String(old.qty) }, filters) &&
                !matchesFilters(row, filters)
              );
            });
          showToast(moved ? '订单已保存，已修改行移出当前筛选' : '订单已保存', 'success');
        }
        return true;
      }
      setPhase('正在核对订单和主数据…');
      const fresh = await getDatasets();
      if (signal.aborted) return false;
      setData(fresh);
      if (account.id && fresh.order_summary.revision !== saved.revision)
        throw new Error('订单或临时尺寸已变化，请重新加载并核对');
      if (suppliers.some((id) => !fresh.suppliers.includes(id)))
        throw new Error('原参选供应商已失效，请重新选择');
      const issues = await review.checkNow(current.lines);
      if (signal.aborted) return false;
      const next = describeReview(current.rows, issues, saved);
      if (next.invalid.length || !next.eligible.length) {
        setError(
          next.invalid.length ? '请先修正订单错误' : '暂无可测算订单，请补录或下载待维护清单',
        );
        return false;
      }
      setPhase('');
      if (!(await confirmReview(review.eligible, next)) || signal.aborted) return false;
      const eligible = next.eligible.map((t) => current.rows[t.rows[0]].plan_id);
      setPlans(eligible);
      const params = { default_origin_city: origin, suppliers };
      if (account.id && !fresh.sample_mode) {
        setStage(1);
        setPhase('正在提交测算…');
        try {
          const submitted = await enqueueCalculation(params);
          void client.invalidateQueries({ queryKey: jobsKey });
          if (!signal.aborted) observe(submitted);
        } catch (e) {
          if (signal.aborted) return false;
          if (e instanceof ApiError && e.status >= 400 && e.status < 500) {
            review.retry();
            throw e;
          }
          calculation.uncertain();
        }
      } else {
        setStage(2);
        setPhase('正在计算装箱方案与整票费用…');
        const result = await createSimulation(params);
        if (signal.aborted) return false;
        calculation.openResult(result);
      }
      return true;
    } catch (e) {
      if (!signal.aborted) setError(e instanceof Error ? e.message : String(e));
      return false;
    } finally {
      activeRun.current = null;
      setAction((current) => (current === 'refresh' ? current : undefined));
      setPhase('');
    }
  }
  useLeaveGuard(
    dirty,
    () => save(),
    () => {
      if (source) setDraft(project(source));
      setSuppliers(savedDispatch.suppliers);
      setOrigin(savedDispatch.origin);
    },
    dirty && busy,
  );
  if (!source || !data)
    return (
      <WorkflowPage step="review">
        {error ? (
          <ErrorState message={error} onRetry={reload} />
        ) : (
          <LoadingState label="正在读取订单和发运配置…" />
        )}
      </WorkflowPage>
    );
  if (!rows.length) return <Navigate replace to="/data-preparation" />;

  const items = source.dimension_items ?? [];
  const temporaryCount = items.filter((item) => item.temporary).length;
  const needsSizes =
    (!dirty && items.some((item) => !item.temporary)) ||
    review.issues.some((i) => i.master === 'pv');
  const canMaintain = account.maintain || data.sample_mode;
  const invalid = review.invalid.length > 0;
  const allDeferred =
    ready && !review.checking && !review.failure && !invalid && !review.eligible.length;
  const selectedJob = calculation.job;
  const showProgress = calculation.active || (action === 'simulate' && !!phase);
  return (
    <WorkflowPage
      step="review"
      meta={
        <>
          {source.number && <b>{source.number}</b>}
          <span>
            {source.filename?.toLowerCase().endsWith('.csv') ? (
              <FileTextOutlined aria-hidden />
            ) : (
              <FileExcelOutlined aria-hidden />
            )}
            <b className="workflow-filename" tabIndex={0} title={source.filename}>
              {source.filename || (data.sample_mode ? '示例发运订单.xlsx' : '当次发运订单')}
            </b>
            {source.sheet && <>· {source.sheet}</>}
          </span>
          <span>
            <EnvironmentOutlined aria-hidden />
            始发地：{warehouse(origin)}
          </span>
          <span>
            <TruckOutlined aria-hidden />
            参选供应商：{suppliers.join('、') || '未配置'}
          </span>
        </>
      }
      summary={
        <button
          className="workflow-button change-dispatch"
          disabled={busy}
          onClick={() => setSettings(true)}
        >
          修改始发地/供应商
        </button>
      }
      footer={
        <>
          <div className="review-lock">
            <span>
              <LockOutlined aria-hidden /> 首次测算成功后，订单和发运配置将锁定。
            </span>
            {error && <span role="alert">{error}</span>}
            {badConfig && (
              <span role="alert">
                {expiredSuppliers.length
                  ? '已失效的供应商 ' + expiredSuppliers.join('、') + '，请重新选择'
                  : '请至少选择一家有效供应商'}
              </span>
            )}
          </div>
          <button
            className="workflow-button primary order-action"
            disabled={
              busy || (!invalid && (!ready || review.checking || !!review.failure || allDeferred))
            }
            aria-busy={action === 'simulate'}
            onClick={() => void save(true)}
          >
            {action === 'simulate' || calculation.active ? (
              '测算中'
            ) : invalid ? (
              '定位错误'
            ) : allDeferred ? (
              '暂无可测算订单'
            ) : (
              <>
                {dirty ? '保存并开始测算' : '开始执行测算'}
                {ready &&
                  !review.checking &&
                  !review.failure &&
                  ' ' + review.eligible.length + ' 票'}
                <ArrowRightOutlined aria-hidden />
              </>
            )}
          </button>
        </>
      }
    >
      {showProgress && (
        <CalculationProgress
          supplierCount={selectedJob?.supplier_count ?? suppliers.length}
          rowCount={rows.length}
          stage={calculation.active ? calculation.stage : stage}
          phase={calculation.active ? calculation.phase : phase}
          ticketCount={review.total}
          plans={plans.length ? plans : review.eligible.map((t) => rows[t.rows[0]].plan_id)}
          number={source.number}
          filename={source.filename}
          included={selectedJob?.included_count ?? (plans.length || undefined)}
          deferred={selectedJob?.deferred_count}
          controls={calculation.controls}
          created={selectedJob?.created}
        />
      )}
      <section className="dispatch-panel portal-sheet">
        <div className="sheet-title">
          <h2>当次发运订单明细</h2>
          <small>
            共 {rows.length} 条商品行 ·{' '}
            {action === 'refresh' ? (
              <PackingLoader label="正在更新订单和主数据…" />
            ) : (
              <>按方案编号、中心编号及收货中心 SAP 编号分票</>
            )}
          </small>
          {(Object.keys(filters).length > 0 || category) && (
            <button className="workflow-button subtle" onClick={clearFilters}>
              <DeleteOutlined aria-hidden />
              清除筛选
            </button>
          )}
          {sort && (
            <button
              className="workflow-button subtle"
              onClick={() => setSort(undefined)}
              disabled={busy}
            >
              <UndoOutlined aria-hidden /> 恢复原单顺序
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
            onClick={() => void save()}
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
              undo={undo && dirty ? undoEdit : undefined}
              pasted={undo?.pasted}
              jump={jump}
            />
            <ReviewNotice
              review={review}
              sourceRows={source.source_rows}
              maintain={canMaintain}
              filter={category?.status}
              select={(status) => setCategory(status ? choose(status, review.byRow) : undefined)}
              dimensionLabel={
                needsSizes || temporaryCount || items.length
                  ? (dirty ? '保存订单并' : '') +
                    (needsSizes ? '补录尺寸' : dirty ? '查看临时尺寸' : '临时尺寸') +
                    (temporaryCount ? ' · 已补 ' + temporaryCount + ' 个物料' : '')
                  : undefined
              }
              onDimensions={(sap = '', index) => {
                dimensionOrigin.current = index;
                if (dirty) void save(false, sap);
                else if (items.length) setSizes(sap);
                else reload();
              }}
              download={review.hasReviewIssues ? downloadReview : undefined}
              downloading={downloading}
              dirty={dirty}
              badConfig={badConfig}
              rows={rows}
              jump={jump}
              onMaintenance={(index, key) => {
                returning = {
                  workspace: data.workspace_id,
                  batch: selection.batch,
                  filename: source.filename,
                  index,
                  key,
                  filters,
                  sort,
                  category,
                };
              }}
              busy={busy || sizes !== undefined || columns}
              missing={data.missing.map(
                (kind) => data.datasets.find((d) => d.kind === kind)?.label ?? kind,
              )}
            />
          </div>
          <ReviewGrid
            ref={grid}
            filters={filters}
            setFilters={setFilters}
            sort={sort}
            setSort={setSort}
            category={category?.visible}
            sourceRows={source.source_rows}
            restore={restore?.category && review.checking ? undefined : restore}
            statuses={review.byRow}
            cells={review.cells}
            rows={rows}
            original={source.rows}
            hidden={hidden}
            zones={data.temperatures}
            busy={busy}
            update={(next, pasted = false) => {
              setUndo({ previous: draft, pasted });
              if (error) setError('');
              setDraft(projectDraft(next, draft));
            }}
          />
        </Suspense>
      </section>
      {settings && (
        <DispatchSettings
          origin={origin}
          suppliers={suppliers}
          origins={data.origins ?? []}
          available={data.suppliers}
          onClose={() => setSettings(false)}
          onApply={(city, chosen) => {
            setSettings(false);
            setOrigin(city);
            setSuppliers(chosen);
            setUndo(undefined);
            setError('');
          }}
        />
      )}
      {sizes !== undefined && items.length > 0 && (
        <DimensionDialog
          key={sizes}
          initialSap={sizes}
          source={source}
          maintain={canMaintain}
          workspace={data.workspace_id}
          zones={data.temperatures}
          onClose={closeDimensions}
          onSaved={(saved, message, next) => {
            if (next) setSizes(next);
            else closeDimensions();
            setError('');
            accept(saved);
            showToast(message, 'success');
            review.retry();
          }}
        />
      )}
      {columns && (
        <ColumnSettingsDialog
          hidden={hidden}
          saving={action === 'columns'}
          onClose={() => setColumns(false)}
          onSave={(next, reset) => {
            setAction('columns');
            void savePreferences(next)
              .then(() => {
                localStorage.setItem(showAllKey, next.length ? '0' : '1');
                clearFilters();
                if (reset) grid.current?.resetWidths();
                setSort(undefined);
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
