import { useEffect, useMemo, useRef, useState } from 'react';
import {
  AimOutlined,
  ArrowLeftOutlined,
  CodeSandboxOutlined,
  LeftOutlined,
  RightOutlined,
  TruckOutlined,
} from '@ant-design/icons';
import { PackingLoader } from '@alds/workbench/loading';
import './preview.css';
import Scene from '@alds/packing';
import { materialColors } from '@alds/packing/colors';
import type { Item, Vec } from '@alds/packing/model';

type Row = Record<string, string>;
type Cargo = Item & Load & { line: number; weight_g: number };
type Load = { inner_size_mm: Vec; placements: Cargo[] };
export type Trip = Load & {
  vehicle: string;
  warehouse: string;
  province: string;
  cities: string[];
  stops: string[];
  weight: number;
  limit: number;
  slots: number;
  utilization: string;
  carrier?: string;
  quote?: string;
  cost?: string;
  extra: string;
  base: string;
  surcharge: string;
  fee: string;
  boxes: Record<string, number>;
};
export type Result = {
  total: string | null;
  cartons: number;
  trips: Trip[];
  splits: { line: number; order: string; count: number }[];
};

type Unit = Cargo | (Item & { weight_g: number; line?: never; placements?: never });
type InspectorProps = {
  trip: { inner_size_mm: Vec; placements: Unit[] };
  lines?: Row[];
  parcel?: boolean;
  sample?: boolean;
};

export function LoadInspector({ trip, lines, parcel, sample }: InspectorProps) {
  const viewport = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (sample) return;
    viewport.current?.scrollIntoView({
      block: 'nearest',
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
        ? 'instant'
        : 'smooth',
    });
  }, [sample]);
  const [path, enter] = useState<Cargo[]>([]);
  const [selected, pick] = useState('');
  const [layer, setLayer] = useState('');
  const [view, setView] = useState('等轴');
  // Scene uses a revision after the view name to reset orbit and zoom without replacing the canvas.
  const [reset, recenter] = useState(0);
  const bin = path.at(-1) ?? trip;
  const items = bin.placements;
  const colors = useMemo(() => materialColors(items.map((p) => p.group)), [items]);
  const heights = useMemo(
    () => [...new Set(items.map((p) => p.position_mm[2]))].sort((a, b) => a - b),
    [items],
  );
  const visible = layer ? items.filter((p) => p.position_mm[2] === Number(layer)) : items;
  const position = visible.findIndex((p) => p.instance_id === selected);
  const cargo = visible[position];
  const row = cargo?.line && lines?.[cargo.line - 1];
  const title = parcel ? '零担箱内胆' : ['车厢', '托盘货区', '保温箱内胆'][path.length];
  const pallet = !parcel && !path.length;
  const noun = pallet ? '托盘' : '包装';
  function navigate(next: Cargo[], focus = '') {
    enter(next);
    setLayer('');
    pick(focus);
  }
  return (
    <div ref={viewport} className="load-view">
      {!sample && (
        <div className="load-path">
          {path.length > 0 && (
            <button
              className="plain"
              onClick={() => navigate(path.slice(0, -1), path[path.length - 1].instance_id)}
            >
              <ArrowLeftOutlined aria-hidden /> 返回上层
            </button>
          )}
          <strong>{title}</strong>
          <span>{path.at(-1)?.instance_id}</span>
          <span>{bin.inner_size_mm.join(' × ')} mm</span>
        </div>
      )}
      <div className="load-grid">
        <div className="truck-stage">
          <Scene
            bin={{ ...bin, metrics: {} }}
            colors={colors}
            step={items.length}
            selected={selected}
            pick={pick}
            playing={false}
            duration={500}
            walls={true}
            cog={false}
            highlight=""
            isolate={false}
            layer={layer}
            cut={100}
            view={view + ':' + reset}
            loading={<PackingLoader label="正在加载三维视图…" />}
          />
          <div className="load-camera" role="group" aria-label="装载视角">
            {['等轴', '俯视', '正视', '侧视'].map((v) => (
              <button
                key={v}
                aria-pressed={view === v}
                onClick={() => {
                  setView(v);
                  recenter((n) => n + 1);
                }}
              >
                {v}
              </button>
            ))}
            <button
              aria-label="重置视角"
              title="重置视角"
              onClick={() => {
                setView('等轴');
                recenter((n) => n + 1);
              }}
            >
              <AimOutlined aria-hidden />
            </button>
          </div>
          <span className="load-hint">拖动旋转，滚轮或双指缩放</span>
        </div>
        <div className="load-inspect">
          <div className="load-heading">
            <strong>{noun}明细</strong>
            <span>
              {position >= 0 ? position + 1 + ' / ' : '共 '}
              {visible.length} {pallet ? '托' : '件'}
            </span>
          </div>
          {heights.length > 1 && (
            <select
              aria-label="按底面高度分层查看"
              value={layer}
              onChange={(e) => {
                setLayer(e.target.value);
                pick('');
              }}
            >
              <option value="">全部高度</option>
              {heights.map((z) => (
                <option value={z} key={z}>
                  底面高度 {z} mm
                </option>
              ))}
            </select>
          )}
          <div className="load-choose">
            <select
              aria-label={sample ? '选择托盘' : '查看装载对象'}
              value={selected}
              title={cargo ? cargo.instance_id + ' · ' + cargo.group : undefined}
              onChange={(e) => pick(e.target.value)}
            >
              <option value="">{sample ? '全部托盘' : '选择' + noun + '查看详情'}</option>
              {visible.map((u) => (
                <option key={u.instance_id} value={u.instance_id}>
                  {u.instance_id} · {u.group}
                </option>
              ))}
            </select>
            <button
              className="plain"
              aria-label={'上一个' + noun}
              disabled={position <= 0}
              onClick={() => pick(visible[position - 1].instance_id)}
            >
              <LeftOutlined aria-hidden />
            </button>
            <button
              className="plain"
              aria-label={'下一个' + noun}
              disabled={position >= visible.length - 1}
              onClick={() => pick(visible[position + 1].instance_id)}
            >
              <RightOutlined aria-hidden />
            </button>
          </div>
          <div role="status" aria-atomic="true" className="load-detail">
            {cargo ? (
              <>
                <strong>
                  <i style={{ backgroundColor: colors.get(cargo.group) }} aria-hidden />
                  订单 {cargo.group} · {cargo.instance_id} · {cargo.weight_g / 1000} kg
                </strong>
                {row && <span>收货点 {row.收货点}</span>}
                <span>
                  {pallet ? '含托尺寸' : '装载尺寸'} {cargo.oriented_size_mm.join(' × ')} mm
                </span>
                <span>坐标 ({cargo.position_mm.join(', ')}) mm</span>
                {row && !cargo.placements?.length && (
                  <b>
                    原单第 {cargo.line} 行 · {row.物料编码} · 批号 {row.批号}
                    {row.文件 && (
                      <small>
                        {row.文件} {row.位置}
                      </small>
                    )}
                  </b>
                )}
              </>
            ) : (
              <>点击图中的{noun}或从列表选择，查看尺寸、重量和装载坐标。</>
            )}
          </div>
          {cargo?.placements?.length ? (
            <button className="primary" onClick={() => navigate([...path, cargo])}>
              {path.length ? '查看箱内明细' : '查看托内明细'} <RightOutlined aria-hidden />
            </button>
          ) : null}
          {!cargo && (
            <div className="load-legend">
              <strong>订单配色</strong>
              {[...new Set(visible.map((p) => p.group))].map((group) => (
                <span key={group}>
                  <i style={{ backgroundColor: colors.get(group) }} aria-hidden />
                  {group}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function Vehicle({ trip: t, lines, index }: { trip: Trip; lines: Row[]; index: number }) {
  const [show, toggle] = useState(false);
  return (
    <div className="vehicle">
      <div className="vehicle-heading">
        <TruckOutlined aria-hidden />
        <strong>
          第 {index + 1} 车 · {t.vehicle}
        </strong>
        <span className="vehicle-route">
          {t.warehouse} → {t.province} {t.cities.join('、')}
        </span>
        <b>{t.cost ? '¥ ' + t.cost : '缺完整报价'}</b>
        <button className="plain" aria-expanded={show} onClick={() => toggle(!show)}>
          <CodeSandboxOutlined aria-hidden /> {show ? '收起装车图' : '查看 3D 装车图'}
        </button>
      </div>
      <div className="vehicle-stats">
        <span>
          {t.placements.length} / {t.slots} 托位
        </span>
        <span>装载率 {t.utilization}%</span>
        <span>
          {t.weight / 1000} / {t.limit / 1000} kg
        </span>
        <span>
          {t.stops.length} 点（{t.stops.join('、')}）
        </span>
      </div>
      <div className="vehicle-reference">
        <span>订单</span>
        <div>
          {[...new Set(t.placements.flatMap((p) => p.placements.map((u) => u.group)))].join('、')}
        </div>
        {Object.keys(t.boxes).length > 0 && (
          <>
            <span>随车保温</span>
            <div>
              {Object.entries(t.boxes)
                .map(([k, n]) => k + ' × ' + n)
                .join('、')}{' '}
              · ¥ {t.fee}
            </div>
          </>
        )}
        <span>报价</span>
        {t.cost ? (
          <div>
            承运商 {t.carrier} · {t.quote} 基价 {t.base} + 加点 {t.extra} + 随车保温 {t.fee} +
            附加费 {t.surcharge} 元
          </div>
        ) : (
          <div className="vehicle-warning">请核对城市组合、车型、加点费和统一承运商条件。</div>
        )}
      </div>
      {show && <LoadInspector trip={t} lines={lines} />}
    </div>
  );
}

type Amount = { total: string | null; hours: number | null };
type Offer = Amount & {
  carrier: string;
  charges?: { quote: string; spec: string; count: number; price: string }[];
};
export type Parcel = Amount & {
  order: string;
  city: string;
  province: string;
  error?: string;
  carrier: string;
  offers: Offer[];
  detail: { line: number; sku: string; cartons: number; pieces: number; unit: string }[];
  boxes: (Load & { spec: string; weight: number })[];
};
export type Comparison = {
  truck: Result & Amount & { error?: string; offers?: (Offer & { trips: Trip[] })[] };
  box: Amount & { orders: Parcel[] };
  defaults: Record<string, string | null>;
  cartons: number;
  best: string[];
  difference: string | null;
};
function eta(value: number | null) {
  return value ? value + ' 小时' : '时效未齐';
}
function money(value: string | null) {
  return value === null ? '不可比' : '¥ ' + value;
}

export function ParcelCard({ order: o, lines }: { order: Parcel; lines: Row[] }) {
  const [index, choose] = useState(0);
  const [show, open] = useState(false);
  const bin = o.boxes?.[index];
  return (
    <details className="parcel" onToggle={(e) => open(e.currentTarget.open)}>
      <summary>
        <RightOutlined aria-hidden />
        <strong>{o.order}</strong>
        <span>{o.city}</span>
        {o.error ? (
          <span className="vehicle-warning">{o.error}</span>
        ) : (
          <>
            <span className="parcel-carrier">{o.carrier}</span>
            <span className="parcel-count">{o.boxes.length} 个温控箱</span>
            <b>{money(o.total)}</b>
          </>
        )}
      </summary>
      {show && bin && (
        <div className="parcel-body">
          <div className="parcel-detail">
            {o.detail.map((d) => (
              <span key={d.line}>
                第 {d.line} 行 · {d.sku} {d.cartons} 外箱 → {d.pieces} {d.unit}
              </span>
            ))}
          </div>
          {o.offers.map((a) => (
            <div key={a.carrier} className="parcel-offer">
              <strong>
                {a.carrier} · {money(a.total)}
              </strong>
              <span>{eta(a.hours)}</span>
              <div>
                {a.charges?.map((x, i) => (
                  <span key={i}>
                    {x.quote} {x.spec} × {x.count}（单价 {x.price} 元）
                  </span>
                ))}
              </div>
            </div>
          ))}
          <label className="parcel-selector">
            查看装箱图
            <select value={index} onChange={(e) => choose(Number(e.target.value))}>
              {o.boxes.map((b, i) => (
                <option key={i} value={i}>
                  第 {i + 1} 箱 · {b.spec} · {b.placements.length} 件 · 含箱 {b.weight / 1000} kg
                </option>
              ))}
            </select>
          </label>
          <LoadInspector key={index} trip={bin} lines={lines} parcel />
        </div>
      )}
    </details>
  );
}
