import { ask } from '@/shared/components/decision';
import { ResizableTable, ResizeHeader } from '@alds/workbench/resizable-table';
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
  PayCircleOutlined,
  TruckOutlined,
  ExclamationCircleOutlined,
} from '@ant-design/icons';
import { PendingOrders } from '@/modules/simulation-results/PendingOrders';

import { WorkflowPage } from './WorkflowPage';
import './results.css';
import { CostStrip } from '@/modules/simulation-results/QuoteComparison';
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
  overload,
  packingMatches,
  peakUtilization,
  proposalOf,
  validBoxCount,
  validLoadLimit,
  utilizationText,
} from '@/modules/simulation-results/selectors';
import { useEffect, useMemo, useCallback, useLayoutEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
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
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PackingLoader,
} from '@/shared/components/AsyncState';
import { ExportDialog } from './ValidationExportPage';
import { hashKey, useQuery, useQueryClient } from '@tanstack/react-query';
import { warehouse } from '@/config/warehouse';
import type { components } from '@/services/generated/api-types';
import { account, selection, API_PREFIX, request, bindReportBatch } from '@/services/httpClient';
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
  const sample = useWorkbenchStore((s) => s.sample);
  const { data: plans = [] } = useQuery({
    queryKey: ['saved-plans', account.id, selection.batch],
    queryFn: () => request<components['schemas']['PlanEntry'][]>(API_PREFIX + '/plans'),
    enabled: !report && !!account.id && !!selection.batch && !sample,
    refetchInterval: 5000,
  });
  useEffect(() => {
    if (!id && plans.length && !sample) useWorkbenchStore.setState({ simulationId: plans[0].id });
  }, [id, plans, sample]);
  return (
    <PlanResults
      key={report ? 'report:' + report : id}
      plans={report ? [] : plans}
      report={report}
    />
  );
}
function PlanResults({
  plans,
  report,
}: {
  plans: components['schemas']['PlanEntry'][];
  report: string | null;
}) {
  const navigate = useNavigate();
  const [routeParams] = useSearchParams();
  const paramsReturn = routeParams.get('from') === 'history' ? '/history' : '/data-preparation';
  const store = useWorkbenchStore();
  const { showToast } = useToast();
  const client = useQueryClient();
  const simulationId = report || store.simulationId;
  const [fresh] = useState(() =>
    report ? undefined : client.getQueryData<SimulationResponse>(['new-simulation', simulationId]),
  );
  const [simulation, setSimulation] = useState<SimulationResponse | null>(fresh ?? null);

  const [view, setView] = useState<OrderResult | null>(null);
  const [resetTarget, setResetTarget] = useState<OrderResult | null>(null);
  const [adjusting, setAdjusting] = useState<{ order: OrderResult; supplier?: string } | null>(
    null,
  );
  const [error, setError] = useState('');
  const [reviewError, setReviewError] = useState('');
  const [action, setAction] = useState<'restore' | 'commit' | { id: string; label: string }>();
  const [savingSelection, setSavingSelection] = useState(false);
  const [selectionConflict, setSelectionConflict] = useState(false);
  const busy = !!action || savingSelection;

  const [editedPositions, setEditedPositions] = useState<number[]>();
  const [edit, setEdit] = useState<{
    before: SimulationResponse;
    body: AdjustmentBody;
    order: OrderResult;
  }>();
  const chosen =
    editedPositions ??
    (simulation?.plan_number
      ? (simulation.positions ?? undefined)
      : !simulation?.committed && store.shipmentDraft?.simulationId === simulationId
        ? store.shipmentDraft.positions
        : undefined);
  const [warnings, setWarnings] = useState<Record<string, ApiError | undefined>>({});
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
  const [analysis, showAnalysis] = useState(false);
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
  const [reviewing, review] = useState(false);
  const [confirmed, setConfirmed] = useState<Shipment>();
  // The table mounts before the parent scroll node. Attach it explicitly even
  // when no shipment is selected and there is no summary query to rerender it.
  const [scroll, setScroll] = useState<HTMLDivElement | null>(null);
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
      setSimulation(loaded);
      setSortView({});
      setSelectionConflict(false);
      setEditedPositions(undefined);
      setEdit(undefined);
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
  const [claimed, setClaimed] = useState<Set<string>>(() => new Set());
  const shipping = useMemo(() => {
    const positions = chosen && new Set(chosen);
    return orders.filter(
      (o) =>
        canShip(o) && !claimed.has(o.order_id) && (!positions || positions.has(o.source_order)),
    );
  }, [orders, chosen, claimed]);
  const overloads = useMemo(() => new Map(orders.map((o) => [o.order_id, overload(o)])), [orders]);
  const orderCosts = useMemo(
    () => new Map(simulation?.cost_summary?.orders?.map((c) => [c.order_id, c])),
    [simulation],
  );

  const shipmentKey = useMemo(() => {
    const queryKey = [
      'shipment',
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
    queryFn: () => shipment(simulationId!, shipping),
    retry: false,
  });
  const excludeClaimed = useCallback(
    (e: unknown) => {
      if (!(e instanceof ApiError) || e.code !== 'TICKET_CONFIRMED' || simulation?.committed)
        return false;
      const ids = new Set(
        e.details.flatMap((d) =>
          d.field === 'order_id' && typeof d.value === 'string' ? [d.value] : [],
        ),
      );
      if (!shipping.some((o) => ids.has(o.order_id))) return false;
      setClaimed((previous) => new Set([...previous, ...ids]));
      setEditedPositions(shipping.filter((o) => !ids.has(o.order_id)).map((o) => o.source_order));
      review(false);
      setReviewError('');
      return true;
    },
    [shipping, simulation?.committed],
  );
  useEffect(() => {
    excludeClaimed(summaryQuery.error);
  }, [summaryQuery.error, excludeClaimed]);
  const summary = confirmed ?? summaryQuery.data;
  const cost = summary?.cost;
  const included = useMemo(
    () => (simulation?.committed ? (summary?.order_ids ?? []) : shipping.map((o) => o.order_id)),
    [simulation?.committed, summary?.order_ids, shipping],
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
  const excludeSelected = filter === 'excluded' ? includedSet : null;
  const filtered = useMemo(
    () =>
      ordered.filter((o) => {
        if (filter === 'alerts' && !alerts.has(o.order_id)) return false;
        if (filter === 'draft' && !o.draft_id && edit?.order.order_id !== o.order_id) return false;
        if (filter === 'modified' && !modified(o)) return false;
        if (excludeSelected?.has(o.order_id)) return false;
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
    [ordered, filter, alerts, excludeSelected, packing, needle, edit?.order.order_id],
  );

  const statusText = useCallback(
    (order: OrderResult) => {
      const rejection = warnings[order.order_id];
      const capacityError = rejection
        ? ['CAPACITY_EXCEEDED', 'VOLUME_CAPACITY'].includes(rejection.code)
        : !!overloads.get(order.order_id);
      if (capacityError) return '超载预警';
      if (rejection || needsReview(order)) return '装箱待复核';
      return alerts.has(order.order_id) ? order.status.text : '正常可发';
    },
    [warnings, overloads, alerts],
  );

  // Only the rows on screen follow the column controls. Shipping always uses the
  // original, independently checked set of complete tickets.
  const columns = useMemo<Record<string, ColumnReader<OrderResult>>>(
    () => ({
      ship: (o) => (includedSet.has(o.order_id) ? '已勾选' : '未勾选'),
      supplier: (o) => proposalOf(o)?.supplier_name || o.selected_supplier_id || '待指定',
      applicant: (o) => o.applicant,
      plan: (o) => o.plan_no || o.order_id,
      center: (o) => o.center_id + ' (' + o.hospital_name + ')',
      status: statusText,
      amount: (o) => (o.current_amount == null ? null : Number(o.current_amount)),
      peak: (o) => peakUtilization(proposalOf(o)?.segments),
      boxes: (o) => boxSummary(proposalOf(o)?.segments).split(' / '),
    }),
    [includedSet, statusText],
  );
  const table = useHeaderFilters(filtered, columns, (reason) => {
    if (reason === 'sort') setAlertsFirst(false);
    resetScroll();
  });
  // Freeze row identities, never the order payloads. Live prices and controls
  // still update while edits would otherwise move a row out of view.
  const matches = useMemo(() => {
    if (pinned) {
      const byId = new Map(orders.map((o) => [o.order_id, o]));
      return pinned.flatMap((id) => byId.get(id) ?? []);
    }
    return table.rows;
  }, [pinned, orders, table.rows]);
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
  const selectable = useMemo(
    () => matches.filter((o) => canShip(o) && !claimed.has(o.order_id)),
    [matches, claimed],
  );
  const selectedMatches = useMemo(
    () => selectable.reduce((n, o) => n + Number(includedSet.has(o.order_id)), 0),
    [selectable, includedSet],
  );
  const pendingCount = useMemo(
    () => Object.keys(simulation?.pending_orders ?? {}).length,
    [simulation?.pending_orders],
  );
  const [dismissedRun, setDismissedRun] = useState<string | null>(null);
  const pendingHidden = pendingCount > 0 && dismissedRun === simulationId;
  const dismissPending = useCallback(() => setDismissedRun(simulationId), [simulationId]);
  const shippingProblem = useMemo(() => {
    if (shipping.some((o) => warnings[o.order_id])) return '调整未生效，请重算或保留原值';
    if (shipping.some((o) => o.draft_id)) return '请先保存或撤销订单调整';
    if (shipping.some((o) => !o.status.complete && !o.status.manual_released))
      return '所选订单存在未解决的异常';
    return '';
  }, [shipping, warnings]);
  function select(items: OrderResult[], checked: boolean) {
    if (!simulationId || simulation?.committed) return;
    const next = new Set(shipping.map((o) => o.source_order));
    for (const { source_order } of items) {
      if (checked) next.add(source_order);
      else next.delete(source_order);
    }
    setEditedPositions([...next]);
  }
  function saveSelection() {
    if (!editedPositions || !simulationId || !simulation) return;
    const positions = editedPositions;
    if (!simulation.plan_number) {
      store.setShipmentDraft(simulationId, positions);
      setEditedPositions(undefined);
      return;
    }

    setSavingSelection(true);
    void request<{ version: number }>(API_PREFIX + '/simulations/' + simulationId + '/selection', {
      method: 'PUT',
      body: { positions, version: simulation.selection_version },
    })
      .then(({ version }) => {
        setEditedPositions(undefined);
        setSimulation((current) =>
          current ? { ...current, positions, selection_version: version } : current,
        );
      })
      .catch((err: unknown) => {
        setSelectionConflict(true);
        showToast(err instanceof Error ? err.message : '勾选未同步，请重新加载', 'error');
      })
      .finally(() => setSavingSelection(false));
  }

  if (!simulationId || error || !simulation) {
    return (
      <WorkflowPage step="results">
        {!simulationId ? (
          <div className="dispatch-panel workflow-empty">
            <EmptyState title="尚未运行模拟。" description="请先在订单核对页运行测算。" />
            <button
              type="button"
              className="workflow-button primary"
              onClick={() => navigate('/simulation-settings')}
            >
              去核对订单
            </button>
          </div>
        ) : error ? (
          <ErrorState message={error} onRetry={() => void load()} />
        ) : (
          <LoadingState label="正在读取模拟结果…" />
        )}
      </WorkflowPage>
    );
  }

  const updateFromAdjustment = (result: AdjustmentResult) => {
    if (!pinned && (alertsFirst || table.sorted)) {
      const ids = matches.map((o) => o.order_id);
      setSortView((current) => (current === sortView ? { pinned: ids } : current));
    }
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

  const previewOrder = async (
    order: OrderResult,
    segment?: SegmentAdjustment,
    supplierId?: string,
  ) => {
    setAction({ id: order.order_id, label: '正在重算' });
    try {
      const body: AdjustmentBody = {
        segments: segment
          ? [...(edit?.body.segments ?? []).filter((s) => s.unit_id !== segment.unit_id), segment]
          : [],
        supplier_id: supplierId ?? edit?.body.supplier_id,
        expected_revision: order.revision,
        draft_id: order.draft_id,
      };
      const result = await previewAdjustment(simulationId, order.order_id, body);
      setEdit({ before: edit?.before ?? simulation, body, order: result.order });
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
      reset_price: false,
    });
  };

  const discardOrder = async (order: OrderResult) => {
    if (edit) {
      // Shipment selection is saved independently of the order preview.
      setSimulation((current) =>
        current
          ? { ...current, orders: edit.before.orders, cost_summary: edit.before.cost_summary }
          : current,
      );
      setEdit(undefined);
      setWarnings((current) => ({ ...current, [order.order_id]: undefined }));
      return;
    }
    if (!order.draft_id) return;
    setAction({ id: order.order_id, label: '正在撤销' });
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
      setAction(undefined);
    }
  };

  const saveOrder = async (order: OrderResult) => {
    setAction({ id: order.order_id, label: '正在保存' });
    try {
      const result = await saveAdjustment(
        simulationId,
        order.order_id,
        edit?.body ?? {
          segments: [],
          expected_revision: order.revision,
          draft_id: order.draft_id,
        },
      );
      setEdit(undefined);
      updateFromAdjustment(result);
      showToast(`订单 ${order.plan_no || order.order_id} 已保存`, 'success');
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setAction(undefined);
    }
  };

  const switchSupplier = async (order: OrderResult, supplierId: string) => {
    if (!supplierId || supplierId === order.selected_supplier_id) {
      return;
    }
    await previewOrder(order, undefined, supplierId);
  };

  const locked = simulation.committed;
  const changed =
    store.origin !== simulation.parameters.default_origin_city ||
    (store.suppliers.length > 0 &&
      (store.suppliers.length !== simulation.parameters.suppliers.length ||
        store.suppliers.some((id) => !simulation.parameters.suppliers.includes(id))));
  const readOnly = busy || selectionConflict || simulation.expired || locked || changed;
  const invalidLimit = !validLoadLimit(packing.above);
  const hasFilters = !!(
    table.filtered ||
    search ||
    filter !== 'all' ||
    packing.multipleDrugs ||
    packing.multipleBoxes ||
    packing.above
  );
  const isLoading = summaryQuery.isFetching && !confirmed;

  const boxes = summary?.boxes.reduce((n, b) => n + b.count, 0) ?? 0;
  const allOpen = matches.length > 0 && matches.every((o) => expanded.has(o.order_id));
  const current = included.length ? money(cost?.current) : money('0');
  const toggleAll = () => {
    const next = new Set(expanded);
    for (const o of matches) {
      if (allOpen) next.delete(o.order_id);
      else next.add(o.order_id);
    }
    expand(next);
    scroll?.scrollTo({ top: 0 });
  };
  const confirm = async () => {
    if (locked) {
      setExporting(true);
      return;
    }
    setAction('commit');
    try {
      setReviewError('');
      if (
        summary?.duplicate &&
        !(await ask(
          '其他批次已确认相同的方案编号、中心编号和收货中心 SAP 编号。请核实是否为独立发运或业务修订。仍要确认吗？',
        ))
      )
        return;
      const batch = await shipment(
        simulationId,
        shipping,
        true,
        simulation.selection_version,
        !!summary?.duplicate,
      );
      setConfirmed(batch);
      review(false);
      store.setShipmentDraft(simulationId);
      setSimulation({ ...simulation, committed: true, committed_at: batch.committed_at });
      setExporting(true);
    } catch (e) {
      if (excludeClaimed(e)) return;
      setReviewError(e instanceof Error ? e.message : String(e));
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
  const problem = locked
    ? ''
    : edit
      ? '请先保存或撤销订单调整'
      : editedPositions
        ? claimed.size
          ? '同源批次已确认 ' + claimed.size + ' 票，已排除，请核对并保存勾选'
          : '请先保存勾选'
        : selectionConflict
          ? '勾选未同步，请重新加载'
          : simulation.expired || (changed && !locked)
            ? '数据已更新，请返回核对页重新测算'
            : !included.length
              ? '请选择发运订单'
              : summaryQuery.error
                ? summaryQuery.error.message
                : shippingProblem;
  return (
    <WorkflowPage
      step="results"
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
          <span>
            <PayCircleOutlined aria-hidden />
            成本优先
          </span>
          {simulation.plan_number &&
            (plans.length > 1 ? (
              <select
                aria-label="切换本批方案"
                className="batch-select"
                value={simulationId}
                disabled={busy}
                onChange={(event) =>
                  useWorkbenchStore.setState({
                    simulationId: event.target.value,
                    shipmentDraft: undefined,
                  })
                }
              >
                {plans.map((p) => (
                  <option value={p.id} key={p.id}>
                    {p.number} · 第 {p.revision} 版 · {p.suppliers.join('、')}
                    {p.report_id ? ' · 已确认' : ''}
                  </option>
                ))}
              </select>
            ) : (
              <span>{simulation.plan_number}</span>
            ))}
          {locked && (
            <span className="workflow-locked">
              <LockOutlined aria-hidden />
              已确认锁定
            </span>
          )}
        </>
      }
      summary={<CostStrip cost={cost} total={current} loading={isLoading} />}
      footer={
        <>
          <button
            className="workflow-button back-review"
            onClick={() => (report ? navigate(paramsReturn) : navigate('/order-verification'))}
          >
            <ArrowLeftOutlined aria-hidden />
            返回
          </button>
          {editedPositions && (
            <button className="workflow-button" disabled={readOnly} onClick={saveSelection}>
              保存勾选
            </button>
          )}
          <div className="workflow-counts">
            <span>
              已勾选{' '}
              <b>
                {included.length} / {orders.length}
              </b>{' '}
              票 · {summary ? boxes : '—'} 箱
            </span>
            <span className="freight-total">
              预计总运费 <b className="num">{current}</b>
            </span>
          </div>
          {problem && <span role="alert">{problem}</span>}
          {selectionConflict && (
            <button className="workflow-button" onClick={() => void load()}>
              重新加载
            </button>
          )}
          <button
            className="workflow-button analysis-button"
            disabled={!summary || isLoading}
            onClick={() => showAnalysis(true)}
          >
            <BarChartOutlined aria-hidden />
            费用分析
          </button>
          <button
            className="workflow-button primary"
            disabled={busy || !!problem || !summary || isLoading}
            onClick={() => (locked ? setExporting(true) : review(true))}
          >
            {locked ? <DownloadOutlined aria-hidden /> : <FileExcelOutlined aria-hidden />}
            {locked ? '下载已确认报表' : '确认方案并导出报表'}
          </button>
        </>
      }
    >
      <PendingOrders
        pending={simulation.pending_orders}
        count={pendingCount}
        included={orders.length}
        hidden={pendingHidden}
        onClose={dismissPending}
      />
      <section className="dispatch-panel portal-sheet">
        <div className="packing-filters" role="group" aria-label="装箱筛选与排序">
          <div className="sheet-title" data-editing={!!edit}>
            <h2>装箱方案明细</h2>
            <output>
              显示 {matches.length} / {orders.length} 票
              {reviewCount > 0 && (
                <span title="展开整票比价可查看仍可能降价的箱型">
                  {' '}
                  · 全批 {reviewCount} 票可能降价
                </span>
              )}
            </output>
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
                        const first = panel.querySelector('select');
                        const last = panel.querySelector('.tool-footer .primary');
                        e.stopPropagation();
                        if (e.target === (e.shiftKey ? first : last)) {
                          e.preventDefault();
                          returnToFilterTrigger();
                        }
                      }}
                    >
                      <div className="tool-panel">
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
                              <option value="all">全部状态 ({orders.length})</option>
                              <option value="alerts">预警 ({alerts.size})</option>
                              <option value="modified">人工调整</option>
                              <option value="draft">待保存</option>
                              <option value="excluded">未选发运</option>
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
                              <input
                                type="checkbox"
                                checked={packing.multipleDrugs}
                                onChange={(e) => {
                                  setPacking({ ...packing, multipleDrugs: e.target.checked });
                                  resetScroll();
                                }}
                              />
                              一票多药
                            </label>
                            <label className="packing-chip" title="按当前方案合计各温区的箱数">
                              <input
                                type="checkbox"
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
                          完成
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
                    className="result-command"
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
              </div>
            </div>
            {!locked && edit && (
              <div className="ticket-actions">
                <button
                  type="button"
                  className="workflow-button"
                  disabled={busy || !edit}
                  onClick={() => edit && void discardOrder(edit.order)}
                >
                  <UndoOutlined aria-hidden />
                  撤销本票修改
                </button>
                <button
                  type="button"
                  className="workflow-button primary"
                  disabled={readOnly || !edit}
                  onClick={() => edit && void saveOrder(edit.order)}
                >
                  <SaveOutlined aria-hidden />
                  保存订单
                </button>
              </div>
            )}
          </div>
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
            <Suspense fallback={<LoadingState label="正在加载费用图表…" />}>
              <CostAnalysis batch={summary} orders={orders} />
            </Suspense>
          )}
        </Modal>
        <div className="portal-scroll decision-scroll" ref={setScroll}>
          <ResizableTable
            initialWidths={[94, '12%', '22%', '12%', '15%', '11%', '9%', '11%']}
            className="result-table"
          >
            <thead>
              <tr>
                <ResizeHeader>
                  <div className="ship-header">
                    <input
                      type="checkbox"
                      aria-label="全选当前筛选结果"
                      disabled={readOnly || !selectable.length}
                      checked={selectable.length > 0 && selectedMatches === selectable.length}
                      ref={(node) => {
                        if (node)
                          node.indeterminate =
                            selectedMatches > 0 && selectedMatches < selectable.length;
                      }}
                      onChange={(e) => select(selectable, e.target.checked)}
                    />
                    {table.header('ship', null, '发运')}
                  </div>
                </ResizeHeader>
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
                  {table.header('status', '状态')}
                </ResizeHeader>
                <ResizeHeader>操作</ResizeHeader>
              </tr>
            </thead>
            <VirtualOrders scroll={scroll} orders={matches}>
              {(order) => {
                const rowDisabled = readOnly || (!!edit && edit.order.order_id !== order.order_id);
                const id = order.order_id,
                  proposal = proposalOf(order),
                  pending = !!order.draft_id || edit?.order.order_id === id,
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
                      <td>
                        <input
                          aria-label={'发运 ' + id}
                          type="checkbox"
                          checked={includedSet.has(id)}
                          disabled={readOnly || claimed.has(id) || !canShip(order)}
                          title={
                            claimed.has(id)
                              ? '同源批次已确认'
                              : canShip(order)
                                ? undefined
                                : '未取得完整有效的报价，暂不能发运'
                          }
                          onChange={(e) => select([order], e.target.checked)}
                        />
                      </td>
                      <td className="order-plan">
                        {claimed.has(id) && <small>已在同源批次确认</small>}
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
                        {order.current_amount != null && (
                          <small
                            className={Number(saving) < 0 ? 'price-gap' : undefined}
                            title="与本轮其他参选供应商的最低有效整票报价比较"
                          >
                            {saving == null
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
                            ) : modified(order) ? (
                              <small>已保存</small>
                            ) : null}
                          </>
                        )}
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
                        {modified(order) ? (
                          <button
                            className="reset-order"
                            aria-label="恢复系统推荐"
                            title="恢复系统推荐"
                            disabled={rowDisabled || pending}
                            onClick={() => setResetTarget(order)}
                          >
                            重置
                          </button>
                        ) : (
                          <Dropdown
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
                                  disabled: rowDisabled || pending,
                                  onClick: () => setResetTarget(order),
                                },
                              ],
                            }}
                          >
                            <button className="more-actions" aria-label={'更多操作 ' + id}>
                              <MoreOutlined />
                            </button>
                          </Dropdown>
                        )}
                      </td>
                    </tr>
                    {open && (
                      <OrderDetail
                        order={offerOrder}
                        readOnly={rowDisabled}
                        recheck={(supplier) =>
                          edit
                            ? showToast('请先保存或撤销本票修改', 'error')
                            : setAdjusting({ order: offerOrder, supplier })
                        }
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
                                  disabled={rowDisabled || !!edit}
                                  onClick={() => setAdjusting({ order: offerOrder })}
                                >
                                  {!order.status.complete
                                    ? '人工指定'
                                    : hasMixedBoxes
                                      ? '调整箱型和箱数'
                                      : '调整单价'}
                                </button>
                              )}
                              {pending && !edit && (
                                <>
                                  <button
                                    disabled={rowDisabled}
                                    onClick={() => void saveOrder(order)}
                                  >
                                    保存订单
                                  </button>
                                  <button
                                    disabled={rowDisabled}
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
          </ResizableTable>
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
          将重新选箱和比价，覆盖本票已保存的承运商、箱型、箱数和人工价格。
        </p>
        {simulation.parameters.mode !== 'scalar' && (
          <p>只想查看其他摆法？请保留当前方案，在「3D 预览」中选择「重新摆放」。</p>
        )}
      </Modal>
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
            busy: action === 'commit',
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
          order={adjusting.order}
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
