import { useEffect, useRef, useState, type ReactNode } from 'react';
import {
  ArrowRightOutlined,
  AuditOutlined,
  CheckCircleFilled,
  DownloadOutlined,
  FileExcelOutlined,
  ReloadOutlined,
  SaveOutlined,
  UndoOutlined,
  UpOutlined,
} from '@ant-design/icons';
import { PackingLoader } from '@alds/workbench/loading';
import { DownloadLink } from '@alds/workbench/download';
import { Vehicle, ParcelCard, type Trip, type Parcel } from './LoadView';
import type { components } from './services/generated/api-types';
import { useRecords } from './useRecords';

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
  setEdited: (edited: boolean) => void;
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

export function ParcelList<T extends Parcel>({
  orders,
  heading,
  children,
}: {
  orders: T[];
  heading: string;
  children: (item: T) => ReactNode;
}) {
  const table = useRecords(orders, {}, (row, query) =>
    [row.order, row.city, row.carrier].some((v) => v?.toLowerCase().includes(query)),
  );
  return (
    <>
      <div className="quote-head">
        <h3>{heading}</h3>
        {orders.length > 8 && (
          <>
            {table.searchField('搜索零担订单', '原单号、城市或承运商')}
            {table.pager}
          </>
        )}
      </div>
      {table.rows.map(children)}
      {!table.rows.length && (
        <p className="plan-note">
          {orders.length ? '没有符合条件的零担订单' : '此批次暂无零担报价'}
        </p>
      )}
    </>
  );
}

export function Delivery({
  access,
  initialMode,
  options,
  active,
  setActive,
  busy,
  setBusy,
}: {
  active: boolean;
  setActive: (active: boolean) => void;
  busy: string;
  setBusy: (label: string) => void;
  access: PlanAccess;
  initialMode: string;
  options: Options;
}) {
  const [list, history] = useState<Summary[]>([]);
  const [data, display] = useState<Snapshot>();
  const [input, edit] = useState<Config>(fresh(initialMode, options));
  const [loadingHistory, setLoadingHistory] = useState(true);
  const panel = useRef<HTMLFieldSetElement>(null);
  useEffect(() => {
    if (!active) return;
    panel.current?.scrollIntoView({
      block: 'start',
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
        ? 'instant'
        : 'smooth',
    });
  }, [active]);
  const [error, say] = useState('');
  const [dirty, mark] = useState(false);
  const [name, title] = useState('调度方案');
  const [checked, check] = useState(false);
  const { api, url, setEdited } = access;
  // Repricing clears dirty, but adjustments are not saved until a version exists.
  useEffect(() => {
    if (data?.version) setEdited(false);
  }, [data, setEdited]);
  useEffect(() => () => setEdited(false), [setEdited]);
  useEffect(() => {
    let mounted = true;
    api<Summary[]>('')
      .then((items) => {
        if (mounted) history(items);
      })
      .catch((e) => {
        if (mounted) say(e.message);
      })
      .finally(() => {
        if (mounted) setLoadingHistory(false);
      });
    return () => {
      mounted = false;
    };
  }, [api]);
  async function run(label: string, action: () => Promise<void>) {
    setBusy(label);
    say('');
    try {
      await action();
    } catch (e) {
      say((e as Error).message);
    } finally {
      setBusy('');
    }
  }
  function load(snapshot: Snapshot) {
    display(snapshot);
    setActive(true);
    edit({ ...snapshot.config, parent: snapshot.version ?? snapshot.config.parent });
    mark(false);
    check(false);
    if (snapshot.name) title(snapshot.name);
  }
  function patch(change: Partial<Config>) {
    setEdited(true);
    edit({ ...input, ...change });
    mark(true);
    check(false);
    say('');
  }
  function preview(config: Config) {
    mark(true);
    check(false);
    return run('正在校验并计价…', async () => {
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
    await run('正在保存调度方案…', async () => {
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
  const expanded = !!data && active;
  const reprice = (
    <button className={dirty ? 'primary' : 'plain'} onClick={() => preview(input)}>
      <ReloadOutlined aria-hidden />
      重新校验并计价
    </button>
  );
  const status = busy ? (
    <PackingLoader label={busy} />
  ) : error ? (
    <p className="problem" role="alert">
      {error}
    </p>
  ) : null;
  return (
    <fieldset className="panel delivery" aria-label="调度与仓库复核" ref={panel} disabled={!!busy}>
      <div className="delivery-head">
        <div>
          <h3>
            <AuditOutlined aria-hidden />
            调度与仓库复核
          </h3>
          {expanded ? (
            <div className="plan-note">
              <span>
                {data.version ? '已保存 V' + data.version + ' · ' + data.name : '试算预览'}
              </span>
              {dirty ? (
                <b>调整待校验</b>
              ) : (
                data.version && (
                  <b className={data.reviewed ? 'verified' : ''}>
                    {data.reviewed ? '已复核' : '待复核'}
                  </b>
                )
              )}
              <span>成本推荐 {data.recommendation.join('、') || '暂无'}</span>
              <details className="rule-info">
                <summary>主数据 V{data.config.catalog_version}</summary>
                规则 {data.rule}，求解器 {data.solver}
                {data.config.parent > 0 && '，源自 V' + data.config.parent}
              </details>
            </div>
          ) : (
            <p>
              {data
                ? '已保留当前调整，可继续复核。'
                : '将按' + (initialMode || '冷链车') + '方案复核。可核对分配、调整费用并保存版本。'}
            </p>
          )}
        </div>
        {loadingHistory ? (
          <PackingLoader label="正在读取历史方案…" />
        ) : (
          list.length > 0 && (
            <select
              aria-label="历史方案"
              value={dirty || !expanded ? '' : (data.version ?? '')}
              onChange={(e) => {
                const v = e.target.value;
                if (v) run('正在读取历史方案…', async () => load(await api<Snapshot>('/' + v)));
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
          )
        )}
        {data ? (
          <button className="plain" aria-expanded={active} onClick={() => setActive(!active)}>
            {active ? (
              <>
                <UpOutlined aria-hidden />
                收起复核
              </>
            ) : (
              <>
                继续调度复核
                <ArrowRightOutlined aria-hidden />
              </>
            )}
          </button>
        ) : (
          <button
            className="primary"
            onClick={() => {
              title('调度方案');
              preview(fresh(initialMode, options));
            }}
          >
            进入调度复核
            <ArrowRightOutlined aria-hidden />
          </button>
        )}
      </div>
      {!expanded && status}
      {expanded && (
        <>
          <div className="delivery-options">
            <label>
              运输方式
              <select
                aria-label="运输方式"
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
            {input.mode === '冷链车' && (
              <>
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
              </>
            )}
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
              <ReloadOutlined aria-hidden />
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
              <UndoOutlined aria-hidden />
              恢复自动分配
            </button>
          </div>
          {input.mode === '冷链车' && (
            <>
              <div className="plan-heading">
                <h4>车次分配</h4>
                <span>
                  同车填相同车次，分车填不同正整数。移单会清除车型、承运商和实托调整，请重新校验。
                </span>
              </div>
              <div className="allocations">
                {data.selected.assignments?.map((a) => (
                  <label key={a.key}>
                    <span>
                      <b>{a.order}</b> · {a.stop} {a.split ? '已批分托 ' + a.key : ''}
                    </span>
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
                  <div className="delivery-options">
                    <h4>第 {t.route} 车</h4>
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
                        <span>
                          <b>{k.stop}</b> · 预估 {k.expected} 托
                        </span>
                        实托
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
          {input.mode === '温控箱' && (
            <ParcelList key={data.version} orders={orders} heading="零担承运商分配">
              {(o) => (
                <div className="review-parcel" key={o.route}>
                  <div className="delivery-options">{chooseCarrier(o.route)}</div>
                  {dirty ? (
                    <strong>
                      {o.order} · {o.city}
                    </strong>
                  ) : (
                    <ParcelCard key={data.digest} order={o} lines={data.batch.lines} />
                  )}
                </div>
              )}
            </ParcelList>
          )}
          <div className="fee-adjust">
            <label>
              整批调价（元）
              <input value={input.delta} onChange={(e) => patch({ delta: e.target.value })} />
            </label>
            <label>
              调整原因
              <input
                placeholder="非零调价需填写原因"
                maxLength={500}
                value={input.reason}
                onChange={(e) => patch({ reason: e.target.value })}
              />
            </label>
            {!dirty && reprice}
          </div>
          <div className={'delivery-actions' + (dirty || busy ? ' pending' : '')}>
            {status}
            {busy ? null : dirty ? (
              <>
                {!status && <p>请先校验调整，再保存或导出。</p>}
                {reprice}
              </>
            ) : (
              <>
                <div className="review-total">
                  <strong>调度总额 ¥ {data.total}</strong>
                  <span>
                    运费 {data.selected.total} 元 · 调价 {input.delta} 元
                  </span>
                </div>
                {data.version && data.reviewed && (
                  <div className="shipment-downloads">
                    <DownloadLink href={url('/' + data.version + '/xlsx')} download>
                      <FileExcelOutlined aria-hidden />
                      下载内部原单核对表
                    </DownloadLink>
                    {[...carriers].map((id) => (
                      <DownloadLink
                        key={id}
                        href={url('/' + data.version + '/xlsx?carrier=' + encodeURIComponent(id))}
                        download
                      >
                        <DownloadOutlined aria-hidden />
                        下载 {id} {trips.length ? '供应商约车表' : '零担发运表'}
                      </DownloadLink>
                    ))}
                  </div>
                )}
                {data.version ? (
                  <button className="plain" onClick={() => preview(input)}>
                    基于此版调整
                  </button>
                ) : (
                  <>
                    <label>
                      方案名称
                      <input
                        maxLength={100}
                        value={name}
                        onChange={(e) => {
                          setEdited(true);
                          title(e.target.value);
                        }}
                      />
                    </label>
                    <label>
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(e) => {
                          setEdited(true);
                          check(e.target.checked);
                        }}
                      />
                      已逐项核对实际托数或零担箱及费用
                    </label>
                    <button className="primary" disabled={!name.trim()} onClick={save}>
                      {checked ? <CheckCircleFilled aria-hidden /> : <SaveOutlined aria-hidden />}
                      {checked ? '确认复核并保存' : '保存待复核方案'}
                    </button>
                  </>
                )}
              </>
            )}
          </div>
        </>
      )}
    </fieldset>
  );
}
