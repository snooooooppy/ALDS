import { useMemo, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useQuery, keepPreviousData, useQueryClient } from '@tanstack/react-query';
import { request } from '@/services/httpClient';
import { modes, selectLayout, type Mode } from './layouts';
import { withPreviewLayouts } from './localLayouts';
import type { OrderResult, SimulationParameters } from '@/services/api';
import { tint } from './colors';
import Scene, { type Bin } from './Scene';
import './packing.css';

type Plan = {
  plan_id: string;
  supplier: string;
  selected: boolean;
  alternative?: boolean;
  amount: string | null;
  status: string;
  message?: string;
  bins: Bin[];
};
type Status = { progress: number; status: string; message?: string };
const root = '/api/v1/packing-jobs/';
const pct = (value: number) => (value * 100).toFixed(1) + '%';
const labels: Record<string, string> = {
  bounds: '空间边界',
  collision: '货物碰撞',
  rotation: '允许方向',
  support: '底面支撑',
  weight: '最大载荷',
  center_of_gravity: '重心偏移',
  coolant: '顶部预留',
};
function utilization(plan: Plan) {
  const volumes = plan.bins.map((b) => b.inner_size_mm.reduce((x, y) => x * y, 1));
  return pct(
    plan.bins.reduce((v, b, i) => v + volumes[i] * b.metrics.geometric_utilization, 0) /
      volumes.reduce((a, b) => a + b, 0),
  );
}
export default function PackingViewer({
  sid,
  rules,
  order,
  close,
}: {
  sid: string;
  rules?: SimulationParameters['rules'];
  order: OrderResult;
  close: () => void;
}) {
  const [attempt, retry] = useState(0);
  const [job, setJob] = useState('');
  const [error, setError] = useState('');
  const [full, maximize] = useState(false);
  const [choice, choose] = useState('');
  const [box, setBox] = useState(0);
  const [preference, setPreference] = useState<Mode>('balanced');
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  useEffect(() => {
    let disposed = false,
      id = '';
    const release = () => {
      if (id) void request(root + id, { method: 'DELETE' }).catch(() => {});
    };
    const url =
      '/api/v1/simulations/' +
      sid +
      '/orders/' +
      encodeURIComponent(order.order_id) +
      '/packing-jobs?revision=' +
      order.revision +
      '&deep=' +
      (attempt > 0);
    setError('');
    setJob('');
    choose('');
    setBox(0);
    const timer = setTimeout(
      () =>
        void request<{ job_id: string }>(url, { method: 'POST' })
          .then((r) => {
            id = r.job_id;
            if (disposed) release();
            else setJob(id);
          })
          .catch((e) => setError(String(e))),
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
    queryFn: () => request<Status>(root + job),
    retry: false,
    refetchInterval: (q) => (q.state.data?.status === 'RUNNING' ? 500 : false),
  });
  const plans = useQuery({
    queryKey: ['plans', job],
    enabled: status.data?.status === 'DONE',
    queryFn: () => request<Plan[]>(root + job + '/plans'),
    retry: false,
  });
  const list = plans.data || [];
  const plan = list.find((p) => p.plan_id === choice) || list.find((p) => p.bins.length) || list[0];
  const summary = plan?.bins[box];
  const cache = useQueryClient();
  const bin = useQuery({
    queryKey: ['bin', job, plan?.plan_id, summary?.bin_id],
    enabled: !!summary,
    queryFn: () => request<Bin>(root + job + '/plans/' + plan.plan_id + '/bins/' + summary.bin_id),
    retry: false,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    gcTime: 30000,
  });
  useEffect(() => {
    const inactive = cache
      .getQueryCache()
      .findAll({ queryKey: ['bin', job], type: 'inactive' })
      .sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt);
    inactive.slice(2).forEach((q) => cache.removeQueries({ queryKey: q.queryKey, exact: true }));
  }, [bin.data, job, cache]);
  const preview = useMemo(() => bin.data && withPreviewLayouts(bin.data, rules), [bin.data, rules]);
  const displayed = useMemo(
    () => preview && selectLayout(preview, preference),
    [preview, preference],
  );
  const issue =
    error ||
    status.error?.message ||
    plans.error?.message ||
    bin.error?.message ||
    status.data?.message;
  return createPortal(
    <dialog
      className={'pv' + (full ? ' pv-full' : '')}
      ref={dialog}
      onCancel={close}
      aria-label="3D 装箱预览"
    >
      <header>
        <b>3D 装箱预览</b>
        <span>
          {order.plan_no || order.order_id} · 已保存版本 {order.revision}
        </span>
        <button onClick={() => retry((x) => x + 1)}>深度重算</button>
        <button onClick={() => maximize(!full)}>{full ? '还原' : '全屏'}</button>
        <button onClick={close}>{status.data?.status === 'RUNNING' ? '取消计算' : '关闭'}</button>
      </header>
      <div className="pv-layout">
        <aside>
          <h4>供应商方案</h4>
          {list.map((p) => (
            <button
              className={'pv-plan' + (p === plan ? ' active' : '')}
              key={p.plan_id}
              onClick={() => {
                choose(p.plan_id);
                setBox(0);
              }}
            >
              <strong>
                {p.supplier}
                {p.selected ? ' · 当前' : p.alternative ? ' · 备选' : ''}
              </strong>
              <span>{p.bins.map((b) => b.box_type).join(' + ')}</span>
              <b>{p.amount !== null ? '¥ ' + p.amount : '未计价'}</b>
              <span>
                {p.bins.length ? p.bins.length + ' 箱 · 利用率 ' + utilization(p) : p.message}
              </span>
            </button>
          ))}
          {plan?.bins.length > 0 && <h4>箱体明细</h4>}
          {plan?.bins.map((b, i) => (
            <button
              key={b.bin_id}
              className={'pv-bin' + (i === box ? ' active' : '')}
              onClick={() => setBox(i)}
            >
              第 {i + 1} 箱 · {b.box_type}
              <br />
              {b.temperature} · {b.metrics.packed_count} 件
            </button>
          ))}
        </aside>
        {issue ? (
          <p className="pv-message">{issue}</p>
        ) : displayed && summary ? (
          <Inspection
            bin={displayed.bin}
            notice={displayed.notice || (preview !== bin.data ? '本地预览 · 箱型与报价不变' : '')}
            loading={bin.isPlaceholderData}
            mode={displayed.mode}
            change={setPreference}
          />
        ) : (
          <p className="pv-message">
            {plan && !summary
              ? plan.status + ' · ' + plan.message
              : '正在计算三维布局 ' + (status.data?.progress || 0) + '%'}
          </p>
        )}
      </div>
    </dialog>,
    document.body,
  );
}
function Inspection({
  bin,
  loading,
  mode,
  notice,
  change,
}: {
  bin: Bin;
  loading: boolean;
  mode: Mode;
  notice: string;
  change: (mode: Mode) => void;
}) {
  const m = bin.metrics;
  const items = bin.placements,
    n = items.length;
  const [step, seek] = useState(n),
    [playing, play] = useState(false),
    [speed, rate] = useState(1);
  const [selected, pick] = useState(''),
    [sku, highlight] = useState(''),
    [isolate, solo] = useState(false);
  const [layer, filter] = useState(''),
    [cut, slice] = useState(100),
    [walls, shell] = useState(true),
    [view, camera] = useState('等轴'),
    [cog, mark] = useState(false);
  const [page, setPage] = useState(0);
  const [previous, setPrevious] = useState(bin);
  if (previous !== bin) {
    setPrevious(bin);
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
  const layers = useMemo(
    () => [...new Set(items.map((i) => i.position_mm[2]))].sort((a, b) => a - b),
    [items],
  );
  const skus = useMemo(() => [...new Set(items.map((i) => i.sap_code))], [items]);
  const volumes = useMemo(() => {
    const sums = [0];
    for (const i of items)
      sums.push(sums[sums.length - 1] + i.oriented_size_mm.reduce((a, b) => a * b, 1));
    return sums;
  }, [items]);
  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => {
      if (step === n) play(false);
      else seek(step + 1);
    }, duration);
    return () => clearTimeout(timer);
  }, [playing, step, n, duration]);
  const go = (i: number) => {
    play(false);
    seek(i);
    pick('');
  };
  const current = items.find((i) => i.instance_id === selected) || items[step - 1];
  const volume = volumes[step] / bin.inner_size_mm.reduce((a, b) => a * b, 1);
  const offset = Math.min(page, Math.max(0, Math.ceil(step / 50) - 1)) * 50;
  return (
    <>
      <main aria-busy={loading} style={{ opacity: loading ? 0.35 : 1 }}>
        <div className="pv-controls pv-modes" role="group" aria-label="摆放方式">
          <strong>摆放方式</strong>
          {(Object.keys(modes) as Mode[]).map((key) => (
            <button
              key={key}
              disabled={loading || (key !== 'original' && (!bin.layouts || n > 1000))}
              aria-pressed={mode === key}
              className={mode === key ? 'active' : ''}
              onClick={() => change(key)}
            >
              {modes[key]}
            </button>
          ))}
          <small role="status">{notice || '仅预览 · 箱型与报价不变'}</small>
        </div>
        <div className="pv-controls">
          {['等轴', '俯视', '正视', '侧视'].map((v) => (
            <button key={v} onClick={() => camera(v + ':' + Date.now())}>
              {v}
            </button>
          ))}
          <label>
            <input type="checkbox" checked={walls} onChange={() => shell(!walls)} />
            外壳
          </label>
          <select aria-label="分层" value={layer} onChange={(e) => filter(e.target.value)}>
            <option value="">全部层</option>
            {layers.map((z) => (
              <option key={z} value={z}>
                底高 {z} mm
              </option>
            ))}
          </select>
        </div>
        <div className="pv-scene">
          <Scene
            {...{
              bin,
              step,
              playing,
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
        </div>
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
          {cut}% <span>拖动旋转 · 滚轮缩放 · 右键平移</span>
        </div>
        <div className="pv-controls pv-player">
          <button aria-label="空箱" title="空箱" onClick={() => go(0)}>
            Ⅰ◀
          </button>
          <button aria-label="上一步" title="上一步" onClick={() => go(Math.max(step - 1, 0))}>
            ◀
          </button>
          <button
            className="active"
            onClick={() => {
              if (!playing) {
                pick('');
                slice(100);
                filter('');
                solo(false);
                seek(step === n ? 1 : step + 1);
              }
              play(!playing);
            }}
          >
            {playing ? '暂停' : '播放'}
          </button>
          <button aria-label="下一步" title="下一步" onClick={() => go(Math.min(step + 1, n))}>
            ▶
          </button>
          <button aria-label="最终布局" title="最终布局" onClick={() => go(n)}>
            ▶Ⅰ
          </button>
          <input
            aria-label="装箱步骤"
            style={{ flex: 1, minWidth: 60 }}
            type="range"
            min={0}
            max={n}
            value={step}
            onChange={(e) => go(+e.target.value)}
          />
          {step}/{n}
          <select aria-label="播放速度" value={speed} onChange={(e) => rate(+e.target.value)}>
            {[0.5, 1, 2, 4].map((s) => (
              <option key={s} value={s}>
                {s}×
              </option>
            ))}
          </select>
        </div>
      </main>
      <aside>
        <h4>箱体净尺寸 · mm</h4>
        <strong>{bin.inner_size_mm.join(' × ')}</strong>
        <p>
          计价 {bin.billing_volume_l} L · {bin.unit_price ? '¥ ' + bin.unit_price : '未计价'}
        </p>
        {m.floor_count !== undefined && (
          <>
            <h4>最终摆放 · 静态估算</h4>
            <div className="pv-check">
              落底件数
              <strong>
                {m.floor_count} / {n} 件
              </strong>
            </div>
            <div className="pv-check">
              底面覆盖率<strong>{pct(m.floor_ratio ?? 0)}</strong>
            </div>
            <div className="pv-check">
              堆放高度<strong>{m.height_mm} mm</strong>
            </div>
            <div className="pv-check">
              {m.center_of_gravity_mm ? '重心' : '体积中心'}水平偏移
              <strong>{m.offset_mm?.toFixed(1)} mm</strong>
            </div>
            <div className="pv-check">
              {m.center_of_gravity_mm ? '重心' : '体积中心'}高度
              <strong>{m.center_height_mm?.toFixed(1)} mm</strong>
            </div>
            <p className="pv-caution">
              {!m.center_of_gravity_mm && '重量不全，按体积估算。'}未模拟运输振动和滑移。
            </p>
          </>
        )}
        <h4>当前空间利用率</h4>
        <b className="pv-value">{pct(volume)}</b>
        <progress max="1" value={volume} />
        <p>最终有效容积利用率 {pct(bin.metrics.effective_utilization)}</p>
        <h4>最终布局校验</h4>
        {Object.entries(bin.checks).map(([k, v]) => (
          <div className="pv-check" key={k}>
            {labels[k] || k}
            <span style={{ color: v === 'PASS' ? '#13765c' : '#996411' }}>
              {v === 'PASS' ? '✓ 通过' : '未验证'}
            </span>
          </div>
        ))}
        {bin.metrics.center_of_gravity_mm && (
          <label>
            <input type="checkbox" checked={cog} onChange={() => mark(!cog)} />
            显示最终重心 · {bin.metrics.packed_weight_g} g
          </label>
        )}
        <h4>按 SAP 查看</h4>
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
            <strong style={{ color: tint(current.sap_code) }}>{current.sap_code}</strong>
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
          {step > 50 && (
            <>
              <button disabled={!offset} onClick={() => setPage(offset / 50 - 1)}>
                上一页
              </button>
              <button disabled={offset + 50 >= step} onClick={() => setPage(offset / 50 + 1)}>
                下一页
              </button>
            </>
          )}
          {items.slice(offset, Math.min(step, offset + 50)).map((i) => (
            <button className="pv-bin" key={i.instance_id} onClick={() => pick(i.instance_id)}>
              {i.step} · {i.sap_code}
            </button>
          ))}
        </details>
      </aside>
    </>
  );
}
