import { useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from 'react';
import { getSimulation, type OrderResult, type SimulationResponse } from '@/services/api';
import { ApiError } from '@/services/apiError';
import { API_PREFIX, request } from '@/services/httpClient';
import { useToast } from '@/shared/hooks/useToast';
import { canShip } from './selectors';

export function samePositions(left: number[], right: number[]) {
  const set = new Set(left);
  return set.size === right.length && right.every((position) => set.has(position));
}

// An empty saved list is meaningful. A newly released order never expands the original selection.
export function initialRange(simulation: SimulationResponse): SimulationResponse {
  if (simulation.default_positions != null) return simulation;
  return {
    ...simulation,
    default_positions: simulation.orders.filter(canShip).map((order) => order.source_order),
  };
}

export function useShipmentRange(
  simulation: SimulationResponse | null,
  setSimulation: Dispatch<SetStateAction<SimulationResponse | null>>,
) {
  const { showToast } = useToast();
  const [edited, setEdited] = useState<number[]>();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState(false);
  const [unverified, setUnverified] = useState<{ positions: number[]; submitted: number }>();
  const intent = useRef(0);
  const history = useRef<{ before: number[]; intent: number; at: number }[]>([]);
  const inFlight = useRef(false);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const orders = simulation?.orders;
  const baseline = simulation?.positions ?? simulation?.default_positions;
  const selectable = useMemo(() => orders?.filter(canShip) ?? [], [orders]);
  const shipping = useMemo(() => {
    const positions = new Set(edited ?? baseline);
    return selectable.filter((o) => positions.has(o.source_order));
  }, [edited, baseline, selectable]);
  const delta = useMemo(() => {
    const base = new Set(baseline);
    const current = new Set(shipping.map((o) => o.source_order));
    const added = shipping.filter((o) => !base.has(o.source_order));
    const removed = (orders ?? []).filter(
      (o) => base.has(o.source_order) && !current.has(o.source_order),
    );
    return { added, removed };
  }, [shipping, baseline, orders]);
  const dirty =
    !simulation?.committed && !!(unverified || delta.added.length || delta.removed.length);

  function select(items: OrderResult[], checked: boolean) {
    if (!simulation || simulation.committed || conflict) return;
    const before = shipping.map((o) => o.source_order);
    const next = new Set(before);
    for (const item of items) {
      if (checked && canShip(item)) next.add(item.source_order);
      else next.delete(item.source_order);
    }
    if (next.size === before.length) return;
    if (!dirty && !inFlight.current) history.current = [];
    history.current.push({ before, intent: ++intent.current, at: performance.now() });
    setEdited([...next]);
    setError('');
  }

  function undoAfter(lastAdjustment: number) {
    const last = history.current.at(-1);
    if (!last || !dirty || last.at < lastAdjustment || conflict || saving) return false;
    history.current.pop();
    ++intent.current;
    setEdited(last.before);
    setError('');
    return true;
  }

  function reset() {
    history.current = [];
    ++intent.current;
    setEdited(undefined);
    setConflict(false);
    setUnverified(undefined);
    setError('');
  }

  async function save(): Promise<boolean> {
    if (!dirty) return true;
    if (!simulation || conflict || inFlight.current) return false;
    const sid = simulation.simulation_id;
    const positions = unverified?.positions ?? shipping.map((o) => o.source_order);
    const version = simulation.selection_version;
    const submitted = unverified?.submitted ?? intent.current;
    inFlight.current = true;
    setSaving(true);
    setError('');
    try {
      let saved = version;
      let failed: unknown;
      if (!unverified) {
        try {
          const response = await request<{ version: number }>(
            API_PREFIX + '/simulations/' + encodeURIComponent(sid) + '/selection',
            { method: 'PUT', body: { positions, version } },
          );
          saved = response.version;
        } catch (caught) {
          if (
            caught instanceof ApiError &&
            caught.status > 0 &&
            caught.status < 500 &&
            caught.status !== 409
          )
            throw caught;
          failed = caught;
        }
      }
      // After a dropped response, even a second outage must not permit a blind retry.
      if (unverified || failed) {
        let remote: SimulationResponse;
        try {
          remote = await getSimulation(sid);
        } catch {
          if (mounted.current) setUnverified({ positions, submitted });
          throw new Error('暂时无法核实保存结果，请恢复连接后核实发运范围。');
        }
        if (!mounted.current) return false;
        setUnverified(undefined);
        if (
          remote.simulation_id !== sid ||
          remote.committed ||
          (remote.selection_version !== version &&
            (remote.selection_version !== version + 1 ||
              remote.positions == null ||
              !samePositions(positions, remote.positions)))
        ) {
          setConflict(true);
          throw new Error('任务已在其他页面更新。本页勾选已保留，请核对后重新加载。');
        }
        if (remote.selection_version === version)
          throw failed ?? new Error('上次保存没有生效，请重试。');
        saved = remote.selection_version;
      }
      if (!mounted.current) return false;
      setSimulation((current) =>
        current?.simulation_id === sid && !current.committed
          ? { ...current, positions, selection_version: saved }
          : current,
      );
      history.current = history.current.filter((item) => item.intent > submitted);
      const unchanged = intent.current === submitted;
      if (unchanged) setEdited(undefined);
      showToast('已保存发运范围，共 ' + positions.length + ' 票', 'success');
      return unchanged;
    } catch (caught) {
      if (mounted.current) setError(caught instanceof Error ? caught.message : '保存失败，请重试');
      return false;
    } finally {
      inFlight.current = false;
      if (mounted.current) setSaving(false);
    }
  }
  return {
    selectable,
    shipping,
    delta,
    dirty,
    select,
    undoAfter,
    save,
    reset,
    error,
    conflict,
    unverified: !!unverified,
    saving,
    saved: simulation?.positions != null,
    baselineCount: baseline?.length ?? 0,
  };
}
