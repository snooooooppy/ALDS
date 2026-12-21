import { useEffect, useState } from 'react';
import { Vehicle, ParcelCard, type Trip, type Parcel } from './LoadView';
import type { components } from './services/generated/api-types';

type Config = Required<components['schemas']['Adjustment']>;
type Options = Config['options'];
type Row = Record<string, string>;
type Summary = { version: number; name: string; total: string; mode: string; reviewed: boolean };
type DispatchTrip = Trip & {
  route: string;
  checks: { stop: string; key: string; expected: number; actual: number }[];
};
type Snapshot = {
  version?: number;
  name?: string;
  reviewed?: boolean;
  digest: string;
  total: string;
  config: Config;
  batch: { catalog: Record<string, Row[]>; lines: Row[] };
  rule: string;
  solver: string;
  recommendation: string[];
  selected: {
    total: string;
    trips?: DispatchTrip[];
    orders?: (Parcel & { route: string })[];
    assignments?: {
      order: string;
      stop: string;
      key: string;
      route: number;
      split: boolean;
      original: number;
    }[];
  };
};
export type PlanAccess = {
  api: <T>(suffix: string, data?: object) => Promise<T>;
  url: (suffix: string) => string;
};

function fresh(mode: string, options: Options): Config {
  return {
    mode: mode === '温控箱' ? '温控箱' : '冷链车',
    options,
    carriers: {},
    vehicles: {},
    moves: {},
    actual: {},
    parent: 0,
    catalog_version: 0,
    delta: '0',
    reason: '',
  };
}

export function Delivery({
  access,
  initialMode,
  options,
}: {
  access: PlanAccess;
  initialMode: string;
  options: Options;
}) {
  const [list, history] = useState<Summary[]>([]);
  const [data, display] = useState<Snapshot>();
  const [input, edit] = useState<Config>(fresh(initialMode, options));
  const [busy, wait] = useState(false);
  const [error, say] = useState('');
  const [dirty, mark] = useState(false);
  const [name, title] = useState('调度方案');
  const [checked, check] = useState(false);
  const { api, url } = access;
  useEffect(() => {
    let active = true;
    api<Summary[]>('')
      .then((items) => {
        if (active) history(items);
      })
      .catch((e) => {
        if (active) say(e.message);
      });
    return () => {
      active = false;
    };
  }, [api]);
  async function run(action: () => Promise<void>) {
    wait(true);
    say('');
    try {
      await action();
    } catch (e) {
      say((e as Error).message);
    } finally {
      wait(false);
    }
  }
  function load(snapshot: Snapshot) {
    display(snapshot);
    edit({ ...snapshot.config, parent: snapshot.version ?? snapshot.config.parent });
    mark(false);
    check(false);
    if (snapshot.name) title(snapshot.name);
  }
  function patch(change: Partial<Config>) {
    edit({ ...input, ...change });
    mark(true);
    check(false);
    say('');
  }
  function preview(config: Config) {
    mark(true);
    check(false);
    return run(async () => {
      const outcome = await api<
        Snapshot | { pending: { line: number; order: string; count: number }[]; version: number }
      >('/preview', config);
      if ('pending' in outcome) {
        const description = outcome.pending
          .map((r) => r.order + ' · ' + r.count + ' 托')
          .join('、');
        if (!window.confirm(description + ' 超出单车能力，批准本次按整托拆单？')) {
          say('拆单未批准，未生成方案。');
          return;
        }
        load(
          await api<Snapshot>('/preview', {
            ...config,
            catalog_version: outcome.version,
            options: { ...config.options, approved: outcome.pending.map((s) => s.line) },
          }),
        );
      } else load(outcome);
    });
  }
  async function save() {
    if (!data || dirty) return;
    await run(async () => {
      const saved = await api<Snapshot>('', {
        config: data.config,
        digest: data.digest,
        reviewed: checked,
        name,
      });
      load(saved);
      history(await api<Summary[]>(''));
    });
  }
  const trips = data?.selected.trips ?? [];
  const orders = data?.selected.orders ?? [];
  const carriers = new Set([...trips, ...orders].map((t) => t.carrier!));
  const tables = data?.batch.catalog;
  const chooseCarrier = (key: string) => (
    <label>
      承运商
      <select
        aria-label={'承运商 ' + key}
        value={input.carriers[key] ?? ''}
        onChange={(e) => patch({ carriers: { ...input.carriers, [key]: e.target.value } })}
      >
        <option value="">自动择优</option>
        {tables?.供应商.map((r) => (
          <option key={r.供应商} value={r.供应商}>
            {r.供应商} · {r.名称}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <fieldset className="delivery" disabled={busy}>
      <div className="tools">
        <h3>调度与仓库复核</h3>
        <button
          className="primary"
          onClick={() => {
            title('调度方案');
            preview(fresh(initialMode, options));
          }}
        >
          进入调度复核
        </button>
        {list.length > 0 && (
          <select
            aria-label="历史方案"
            value={dirty ? '' : (data?.version ?? '')}
            onChange={(e) => {
              const v = e.target.value;
              if (v) run(async () => load(await api<Snapshot>('/' + v)));
            }}
          >
            <option value="">历史方案（{list.length}）</option>
            {list.map((r) => (
              <option key={r.version} value={r.version}>
                V{r.version} · {r.name} · {r.mode} · ¥ {r.total} ·{' '}
                {r.reviewed ? '已复核' : '待复核'}
              </option>
            ))}
          </select>
        )}
      </div>
      {!data && (
        <p>
          按{initialMode || '冷链车'}
          方案进入。可在整批比价中选择运输方式，已保存的方案可从历史方案打开。
        </p>
      )}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {data && (
        <>
          <p>
            {data.version
              ? '已保存 V' +
                data.version +
                ' · ' +
                data.name +
                ' · ' +
                (data.reviewed ? '已复核' : '待复核')
              : '试算预览'}{' '}
            · 主数据 V{data.config.catalog_version} · {data.rule} · {data.solver} · 成本推荐{' '}
            {data.recommendation.join('、') || '暂无'}{' '}
            {data.config.parent > 0 && ' · 源自 V' + data.config.parent}
          </p>
          <div className="tools">
            <label>
              运输方式
              <select
                value={input.mode}
                onChange={(e) => {
                  const cfg = {
                    ...fresh(e.target.value, input.options),
                    catalog_version: input.catalog_version,
                    parent: input.parent,
                  };
                  patch(cfg);
                  preview(cfg);
                }}
              >
                <option>冷链车</option>
                <option>温控箱</option>
              </select>
            </label>
            <button
              className="plain"
              onClick={() => {
                if (window.confirm('按最新主数据重新生成方案并清除本页调度调整？历史版本将保留。'))
                  preview({
                    ...fresh(input.mode, input.options),
                    catalog_version: -1,
                    options: { ...input.options, approved: [] },
                    parent: input.parent,
                  });
              }}
            >
              按最新主数据重算
            </button>
            <button
              className="plain"
              onClick={() =>
                preview({
                  ...fresh(input.mode, input.options),
                  catalog_version: input.catalog_version,
                  parent: input.parent,
                })
              }
            >
              恢复自动分配
            </button>
          </div>
          {input.mode === '冷链车' && (
            <>
              <div className="tools">
                <label>
                  <input
                    type="checkbox"
                    checked={input.options.mix}
                    onChange={(e) =>
                      patch({ options: { ...input.options, mix: e.target.checked }, actual: {} })
                    }
                  />{' '}
                  同点混托
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={input.options.multi_supplier}
                    onChange={(e) =>
                      patch({ options: { ...input.options, multi_supplier: e.target.checked } })
                    }
                  />{' '}
                  分车选择承运商
                </label>
                <label>
                  组托规格
                  <select
                    value={input.options.pallet}
                    onChange={(e) =>
                      patch({
                        options: { ...input.options, pallet: e.target.value, approved: [] },
                        actual: {},
                        moves: {},
                        vehicles: {},
                        carriers: {},
                      })
                    }
                  >
                    {tables?.托盘.map((p) => (
                      <option key={p.托盘编码}>{p.托盘编码}</option>
                    ))}
                  </select>
                </label>
              </div>
              <p>
                同车填相同车次，分车填不同正整数。移单会清除车型、承运商和实托调整，请重新校验。
              </p>
              <div className="allocations">
                {data.selected.assignments?.map((a) => (
                  <label key={a.key}>
                    {a.order} · {a.stop} {a.split ? '已批分托 ' + a.key : ''}
                    <input
                      type="number"
                      min="1"
                      aria-label={'车次 ' + a.key}
                      value={input.moves[a.key] ?? a.original}
                      onChange={(e) =>
                        patch({
                          moves: { ...input.moves, [a.key]: Number(e.target.value) },
                          actual: {},
                          vehicles: {},
                          carriers: {},
                        })
                      }
                    />
                  </label>
                ))}
              </div>
              {trips.map((t) => (
                <div className="review-trip" key={t.route}>
                  <div className="tools">
                    <b>第 {t.route} 车</b>
                    {chooseCarrier(t.route)}
                    <label>
                      车型
                      <select
                        aria-label={'车型 ' + t.route}
                        value={input.vehicles[t.route] ?? ''}
                        onChange={(e) =>
                          patch({ vehicles: { ...input.vehicles, [t.route]: e.target.value } })
                        }
                      >
                        <option value="">自动择优</option>
                        {tables?.车辆
                          .filter((v) => v.温区 === input.options.zone)
                          .map((r) => (
                            <option key={r.车型}>{r.车型}</option>
                          ))}
                      </select>
                    </label>
                  </div>
                  <div className="allocations">
                    {t.checks.map((k) => (
                      <label key={k.key}>
                        {k.stop} · 预估 {k.expected} 托 · 实托
                        <input
                          type="number"
                          min="1"
                          aria-label={'实托 ' + k.key}
                          value={input.actual[k.key] ?? (dirty ? k.expected : k.actual)}
                          onChange={(e) =>
                            patch({ actual: { ...input.actual, [k.key]: Number(e.target.value) } })
                          }
                        />
                      </label>
                    ))}
                  </div>
                  {!dirty && (
                    <Vehicle
                      key={data.digest}
                      trip={t}
                      index={Number(t.route) - 1}
                      lines={data.batch.lines}
                    />
                  )}
                </div>
              ))}
            </>
          )}
          {input.mode === '温控箱' &&
            orders.map((o) => (
              <div className="review-trip" key={o.route}>
                <div className="tools">
                  <b>{o.order}</b>
                  {chooseCarrier(o.route)}
                </div>
                {!dirty && <ParcelCard key={data.digest} order={o} lines={data.batch.lines} />}
              </div>
            ))}
          <div className="tools">
            <label>
              整批调价（元）
              <input value={input.delta} onChange={(e) => patch({ delta: e.target.value })} />
            </label>
            <label>
              调整原因
              <input
                maxLength={500}
                value={input.reason}
                onChange={(e) => patch({ reason: e.target.value })}
              />
            </label>
            <button className="plain" onClick={() => preview(input)}>
              重新校验并计价
            </button>
          </div>
          {dirty ? (
            <p className="notice">当前调整尚未通过校验，不能保存或导出。</p>
          ) : (
            <>
              <div className="plan-total">
                <strong>调度总额 ¥ {data.total}</strong>
                <span>
                  运费 {data.selected.total} 元 · 调价 {input.delta} 元
                </span>
              </div>
              {data.version && data.reviewed && (
                <div className="tools">
                  <a href={url('/' + data.version + '/xlsx')} download>
                    下载内部原单核对表
                  </a>
                  {[...carriers].map((id) => (
                    <a
                      key={id}
                      href={url('/' + data.version + '/xlsx?carrier=' + encodeURIComponent(id))}
                      download
                    >
                      下载 {id} {trips.length ? '供应商约车表' : '零担发运表'}
                    </a>
                  ))}
                </div>
              )}
              {data.version ? (
                <div className="tools">
                  <button className="plain" onClick={() => preview(input)}>
                    基于此版调整
                  </button>
                </div>
              ) : (
                <div className="tools">
                  <label>
                    方案名称
                    <input maxLength={100} value={name} onChange={(e) => title(e.target.value)} />
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={(e) => check(e.target.checked)}
                    />{' '}
                    已逐项核对实际托数或零担箱及费用
                  </label>
                  <button className="primary" disabled={!name.trim()} onClick={save}>
                    {checked ? '确认复核并保存' : '保存待复核方案'}
                  </button>
                </div>
              )}
            </>
          )}
        </>
      )}
    </fieldset>
  );
}
