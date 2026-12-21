import {
  CalculatorOutlined,
  CheckCircleFilled,
  ExclamationCircleOutlined,
  InboxOutlined,
  SwapOutlined,
  TruckOutlined,
} from '@ant-design/icons';
import { PackingLoader } from '@alds/workbench/loading';
import { useEffect, useRef, useState } from 'react';
import { Vehicle, ParcelCard, type Result, type Comparison } from './LoadView';
import { Delivery, ParcelList, type PlanAccess } from './Delivery';
import './planning.css';

type Row = Record<string, string>;
function eta(value: number | null) {
  return value ? value + ' 小时' : '时效未齐';
}
function money(value: string | null) {
  return value === null ? '不可比' : '¥ ' + value;
}

function CostSummary({
  data,
  choice,
  disabled,
  select,
}: {
  data: Comparison;
  choice: string;
  disabled: boolean;
  select: (s: string) => void;
}) {
  const { truck, box, best, difference } = data;
  const options = [
    { name: '冷链车', result: truck, Icon: TruckOutlined },
    { name: '温控箱', result: box, Icon: InboxOutlined },
  ];
  return (
    <section className="panel comparison-summary">
      <div className="plan-heading">
        <h3>
          {!best.length
            ? '两种方式均不可比'
            : best.length === 2
              ? '两种方式同价'
              : difference === null
                ? '仅' + best[0] + '可完整计价'
                : '推荐' + best[0]}
        </h3>
        <span>{data.cartons} 个完整外箱</span>
        {difference !== null && <strong>整批价差 ¥ {difference}</strong>}
      </div>
      <div className="mode-grid">
        {options.map(({ name, result: r, Icon }) => (
          <div key={name} className={best.includes(name) ? 'preferred' : ''}>
            <span>
              <Icon aria-hidden />
              {name === '温控箱' ? '独立零担温控箱' : name}
            </span>
            <b>{money(r.total)}</b>
            <span>
              {name === '温控箱' ? box.orders.length + ' 单' : truck.trips.length + ' 车'} ·{' '}
              {eta(r.hours)}
            </span>
          </div>
        ))}
        <label className="plan-input">
          本次调度选择
          <select value={choice} disabled={disabled} onChange={(e) => select(e.target.value)}>
            <option value="">尚未选择</option>
            {options.map(({ name, result }) => (
              <option key={name} value={name} disabled={result.total === null}>
                {name} · {money(result.total)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="plan-note">
        <span>
          区域默认承运商{' '}
          {Object.entries(data.defaults)
            .map(([province, id]) => province + ' ' + (id ?? '未配置'))
            .join('、') || '未配置'}
        </span>
        <span>整批时效取最长一程，仅供参考。</span>
      </div>
      {truck.error && (
        <p className="problem" role="alert">
          冷链车 · {truck.error}
        </p>
      )}
    </section>
  );
}

function Quotes({ data: { truck, box }, lines }: { data: Comparison; lines: Row[] }) {
  return (
    <>
      {!!truck.offers?.length && (
        <details className="carrier-offers">
          <summary>冷链车承运商报价 · {truck.offers.length} 个方案</summary>
          {truck.offers.map((a) => (
            <div key={a.carrier}>
              <strong>{a.carrier}</strong>
              <b>{money(a.total)}</b>
              <span>{eta(a.hours)}</span>
              <span>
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
              </span>
            </div>
          ))}
        </details>
      )}
      <ParcelList orders={box.orders} heading="零担逐单比价">
        {(o) => <ParcelCard key={o.order} order={o} lines={lines} />}
      </ParcelList>
    </>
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
  const [reviewing, review] = useState(false);
  const [reviewBusy, setReviewBusy] = useState('');
  const zones = [...new Set(tables.车辆.map((v) => v.温区))];
  const [pallet, setPallet] = useState(tables.托盘[0]?.托盘编码 ?? '');
  const [zone, setZone] = useState(zones[0] ?? '');
  const [mix, setMix] = useState(true);
  const [multi, setMulti] = useState(false);
  const [result, set] = useState<Result>();
  const [comparison, report] = useState<Comparison>();
  const [busy, wait] = useState<'truck' | 'compare'>();
  const [error, say] = useState('');
  const output = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const panel = output.current;
    if (!panel || (!result && !comparison)) return;
    // Keep the current position when the new summary already fits below the controls.
    if (panel.getBoundingClientRect().top > window.innerHeight - 310) {
      panel.scrollIntoView({
        block: 'start',
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
          ? 'instant'
          : 'smooth',
      });
    }
  }, [comparison, result]);
  function clear() {
    say('');
    set(undefined);
    report(undefined);
    select('');
    review(false);
    reset((x) => x + 1);
  }
  async function run(approved: number[] = [], compare = false) {
    wait(compare ? 'compare' : 'truck');
    clear();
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
      wait(undefined);
    }
  }

  const approved = result?.trips.length ? result.splits.map((s) => s.line) : [];
  return (
    <div className="truck-plan">
      <section className="panel plan-setup">
        <div className="plan-heading">
          <h2>
            <TruckOutlined aria-hidden />
            冷链车试算
          </h2>
          <span>
            按已锁定的订单与报价试算。不同 Site 分别组托，可同车配送，最多停靠 3 个收货点。
          </span>
        </div>
        <fieldset
          className="plan-options"
          aria-label="冷链车试算设置"
          disabled={!!busy || !!reviewBusy}
          onChange={clear}
        >
          <label className="plan-input">
            托盘规格
            <select value={pallet} onChange={(e) => setPallet(e.target.value)}>
              {tables.托盘.map((p) => (
                <option key={p.托盘编码} value={p.托盘编码}>
                  {p.托盘编码} · {p.长mm} × {p.宽mm} mm
                </option>
              ))}
            </select>
          </label>
          <label className="plan-input">
            车厢温区
            <select value={zone} onChange={(e) => setZone(e.target.value)}>
              {zones.map((z) => (
                <option key={z}>{z}</option>
              ))}
            </select>
          </label>
          <div className="plan-checks">
            <label>
              <input type="checkbox" checked={mix} onChange={(e) => setMix(e.target.checked)} />
              同点允许混托
            </label>
            <label>
              <input type="checkbox" checked={multi} onChange={(e) => setMulti(e.target.checked)} />
              允许多承运商
            </label>
          </div>
          <div className="plan-actions">
            <button className="plain" disabled={!pallet || !zone} onClick={() => run()}>
              <CalculatorOutlined aria-hidden />
              生成冷链车方案
            </button>
            <button
              className="primary"
              title="比较同一批订单的冷链车和独立零担温控箱费用"
              onClick={() => run(approved, true)}
            >
              <SwapOutlined aria-hidden />
              整批比价
            </button>
          </div>
        </fieldset>
        {(!pallet || !zone) && (
          <p className="problem">快照中缺少托盘或车辆，请完善主数据后重新建批。</p>
        )}
        {reviewing && <p className="plan-note">重新试算或切换运输方式会清除未保存的调度调整。</p>}
        {error && (
          <p className="problem" role="alert">
            {error}
          </p>
        )}
      </section>
      {busy ? (
        <div className="panel planning-progress">
          <PackingLoader
            label={busy === 'truck' ? '正在匹配车辆和组托方案…' : '正在比较冷链车和温控箱费用…'}
          />
        </div>
      ) : (
        <div ref={output} className={comparison ? 'cost-panel' : 'trial-panel'}>
          {comparison && (
            <CostSummary
              data={comparison}
              choice={choice}
              disabled={!!reviewBusy}
              select={(value) => {
                select(value);
                review(false);
              }}
            />
          )}
          {result && !result.trips.length && (
            <div className="panel split-decision">
              <div>
                <h3>
                  <ExclamationCircleOutlined aria-hidden />
                  超出单车容量，需批准拆单
                </h3>
                <p>按完整托盘分车，批准仅对本次试算有效。{comparison && '批准后将重新比价。'}</p>
                {result.splits.map((s) => (
                  <strong key={s.line}>
                    {s.order} · {s.count} 托
                  </strong>
                ))}
              </div>
              <button
                className="primary"
                disabled={!!reviewBusy}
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
          )}
          <Delivery
            key={epoch + choice}
            access={access}
            initialMode={choice || (!comparison && result?.total ? '冷链车' : '')}
            options={{ pallet, zone, mix, multi_supplier: multi, approved }}
            active={reviewing}
            setActive={review}
            busy={reviewBusy}
            setBusy={setReviewBusy}
          />
          {(comparison || !!result?.trips.length) && (
            <details className="panel trial-detail" open={!reviewing}>
              <summary>试算明细</summary>
              {comparison && <Quotes data={comparison} lines={lines} />}
              {!!result?.trips.length && (
                <>
                  <div className="plan-heading plan-total">
                    <strong>
                      {result.total
                        ? (comparison ? '冷链车 · ¥ ' : '当前可行方案 · ¥ ') + result.total
                        : '报价不完整，暂不可比'}
                    </strong>
                    <span>
                      {result.trips.length} 车 ·{' '}
                      {result.trips.reduce((n, t) => n + t.placements.length, 0)} 托 ·{' '}
                      {result.cartons} 箱已核对
                    </span>
                    {!!result.splits.length && (
                      <span className="split-ok">
                        <CheckCircleFilled aria-hidden />
                        已批准按整托拆分 {result.splits.map((s) => s.order).join('、')}
                      </span>
                    )}
                  </div>
                  {result.trips.map((t, i) => (
                    <Vehicle key={i} index={i} trip={t} lines={lines} />
                  ))}
                </>
              )}
            </details>
          )}
        </div>
      )}
    </div>
  );
}
