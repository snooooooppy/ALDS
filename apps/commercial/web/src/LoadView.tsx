import { useState } from 'react';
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

function View({ trip, lines, parcel }: { trip: Load; lines: Row[]; parcel?: boolean }) {
  const [path, enter] = useState<Cargo[]>([]);
  const [selected, pick] = useState('');
  const [view, setView] = useState('等轴');
  const bin = path.at(-1) ?? trip;
  const cargo = bin.placements.find((u) => u.instance_id === selected);
  const row = cargo && lines[cargo.line - 1];
  const title = parcel ? '零担箱内胆' : ['车厢', '托盘货区', '保温箱内胆'][path.length];
  function navigate(p: Cargo[]) {
    enter(p);
    pick('');
  }
  return (
    <div className="truck">
      <div className="tools">
        {path.length > 0 && (
          <button className="plain" onClick={() => navigate(path.slice(0, -1))}>
            返回上层
          </button>
        )}
        <strong>
          {title} · {bin.inner_size_mm.join(' × ')} mm
        </strong>
        {['等轴', '俯视', '侧视'].map((v) => (
          <button
            key={v}
            aria-pressed={view === v}
            className={view === v ? 'primary' : 'plain'}
            onClick={() => setView(v)}
          >
            {v}
          </button>
        ))}
      </div>
      <div className="truck-stage">
        <Scene
          key={path.map((p) => p.instance_id).join('/')}
          bin={{ ...bin, metrics: {} }}
          colors={materialColors(bin.placements.map((p) => p.group))}
          step={bin.placements.length}
          selected={selected}
          pick={pick}
          playing={false}
          duration={500}
          walls={true}
          cog={false}
          highlight=""
          isolate={false}
          layer=""
          cut={100}
          view={view}
        />
      </div>
      <div className="tools">
        <select aria-label="查看装载对象" value={selected} onChange={(e) => pick(e.target.value)}>
          <option value="">选择{path.length || parcel ? '包装' : '托盘'}查看详情</option>
          {bin.placements.map((u) => (
            <option key={u.instance_id} value={u.instance_id}>
              {u.instance_id} · {u.group}
            </option>
          ))}
        </select>
        {cargo && row && (
          <>
            <span>
              订单 {cargo.group} · 收货点 {row.收货点} · {cargo.weight_g / 1000} kg ·{' '}
              {cargo.oriented_size_mm.join(' × ')} mm · 坐标 ({cargo.position_mm.join(', ')}) mm
            </span>
            {cargo.placements.length ? (
              <button className="primary" onClick={() => navigate([...path, cargo])}>
                {path.length ? '查看箱内明细' : '查看托内明细'}
              </button>
            ) : (
              <b>
                原单第 {cargo.line} 行 · {row.物料编码} · 批号 {row.批号} · {row.文件} {row.位置}
              </b>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export function Vehicle({ trip: t, lines, index }: { trip: Trip; lines: Row[]; index: number }) {
  const [show, toggle] = useState(false);
  return (
    <div className="vehicle">
      <div className="tools">
        <strong>
          第 {index + 1} 车 · {t.vehicle}
        </strong>
        <span>
          {t.warehouse} → {t.province} · {t.cities.join('、')}
        </span>
        <b>{t.cost ? '¥ ' + t.cost : '缺完整报价'}</b>
      </div>
      <p>
        {t.placements.length} / {t.slots} 托位 · 装载率 {t.utilization}% · {t.weight / 1000} /{' '}
        {t.limit / 1000} kg · {t.stops.length} 点（{t.stops.join('、')}）
      </p>
      <p>
        订单{' '}
        {[...new Set(t.placements.flatMap((p) => p.placements.map((u) => u.group)))].join('、')}
      </p>
      {Object.keys(t.boxes).length > 0 && (
        <p>
          随车保温{' '}
          {Object.entries(t.boxes)
            .map(([k, n]) => k + ' × ' + n)
            .join('、')}{' '}
          · ¥ {t.fee}
        </p>
      )}
      <p>
        {t.cost ? (
          <>
            承运商 {t.carrier} · 报价 {t.quote} · 基价 {t.base} + 加点 {t.extra} + 随车保温 {t.fee}{' '}
            + 附加费 {t.surcharge} 元
          </>
        ) : (
          '请核对城市组合、车型、加点费和统一承运商条件。'
        )}
      </p>
      <button className="plain" aria-expanded={show} onClick={() => toggle(!show)}>
        {show ? '收起装车图' : '查看 3D 装车图'}
      </button>
      {show && <View trip={t} lines={lines} />}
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
        {o.order} · {o.city} ·{' '}
        {o.error ?? o.carrier + ' · ' + o.boxes.length + ' 个温控箱 · ' + money(o.total)}
      </summary>
      {show && bin && (
        <>
          {o.detail.map((d) => (
            <p key={d.line}>
              第 {d.line} 行 · {d.sku} · {d.cartons} 外箱 → {d.pieces} {d.unit}
            </p>
          ))}
          {o.offers.map((a) => (
            <p key={a.carrier}>
              <strong>
                {a.carrier} · {money(a.total)}
              </strong>{' '}
              {a.charges?.map((x, i) => (
                <span key={i}>
                  {' '}
                  · {x.quote} {x.spec} × {x.count}（单价 {x.price} 元）
                </span>
              ))}{' '}
              · {eta(a.hours)}
            </p>
          ))}
          <label>
            查看装箱图
            <select value={index} onChange={(e) => choose(Number(e.target.value))}>
              {o.boxes.map((b, i) => (
                <option key={i} value={i}>
                  第 {i + 1} 箱 · {b.spec} · {b.placements.length} 件 · 含箱 {b.weight / 1000} kg
                </option>
              ))}
            </select>
          </label>
          <View key={index} trip={bin} lines={lines} parcel />
        </>
      )}
    </details>
  );
}
