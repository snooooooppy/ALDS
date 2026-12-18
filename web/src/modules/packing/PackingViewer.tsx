import { useMemo, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useQuery } from '@tanstack/react-query';
import { useHeaderFilters } from '@/shared/components/TableFilters';
import { packingApi, type PackingPlan as Plan } from '@/services/api';
import { previewLayouts, timeline } from './layouts';
import type { OrderResult } from '@/services/api';
import { materialColors } from './colors';
import Scene, { type Bin } from './Scene';
import './packing.css';

const pct = (value: number) => (value * 100).toFixed(1) + '%';
const labels: Record<string, string> = {
  bounds: '空间边界',
  collision: '货物碰撞',
  rotation: '允许方向',
  same_sku_stack: '仅同款叠放',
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
  const [group, setGroup] = useState(0);
  const [box, setBox] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = overflow;
      node.close();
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
    setGroup(0);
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
    queryKey: ['plans', job],
    enabled: status.data?.status === 'DONE',
    queryFn: () => packingApi.plans(job),
    retry: false,
  });
  const list = plans.data || [];
  const plan =
    list.find((p) => p.plan_id === choice) ||
    list.find((p) => p.selected && (attempt > 0 || p.bins.length)) ||
    list.find((p) => p.bins.length) ||
    list[0];
  const details = useQuery({
    queryKey: ['bins', job, plan?.plan_id],
    enabled: !!plan?.bins.length,
    queryFn: async ({ signal }) => {
      // The local solver uses a single worker. Queue requests here so that each
      // bin has its own timeout and changing supplier cancels the rest.
      const result: Bin[] = [];
      for (const b of plan.bins) {
        signal.throwIfAborted();
        result.push(await packingApi.bin(job, plan.plan_id, b.bin_id, signal));
      }
      return result;
    },
    retry: false,
    staleTime: Infinity,
    gcTime: 30000,
  });
  const groups = useMemo(() => {
    const result = new Map<string, Bin[]>();
    for (const bin of details.data ?? []) {
      const key = JSON.stringify([bin.box_type, bin.temperature]);
      const members = result.get(key) ?? [];
      members.push(bin);
      result.set(key, members);
    }
    return [...result.values()];
  }, [details.data]);
  const originals = group === -1 ? details.data : groups[group];
  const center = order.center_id;
  const issue =
    error ||
    status.error?.message ||
    plans.error?.message ||
    details.error?.message ||
    status.data?.message;
  return createPortal(
    <dialog
      className={'pv' + (full ? ' pv-full' : '')}
      ref={dialog}
      onClick={(e) => {
        if (
          e.target === e.currentTarget &&
          e.clientX < e.currentTarget.getBoundingClientRect().left
        )
          close();
      }}
      onCancel={close}
      aria-label="3D 装箱预览"
    >
      <header>
        <div>
          <strong>3D 装箱仿真核验</strong>{' '}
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
        {groups.length > 1 && (
          <nav aria-label="切换箱组">
            {groups.map(([bin, ...others], i) => (
              <button
                key={bin.bin_id}
                aria-pressed={group === i}
                className={group === i ? 'active' : ''}
                onClick={() => {
                  setGroup(i);
                  setBox(0);
                }}
              >
                箱组 {i + 1}：{bin.box_type} ({bin.temperature}) × {others.length + 1}箱
              </button>
            ))}
            {groups.length > 1 && (
              <button
                className={group === -1 ? 'active' : ''}
                onClick={() => {
                  setGroup(-1);
                  setBox(0);
                }}
              >
                全部箱组
              </button>
            )}
          </nav>
        )}
        <aside className="pv-suppliers">
          <div className="pv-controls">
            <b>供应商方案</b>
            <button
              title="按已保存的箱型、箱数重新搜索摆法，不修改订单和报价"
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
                setGroup(0);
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
                {p.bins.length ? p.bins.length + ' 箱 · 利用率 ' + utilization(p) : p.message}
              </span>
            </button>
          ))}
          {originals && originals.length > 1 && <h4>切换箱体</h4>}
          {originals &&
            originals.length > 1 &&
            originals.map((b, i) => (
              <button
                key={b.bin_id}
                className={'pv-bin' + (i === box ? ' active' : '')}
                aria-pressed={i === box}
                title="查看本箱明细"
                onClick={() => {
                  setBox(i);
                  dialog.current?.scrollTo(0, 0);
                }}
              >
                第 {i + 1} 箱 · {b.box_type}
              </button>
            ))}
        </aside>
        {issue ? (
          <p className="pv-message">{issue}</p>
        ) : originals?.length ? (
          <Inspection
            key={job + ':' + plan.plan_id + ':' + group}
            rows={order.rows}
            originals={originals}
            box={box}
            setBox={setBox}
          />
        ) : (
          <p className="pv-message">
            {details.isFetching
              ? '正在加载全部 ' + plan.bins.length + ' 箱…'
              : plan && !plan.bins.length
                ? plan.status + ' · ' + plan.message
                : '正在计算三维布局 ' + (status.data?.progress || 0) + '%'}
          </p>
        )}
      </div>
    </dialog>,
    document.body,
  );
}
export function Inspection({
  rows,
  originals,
  box,
  setBox,
}: {
  rows: OrderResult['rows'];
  originals: Bin[];
  box: number;
  setBox: (index: number) => void;
}) {
  const { byBox, views, notice } = useMemo(() => previewLayouts(originals), [originals]);
  const [mode, change] = useState(0);
  const bins = views[mode];
  const bin = bins[box];
  const options = byBox[box];
  const m = bin.metrics;
  const { items, starts, stops } = useMemo(() => timeline(bins), [bins]);
  const colors = useMemo(() => materialColors(rows.map((row) => row.sap_code)), [rows]);
  const n = items.length;
  const [step, seek] = useState(n),
    [playing, play] = useState(false),
    [speed, rate] = useState(1);
  const [selection, setSelection] = useState({ box, id: '' }),
    [sku, highlight] = useState(''),
    [isolate, solo] = useState(false);
  const selected = selection.box === box ? selection.id : '';
  const pick = (id: string, index = box) => setSelection({ box: index, id });
  const [layer, filter] = useState(''),
    [cut, slice] = useState(100),
    [walls, shell] = useState(true),
    [view, camera] = useState('等轴'),
    [cog, mark] = useState(false);
  const [byLayer, setByLayer] = useState(false);
  const [page, setPage] = useState(0);
  const [previous, setPrevious] = useState(bins);
  const [previousBox, setPreviousBox] = useState(box);
  if (previousBox !== box) {
    setPreviousBox(box);
    filter('');
    if (selection.box !== box && selection.id) pick('');
    setPage(0);
  }
  if (previous !== bins) {
    setPrevious(bins);
    play(false);
    seek(n);
    pick('');
    filter('');
    slice(100);
    solo(false);
    highlight('');
    setPage(0);
  }
  const duration = 500 / speed;
  const layers = useMemo(() => [...new Set(bin.placements.map((i) => i.position_mm[2]))], [bin]);
  const groupedHeights = bins.some(
    ({ metrics }) =>
      metrics.max_stack_layers != null && (metrics.layer_count ?? 0) > metrics.max_stack_layers,
  );
  const next = byLayer ? (stops.find((v) => v > step) ?? n) : Math.min(step + 1, n);
  const prev = byLayer
    ? (stops[stops.findIndex((v) => v >= step) - 1] ?? 0)
    : Math.max(step - 1, 0);
  // Keep the legend in the same order when the loading sequence changes.
  const quantities = useMemo(() => {
    const counts = new Map<string, number>();
    for (const carton of originals) {
      for (const { sap_code } of carton.placements) {
        counts.set(sap_code, (counts.get(sap_code) ?? 0) + 1);
      }
    }
    return counts;
  }, [originals]);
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
      else {
        seek(next);
        setBox(items[next - 1].box);
      }
    }, duration);
    return () => clearTimeout(timer);
  }, [playing, step, n, duration, next, items, setBox]);
  const go = (i: number) => {
    play(false);
    seek(i);
    setBox(items[Math.max(0, i - 1)].box);
    pick('');
  };
  const localStep = Math.max(0, Math.min(bin.placements.length, step - starts[box]));
  const current =
    bin.placements.find((i) => i.instance_id === selected) || bin.placements[localStep - 1];
  const volume = volumes[localStep] / bin.inner_size_mm.reduce((a, b) => a * b, 1);
  const offset = Math.min(page, Math.max(0, Math.ceil(localStep / 50) - 1)) * 50;
  return (
    <>
      <main aria-busy={false} aria-label={`共 ${bins.length} 箱`}>
        <div className="pv-scene">
          <Scene
            {...{
              bins,
              originals,
              colors,
              box,
              starts,
              setBox,
              step,
              playing: playing && !byLayer,
              duration,
              selected,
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
            空间利用率：<strong>{pct(volume)}</strong> · {bin.placements.length} 件
          </section>
          <section className="pv-modes" role="group" aria-label="摆放方式">
            <button
              className="active"
              disabled={views.length === 1}
              title={views.length === 1 ? notice : '切换到下一种摆放方式'}
              onClick={() => change((i) => (i + 1) % views.length)}
            >
              摆放方式 {mode + 1}/{views.length} <span aria-hidden="true">⇄</span>
            </button>
            <button
              aria-label="还原摆放方式"
              title="还原到打开预览时的摆放方式"
              disabled={mode === 0}
              onClick={() => change(0)}
            >
              还原 <span aria-hidden="true">↺</span>
            </button>
            {notice && <small role="status">{notice}</small>}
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
              solo(false);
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
                solo(false);
                const first = step === n ? (byLayer ? stops[1] : 1) : next;
                seek(first);
                setBox(items[first - 1].box);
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
              onClick={() => {
                highlight(sku === code ? '' : code);
                pick('');
              }}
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
      <aside className="pv-tools">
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
        {bins.length > 1 && (
          <strong className="pv-detail-title">
            第 {box + 1} 箱 · {bin.box_type}
          </strong>
        )}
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
                onChange={(e) => slice(+e.target.value)}
              />
            </label>
            {cut}%
          </div>
          {m.floor_count !== undefined && (
            <>
              <h4>最终摆放 · 静态估算</h4>
              {options.length > 1 && (
                <p className="pv-hint">切换摆法只影响预览，箱型、箱数和报价不变。</p>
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
                          filter(layer === String(l.z_mm) ? '' : String(l.z_mm));
                          slice(100);
                          solo(false);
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
              {options.length < views.length && (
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
        <details className="pv-engineering">
          <summary>货物与逐件清单</summary>
          <select
            aria-label="高亮 SAP"
            value={sku}
            onChange={(e) => {
              highlight(e.target.value);
              pick('');
            }}
          >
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
          {current && (
            <>
              <h4>
                {selected ? '选中货物' : '当前步骤'} · {current.step}
              </h4>
              <strong style={{ color: colors.get(current.sap_code) }}>{current.sap_code}</strong>
              <p>
                编号 {current.instance_id}
                <br />
                尺寸 {current.oriented_size_mm.join(' × ')}
                <br />
                坐标 {current.position_mm.join(', ')}
                <br />
                方向 {current.rotation}
              </p>
            </>
          )}
          <details>
            <summary>逐件清单</summary>
            {localStep > 50 && (
              <>
                <button disabled={!offset} onClick={() => setPage(offset / 50 - 1)}>
                  上一页
                </button>
                <button
                  disabled={offset + 50 >= localStep}
                  onClick={() => setPage(offset / 50 + 1)}
                >
                  下一页
                </button>
              </>
            )}
            {bin.placements.slice(offset, Math.min(localStep, offset + 50)).map((i) => (
              <button className="pv-bin" key={i.instance_id} onClick={() => pick(i.instance_id)}>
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
      <table>
        <thead>
          <tr>
            <th>{table.header('name', '摆放')}</th>
            <th>{table.header('layers', '叠层')}</th>
            <th>{table.header('height', '堆高')}</th>
            <th>{table.header('spread', '柱顶高差')}</th>
            <th>{table.header('center', centerName(bin) + '高度')}</th>
            <th>{table.header('offset', '偏移')}</th>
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
      </table>
      {table.active && (
        <button type="button" onClick={table.reset}>
          清除列筛选和排序
        </button>
      )}
    </>
  );
}
