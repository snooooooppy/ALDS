import { useState } from 'react';
import { Vehicle, ParcelCard, type Result, type Comparison } from './LoadView';
import { Delivery, type PlanAccess } from './Delivery';
type Row = Record<string, string>;
function eta(value: number | null) {
  return value ? value + ' 小时' : '时效未齐';
}
function money(value: string | null) {
  return value === null ? '不可比' : '¥ ' + value;
}

function CostPanel({
  data,
  lines,
  choice,
  select,
}: {
  data: Comparison;
  lines: Row[];
  choice: string;
  select: (s: string) => void;
}) {
  const { truck, box, best, difference } = data;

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
        本次调度选择（进入调度复核后可保存）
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
  access,
}: {
  tables: Record<string, Row[]>;
  lines: Row[];
  access: PlanAccess;
  solve: (options: object, compare: boolean) => Promise<unknown>;
}) {
  const [choice, select] = useState('');
  const [epoch, reset] = useState(0);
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
    select('');
    reset((x) => x + 1);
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
          select('');
          reset((x) => x + 1);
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
      {comparison && <CostPanel data={comparison} lines={lines} choice={choice} select={select} />}
      {(!pallet || !zone) && <p>快照中缺少托盘或车辆，请完善主数据后重新建批。</p>}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      <Delivery
        key={epoch + choice}
        access={access}
        initialMode={choice || (!comparison && result?.total ? '冷链车' : '')}
        options={{
          pallet,
          zone,
          mix,
          multi_supplier: multi,
          approved: result?.trips.length ? result.splits.map((s) => s.line) : [],
        }}
      />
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
