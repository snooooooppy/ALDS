import { ask } from '@/shared/components/decision';
import { SelectionCell } from '@/shared/components/SelectionCell';
import { ResultTable } from '@/modules/simulation-results/ResultTable';
import { ShipmentFilter, type ShipmentScope } from '@/modules/simulation-results/ShipmentFilter';
import { ResizeHeader } from '@alds/workbench/resizable-table';
import { useHeaderFilters, type ColumnReader } from '@alds/workbench/table';
import { VirtualOrders } from '@/modules/simulation-results/VirtualOrders';
import { lazy, Suspense } from 'react';
import { Dropdown, Modal } from 'antd';
import {
  ArrowLeftOutlined,
  FilterOutlined,
  SortAscendingOutlined,
  SaveOutlined,
  UndoOutlined,
  BarChartOutlined,
  DownloadOutlined,
  EnvironmentOutlined,
  FileExcelOutlined,
  DownOutlined,
  MoreOutlined,
  RightOutlined,
  UpSquareOutlined,
  DownSquareOutlined,
  ReloadOutlined,
  SearchOutlined,
  LockOutlined,
  TruckOutlined,
  ExclamationCircleOutlined,
} from '@ant-design/icons';
import { PendingOrders } from '@/modules/simulation-results/PendingOrders';

import { WorkflowPage } from './WorkflowPage';
import './results.css';
import { CostStrip, type AnalysisScope } from '@/modules/simulation-results/QuoteComparison';
import { OrderDetail } from '@/modules/simulation-results/OrderDetail';
import {
  available,
  canRecheck,
  canShip,
  boxSummary,
  changeMarker,
  modified,
  displayOrder,
  initialPackingFilters,
  money,
  amountDifference,
  overload,
  packingMatches,
  peakUtilization,
  proposalOf,
  validBoxCount,
  validLoadLimit,
  utilizationText,
} from '@/modules/simulation-results/selectors';
import { useEffect, useMemo, useCallback, useLayoutEffect, useRef, useState } from 'react';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { jobsUrl, type Job } from '@/services/calculations';
import PackingViewer from '@/modules/packing/PackingViewer';
import { PreviewBoundary } from '@/modules/packing/PreviewBoundary';
import { AdjustmentDialog } from '@/modules/simulation-results/AdjustmentDialog';
import {
  getSimulation,
  type AdjustmentBody,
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
import { ErrorState, LoadingState, PackingLoader } from '@/shared/components/AsyncState';
import { ExportDialog } from './ValidationExportPage';
import { hashKey, useQuery, useQueryClient } from '@tanstack/react-query';
import { warehouse } from '@/config/warehouse';
import { initialRange, useShipmentRange } from '@/modules/simulation-results/useShipmentRange';
import { useLeaveGuard } from '@/shared/hooks/useLeaveGuard';
import { account, selection, request, bindReportBatch } from '@/services/httpClient';
import { shipment, restoreRecommendation } from '@/services/api';
import { ApiError } from '@/services/apiError';
import { useToast } from '@/shared/hooks/useToast';

function needsReview(o: OrderResult) {
  const status = proposalOf(o)?.packing_status;
  return !!status && status !== 'FEASIBLE';
}

const CostAnalysis = lazy(() =>
  import('@/modules/simulation-results/CostAnalysis').catch(() => ({
    default: () => (
      <ErrorState message="图表加载失败，请检查本地服务。可关闭此窗口继续核对订单。" />
    ),
  })),
);
export function SimulationResultsPage() {
  const [params] = useSearchParams();
  const report = params.get('report');
  const current = useWorkbenchStore((s) => s.simulationId);
  const id = report || current;
  if (!id) return <Navigate replace to="/data-preparation" />;
  return <PlanResults key={report ? 'report:' + report : id} report={report} simulationId={id} />;
}

function PlanResults({ report, simulationId }: { report: string | null; simulationId: string }) {
  const navigate = useNavigate();
  const [routeParams] = useSearchParams();
  const backToHistory = routeParams.get('from') === 'history';
  const returnTo = routeParams.get('returnTo');
  const paramsReturn = backToHistory
    ? returnTo?.startsWith('/history?')
      ? returnTo
      : '/history'
    : '/data-preparation';
  const store = useWorkbenchStore();
  const { showToast } = useToast();
  const client = useQueryClient();
  const [fresh] = useState(() =>
    report ? undefined : client.getQueryData<SimulationResponse>(['new-simulation', simulationId]),
  );
  const [simulation, setSimulation] = useState<SimulationResponse | null>(() =>
    fresh ? initialRange(fresh) : null,
  );

  const [view, setView] = useState<OrderResult | null>(null);
  const [resetTarget, setResetTarget] = useState<OrderResult | null>(null);
  const [adjusting, setAdjusting] = useState<{ order: OrderResult; supplier?: string } | null>(
    null,
  );
  const [error, setError] = useState('');
  const [reviewError, setReviewError] = useState('');
  const [action, setAction] = useState<
    'restore' | 'commit' | 'review' | { id: string; label: string }
  >();
  const [uncertain, setUncertain] = useState(false);
  const [draftBase, setDraftBase] = useState<string | null>();
  const [showDelta, setShowDelta] = useState(false);
  const range = useShipmentRange(simulation, setSimulation);
  const { shipping, select } = range;
  const busy = !!action || range.saving;
  const [warnings, setWarnings] = useState<Record<string, ApiError | undefined>>({});
  const [scope, setScope] = useState<ShipmentScope>('all');
  const [filter, setFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [packing, setPacking] = useState(initialPackingFilters);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const filterTrigger = useRef<HTMLButtonElement>(null);
  function returnToFilterTrigger() {
    setFiltersOpen(false);
    filterTrigger.current?.focus();
  }
  // An async price response can only freeze the view that initiated it.
  const [sortView, setSortView] = useState<{ pinned?: string[] }>({});
  const { pinned } = sortView;
  const [alertsFirst, setAlertsFirst] = useState(false);
  const [analysis, showAnalysis] = useState<AnalysisScope>();
  const [expanded, expand] = useState(() => new Set<string>());
  const revealOrder = useRef<string | null>(null);
  function toggle(id: string) {
    revealOrder.current = expanded.has(id) ? null : id;
    expand((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }
  const [reviewed, review] = useState<Shipment>();
  const [confirmed, setConfirmed] = useState<Shipment>();
  // The table mounts before the parent scroll node. Attach it explicitly even
  // when no shipment is selected and there is no summary query to rerender it.
  const [scroll, setScroll] = useState<HTMLDivElement | null>(null);
  useLayoutEffect(() => {
    if (!scroll || typeof ResizeObserver === 'undefined') return;
    const cells = scroll.querySelectorAll<HTMLElement>('.result-table > thead > tr > th');
    if (cells.length < 2) return;
    const sync = () => {
      const first = cells[0].getBoundingClientRect().width;
      const second = cells[1].getBoundingClientRect().width;
      scroll.style.setProperty('--ship-width', first + 'px');
      scroll.style.setProperty('--receiver-start', first + second + 'px');
    };
    sync();
    const observer = new ResizeObserver(sync);
    observer.observe(cells[0]);
    observer.observe(cells[1]);
    return () => observer.disconnect();
  }, [scroll]);
  const beforeSearch = useRef<ScrollToOptions | null>(null);
  useLayoutEffect(() => {
    if (!search && beforeSearch.current && scroll) {
      scroll.scrollTo(beforeSearch.current);
      beforeSearch.current = null;
    }
  }, [scroll, search]);
  function resetScroll() {
    setSortView({});
    scroll?.scrollTo({ top: 0 });
  }
  function selectFilter(value: string) {
    setFilter(value);
    resetScroll();
  }
  function clearFilters() {
    setSearch('');
    setPacking(initialPackingFilters);
    table.clearFilters();
    setScope('all');
    selectFilter('all');
  }

  const [exporting, setExporting] = useState(false);

  const cancelled = useRef(false);
  const releaseBatch = useRef<() => void>(undefined);
  const load = useCallback(async () => {
    if (!simulationId) {
      return;
    }
    setError('');
    try {
      if (report && account.id && !store.sample) {
        const job = await request<Job>(jobsUrl + '/' + encodeURIComponent(report));
        if (job.id !== report || !job.confirmed || job.status !== 'succeeded')
          throw new Error('该批次暂无可查看的已确认结果');
        if (cancelled.current) return;
        if (job.batch !== selection.batch)
          releaseBatch.current = bindReportBatch(report, job.batch);
      }
      const loaded = await getSimulation(simulationId);
      if (cancelled.current) return;
      if (loaded.simulation_id !== simulationId || (report && !loaded.committed))
        throw new Error('未找到对应的测算结果');
      if (!report && loaded.plan_number)
        useWorkbenchStore
          .getState()
          .setSimulation(
            simulationId,
            loaded.parameters.suppliers,
            loaded.parameters.default_origin_city,
          );
      setSimulation(initialRange(loaded));
      setSortView({});
      setUncertain(false);
      setDraftBase(undefined);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  }, [simulationId, report, store.sample]);

  useEffect(() => {
    cancelled.current = false;
    if (fresh && fresh.simulation_id === simulationId) {
      client.removeQueries({ queryKey: ['new-simulation', simulationId], exact: true });
    } else void load();
    return () => {
      cancelled.current = true;
      releaseBatch.current?.();
    };
  }, [client, fresh, simulationId, load]);

  const orders = useMemo(() => simulation?.orders ?? [], [simulation]);
  const reviewCount = useMemo(
    () => orders.filter((o) => o.minimum_cost_confirmed === false).length,
    [orders],
  );
  const edit = useMemo(() => orders.find((order) => order.draft_id), [orders]);
  const overloads = useMemo(() => new Map(orders.map((o) => [o.order_id, overload(o)])), [orders]);
  const orderCosts = useMemo(
    () => new Map(simulation?.cost_summary?.orders?.map((c) => [c.order_id, c])),
    [simulation],
  );

  const shipmentKey = useMemo(() => {
    const queryKey = [
      'shipment',
      account.id,
      simulationId,
      simulation?.committed,
      shipping.map((o) => [o.order_id, o.revision, o.draft_id]),
    ];
    // TanStack otherwise serializes every selected order even on unrelated UI changes.
    return { queryKey, queryHash: hashKey(queryKey) };
  }, [shipping, simulationId, simulation?.committed]);
  const summaryQuery = useQuery({
    ...shipmentKey,
    refetchOnWindowFocus: false,
    enabled:
      !confirmed &&
      !!simulationId &&
      (!!simulation?.committed || (!!shipping.length && !simulation?.expired)),
    networkMode: 'always',
    queryFn: async () => {
      const batch = await shipment(simulationId, shipping);
      if (batch.simulation_id !== simulationId)
        throw new Error('汇总与当前任务不一致，请重新读取。');
      if (!batch.committed_at) {
        const ids = new Set(batch.order_ids);
        if (ids.size !== shipping.length || shipping.some((order) => !ids.has(order.order_id)))
          throw new Error('发运清单已变化，请重新核对。');
      }
      return batch;
    },
    retry: false,
  });
  const summary = confirmed ?? (summaryQuery.isError ? undefined : summaryQuery.data);
  useEffect(() => {
    // A second tab can finish a confirmation while this page is reading the total.
    if (simulation && !simulation.committed && summary?.committed_at) {
      setConfirmed(summary);
      setSimulation({
        ...simulation,
        committed: true,
        committed_at: summary.committed_at,
        shipment_ids: summary.order_ids,
        files: summary.files,
      });
    }
  }, [summary, simulation]);
  const cost = summary?.cost;
  const included = useMemo(
    () =>
      simulation?.committed
        ? (summary?.order_ids ?? simulation.shipment_ids ?? [])
        : shipping.map((o) => o.order_id),
    [simulation, summary?.order_ids, shipping],
  );
  const includedSet = useMemo(() => new Set(included), [included]);
  const alerts = useMemo(() => {
    const ids = new Set<string>();
    for (const o of orders) {
      if (
        warnings[o.order_id] ||
        overloads.get(o.order_id) ||
        needsReview(o) ||
        !o.status.complete ||
        o.status.kind === 'warn' ||
        o.status.kind === 'bad'
      )
        ids.add(o.order_id);
    }
    return ids;
  }, [orders, warnings, overloads]);
  const ordered = useMemo(
    () => displayOrder(orders, alertsFirst, alerts),
    [orders, alertsFirst, alerts],
  );
  const needle = search.trim().toLowerCase();
  const filtered = useMemo(
    () =>
      ordered.filter((o) => {
        if (filter === 'alerts' && !alerts.has(o.order_id)) return false;
        if (filter === 'draft' && !o.draft_id) return false;
        if (filter === 'modified' && !modified(o)) return false;
        if (!packingMatches(o, packing)) return false;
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
              r.sap_code.toLowerCase().includes(needle) ||
              r.drug_name.toLowerCase().includes(needle),
          )
        );
      }),
    [ordered, filter, alerts, packing, needle],
  );

  const locked = !!simulation?.committed;
  const statusText = useCallback(
    (order: OrderResult) => {
      const rejection = warnings[order.order_id];
      const capacityError = rejection
        ? ['CAPACITY_EXCEEDED', 'VOLUME_CAPACITY'].includes(rejection.code)
        : !!overloads.get(order.order_id);
      if (capacityError) return '超载预警';
      if (rejection || needsReview(order)) return '装箱待复核';
      if (order.minimum_cost_confirmed === false && canShip(order)) return '可能降价';
      return alerts.has(order.order_id) ? order.status.text : locked ? '符合条件' : '正常可发';
    },
    [warnings, overloads, alerts, locked],
  );

  // Only the rows on screen follow the column controls. Shipping always uses the
  // original, independently checked set of complete tickets.
  const columns = useMemo<Record<string, ColumnReader<OrderResult>>>(
    () => ({
      supplier: (o) => proposalOf(o)?.supplier_name || o.selected_supplier_id || '待指定',
      applicant: (o) => o.applicant,
      plan: (o) => o.plan_no || o.order_id,
      center: (o) => o.center_id + ' (' + o.hospital_name + ')',
      status: statusText,
      amount: (o) => (o.current_amount == null ? null : Number(o.current_amount)),
      peak: (o) => peakUtilization(proposalOf(o)?.segments),
      boxes: (o) => boxSummary(proposalOf(o)?.segments).split(' / '),
    }),
    [statusText],
  );
  const table = useHeaderFilters(filtered, columns, (reason) => {
    if (reason === 'sort') setAlertsFirst(false);
    resetScroll();
  });
  // Freeze row identities, never payloads. Scope remains live while an adjustment
  // is being previewed, so changing a checkbox still respects the open filter.
  const candidates = useMemo(() => {
    if (!pinned) return table.rows;
    const byId = new Map((edit ? orders : table.rows).map((o) => [o.order_id, o]));
    return pinned.flatMap((id) => byId.get(id) ?? []);
  }, [pinned, orders, table.rows, edit]);
  // Scope counts include all other criteria, including column filters.
  const selectedInFilters = useMemo(
    () => candidates.reduce((n, o) => n + Number(includedSet.has(o.order_id)), 0),
    [candidates, includedSet],
  );
  const matches = useMemo(
    () =>
      scope === 'all'
        ? candidates
        : candidates.filter((o) => includedSet.has(o.order_id) === (scope === 'selected')),
    [candidates, includedSet, scope],
  );
  // Reveal just the opened group, never newly mounted rows during virtual scrolling.
  useLayoutEffect(() => {
    const id = revealOrder.current;
    if (id === null) return;
    revealOrder.current = null;
    const index = matches.findIndex((order) => order.order_id === id);
    scroll?.querySelector('#order-block-' + index + ' .order-detail')?.scrollIntoView?.({
      block: 'nearest',
      inline: 'nearest',
    });
  }, [expanded, matches, scroll]);
  const selectable = useMemo(() => matches.filter(canShip), [matches]);
  // An editable selection contains only eligible orders. The archived set
  // comes from the confirmed shipment and is displayed without checkboxes.
  const selectedMatches = scope === 'excluded' ? 0 : selectedInFilters;
  const hiddenSelected = included.length - selectedMatches;
  const archivedRemaining = useMemo(
    () =>
      simulation?.committed && (summary || simulation.shipment_ids)
        ? orders.filter((o) => !includedSet.has(o.order_id))
        : undefined,
    [simulation?.committed, simulation?.shipment_ids, summary, orders, includedSet],
  );
  const pendingCount = useMemo(
    () => Object.keys(simulation?.pending_orders ?? {}).length,
    [simulation?.pending_orders],
  );
  const [dismissedRun, setDismissedRun] = useState<string | null>(null);
  const pendingHidden = !simulation?.committed && pendingCount > 0 && dismissedRun === simulationId;
  const dismissPending = useCallback(() => setDismissedRun(simulationId), [simulationId]);
  const adjustedRow = useRef<string | null>(null);
  useEffect(() => {
    const id = adjustedRow.current;
    if (!id) return;
    adjustedRow.current = null;
    if (!matches.some((order) => order.order_id === id)) {
      showToast('该票不再符合当前筛选，已从列表移出。', 'success');
    }
  }, [matches, showToast]);
  const shippingProblem = useMemo(() => {
    if (shipping.some((o) => warnings[o.order_id])) return '调整未生效，请修正或保留原值';
    if (shipping.some((o) => o.draft_id)) return '请先保存或撤销订单调整';
    if (shipping.some((o) => !o.status.complete && !o.status.manual_released))
      return '所选订单存在未解决的异常';
    return '';
  }, [shipping, warnings]);
  const lastAdjustment = useRef(0);
  const dialogOpen = !!(
    view ||
    analysis ||
    reviewed ||
    adjusting ||
    resetTarget ||
    showDelta ||
    exporting
  );
  const readOnly = !!(
    action ||
    range.conflict ||
    range.unverified ||
    simulation?.expired ||
    locked ||
    uncertain
  );
  useLeaveGuard(
    !locked && (!!edit || range.dirty),
    async () => {
      if (busy || readOnly || adjusting) return false;
      if (edit && !(await saveOrder(edit))) return false;
      return range.save();
    },
    async () => {
      if (busy) return false;
      if (edit && !(await discardOrder(edit))) return false;
      range.reset();
      return true;
    },
    busy || !!adjusting || (dialogOpen && (!!edit || range.dirty)),
  );
  // Bind during the same commit as the leave guard. A shortcut pressed as a
  // preview appears must save only that ticket, even before passive effects run.
  useLayoutEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (
        event.isComposing ||
        event.defaultPrevented ||
        (!event.ctrlKey && !event.metaKey) ||
        event.shiftKey ||
        dialogOpen ||
        (event.target instanceof Element && event.target.closest('dialog, [role=dialog]'))
      )
        return;
      const key = event.key.toLowerCase();
      if (key === 's' && edit) {
        event.preventDefault();
        if (!busy && !readOnly) void saveOrder(edit);
        return;
      }
      if (
        key !== 'z' ||
        busy ||
        readOnly ||
        (event.target instanceof HTMLElement &&
          event.target.matches('input:not([type=checkbox]), textarea, [contenteditable=true]'))
      )
        return;
      if (range.undoAfter(edit ? lastAdjustment.current : 0)) event.preventDefault();
      else if (edit) {
        event.preventDefault();
        void discardOrder(edit);
      }
    }
    window.addEventListener('keydown', shortcut, true);
    return () => window.removeEventListener('keydown', shortcut, true);
  });
  if (error || !simulation) {
    return (
      <WorkflowPage step="results">
        {error ? (
          <ErrorState message={error} onRetry={() => void load()} />
        ) : (
          <LoadingState label="正在读取测算结果…" />
        )}
      </WorkflowPage>
    );
  }

  const updateFromAdjustment = (result: AdjustmentResult) => {
    if (cancelled.current) return;
    const previous = orders.find((o) => o.order_id === result.order.order_id);
    if (!previous || (edit && previous.order_id !== edit.order_id)) return;
    lastAdjustment.current = performance.now();
    if (!result.order.draft_id) {
      setDraftBase(undefined);
      if (hasFilters && matches.includes(previous)) adjustedRow.current = previous.order_id;
    } else if (!previous.draft_id) setDraftBase(previous.current_amount);
    if (!pinned && (alertsFirst || table.sorted || (result.order.draft_id && hasFilters))) {
      const ids = candidates.map((o) => o.order_id);
      setSortView((current) => (current === sortView ? { pinned: ids } : current));
    }
    if (!result.order.draft_id && pinned && hasFilters && !table.sorted && !alertsFirst)
      setSortView({});
    setWarnings((current) => ({ ...current, [result.order.order_id]: undefined }));
    setSimulation((current) =>
      current
        ? {
            ...current,
            orders: current.orders.map((order) =>
              order.order_id === result.order.order_id ? result.order : order,
            ),
            cost_summary: result.cost_summary,
          }
        : current,
    );
  };

  const previewOrder = async (
    order: OrderResult,
    segment?: SegmentAdjustment,
    supplierId?: string,
  ) => {
    setAction({ id: order.order_id, label: '正在重算' });
    try {
      const body: AdjustmentBody = {
        segments: segment ? [segment] : [],
        supplier_id: supplierId,
        expected_revision: order.revision,
        draft_id: order.draft_id,
      };
      const result = await previewAdjustment(simulationId, order.order_id, body);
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

      if (!cancelled.current)
        showToast(caught instanceof Error ? caught.message : String(caught), 'error');
      return false;
    } finally {
      setAction(undefined);
    }
  };

  const changeBox = (
    order: OrderResult,
    segment: SegmentResult,
    boxId: string | null,
    count: number,
  ) => {
    if (!validBoxCount(count, segment.max_box_count)) {
      showToast(`箱数须为 1 至 ${segment.max_box_count} 的整数`, 'error');
      return;
    }
    // Other zones can contain several box types. Their display text isn't a box ID.
    void previewOrder(order, {
      unit_id: segment.unit_id,
      box_id: boxId,
      box_count: count,
      unit_price: null,
      reset_price: boxId !== segment.box_id,
    });
  };

  async function discardOrder(order: OrderResult) {
    if (!order.draft_id || readOnly) return false;
    setAction({ id: order.order_id, label: '正在撤销' });
    try {
      updateFromAdjustment(
        await discardAdjustment(simulationId, order.order_id, {
          expected_revision: order.revision,
          draft_id: order.draft_id,
        }),
      );
      showToast('已恢复本票上次保存的方案', 'success');
      return true;
    } catch (caught) {
      if (!cancelled.current)
        showToast(caught instanceof Error ? caught.message : String(caught), 'error');
      return false;
    } finally {
      setAction(undefined);
    }
  }

  async function saveOrder(order: OrderResult) {
    if (!order.draft_id || readOnly) return false;
    setAction({ id: order.order_id, label: '正在保存' });
    try {
      const result = await saveAdjustment(simulationId, order.order_id, {
        segments: [],
        expected_revision: order.revision,
        draft_id: order.draft_id,
      });
      updateFromAdjustment(result);
      showToast(`已保存本票调整 · ${order.plan_no || order.order_id}`, 'success');
      return true;
    } catch (caught) {
      if (!cancelled.current)
        showToast(caught instanceof Error ? caught.message : String(caught), 'error');
      return false;
    } finally {
      setAction(undefined);
    }
  }

  const switchSupplier = async (order: OrderResult, supplierId: string) => {
    if (!supplierId || supplierId === order.selected_supplier_id) {
      return;
    }
    const adjusted = proposalOf(order)?.segments.some(
      (s) =>
        s.manual_price ||
        s.manual_changes?.box_id !== undefined ||
        s.manual_changes?.box_count !== undefined,
    );
    if (
      adjusted &&
      !(await ask('切换承运商将替换本票人工箱型、箱数和单价，按新承运商合同价计费。继续切换吗？'))
    )
      return;
    await previewOrder(order, undefined, supplierId);
  };

  const invalidLimit = !validLoadLimit(packing.above);
  const hasFilters = !!(
    table.filtered ||
    search ||
    filter !== 'all' ||
    scope !== 'all' ||
    packing.multipleDrugs ||
    packing.multipleBoxes ||
    packing.above
  );
  const isLoading = summaryQuery.isFetching && !confirmed;
  const unavailable = !!summaryQuery.error && !confirmed;
  const empty = !locked && !included.length;
  const boxes = empty ? 0 : summary?.boxes.reduce((n, b) => n + b.count, 0);
  const allOpen = matches.length > 0 && matches.every((o) => expanded.has(o.order_id));
  const current = empty ? money('0') : isLoading ? '—' : money(cost?.current);
  const preview = !!edit && includedSet.has(edit.order_id);
  const filename = simulation.filename || (store.sample ? '示例发运订单.xlsx' : '');
  const toggleAll = () => {
    const next = new Set(expanded);
    for (const o of matches) {
      if (allOpen) next.delete(o.order_id);
      else next.add(o.order_id);
    }
    expand(next);
    scroll?.scrollTo({ top: 0 });
  };
  const acceptConfirmation = (batch: Shipment) => {
    if (cancelled.current) return;
    setConfirmed(batch);
    review(undefined);
    setSimulation({
      ...simulation,
      committed: true,
      committed_at: batch.committed_at,
      shipment_ids: batch.order_ids,
      files: batch.files,
    });
    setExporting(true);
  };
  const openReview = async () => {
    if (busy || edit || readOnly || empty) return;
    setAction('review');
    setReviewError('');
    try {
      if (range.dirty && !(await range.save())) return;
      const updated = await summaryQuery.refetch({ throwOnError: true });
      const batch = updated.data;
      if (!batch || cancelled.current) return;
      if (batch.committed_at) return acceptConfirmation(batch);
      review(batch);
    } catch (caught) {
      if (!cancelled.current)
        showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setAction(undefined);
    }
  };
  const confirm = async () => {
    if (!reviewed || busy || readOnly || edit || range.dirty || !shipping.length) return;
    setAction('commit');
    try {
      setReviewError('');
      const batch = await shipment(simulationId, shipping, true, simulation.selection_version);
      acceptConfirmation(batch);
    } catch (e) {
      if (cancelled.current) return;
      const reason = e instanceof Error ? e.message : String(e);
      try {
        const original = await getSimulation(simulationId);
        if (cancelled.current) return;
        if (original.committed) {
          setSimulation(original);
          review(undefined);
          setExporting(true);
          return;
        }
        if (
          original.selection_version !== simulation.selection_version ||
          (e instanceof ApiError && e.status === 409)
        ) {
          review(undefined);
          setUncertain(true);
          return;
        }
        setReviewError(reason);
      } catch {
        review(undefined);
        setUncertain(true);
      }
    } finally {
      setAction(undefined);
    }
  };
  const restore = async () => {
    if (!resetTarget || readOnly) return;
    setAction('restore');
    try {
      updateFromAdjustment(await restoreRecommendation(simulationId, resetTarget));
      showToast('本票已恢复系统推荐', 'success');
    } catch (e) {
      showToast(String(e), 'error');
    } finally {
      setAction(undefined);
      setResetTarget(null);
    }
  };
  const deltaText = [
    range.delta.added.length && '新增 ' + range.delta.added.length + ' 票',
    range.delta.removed.length && '移出 ' + range.delta.removed.length + ' 票',
    range.unverified ? '待核实' : '未保存',
  ]
    .filter(Boolean)
    .join('，');
  const problem = locked
    ? ''
    : uncertain
      ? '发运状态待核实，请重新连接'
      : range.conflict
        ? range.error
        : range.unverified
          ? '请先核实上次保存结果'
          : simulation.expired
            ? '该任务已过期'
            : edit
              ? '请先保存或撤销 ' + (edit.plan_no || edit.order_id) + ' 的调整'
              : empty
                ? '请选择发运订单'
                : shippingProblem;
  return (
    <WorkflowPage
      step="results"
      title={locked ? '已确认的发运方案' : undefined}
      meta={
        <>
          <span>
            <EnvironmentOutlined aria-hidden />
            {warehouse(simulation.parameters.default_origin_city)}
          </span>
          <span>
            <TruckOutlined aria-hidden />
            {simulation.parameters.suppliers.length} 家承运商
          </span>
          <span>任务 {simulation.batch_number || simulationId.slice(0, 8)}</span>
          {filename && (
            <details className="result-file">
              <summary title={filename}>{filename}</summary>
              {filename}
            </details>
          )}
          <span>
            原单 {orders.length + pendingCount} 票 · 纳入 {orders.length} 票 · 暂缓 {pendingCount}{' '}
            票 · 可发运 {range.selectable.length} 票
          </span>
          {locked && (
            <span className="workflow-locked">
              <LockOutlined aria-hidden />
              已确认锁定
            </span>
          )}
        </>
      }
      summary={
        <CostStrip
          locked={locked}
          cost={cost}
          total={current}
          loading={isLoading}
          selected={included.length}
          boxes={boxes}
          preview={preview}
          failure={unavailable}
          analyze={showAnalysis}
          retry={() => void summaryQuery.refetch()}
        />
      }
      footer={
        <>
          <button
            className="workflow-button back-review"
            disabled={busy}
            onClick={() => navigate(paramsReturn)}
          >
            <ArrowLeftOutlined aria-hidden />
            {backToHistory ? '返回历史记录' : '返回工作台'}
          </button>
          <div className="workflow-counts">
            <span>
              {locked ? '已确认' : '已勾选'}{' '}
              <b>
                {locked && !summary && !simulation.shipment_ids ? '—' : included.length} /{' '}
                {orders.length}
              </b>{' '}
              票 · {isLoading ? '—' : (boxes ?? '—')} 箱
            </span>
            {!locked && !range.dirty && <small>{range.saved ? '已保存' : '默认范围'}</small>}
            {!range.dirty && (
              <span className="freight-total">
                {preview ? '预览费用' : '执行费用'} <b className="num">{current}</b>
              </span>
            )}
            {range.dirty && (
              <button
                className="plain selection-delta"
                aria-label={'发运范围修改，' + deltaText}
                onClick={() => setShowDelta(true)}
              >
                {deltaText}
                <small>
                  {range.saved ? '上次保存' : '默认'} {range.baselineCount} 票 · 查看修改
                </small>
              </button>
            )}
          </div>
          {range.dirty && (
            <>
              <button
                className="workflow-button"
                disabled={busy || range.conflict || range.unverified}
                aria-label="撤销勾选修改"
                onClick={range.reset}
              >
                <span className="wide-label">撤销勾选修改</span>
                <span className="compact-label" aria-hidden>
                  撤销
                </span>
              </button>
              <button
                className="workflow-button"
                disabled={busy || (readOnly && !range.unverified)}
                aria-label={
                  range.saving ? '正在保存' : range.unverified ? '核实发运范围' : '保存发运范围'
                }
                onClick={() => void range.save()}
              >
                {range.saving ? (
                  '正在保存'
                ) : range.unverified ? (
                  '核实发运范围'
                ) : (
                  <>
                    <span className="wide-label">保存发运范围</span>
                    <span className="compact-label" aria-hidden>
                      保存范围
                    </span>
                  </>
                )}
              </button>
            </>
          )}
          {(problem || range.error) && <span role="alert">{range.error || problem}</span>}
          {(range.conflict || uncertain) && (
            <button
              className="workflow-button"
              onClick={async () => {
                if (range.dirty && !(await ask('重新加载将放弃本页未保存的勾选修改。继续吗？')))
                  return;
                range.reset();
                await load();
              }}
            >
              {uncertain ? '重新连接' : '重新加载'}
            </button>
          )}
          <button
            className="workflow-button analysis-button"
            disabled={!summary || isLoading}
            onClick={() => showAnalysis('all')}
          >
            <BarChartOutlined aria-hidden />
            费用分析
          </button>
          <button
            className="workflow-button primary"
            disabled={busy || (!locked && (!!problem || !summary || isLoading))}
            onClick={() => (locked ? setExporting(true) : void openReview())}
          >
            {locked ? <DownloadOutlined aria-hidden /> : <FileExcelOutlined aria-hidden />}
            {locked ? '下载报表' : action === 'review' ? '正在核对' : '确认发运'}
          </button>
        </>
      }
    >
      <Modal
        open={showDelta}
        title="发运范围修改"
        footer={null}
        onCancel={() => setShowDelta(false)}
      >
        <p>
          已选 {included.length} 票，{range.saved ? '上次保存' : '默认范围'} {range.baselineCount}{' '}
          票
        </p>
        {[range.delta.added, range.delta.removed].map((group, index) => (
          <div key={index} className="selection-list">
            <b>
              {index ? '移除' : '新增'} {group.length} 票
            </b>
            {group.map((order) => (
              <div key={order.order_id}>
                {order.order_id} · {order.hospital_name}
              </div>
            ))}
          </div>
        ))}
      </Modal>
      <PendingOrders
        pending={simulation.pending_orders}
        count={pendingCount}
        hidden={pendingHidden}
        archivedRemaining={archivedRemaining}
        onClose={locked ? undefined : dismissPending}
      />
      <section className="dispatch-panel portal-sheet">
        <div className="packing-filters" role="group" aria-label="装箱筛选与排序">
          <div className="sheet-title" data-editing={!!edit}>
            <h2>装箱方案明细</h2>
            <div className="visible-results">
              <output>
                {archivedRemaining && !hasFilters
                  ? '纳入 ' + orders.length + ' 票 · 已发运 ' + included.length + ' 票'
                  : '显示 ' + matches.length + ' / ' + orders.length + ' 票'}
                {!locked && reviewCount > 0 && (
                  <span title="展开整票比价可查看仍可能降价的箱型">
                    {' '}
                    · 全批 {reviewCount} 票可能降价
                  </span>
                )}
              </output>
              {hasFilters && hiddenSelected > 0 && (
                <span className="outside-selection" aria-live="polite">
                  · 筛选外{locked ? '已发运' : '已选'} {hiddenSelected} 票
                </span>
              )}
            </div>
            {orders.some(modified) && (
              <span
                className="manual-legend"
                title="将指针停在标记处可查看原推荐值或当前箱型合同单价"
              >
                人工修改
              </span>
            )}
            {pendingHidden && (
              <button
                type="button"
                className="workflow-button notice-reopen"
                autoFocus
                onClick={() => setDismissedRun(null)}
              >
                <ExclamationCircleOutlined aria-hidden />
                查看待维护订单 ({pendingCount})
              </button>
            )}
            <div className="result-toolbar">
              <div className="result-query">
                {' '}
                <label className="workflow-search">
                  <SearchOutlined aria-hidden />
                  <input
                    type="search"
                    className="compact-search"
                    placeholder="搜索订单、药品…"
                    aria-label="搜索测算结果"
                    value={search}
                    onChange={(e) => {
                      if (!search && e.target.value && scroll)
                        beforeSearch.current = { top: scroll.scrollTop, left: scroll.scrollLeft };
                      setSearch(e.target.value);
                      resetScroll();
                    }}
                  />
                </label>
                <Dropdown
                  open={filtersOpen}
                  onOpenChange={setFiltersOpen}
                  trigger={['click']}
                  placement="bottomRight"
                  destroyOnHidden
                  autoFocus
                  popupRender={() => (
                    <div
                      className="result-tools"
                      role="group"
                      aria-label="订单筛选"
                      onKeyDown={(e) => {
                        if (e.key === 'Escape') {
                          e.stopPropagation();
                          returnToFilterTrigger();
                          return;
                        }
                        if (e.key !== 'Tab') return;
                        const panel = e.currentTarget;
                        const first = panel.querySelector('input[type=radio]:checked');
                        const last = panel.querySelector('.tool-footer .primary');
                        e.stopPropagation();
                        if (e.target === (e.shiftKey ? first : last)) {
                          e.preventDefault();
                          returnToFilterTrigger();
                        }
                      }}
                    >
                      <div className="tool-panel">
                        {locked && !archivedRemaining ? (
                          <span>发运结果暂不可用</span>
                        ) : (
                          <ShipmentFilter
                            locked={locked}
                            count={candidates.length}
                            selected={selectedInFilters}
                            value={scope}
                            onChange={(next) => {
                              setScope(next);
                              resetScroll();
                            }}
                          />
                        )}
                        <label>
                          订单状态
                          <span className="more-filters">
                            <select
                              tabIndex={0}
                              aria-label="筛选测算结果"
                              className="compact-select"
                              value={filter}
                              onChange={(e) => selectFilter(e.target.value)}
                            >
                              <option value="all">全部状态</option>
                              <option value="alerts">预警</option>
                              <option value="modified">人工调整</option>
                              {!locked && <option value="draft">待保存</option>}
                            </select>
                            <DownOutlined aria-hidden />
                          </span>
                        </label>
                        <div>
                          装箱特征
                          <div className="tool-choices">
                            <label
                              className="packing-chip"
                              title="同一票中含两个或以上不同的 SAP 编码"
                            >
                              <SelectionCell
                                checked={packing.multipleDrugs}
                                onChange={(e) => {
                                  setPacking({ ...packing, multipleDrugs: e.target.checked });
                                  resetScroll();
                                }}
                              />
                              一票多药
                            </label>
                            <label className="packing-chip" title="按当前方案合计各温区的箱数">
                              <SelectionCell
                                checked={packing.multipleBoxes}
                                onChange={(e) => {
                                  setPacking({ ...packing, multipleBoxes: e.target.checked });
                                  resetScroll();
                                }}
                              />
                              一票多箱
                            </label>
                          </div>
                        </div>
                        <label title="单箱最高装载率超过此值时显示">
                          单箱最高装载率
                          <div className="tool-limit">
                            大于
                            <input
                              type="number"
                              className="compact-search"
                              min={0}
                              max={100}
                              step="any"
                              placeholder="不限"
                              aria-label="装载率大于百分之"
                              aria-invalid={invalidLimit}
                              value={packing.above}
                              onChange={(e) => {
                                setPacking({ ...packing, above: e.target.value });
                                resetScroll();
                              }}
                            />
                            %
                          </div>
                        </label>
                        {invalidLimit && <span role="alert">请输入 0 到 100</span>}
                      </div>

                      <div className="tool-footer">
                        <button
                          type="button"
                          className="tool-reset"
                          disabled={!hasFilters}
                          onClick={clearFilters}
                        >
                          清空筛选
                        </button>

                        <button
                          type="button"
                          className="workflow-button primary"
                          onClick={returnToFilterTrigger}
                        >
                          查看 {matches.length} 票
                        </button>
                      </div>
                    </div>
                  )}
                >
                  <button
                    type="button"
                    ref={filterTrigger}
                    className="result-command result-options"
                    aria-expanded={filtersOpen}
                    data-active={hasFilters}
                  >
                    <FilterOutlined aria-hidden />
                    订单筛选
                  </button>
                </Dropdown>
              </div>
              <div className="result-views" role="group" aria-label="列表视图">
                {!locked && (
                  <Dropdown
                    autoFocus
                    trigger={['click']}
                    menu={{
                      items: [
                        {
                          key: 'all',
                          label: '全选全部可发运订单（' + range.selectable.length + ' 票）',
                          disabled: included.length === range.selectable.length,
                          onClick: () => select(range.selectable, true),
                        },
                        {
                          key: 'none',
                          label: '清空全部勾选（' + included.length + ' 票）',
                          disabled: !included.length,
                          onClick: () => select(range.selectable, false),
                        },
                      ],
                    }}
                  >
                    <button type="button" disabled={readOnly} className="result-command">
                      批量勾选 <DownOutlined aria-hidden />
                    </button>
                  </Dropdown>
                )}
                {pinned && (
                  <button
                    className="result-command refresh-order"
                    title="按最新数据重新排列"
                    onClick={() => setSortView({})}
                  >
                    <ReloadOutlined aria-hidden />
                    刷新排序
                  </button>
                )}

                {table.sorted && (
                  <button
                    type="button"
                    className="result-command original-order"
                    onClick={() => table.clearSort()}
                  >
                    原订单顺序
                  </button>
                )}
                <button
                  type="button"
                  className="result-command"
                  aria-pressed={alertsFirst}
                  title={alertsFirst ? '恢复原订单顺序' : '将预警订单排在最前'}
                  onClick={() => {
                    table.clearSort();
                    setAlertsFirst(!alertsFirst);
                    resetScroll();
                  }}
                >
                  <SortAscendingOutlined aria-hidden />
                  异常优先
                </button>
                <button
                  type="button"
                  className="result-command expand-all"
                  disabled={!matches.length}
                  onClick={toggleAll}
                >
                  {allOpen ? <UpSquareOutlined aria-hidden /> : <DownSquareOutlined aria-hidden />}
                  {allOpen ? '收起全部' : '展开全部'}
                </button>
                <Dropdown
                  autoFocus
                  trigger={['click']}
                  menu={{
                    items: [
                      {
                        key: 'expand',
                        label: allOpen ? '收起全部' : '展开全部',
                        disabled: !matches.length,
                        onClick: toggleAll,
                      },
                      pinned
                        ? { key: 'refresh', label: '刷新排序', onClick: () => setSortView({}) }
                        : null,
                      table.sorted
                        ? { key: 'reset', label: '原订单顺序', onClick: () => table.clearSort() }
                        : null,
                      filename
                        ? {
                            key: 'file',
                            label: <span className="result-menu-file">{filename}</span>,
                            disabled: true,
                          }
                        : null,
                      {
                        key: 'return',
                        label: backToHistory ? '返回历史记录' : '返回工作台',
                        disabled: busy,
                        onClick: () => navigate(paramsReturn),
                      },
                    ],
                  }}
                >
                  <button type="button" className="result-command narrow-actions">
                    更多操作 <DownOutlined aria-hidden />
                  </button>
                </Dropdown>
              </div>
            </div>
            {!locked && edit && (
              <div className="ticket-actions">
                {!matches.some((order) => order.order_id === edit.order_id) && (
                  <button
                    className="plain"
                    type="button"
                    onClick={() => {
                      clearFilters();
                      beforeSearch.current = null;
                      setSearch(edit.order_id);
                      revealOrder.current = edit.order_id;
                      expand((previous) => new Set(previous).add(edit.order_id));
                    }}
                  >
                    定位本票
                  </button>
                )}
                <button
                  type="button"
                  className="workflow-button"
                  disabled={readOnly || range.saving}
                  onClick={() => void discardOrder(edit)}
                >
                  <UndoOutlined aria-hidden />
                  撤销本票调整
                </button>
                <button
                  type="button"
                  className="workflow-button primary"
                  disabled={readOnly || range.saving}
                  onClick={() => void saveOrder(edit)}
                >
                  <SaveOutlined aria-hidden />
                  保存本票调整 · {edit.plan_no || edit.order_id}
                </button>
              </div>
            )}
          </div>
        </div>
        <Modal
          open={!!analysis}
          centered
          className="cost-dialog"
          title={
            (preview ? '调整预览 · ' : '') +
            '费用分析 · ' +
            (locked ? '已发运 ' : '已选 ') +
            included.length +
            ' 票'
          }
          width={820}
          footer={null}
          destroyOnHidden
          onCancel={() => showAnalysis(undefined)}
        >
          {analysis && summary && (
            <Suspense fallback={<LoadingState label="正在加载费用图表…" />}>
              <CostAnalysis
                batch={summary}
                orders={orders}
                initialScope={analysis}
                preview={preview}
                locked={locked}
                dirty={range.dirty}
              />
            </Suspense>
          )}
        </Modal>
        <div className="portal-scroll decision-scroll" ref={setScroll}>
          <ResultTable locked={locked}>
            <thead>
              <tr>
                <th scope="col">
                  {locked ? (
                    '发运结果'
                  ) : (
                    <SelectionCell
                      aria-label="全选当前筛选结果"
                      title={
                        !selectable.length
                          ? '当前结果没有可发运订单'
                          : '仅切换当前结果中的 ' + selectable.length + ' 票可发运订单'
                      }
                      disabled={readOnly || !selectable.length}
                      checked={selectable.length > 0 && selectedMatches === selectable.length}
                      indeterminate={selectedMatches > 0 && selectedMatches < selectable.length}
                      onChange={(e) => select(selectable, e.target.checked)}
                    />
                  )}
                </th>
                <ResizeHeader>{table.header('plan', '方案 / 明细')}</ResizeHeader>
                <ResizeHeader>
                  <div className="receiver-header">
                    {table.header('center', '收货信息')}
                    {table.header('applicant', '申请人')}
                  </div>
                </ResizeHeader>
                <ResizeHeader>{table.header('supplier', '承运商')}</ResizeHeader>
                <ResizeHeader>
                  {table.header('boxes', '箱型 / 装载率', '箱型', {
                    key: 'peak',
                    name: '装载率',
                    descendingFirst: true,
                  })}
                </ResizeHeader>
                <ResizeHeader className="align-end">
                  {table.header('amount', '整票金额')}
                </ResizeHeader>
                <ResizeHeader className="align-center">
                  {table.header('status', locked ? '发运资格' : '状态')}
                </ResizeHeader>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <VirtualOrders scroll={scroll} orders={matches}>
              {(order) => {
                const rowDisabled =
                  readOnly || range.saving || (!!edit && edit.order_id !== order.order_id);
                const id = order.order_id,
                  proposal = proposalOf(order),
                  pending = !!order.draft_id,
                  open = expanded.has(id);
                const summaryText = boxSummary(proposal?.segments);
                const hasMixedBoxes = proposal?.segments.some((s) => s.box_parts?.length);
                const loadRate = peakUtilization(proposal?.segments);
                const saving = orderCosts.get(id)?.pool_difference;
                const quantity = order.rows.reduce((n, row) => n + Number(row.qty), 0);
                const zones = new Set(order.rows.map((r) => r.unit_id)).size;
                const rejection = warnings[id];
                const progress =
                  typeof action === 'object' && action.id === id ? action.label : null;
                const warning = rejection?.message || overloads.get(id);
                const changedBox = proposal?.segments.some(
                  (s) =>
                    s.manual_changes?.box_id !== undefined ||
                    s.manual_changes?.box_count !== undefined,
                );
                const offers = order.proposals.filter((p) =>
                  simulation.parameters.suppliers.includes(p.supplier_id),
                );
                const offerOrder = { ...order, proposals: offers };
                return (
                  <>
                    <tr className={open ? 'order-row expanded' : 'order-row'}>
                      <td data-excluded={!includedSet.has(id) && (!locked || !!archivedRemaining)}>
                        {locked ? (
                          !archivedRemaining ? (
                            '—'
                          ) : includedSet.has(id) ? (
                            '已发运'
                          ) : (
                            '未发运'
                          )
                        ) : (
                          <SelectionCell
                            aria-label={'发运 ' + id}
                            checked={includedSet.has(id)}
                            disabled={readOnly || !canShip(order)}
                            title={canShip(order) ? undefined : '未取得完整有效的报价，暂不能发运'}
                            onChange={(e) => select([order], e.target.checked)}
                          />
                        )}
                      </td>
                      <td className="order-plan">
                        <button
                          className="plain expand-order"
                          title={order.plan_no || id}
                          aria-label={
                            (open ? '收起明细 ' : '展开明细 ') +
                            id +
                            (order.plan_no && !id.includes(order.plan_no)
                              ? ' ' + order.plan_no
                              : '')
                          }
                          aria-expanded={open}
                          onClick={() => toggle(id)}
                        >
                          <RightOutlined aria-hidden />
                          <span>{order.plan_no || id}</span>
                        </button>
                        <small className="order-qty">
                          {quantity.toLocaleString('zh-CN')}件 · {order.rows.length}行
                        </small>
                      </td>
                      <td className="receiver" title={id}>
                        <div>
                          <b>{order.hospital_name}</b> <span>{order.center_id}</span>
                        </div>
                        <small>
                          {order.hospital_city} · 申请人：{order.applicant || '—'}
                        </small>
                      </td>
                      <td {...changeMarker(order, 'supplier_id')}>
                        {locked ? (
                          proposal?.supplier_name || order.selected_supplier_id || '—'
                        ) : (
                          <div className="carrier-select">
                            <select
                              aria-label={'承运供应商 ' + id}
                              disabled={rowDisabled}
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
                            <DownOutlined aria-hidden />
                          </div>
                        )}
                      </td>
                      <td>
                        <button
                          className="plain box-summary"
                          data-manual-summary={changedBox || undefined}
                          aria-expanded={open}
                          title={changedBox ? summaryText + ' · 展开查看人工修改' : summaryText}
                          aria-label={summaryText + '，查看箱组 ' + id}
                          onClick={() => toggle(id)}
                        >
                          {summaryText}
                        </button>
                        <div
                          className={
                            'load-rate' + (loadRate != null && loadRate < 0.3 ? ' low' : '')
                          }
                          title={'各温区中单箱最高装载率 ' + utilizationText(loadRate)}
                        >
                          {loadRate != null && (
                            <progress aria-label="装载率" max={1} value={Math.min(1, loadRate)} />
                          )}
                          {zones > 1 && '最高 '}
                          {loadRate == null ? '—' : (loadRate * 100).toFixed(1) + '%'}
                        </div>
                        {zones > 1 && <small>{zones} 个温区 · 分箱发运</small>}
                      </td>
                      <td className="order-cost">
                        <b>{money(order.current_amount)}</b>
                        {pending && draftBase != null && order.current_amount != null && (
                          <small className="preview-change">
                            预览 {Number(order.current_amount) >= Number(draftBase) ? '+' : ''}
                            {money(amountDifference(order.current_amount, draftBase))}
                          </small>
                        )}
                        {order.current_amount != null && (
                          <small
                            className={Number(saving) < 0 ? 'price-gap' : undefined}
                            title={
                              archivedRemaining && !includedSet.has(id)
                                ? '本票未发运，仅展示测算金额'
                                : '与本轮其他参选供应商的最低有效整票报价比较'
                            }
                          >
                            {archivedRemaining && !includedSet.has(id)
                              ? '未计入合计'
                              : saving == null
                                ? '暂无可比报价'
                                : (Number(saving) < 0 ? '超 ' : '省 ') +
                                  money(saving.replace(/^-/, ''))}
                          </small>
                        )}
                      </td>
                      <td className="align-center" aria-busy={!!progress}>
                        {progress ? (
                          <PackingLoader className="order-progress" label={progress} />
                        ) : (
                          <>
                            <span
                              title={warning || proposal?.reasons?.join('；')}
                              className={'order-state' + (alerts.has(id) ? ' warning' : '')}
                            >
                              {statusText(order)}
                            </span>
                            {!locked && warnings[id] && (
                              <button
                                className="plain"
                                onClick={() => setWarnings((w) => ({ ...w, [id]: undefined }))}
                              >
                                保留原值
                              </button>
                            )}
                            {pending ? (
                              <small>调整预览</small>
                            ) : modified(order) ? (
                              <small>已保存</small>
                            ) : null}
                          </>
                        )}
                      </td>
                      <td className="order-tools">
                        <button
                          disabled={
                            busy || simulation.expired || simulation.parameters.mode === 'scalar'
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
                        {!locked &&
                          (modified(order) ? (
                            <button
                              className="reset-order"
                              aria-label="恢复系统推荐"
                              title="恢复系统推荐"
                              disabled={rowDisabled}
                              onClick={() => setResetTarget(order)}
                            >
                              重置
                            </button>
                          ) : (
                            <Dropdown
                              autoFocus
                              trigger={['click']}
                              menu={{
                                items: [
                                  {
                                    key: 'detail',
                                    label: open ? '收起明细' : '展开明细',
                                    onClick: () => toggle(id),
                                  },
                                  {
                                    key: 'reset',
                                    label: '恢复系统推荐',
                                    disabled: rowDisabled,
                                    onClick: () => setResetTarget(order),
                                  },
                                ],
                              }}
                            >
                              <button className="more-actions" aria-label={'更多操作 ' + id}>
                                <MoreOutlined />
                              </button>
                            </Dropdown>
                          ))}
                      </td>
                    </tr>
                    {open && (
                      <OrderDetail
                        order={offerOrder}
                        readOnly={rowDisabled}
                        locked={locked}
                        recheck={async (supplier) => {
                          if (
                            (modified(order) || pending) &&
                            !(await ask('人工指定将替换本票的箱型、箱数和价格，继续复核吗？'))
                          )
                            return;
                          setAdjusting({ order: offerOrder, supplier });
                        }}
                        switchTo={(sid) => void switchSupplier(order, sid)}
                        changeBox={(segment, box) =>
                          changeBox(order, segment, box, segment.box_count)
                        }
                        changeCount={(segment, count) =>
                          changeBox(order, segment, segment.box_id, Number(count))
                        }
                        actions={
                          !locked && (
                            <>
                              {((!proposal && offers.some((p) => canRecheck(offerOrder, p))) ||
                                proposal?.segments.some(
                                  (s) => s.editable && !s.box_parts?.length,
                                )) && (
                                <button
                                  disabled={rowDisabled}
                                  onClick={() => setAdjusting({ order: offerOrder })}
                                >
                                  {!canShip(order)
                                    ? '人工指定'
                                    : hasMixedBoxes
                                      ? '调整箱型和箱数'
                                      : '调整单价'}
                                </button>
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
          </ResultTable>
          {!matches.length && (
            <div className="empty">
              {invalidLimit ? '装载率超出范围，请在订单筛选中输入 0 到 100' : '没有匹配的订单'}{' '}
              <button className="plain" onClick={clearFilters}>
                显示全部
              </button>
            </div>
          )}
        </div>
      </section>

      <Modal
        title="恢复系统推荐？"
        open={!!resetTarget}
        okText="确认恢复"
        cancelText="保留当前方案"
        cancelButtonProps={{ disabled: busy }}
        okButtonProps={{ danger: true, disabled: readOnly }}
        footer={(buttons) => (
          <div className="adjustment-actions">
            {action === 'restore' && (
              <PackingLoader className="adjustment-progress" label="正在恢复" />
            )}
            {buttons}
          </div>
        )}
        onOk={() => void restore()}
        onCancel={() => !busy && setResetTarget(null)}
      >
        <p>
          订单 {resetTarget?.order_id}{' '}
          将恢复首次测算的推荐方案，清除本票已保存和预览中的承运商、箱型、箱数和人工价格调整。
        </p>
        {simulation.parameters.mode !== 'scalar' && (
          <p>只想查看其他摆法？请保留当前方案，在「3D 预览」中选择「重新摆放」。</p>
        )}
      </Modal>
      {reviewed && !locked && (
        <ExportDialog
          batch={reviewed}
          filename={filename}
          close={() => {
            setReviewError('');
            review(undefined);
          }}
          review={{
            error: reviewError || problem,
            excluded: orders.filter((o) => !includedSet.has(o.order_id)),
            pending: simulation.pending_orders ?? {},
            manual: shipping.filter(modified).length,
            scalar: simulation.parameters.mode !== 'enforce_3d',
            busy: action === 'commit',
            disabled: !!problem || isLoading,
            confirm: () => void confirm(),
          }}
        />
      )}
      {exporting && locked && (
        <ExportDialog
          batch={summary}
          archived={simulation}
          filename={filename}
          close={() => setExporting(false)}
        />
      )}
      {view && (
        <PreviewBoundary onClose={() => setView(null)}>
          <PackingViewer order={view} sid={simulation.simulation_id} close={() => setView(null)} />
        </PreviewBoundary>
      )}
      {adjusting ? (
        <AdjustmentDialog
          simulationId={simulationId}
          order={adjusting.order}
          baseAmount={adjusting.order.draft_id ? draftBase : adjusting.order.current_amount}
          selection={
            includedSet.has(adjusting.order.order_id)
              ? { count: included.length, total: isLoading || unavailable ? undefined : current }
              : undefined
          }
          reviewSupplier={adjusting.supplier}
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
    </WorkflowPage>
  );
}
