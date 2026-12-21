import { useState } from 'react';
import Scene from '@alds/packing';
import { materialColors } from '@alds/packing/colors';
import type { Item, Vec } from '@alds/packing/model';

type Row = Record<string, string>;
type Cargo = Item & Load & { line: number; weight_g: number };
type Load = { inner_size_mm: Vec; placements: Cargo[] };
type Trip = Load & {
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
type Result = {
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

function Vehicle({ trip: t, lines, index }: { trip: Trip; lines: Row[]; index: number }) {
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
type Parcel = Amount & {
  order: string;
  city: string;
  province: string;
  error?: string;
  carrier: string;
  offers: Offer[];
  detail: { line: number; sku: string; cartons: number; pieces: number; unit: string }[];
  boxes: (Load & { spec: string; weight: number })[];
};
type Comparison = {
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

function ParcelCard({ order: o, lines }: { order: Parcel; lines: Row[] }) {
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
            查看最低报价装箱图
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

function CostPanel({ data, lines }: { data: Comparison; lines: Row[] }) {
  const { truck, box, best, difference } = data;
  const [choice, select] = useState('');
  const options = [
    { name: '冷链车', result: truck },
    { name: '温控箱', result: box },
  ];
  return (
    <section className="cost-panel">
      <div className="plan-total">
        <strong>
          {!best.length
            ? '两种方式均不可比'
            : best.length === 2
              ? '两种方式同价'
              : difference === null
                ? '仅' + best[0] + '可完整计价'
                : '推荐' + best[0]}
        </strong>
        <span>
          {data.cartons} 个完整外箱 {difference !== null ? ' · 整批价差 ¥ ' + difference : ''}
        </span>
      </div>
      <div className="mode-grid">
        {options.map(({ name, result: r }) => (
          <div key={name} className={best.includes(name) ? 'preferred' : ''}>
            <span>{name === '温控箱' ? '独立零担温控箱' : name}</span>
            <b>{money(r.total)}</b>
            <span>
              {name === '温控箱' ? box.orders.length + ' 单' : truck.trips.length + ' 车'} ·{' '}
              {eta(r.hours)}
            </span>
          </div>
        ))}
      </div>
      <p>
        区域默认承运商 ·{' '}
        {Object.entries(data.defaults)
          .map(([province, id]) => province + ' ' + (id ?? '未配置'))
          .join('、')}
        。整批时效取最长一程，仅供参考。
      </p>
      {truck.error && <p role="alert">冷链车 · {truck.error}</p>}
      {!truck.trips.length && !!truck.splits.length && <p>冷链车待批准拆单，批准后重新比价。</p>}
      {truck.offers && (
        <details className="parcel">
          <summary>冷链车承运商报价 · {truck.offers.length} 个方案</summary>
          {truck.offers.map((a) => (
            <p key={a.carrier}>
              <strong>
                {a.carrier} · {money(a.total)}
              </strong>{' '}
              · {eta(a.hours)} ·{' '}
              {a.trips
                .map(
                  (t) =>
                    t.vehicle +
                    ' ' +
                    t.cities.join('、') +
                    ' ' +
                    (t.quote ? t.quote + ' ¥ ' + t.cost : '缺报价'),
                )
                .join(' / ')}
            </p>
          ))}
        </details>
      )}
      <h3>零担逐单比价</h3>
      {box.orders.map((o, i) => (
        <ParcelCard key={i} order={o} lines={lines} />
      ))}
      <label>
        本次调度选择（仅本页有效）
        <select value={choice} onChange={(e) => select(e.target.value)}>
          <option value="">尚未选择</option>
          {options.map(({ name, result }) => (
            <option key={name} value={name} disabled={result.total === null}>
              {name} · {money(result.total)}
            </option>
          ))}
        </select>
      </label>
    </section>
  );
}

export function TruckPlan({
  tables,
  lines,
  solve,
}: {
  tables: Record<string, Row[]>;
  lines: Row[];
  solve: (options: object, compare: boolean) => Promise<unknown>;
}) {
  const zones = [...new Set(tables.车辆.map((v) => v.温区))];
  const [pallet, setPallet] = useState(tables.托盘[0]?.托盘编码 ?? '');
  const [zone, setZone] = useState(zones[0] ?? '');
  const [mix, setMix] = useState(true);
  const [multi, setMulti] = useState(false);
  const [result, set] = useState<Result>();
  const [comparison, report] = useState<Comparison>();
  const [busy, wait] = useState(false);
  const [error, say] = useState('');
  async function run(approved: number[] = [], compare = false) {
    wait(true);
    say('');
    set(undefined);
    report(undefined);
    try {
      const response = await solve({ pallet, zone, mix, multi_supplier: multi, approved }, compare);
      if (compare) {
        const data = response as Comparison;
        report(data);
        if (!data.truck.error) set(data.truck);
      } else set(response as Result);
    } catch (e) {
      say((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <div className="truck-plan">
      <h2>冷链车试算</h2>
      <p>
        使用已锁定的订单与报价。不同 Site
        可同车，分别组托。每车最多三点。整批比价会用同一批订单独立试算零担温控箱。
      </p>
      <fieldset
        className="tools"
        disabled={busy}
        onChange={() => {
          set(undefined);
          report(undefined);
          say('');
        }}
      >
        <label>
          托盘规格
          <select value={pallet} onChange={(e) => setPallet(e.target.value)}>
            {tables.托盘.map((p) => (
              <option key={p.托盘编码} value={p.托盘编码}>
                {p.托盘编码} · {p.长mm} × {p.宽mm} mm
              </option>
            ))}
          </select>
        </label>
        <label>
          车厢温区
          <select value={zone} onChange={(e) => setZone(e.target.value)}>
            {zones.map((z) => (
              <option key={z}>{z}</option>
            ))}
          </select>
        </label>
        <label>
          <input type="checkbox" checked={mix} onChange={(e) => setMix(e.target.checked)} />{' '}
          同点允许混托
        </label>
        <label>
          <input type="checkbox" checked={multi} onChange={(e) => setMulti(e.target.checked)} />{' '}
          允许多承运商
        </label>
        <button className="primary" disabled={!pallet || !zone} onClick={() => run()}>
          {busy ? '正在试算…' : '生成冷链车方案'}
        </button>
        <button
          className="primary"
          onClick={() =>
            run(result?.splits.filter(() => result.trips.length > 0).map((s) => s.line) ?? [], true)
          }
        >
          整批比价
        </button>
      </fieldset>
      {comparison && <CostPanel data={comparison} lines={lines} />}
      {(!pallet || !zone) && <p>快照中缺少托盘或车辆，请完善主数据后重新建批。</p>}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {result &&
        (result.trips.length ? (
          <>
            <div className="plan-total">
              <strong>
                {result.total
                  ? (comparison ? '冷链车 · ¥ ' : '当前可行方案 · ¥ ') + result.total
                  : '报价不完整，暂不可比'}
              </strong>
              <span>
                {result.trips.length} 车 ·{' '}
                {result.trips.reduce((n, t) => n + t.placements.length, 0)} 托 · {result.cartons}{' '}
                箱已核对
              </span>
            </div>
            {!!result.splits.length && (
              <p>本次试算已批准按整托拆分 {result.splits.map((s) => s.order).join('、')}</p>
            )}
            {result.trips.map((t, i) => (
              <Vehicle key={i} index={i} trip={t} lines={lines} />
            ))}
          </>
        ) : (
          <div className="notice">
            <p>以下订单超过所选条件下的单车能力，建议按完整托盘分车。批准仅对本次试算有效。</p>
            {result.splits.map((s) => (
              <p key={s.line}>
                {s.order} · {s.count} 托
              </p>
            ))}
            <button
              className="primary"
              onClick={() =>
                run(
                  result.splits.map((s) => s.line),
                  !!comparison,
                )
              }
            >
              批准以上拆单并试算
            </button>
          </div>
        ))}
    </div>
  );
}
