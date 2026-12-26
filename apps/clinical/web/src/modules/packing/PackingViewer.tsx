import { ResizableTable, ResizeHeader } from '@alds/workbench/resizable-table';
import { useMemo, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useQuery } from '@tanstack/react-query';
import { useHeaderFilters } from '@alds/workbench/table';
import { LoadingState, PackingLoader } from '@/shared/components/AsyncState';
import { packingApi, type PackingPlan as Plan } from '@/services/api';
import { usePreview } from './usePreview';
import { belowCut, originalSize, show } from './sceneModel';
import { previewLayouts, timeline } from './layouts';
import type { OrderResult } from '@/services/api';
import { materialColors } from '@alds/packing/colors';
import Scene, { type Bin } from './Scene';
import './packing.css';

const pct = (value: number) => (value * 100).toFixed(1) + '%';
const labels: Record<string, string> = {
  bounds: '空间边界',
  collision: '货物碰撞',
  rotation: '允许方向',
  aligned_stack: '上下底面对齐',
  single_support: '单盒完整承托',
  top_loading: '从箱顶逐件装入',
  support: '底面支撑',
  weight: '最大载荷',
  center_of_gravity: '重心偏移',
  coolant: '顶部预留',
};
function centerName(bin: Bin) {
  return bin.metrics.center_of_gravity_mm ? '重心' : '体积中心';
}
function utilization(plan: Plan) {
  const volumes = plan.bins.map((b) => b.inner_size_mm.reduce((x, y) => x * y, 1));
  return pct(
    plan.bins.reduce((v, b, i) => v + volumes[i] * b.metrics.geometric_utilization, 0) /
      volumes.reduce((a, b) => a + b, 0),
  );
}
export default function PackingViewer({
  sid,
  order,
  close,
}: {
  sid: string;
  order: OrderResult;
  close: () => void;
}) {
  const [attempt, retry] = useState(0);
  const [job, setJob] = useState('');
  const [error, setError] = useState('');
  const [full, maximize] = useState(false);
  const [choice, choose] = useState('');
  const [box, setBox] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const node = dialog.current!;
    const opener = document.activeElement;
    node.showModal();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = overflow;
      node.close();
      if (opener instanceof HTMLElement && opener.isConnected)
        opener.focus({ preventScroll: true });
    };
  }, []);
  useEffect(() => {
    let disposed = false,
      id = '';
    const release = () => {
      if (id) void packingApi.cancel(id).catch(() => {});
    };
    setError('');
    setJob('');
    choose('');
    setBox(0);
    const timer = setTimeout(
      () =>
        void packingApi
          .start(sid, order, attempt > 0)
          .then((r) => {
            id = r.job_id;
            if (disposed) release();
            else setJob(id);
          })
          .catch((e) => {
            if (!disposed) setError(String(e));
          }),
      0,
    );
    return () => {
      clearTimeout(timer);
      disposed = true;
      release();
    };
  }, [sid, order, attempt]);
  const status = useQuery({
    queryKey: ['packing', job],
    enabled: !!job,
    queryFn: () => packingApi.status(job),
    retry: false,
    refetchInterval: (q) => (q.state.data?.status === 'RUNNING' ? 500 : false),
  });
  const plans = useQuery({
    queryKey: ['plans', job, status.data?.status],
    enabled: !!job && !!status.data && status.data.status !== 'ERROR',
    placeholderData: (previous, query) => (query?.queryKey[1] === job ? previous : undefined),
    refetchInterval: status.data?.status === 'RUNNING' ? 250 : false,
    queryFn: () => packingApi.plans(job),
    retry: false,
  });
  const list = plans.data || [];
  const plan =
    list.find((p) => p.plan_id === choice) ||
    list.find((p) => p.selected && (attempt > 0 || p.bins.length)) ||
    list.find((p) => p.bins.length) ||
    list[0];
  const billed = useQuery({
    queryKey: ['original', job, plan?.plan_id],
    enabled: !!plan?.bins.length,
    queryFn: ({ signal }) => packingApi.original(job, plan.plan_id, signal),
    retry: false,
    staleTime: Infinity,
    gcTime: 30000,
  });
  const cartons = billed.data ?? [];
  const active = cartons[box];
  const details = usePreview(job, plan?.plan_id, active, attempt === 0);
  const progress = details.isFetching
    ? '正在优化摆放，当前为原方案'
    : details.isSearching
      ? '正在比较更多摆法…'
      : status.data?.status === 'RUNNING'
        ? '正在计算其他方案…'
        : '';
  const center = order.center_id;
  const issue =
    error ||
    status.error?.message ||
    plans.error?.message ||
    billed.error?.message ||
    details.error?.message ||
    status.data?.message;
  return createPortal(
    <dialog
      className={'pv' + (full ? ' pv-full' : '')}
      ref={dialog}
      onClick={(e) => {
        if (e.target !== e.currentTarget) return;
        const bounds = e.currentTarget.getBoundingClientRect();
        if (
          e.clientX < bounds.left ||
          e.clientX > bounds.right ||
          e.clientY < bounds.top ||
          e.clientY > bounds.bottom
        )
          close();
      }}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      aria-label="3D 装箱预览"
    >
      <header>
        <div>
          <strong>3D 装箱预览{order.draft_id && ' · 调整预览'}</strong>{' '}
          <b>
            {order.plan_no || order.order_id}
            {center && ' · ' + center}
            {order.hospital_name && ' (' + order.hospital_name + ')'}
          </b>
        </div>
        <button className="pv-expand" onClick={() => maximize(!full)}>
          {full ? '还原' : '全屏'}
        </button>
        <button aria-label="关闭" onClick={close}>
          ×
        </button>
      </header>
      <div className="pv-layout">
        {cartons.length > 1 && (
          <nav aria-label="切换箱体">
            {cartons.map((bin, i) => (
              <button
                key={bin.bin_id}
                aria-pressed={box === i}
                className={box === i ? 'active' : ''}
                onClick={() => setBox(i)}
              >
                第 {i + 1} 箱 · {bin.box_type}（{bin.temperature}）
              </button>
            ))}
          </nav>
        )}
        <aside className="pv-suppliers">
          <div className="pv-controls">
            <b>供应商方案</b>
            <button
              title="按当前箱型、箱数重新搜索摆法，不修改订单和报价"
              disabled={!list.length && !issue}
              onClick={() => retry((x) => x + 1)}
            >
              重新摆放
            </button>
          </div>
          {attempt > 0 && <p className="pv-hint">仅预览摆法，已保存的方案和费用不变。</p>}
          {list.map((p) => (
            <button
              className={'pv-plan' + (p === plan ? ' active' : '')}
              key={p.plan_id}
              onClick={() => {
                choose(p.plan_id);
                setBox(0);
                dialog.current?.scrollTo(0, 0);
              }}
            >
              <strong>
                {p.supplier}
                {p.selected ? ' · 当前' : p.alternative ? ' · 备选' : ''}
              </strong>

              <b>{p.amount !== null ? '¥ ' + p.amount : '未计价'}</b>
              <span>
                {p.bins.length
                  ? p.bins.length + ' 箱 · 整票空间利用率 ' + utilization(p)
                  : p.message}
              </span>
            </button>
          ))}
        </aside>
        {issue ? (
          <p className="pv-message">{issue}</p>
        ) : active ? (
          <Inspection
            key={job + ':' + plan.plan_id + ':' + active.bin_id}
            rows={order.rows}
            original={details.initial ?? active}
            improved={details.improved}
            progress={progress}
            box={box}
            total={cartons.length}
          />
        ) : (
          <div className="pv-message">
            {plan && !plan.bins.length ? (
              <>
                <p>
                  {plan.status} · {plan.message}
                </p>
                {progress && <PackingLoader label={progress} />}
              </>
            ) : status.data?.status === 'DONE' && !plans.isFetching && !billed.isFetching ? (
              '暂无装箱方案'
            ) : (
              <LoadingState
                label={
                  billed.isFetching
                    ? '正在加载全部 ' + plan.bins.length + ' 箱…'
                    : status.data?.status === 'DONE'
                      ? '正在加载装箱方案…'
                      : '正在计算三维布局 ' + (status.data?.progress || 0) + '%'
                }
              />
            )}
          </div>
        )}
      </div>
    </dialog>,
    document.body,
  );
}
export function Inspection({
  rows,
  original: initial,
  improved,
  progress,
  box,
  total,
}: {
  rows: OrderResult['rows'];
  original: Bin;
  improved?: Bin;
  progress?: string;
  box: number;
  total: number;
}) {
  // Once the user touches the viewer, even the first asynchronous response
  // must wait for explicit acceptance before replacing the visible layout.
  const [pinned, pin] = useState<Bin>();
  const original = pinned ?? initial;
  const update = improved ?? initial;
  const offer = original !== update && !!update.layouts?.variant_2;
  const hold = () => pin(original);
  const interaction = { onPointerDownCapture: hold, onWheelCapture: hold, onKeyDownCapture: hold };
  const options = useMemo(() => previewLayouts(original), [original]);
  const [mode, change] = useState(0);
  const bin = options[mode] ?? options[0];
  const notice = options.length === 1 ? '暂无其他可行摆法' : '';
  const m = bin.metrics;
  const stops = useMemo(() => timeline(bin), [bin]);
  const colors = useMemo(() => materialColors(rows.map((row) => row.sap_code)), [rows]);
  const n = bin.placements.length;
  const [step, seek] = useState(n),
    [playing, play] = useState(false),
    [speed, rate] = useState(1);
  const [selected, setSelection] = useState(''),
    [sku, highlight] = useState(''),
    [isolate, solo] = useState(false);
  const inspector = useRef<HTMLDetailsElement>(null);
  function pick(id: string) {
    if (id) {
      play(false);
      if (inspector.current) inspector.current.open = true;
      const item = bin.placements.find((p) => p.instance_id === id);
      if (sku && item && item.sap_code !== sku) highlight(item.sap_code);
    }
    setSelection(id);
  }
  function focusSku(code: string) {
    highlight(code);
    if (!code) solo(false);
    pick('');
    setPage(0);
    if (code && inspector.current) inspector.current.open = true;
  }
  const [layer, filter] = useState(''),
    [cut, slice] = useState(100),
    [walls, shell] = useState(true),
    [view, camera] = useState('等轴'),
    [cog, mark] = useState(false);
  const [byLayer, setByLayer] = useState(false);
  const [page, setPage] = useState(0);
  const [previous, setPrevious] = useState(original);
  const [previousMode, setPreviousMode] = useState(mode);
  if (previous !== original || previousMode !== mode) {
    if (previous !== original) change(0);
    setPrevious(original);
    setPreviousMode(mode);
    play(false);
    seek(n);
    pick('');
    filter('');
    slice(100);
    setPage(0);
  }
  const duration = 500 / speed;
  const layers = useMemo(() => [...new Set(bin.placements.map((i) => i.position_mm[2]))], [bin]);
  const groupedHeights = m.max_stack_layers != null && (m.layer_count ?? 0) > m.max_stack_layers;
  const next = byLayer ? (stops.find((v) => v > step) ?? n) : Math.min(step + 1, n);
  const prev = byLayer
    ? (stops[stops.findIndex((v) => v >= step) - 1] ?? 0)
    : Math.max(step - 1, 0);
  // Keep the legend in the same order when the loading sequence changes.
  const quantities = useMemo(() => {
    const counts = new Map<string, number>();

    for (const { sap_code } of original.placements) {
      counts.set(sap_code, (counts.get(sap_code) ?? 0) + 1);
    }
    return counts;
  }, [original]);
  const skus = [...quantities.keys()];
  const volumes = useMemo(() => {
    const sums = [0];
    for (const i of bin.placements)
      sums.push(sums[sums.length - 1] + i.oriented_size_mm.reduce((a, b) => a * b, 1));
    return sums;
  }, [bin]);
  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => {
      if (step === n) play(false);
      else seek(next);
    }, duration);
    return () => clearTimeout(timer);
  }, [playing, step, n, duration, next]);
  const go = (i: number) => {
    play(false);
    seek(i);

    pick('');
  };
  // Cache the visible prefix sizes so playback need not refilter the box at every step.
  const { inspected, counts } = useMemo(() => {
    if (!sku && !layer && cut === 100) return { inspected: bin.placements };
    const counts = [0];
    const inspected = bin.placements.filter((item) => {
      const visible = show(item, { sku, isolate: !!sku, layer }) && belowCut(item, bin, cut);
      counts.push(counts[counts.length - 1] + Number(visible));
      return visible;
    });
    return { inspected, counts };
  }, [bin, sku, layer, cut]);
  const count = counts?.[step] ?? step;
  const chosen = selected
    ? inspected.find((item, index) => index < count && item.instance_id === selected)
    : undefined;
  const current = chosen ?? inspected[count - 1];
  const volume = volumes[step] / bin.inner_size_mm.reduce((a, b) => a * b, 1);
  const offset = Math.min(page, Math.max(0, Math.ceil(count / 50) - 1)) * 50;
  return (
    <>
      <main {...interaction} aria-busy={false} aria-label={`第 ${box + 1} 箱，共 ${total} 箱`}>
        <div className="pv-scene">
          <Scene
            {...{
              bin,
              colors,
              step,
              playing: playing && !byLayer,
              duration,
              selected: chosen?.instance_id ?? '',
              pick,
              sku,
              isolate,
              cut,
              layer,
              walls,
              view,
              cog,
            }}
          />
          <section className="pv-hud">
            <b>
              箱型规格：{bin.box_type}（内体积 {bin.billing_volume_l} L）
            </b>
            <div>
              内径尺寸：{bin.inner_size_mm.map((d) => d / 10).join(' × ')} cm · 温区：
              {bin.temperature}
            </div>
            本箱空间利用率：<strong>{pct(volume)}</strong> · {step} / {bin.placements.length} 件
          </section>
          <section className="pv-modes" role="group" aria-label="摆放方式">
            <button
              className="active"
              disabled={options.length === 1}
              title={options.length === 1 ? notice : '切换到下一种摆放方式'}
              onClick={() => change((i) => (i + 1) % options.length)}
            >
              摆放方式 {mode + 1}/{options.length} <span aria-hidden="true">⇄</span>
            </button>
            <button
              aria-label="还原摆放方式"
              title="还原到打开预览时的摆放方式"
              disabled={mode === 0}
              onClick={() => change(0)}
            >
              还原 <span aria-hidden="true">↺</span>
            </button>
            {offer && (
              <button className="pv-improvement active" onClick={() => pin(update)}>
                {improved || update.recommended_mode !== 'variant_1'
                  ? '查看更优摆法'
                  : '查看可选摆法'}
              </button>
            )}
            {progress ? (
              <small className="pv-preview-status">
                <PackingLoader label={progress} />
              </small>
            ) : (
              !offer && notice && <small role="status">{notice}</small>
            )}
          </section>
          <small className="pv-tip">左键旋转 · 滚轮缩放</small>
        </div>
        <div className="pv-controls pv-player">
          <select
            aria-label="播放方式"
            value={byLayer ? 'layers' : 'items'}
            onChange={(e) => {
              setByLayer(e.target.value === 'layers');
              go(0);
              filter('');
              slice(100);
            }}
          >
            <option value="items">逐件演示</option>
            <option value="layers">{groupedHeights ? '按高度演示' : '逐层演示'}</option>
          </select>
          <button aria-label="空箱" title="空箱" onClick={() => go(0)}>
            Ⅰ◀
          </button>
          <button aria-label="上一步" title="上一步" onClick={() => go(prev)}>
            上一步
          </button>
          <button
            className="active"
            aria-label={playing ? '暂停' : '播放'}
            onClick={() => {
              if (!playing) {
                pick('');
                slice(100);
                filter('');
                const first = step === n ? (byLayer ? stops[1] : 1) : next;
                seek(first);
              }
              play(!playing);
            }}
          >
            {playing ? '暂停' : '▶  自动演示'}
          </button>
          <button aria-label="下一步" title="下一步" onClick={() => go(next)}>
            下一步
          </button>
          <button aria-label="最终布局" title="最终布局" onClick={() => go(n)}>
            ▶Ⅰ
          </button>
          <div className="pv-progress">
            <input
              aria-label="装箱步骤"
              style={{ flex: 1, minWidth: 60 }}
              type="range"
              min={0}
              max={byLayer ? stops.length - 1 : n}
              value={byLayer ? stops.findIndex((v) => v >= step) : step}
              onChange={(e) => go(byLayer ? stops[+e.target.value] : +e.target.value)}
            />
            {byLayer
              ? stops.findIndex((v) => v >= step) +
                '/' +
                (stops.length - 1) +
                (groupedHeights ? ' 组' : ' 层')
              : step + ' / ' + n + ' 件'}
          </div>
          <select aria-label="播放速度" value={speed} onChange={(e) => rate(+e.target.value)}>
            {[0.5, 1, 2, 4].map((s) => (
              <option key={s} value={s}>
                {s}×
              </option>
            ))}
          </select>
        </div>
        <div className="pv-legend">
          {skus.map((code) => (
            <button
              key={code}
              aria-pressed={sku === code}
              onClick={() => focusSku(sku === code ? '' : code)}
            >
              <i style={{ background: colors.get(code) }} />
              <b>
                {rows.find((row) => row.sap_code === code)?.drug_name} ×{quantities.get(code)}
              </b>{' '}
              <small>{code}</small>
            </button>
          ))}
        </div>
      </main>
      <aside {...interaction} className="pv-tools">
        <h4>查看角度</h4>
        <div className="pv-controls">
          {['等轴', '俯视', '正视', '侧视'].map((v) => (
            <button
              key={v}
              aria-pressed={view.split(':')[0] === v}
              className={view.split(':')[0] === v ? 'active' : ''}
              onClick={() => camera(v + ':' + Date.now())}
            >
              {v}
            </button>
          ))}
          <label>
            <input type="checkbox" checked={walls} onChange={() => shell(!walls)} />
            外壳
          </label>
          <select
            aria-label="分层"
            value={layer}
            onChange={(e) => {
              play(false);
              seek(n);
              pick('');
              setPage(0);
              filter(e.target.value);
              slice(100);
              if (e.target.value) camera('俯视:' + Date.now());
            }}
          >
            <option value="">全部层</option>
            {layers.map((z, i) => (
              <option key={z} value={z}>
                {groupedHeights ? '底面 ' : '第 ' + (i + 1) + ' 层 · '}
                {z} mm
              </option>
            ))}
          </select>
        </div>
        {total > 1 && (
          <strong className="pv-detail-title">
            第 {box + 1} 箱 · {bin.box_type}
          </strong>
        )}
        {bin.layout_warning && (
          <p role="alert" className="pv-caution">
            {bin.layout_warning}
          </p>
        )}
        <p className="pv-hint">
          空间利用率按箱子内体积计算，随演示进度变化。结果表展示按有效容积计算的最高单箱装载率。
          {options.length > 1 && '切换摆法不改变箱型、箱数和报价。'}
        </p>
        <details className="pv-engineering">
          <summary>摆放与空间参数</summary>{' '}
          <div className="pv-controls">
            <label>
              水平剖切{' '}
              <input
                type="range"
                min="0"
                max="100"
                value={cut}
                onChange={(e) => {
                  pick('');
                  setPage(0);
                  slice(+e.target.value);
                }}
              />
            </label>
            {cut}%
          </div>
          {m.floor_count !== undefined && (
            <>
              <h4>最终摆放 · 静态估算</h4>

              {m.side_contact_ratio !== undefined && (
                <>
                  <div className="pv-check">
                    侧面接触率<strong>{pct(m.side_contact_ratio)}</strong>
                  </div>
                  <div className="pv-check">
                    上层无相邻支撑<strong>{m.isolated_upper_count} 件</strong>
                  </div>
                  <div className="pv-check">
                    相邻柱顶最大高差<strong>{m.adjacent_step_mm} mm</strong>
                  </div>
                  <div className="pv-check" title="整组货物沿箱长或箱宽方向的剩余空间，取较大值">
                    水平余隙<strong>{m.lateral_clearance_mm} mm</strong>
                  </div>
                  {!!(m.lateral_clearance_mm || m.isolated_upper_count) && (
                    <p className="pv-caution">
                      存在水平余隙或孤立堆叠，运输时可能滑移。请复核固定条件。
                    </p>
                  )}
                </>
              )}
              {m.layers && (
                <>
                  <div className="pv-check">
                    单列最多堆叠<strong>{m.max_stack_layers ?? m.layer_count} 层</strong>
                  </div>
                  <div className="pv-check" title="各层占地面积之和除以各层包围矩形面积之和">
                    层内空隙率<strong>{pct(1 - (m.compactness ?? 1))}</strong>
                  </div>
                  <details className="pv-layers">
                    <summary>按底面高度分组 · 点击俯视</summary>
                    {m.layers.map((l) => (
                      <button
                        type="button"
                        key={l.z_mm}
                        aria-pressed={layer === String(l.z_mm)}
                        className={layer === String(l.z_mm) ? 'active' : ''}
                        onClick={() => {
                          play(false);
                          seek(n);
                          pick('');
                          setPage(0);
                          filter(layer === String(l.z_mm) ? '' : String(l.z_mm));
                          slice(100);
                          camera('俯视:' + Date.now());
                        }}
                      >
                        {l.z_mm} mm · {l.count} 件 · {pct(l.coverage)}
                      </button>
                    ))}
                  </details>
                </>
              )}
              <div className="pv-check">
                落底件数
                <strong>
                  {m.floor_count} / {bin.placements.length} 件
                </strong>
              </div>
              <div className="pv-check">
                底面覆盖率<strong>{pct(m.floor_ratio ?? 0)}</strong>
              </div>
              <div className="pv-check">
                堆放高度<strong>{m.height_mm} mm</strong>
              </div>
              {m.column_height_spread_mm !== undefined && (
                <div className="pv-check" title="最高一列与最低一列货物的顶部高度之差，不计空地">
                  柱顶高差<strong>{m.column_height_spread_mm} mm</strong>
                </div>
              )}
              <div className="pv-check">
                {centerName(bin)}高度
                <strong>{m.center_height_mm?.toFixed(1)} mm</strong>
              </div>
              <div className="pv-check">
                {centerName(bin)}水平偏移
                <strong>{m.offset_mm?.toFixed(1)} mm</strong>
              </div>
              {!m.center_of_gravity_mm && <p className="pv-caution">重量不全，按体积估算。</p>}
            </>
          )}
          {options.length > 1 && (
            <details className="pv-compare">
              <summary>同箱对比 · 毫米</summary>
              {options.length < options.length && (
                <p className="pv-hint">
                  本箱共 {options.length} 种摆法，当前为方式 {(mode % options.length) + 1}。
                </p>
              )}
              <LayoutComparison key={box} bin={bin} options={options} />
            </details>
          )}
        </details>
        <details className="pv-engineering">
          <summary>校验明细</summary>
          <div className="pv-check">
            装箱引擎<span>{bin.engine}</span>
          </div>
          {Object.entries(bin.checks)
            .filter(([k]) => k !== 'uniform_rotation')
            .map(([k, v]) => (
              <div className="pv-check" key={k}>
                {labels[k] || k}
                <span style={{ color: v === 'PASS' ? '#13765c' : '#996411' }}>
                  {v === 'PASS' ? '✓ 通过' : '未验证'}
                </span>
              </div>
            ))}
          <p className="pv-caution">静态校验未考虑手部操作空间、运输振动和滑移。</p>
          {bin.metrics.center_of_gravity_mm && (
            <label>
              <input type="checkbox" checked={cog} onChange={() => mark(!cog)} />
              显示最终重心 · {bin.metrics.packed_weight_g} g
            </label>
          )}
        </details>
        <details className="pv-engineering" ref={inspector}>
          <summary>货物与逐件清单</summary>
          <select aria-label="高亮 SAP" value={sku} onChange={(e) => focusSku(e.target.value)}>
            <option value="">全部产品</option>
            {skus.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
          <label>
            <input
              type="checkbox"
              disabled={!sku}
              checked={isolate}
              onChange={() => solo(!isolate)}
            />
            仅显示选中 SAP
          </label>
          {current ? (
            <>
              <h4>
                {chosen ? '选中货物' : sku || layer || cut < 100 ? '筛选结果' : '当前步骤'} ·{' '}
                {current.step}
              </h4>
              <strong style={{ color: colors.get(current.sap_code) }}>{current.sap_code}</strong>
              <p>
                编号 {current.instance_id}
                <br />
                原始尺寸 {originalSize(current).join(' × ')} mm
                <br />
                摆放尺寸 {current.oriented_size_mm.join(' × ')} mm
                <br />
                坐标 {current.position_mm.join(', ')} mm
                <br />
                方向 {current.rotation}
              </p>
            </>
          ) : (
            <p role="status">当前箱体和步骤下没有符合筛选条件的货物。</p>
          )}
          <details>
            <summary>逐件清单</summary>
            {count > 50 && (
              <>
                <button disabled={!offset} onClick={() => setPage(offset / 50 - 1)}>
                  上一页
                </button>
                <button disabled={offset + 50 >= count} onClick={() => setPage(offset / 50 + 1)}>
                  下一页
                </button>
              </>
            )}
            {inspected.slice(offset, Math.min(count, offset + 50)).map((i) => (
              <button
                className={chosen?.instance_id === i.instance_id ? 'pv-bin active' : 'pv-bin'}
                key={i.instance_id}
                aria-pressed={chosen?.instance_id === i.instance_id}
                onClick={() => pick(i.instance_id)}
              >
                {i.step} · {i.sap_code}
              </button>
            ))}
          </details>
        </details>
      </aside>
    </>
  );
}

function LayoutComparison({ bin, options }: { bin: Bin; options: Bin[] }) {
  const table = useHeaderFilters(
    options.map((option, index) => ({ index, option })),
    {
      name: (r) => '方式 ' + (r.index + 1),
      layers: (r) => r.option.metrics.max_stack_layers ?? r.option.metrics.layer_count,
      height: (r) => r.option.metrics.height_mm,
      spread: (r) => r.option.metrics.column_height_spread_mm,
      center: (r) => r.option.metrics.center_height_mm?.toFixed(1),
      offset: (r) => r.option.metrics.offset_mm?.toFixed(1),
    },
  );
  return (
    <>
      <ResizableTable>
        <thead>
          <tr>
            <ResizeHeader>{table.header('name', '摆放')}</ResizeHeader>
            <ResizeHeader>{table.header('layers', '叠层')}</ResizeHeader>
            <ResizeHeader>{table.header('height', '堆高')}</ResizeHeader>
            <ResizeHeader>{table.header('spread', '柱顶高差')}</ResizeHeader>
            <ResizeHeader>{table.header('center', centerName(bin) + '高度')}</ResizeHeader>
            <ResizeHeader>{table.header('offset', '偏移')}</ResizeHeader>
          </tr>
        </thead>
        <tbody>
          {table.rows.map(({ option, index }) => (
            <tr
              key={index}
              aria-current={bin === option}
              className={bin === option ? 'pv-chosen' : ''}
            >
              <td>方式 {index + 1}</td>
              <td>{option.metrics.max_stack_layers ?? option.metrics.layer_count}</td>
              <td>{option.metrics.height_mm}</td>
              <td>{option.metrics.column_height_spread_mm ?? '—'}</td>
              <td>{option.metrics.center_height_mm?.toFixed(1) ?? '—'}</td>
              <td>{option.metrics.offset_mm?.toFixed(1)}</td>
            </tr>
          ))}
        </tbody>
      </ResizableTable>
      {table.active && (
        <button type="button" onClick={table.reset}>
          清除列筛选和排序
        </button>
      )}
    </>
  );
}
