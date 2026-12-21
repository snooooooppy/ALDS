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

function View({ trip, lines }: { trip: Trip; lines: Row[] }) {
  const [path, enter] = useState<Cargo[]>([]);
  const [selected, pick] = useState('');
  const [view, setView] = useState('等轴');
  const bin = path.at(-1) ?? trip;
  const cargo = bin.placements.find((u) => u.instance_id === selected);
  const row = cargo && lines[cargo.line - 1];
  const title = ['车厢', '托盘货区', '保温箱内胆'][path.length];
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
          <option value="">选择{path.length ? '包装' : '托盘'}查看详情</option>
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

export function TruckPlan({
  tables,
  lines,
  solve,
}: {
  tables: Record<string, Row[]>;
  lines: Row[];
  solve: (options: object) => Promise<unknown>;
}) {
  const zones = [...new Set(tables.车辆.map((v) => v.温区))];
  const [pallet, setPallet] = useState(tables.托盘[0]?.托盘编码 ?? '');
  const [zone, setZone] = useState(zones[0] ?? '');
  const [mix, setMix] = useState(true);
  const [multi, setMulti] = useState(false);
  const [result, set] = useState<Result>();
  const [busy, wait] = useState(false);
  const [error, say] = useState('');
  async function run(approved: number[] = []) {
    wait(true);
    say('');
    set(undefined);
    try {
      set((await solve({ pallet, zone, mix, multi_supplier: multi, approved })) as Result);
    } catch (e) {
      say((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <div className="truck-plan">
      <h2>冷链车试算</h2>
      <p>使用已锁定的订单与报价。不同 Site 可同车，分别组托。每车最多三点。</p>
      <fieldset
        className="tools"
        disabled={busy}
        onChange={() => {
          set(undefined);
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
      </fieldset>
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
                {result.total ? '当前可行方案 · ¥ ' + result.total : '报价不完整，暂不可比'}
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
            <button className="primary" onClick={() => run(result.splits.map((s) => s.line))}>
              批准以上拆单并试算
            </button>
          </div>
        ))}
    </div>
  );
}
