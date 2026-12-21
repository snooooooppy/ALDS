import { TruckPlan } from './TruckPlan';
import { useEffect, useState } from 'react';
import type { components } from './services/generated/api-types';

type Masters = components['schemas']['Masters'];
type Draft = components['schemas']['Draft'] & { sources: string[] };
type Row = Record<string, string>;
type Version = {
  id: string;
  revision: number;
  name: string;
  day: string;
  period: string;
  confirmed: number;
};
type Workspace = {
  token: string;
  masters: Masters;
  columns: Record<string, string[]>;
  fields: string[];
  history: Version[];
};
type Batch = Draft & {
  id?: string;
  confirmed?: boolean;
  catalog?: Masters['tables'];
  groups?: { warehouse: string; province: string; temperature: string; lines: number[] }[];
  issues?: string[];
};
const api = '/commercial/api/v1/';
function endpoint(path: string, id = '') {
  return (
    api +
    path +
    (id ? (path.includes('?') ? '&' : '?') + 'sample_id=' + encodeURIComponent(id) : '')
  );
}
async function send<T>(id: string, path: string, token = '', data?: object): Promise<T> {
  const form = data instanceof FormData;
  const response = await fetch(endpoint(path, id), {
    method: data ? (path === 'masters' ? 'PUT' : 'POST') : 'GET',
    headers: data
      ? { 'X-Commercial-Token': token, ...(form ? {} : { 'Content-Type': 'application/json' }) }
      : {},
    body: form ? data : data ? JSON.stringify(data) : undefined,
  });
  if (!response.headers.get('content-type')?.includes('application/json'))
    throw new Error('请从 8501 入口打开商业化工作台');
  const result = await response.json();
  if (response.status === 422 && path.endsWith('/plans/preview') && result.detail?.pending)
    return result.detail;
  if (!response.ok)
    throw new Error(
      typeof result.detail === 'string' ? result.detail : '请检查批次字段、文件格式和明细行数',
    );
  return result;
}
function fresh(version: number): Batch {
  const now = new Date();
  const date = new Date(now.valueOf() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  return {
    date,
    period: now.getHours() < 12 ? '上午' : '下午',
    name: '发运批次 ' + date,
    lines: [],
    sources: [],
    catalog_version: version,
    revision: 0,
  };
}

const sampleKey = 'alds.commercial.sample';
type Demo = { id: string; workspace: Workspace; batch: Batch };
async function readDemo(id: string): Promise<Demo> {
  const workspace = await send<Workspace>(id, 'workspace');
  const latest = workspace.history[0];
  const batch = await send<Batch>(id, 'batches/' + latest.id);
  return { id, workspace, batch };
}

export function Dispatch() {
  const [data, setData] = useState<Workspace>();
  const [demo, setDemo] = useState<Demo>();
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    async function init() {
      const real = await send<Workspace>('', 'workspace');
      const id = sessionStorage.getItem(sampleKey);
      if (id) {
        try {
          const restored = await readDemo(id);
          if (active) setDemo(restored);
        } catch {
          if (active) {
            sessionStorage.removeItem(sampleKey);
            setError('示例未能恢复，已返回原工作区。');
          }
        }
      }
      if (active) setData(real);
    }
    init().catch((e) => {
      if (active) setError(e.message);
    });
    return () => {
      active = false;
    };
  }, []);
  if (!data)
    return (
      <p className="service-state">
        {error ? '批次服务未连接，请使用 Docker 8501 入口。下方示例可独立使用。' : '正在读取批次…'}
      </p>
    );
  async function switchDemo(exit = false) {
    setError('');
    if (exit) {
      try {
        if (demo) await send(demo.id, 'sample/exit', demo.workspace.token, {});
      } catch {
        setError('已返回原工作区。未连接的示例会自动过期。');
      }
      sessionStorage.removeItem(sampleKey);
      setDemo(undefined);
      return;
    }
    const { id } = await send<{ id: string }>(
      demo?.id ?? '',
      'sample',
      demo?.workspace.token ?? data!.token,
      {},
    );
    const next = await readDemo(id);
    sessionStorage.setItem(sampleKey, id);
    setDemo(next);
  }
  return (
    <>
      {error && (
        <p className="notice" role="status">
          {error}
        </p>
      )}
      <Desk initial={data} inactive={!!demo} switchDemo={switchDemo} />
      {demo && <Desk key={demo.id} initial={demo.workspace} demo={demo} switchDemo={switchDemo} />}
    </>
  );
}

function Desk({
  initial,
  inactive,
  demo,
  switchDemo,
}: {
  initial: Workspace;
  inactive?: boolean;
  demo?: Demo;
  switchDemo: (exit?: boolean) => Promise<void>;
}) {
  function request<T>(path: string, token = '', data?: object) {
    return send<T>(demo?.id ?? '', path, token, data);
  }
  const [tab, open] = useState('发运批次');
  const [masters, setMasters] = useState(initial.masters);
  const [history, setHistory] = useState(initial.history);
  const [batch, setBatch] = useState<Batch>(() => demo?.batch ?? fresh(masters.version));
  const [locked, lock] = useState(!!demo?.batch.confirmed);
  const [dirty, mark] = useState(false);
  const [changed, edit] = useState(false);
  const [busy, wait] = useState(false);
  const [message, say] = useState('');
  const [kind, choose] = useState('产品');
  const [index, select] = useState(0);
  const [issueOnly, filter] = useState(false);
  const line = batch.lines[index];
  const tables = locked && batch.catalog ? batch.catalog : masters.tables;
  const list = tables[kind];
  const unresolved = (r: Row) => r.核对 !== '是' || !!r.问题;
  const count = batch.lines.filter(unresolved).length;
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (dirty || changed) {
        event.preventDefault();
        event.returnValue = true;
      }
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty, changed]);
  async function run(action: () => Promise<void>) {
    wait(true);
    say('');
    try {
      await action();
    } catch (e) {
      say(e instanceof Error ? e.message : String(e));
    } finally {
      wait(false);
    }
  }
  function patch(value: Partial<Batch>) {
    mark(true);
    say('');
    setBatch({ ...batch, ...value, groups: [], issues: [] });
  }
  function updateLine(fields: Row) {
    patch({
      lines: batch.lines.map((r, i) => (i === index ? { ...r, 核对: '', 问题: '', ...fields } : r)),
    });
  }
  function replaceBatch(next: Batch, readonly: boolean) {
    setBatch(next);
    lock(readonly);
    select(0);
    filter(false);
    mark(false);
    open('发运批次');
    say('');
  }
  async function append(file: File) {
    const body = new FormData();
    body.append('file', file);
    const result = await request<{ id: string; lines: Row[] }>('sources', initial.token, body);
    if (batch.sources.includes(result.id)) throw Error('该文件已在本批次中');
    if (batch.lines.length + result.lines.length > 1000)
      throw Error('单批最多 1000 行，请分批处理');
    select(batch.lines.length);
    filter(false);
    patch({ lines: [...batch.lines, ...result.lines], sources: [...batch.sources, result.id] });
    say('已读取 ' + result.lines.length + ' 行，请逐行对照原单。');
  }
  async function save(confirm = false) {
    if (confirm && !window.confirm('确认后锁定本批订单与主数据快照，继续吗？')) return;
    const params = new URLSearchParams({ confirm: String(confirm) });
    if (batch.id) params.set('key', batch.id);
    const next = await request<Batch>('batches?' + params, initial.token, {
      name: batch.name,
      date: batch.date,
      period: batch.period,
      revision: batch.revision,
      catalog_version: masters.version,
      sources: batch.sources,
      lines: batch.lines.map((row) =>
        Object.fromEntries([...initial.fields, '核对', 'ref'].map((k) => [k, row[k] ?? ''])),
      ),
    });
    setBatch(next);
    mark(false);
    lock(confirm);
    setHistory([
      {
        name: next.name,
        day: next.date,
        period: next.period,
        id: next.id!,
        revision: next.revision,
        confirmed: Number(confirm),
      },
      ...history,
    ]);
    const first = next.lines.findIndex(unresolved);
    if (first >= 0) select(first);
    say(
      confirm
        ? '批次已确认，原单与主数据已锁定。'
        : first >= 0
          ? '草稿已保存，请处理待核对行。'
          : '草稿校验通过，可以确认批次。',
    );
  }
  function changeTable(rows: Row[]) {
    setMasters({ ...masters, tables: { ...masters.tables, [kind]: rows } });
    edit(true);
    say('');
  }
  const newBatch = () => {
    if (!dirty || window.confirm('放弃未保存的明细并新建批次？'))
      replaceBatch(fresh(masters.version), false);
  };
  const numbers = batch.lines
    .map((_, i) => i)
    .filter((i) => !issueOnly || unresolved(batch.lines[i]) || i === index);
  if (inactive) return null;
  return (
    <fieldset className="operations" disabled={busy}>
      <div className="tabs">
        {['发运批次', '主数据', '历史版本'].map((t) => (
          <button
            key={t}
            aria-pressed={tab === t}
            onClick={() => {
              open(t);
              say('');
            }}
          >
            {t}
            {t === '历史版本' ? ' · ' + history.length : ''}
          </button>
        ))}
        {!demo && (
          <button className="plain load-demo" onClick={() => run(() => switchDemo())}>
            载入示例
          </button>
        )}
        <button className="primary" disabled={changed} onClick={newBatch}>
          ＋ 新建批次
        </button>
      </div>
      {demo && (
        <div className="demo-banner">
          <div>
            <strong>示例模式</strong>
            <span>临时数据与正式工作区隔离。重新载入或退出将清除示例修改。</span>
          </div>
          <div className="tools">
            <button className="plain" onClick={() => run(() => switchDemo())}>
              重新载入示例
            </button>
            <button className="plain" onClick={() => run(() => switchDemo(true))}>
              退出示例
            </button>
          </div>
          <div className="tools">
            {demo.workspace.history.slice(-4).map((v) => (
              <button
                className={batch.id === v.id ? 'primary' : 'plain'}
                aria-pressed={batch.id === v.id}
                disabled={changed}
                key={v.id}
                onClick={() =>
                  run(async () => {
                    if (dirty && !window.confirm('放弃未保存的明细并切换示例？')) return;
                    const next = await request<Batch>('batches/' + v.id);
                    replaceBatch(next, !!next.confirmed);
                    if (!next.confirmed && next.catalog_version !== masters.version) {
                      setBatch({
                        ...next,
                        lines: next.lines.map((r) => ({ ...r, 核对: '' })),
                        groups: [],
                      });
                      mark(true);
                    }
                  })
                }
              >
                {v.name}
              </button>
            ))}
          </div>
          {tab === '发运批次' && batch.confirmed && (
            <button
              className="plain"
              disabled={changed}
              onClick={() => {
                replaceBatch(
                  {
                    ...fresh(masters.version),
                    name: batch.name + ' · 副本',
                    sources: batch.sources,
                    lines: batch.lines.map((r) => ({
                      ...r,
                      核对: batch.catalog_version === masters.version ? r.核对 : '',
                    })),
                  },
                  false,
                );
                mark(true);
              }}
            >
              复制为可编辑草稿
            </button>
          )}
          {tab === '发运批次' && batch.confirmed && (
            <button
              className="primary"
              onClick={(e) =>
                e.currentTarget
                  .closest('fieldset')
                  ?.querySelector('.truck-plan')
                  ?.scrollIntoView({ block: 'start' })
              }
            >
              前往冷链车试算
            </button>
          )}
        </div>
      )}
      {busy && <p role="status">正在处理，请稍候…</p>}
      {message && (
        <p role="status" className="notice">
          {message}
        </p>
      )}
      {changed && <p className="notice">主数据尚未保存，请先在主数据页保存或撤销。</p>}
      {tab === '发运批次' && (
        <>
          <div className="batch-meta">
            <label>
              批次名称
              <input
                disabled={locked}
                value={batch.name}
                onChange={(e) => patch({ name: e.target.value })}
              />
            </label>
            <label>
              发货日期
              <input
                type="date"
                disabled={locked}
                value={batch.date}
                onChange={(e) => patch({ date: e.target.value })}
              />
            </label>
            <label>
              发运时段
              <select
                disabled={locked}
                value={batch.period}
                onChange={(e) => patch({ period: e.target.value })}
              >
                {['上午', '下午', '其他'].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
            <b>
              {batch.confirmed ? '已确认' : locked ? '历史快照' : dirty ? '未保存' : '草稿'}{' '}
              {batch.revision > 0 && ' · V' + batch.revision}
            </b>
          </div>
          {!locked && (
            <div className="tools">
              <label className="upload">
                导入 Excel / PDF / OCR
                <input
                  aria-label="导入订单文件"
                  type="file"
                  accept=".xlsx,.pdf,.json"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = '';
                    if (file) void run(() => append(file));
                  }}
                />
              </label>
              <button
                className="plain"
                onClick={() => {
                  select(batch.lines.length);
                  patch({ lines: [...batch.lines, {}] });
                }}
              >
                ＋ 手工录入
              </button>
              <a href={api + 'template'} download>
                下载订单模板
              </a>
              <a href={api + 'template?sample=true'} download>
                下载复核样例
              </a>
            </div>
          )}
          {!batch.lines.length ? (
            <div className="blank">
              <h2>等待录入发运明细</h2>
              <p>可追加多个文件。支持单表 XLSX、拣货单 PDF 和 OCR JSON，单文件不超过 12 MB。</p>
              <p>请核对原单后填写完整外箱数。盒数和尾箱不自动换算。</p>
            </div>
          ) : (
            <>
              <div className="summary">
                <b>
                  {batch.lines.length} 行明细 · {count} 行待核对
                </b>
                <label>
                  <input
                    type="checkbox"
                    checked={issueOnly}
                    onChange={(e) => {
                      filter(e.target.checked);
                      if (e.target.checked) select(Math.max(0, batch.lines.findIndex(unresolved)));
                    }}
                  />{' '}
                  仅看待核对
                </label>
              </div>
              <div className="review-area">
                <div className="line-list">
                  {numbers.map((i) => {
                    const row = batch.lines[i];
                    return (
                      <button key={i} aria-pressed={i === index} onClick={() => select(i)}>
                        <b>
                          {i + 1}. {row.Site || '—'} / {row.原单号 || '未填单号'}
                        </b>
                        <em>{unresolved(row) ? '待核对' : '已核对'}</em>
                        <small>
                          {row.物料编码 || '未填物料'} · {row.数量}
                          {row.单位} · {row.客户}
                        </small>
                      </button>
                    );
                  })}
                </div>
                {line && (
                  <div className="editor">
                    <div className="source">
                      {line.ref ? (
                        <a href={endpoint('sources/' + line.ref.split(':')[0], demo?.id)} download>
                          {line.文件}
                        </a>
                      ) : (
                        '手工录入'
                      )}{' '}
                      {line.位置}
                    </div>
                    {line.提示 && <p className="problem">{line.提示}</p>}
                    {line.原文 && (
                      <details open>
                        <summary>原始内容</summary>
                        <pre>{line.原文}</pre>
                      </details>
                    )}
                    <div className="fields">
                      {initial.fields.map((k) => (
                        <label key={k}>
                          {k}
                          <input
                            list={'choices-' + k}
                            disabled={locked}
                            value={line[k] ?? ''}
                            onChange={(e) => updateLine({ [k]: e.target.value })}
                          />
                        </label>
                      ))}
                    </div>
                    {['Site', '客户', '完整地址', '物料编码', '单位'].map((k) => (
                      <datalist key={k} id={'choices-' + k}>
                        {(k === '单位'
                          ? ['箱', '盒']
                          : tables[
                              k === 'Site' ? '仓库' : k === '物料编码' ? '产品' : '收货点'
                            ].map((r) => r[k])
                        ).map((s, i) => (
                          <option key={i} value={s} />
                        ))}
                      </datalist>
                    ))}
                    {line.问题 ? (
                      <p className="problem">{line.问题}</p>
                    ) : (
                      line.收货点 &&
                      !dirty && (
                        <p>
                          {line.物理仓} · {line.省份} / {line.城市} · 收货点 {line.收货点} ·{' '}
                          {line.温区}
                        </p>
                      )
                    )}
                    {!locked && (
                      <div className="tools">
                        <label>
                          <input
                            type="checkbox"
                            checked={line.核对 === '是'}
                            onChange={(e) => updateLine({ 核对: e.target.checked ? '是' : '' })}
                          />{' '}
                          已核对原单与完整外箱数
                        </label>
                        <button
                          className="plain"
                          onClick={() => {
                            select(batch.lines.length);
                            patch({
                              lines: [
                                ...batch.lines,
                                { ...line, 物料编码: '', 数量: '', 单位: '', 核对: '', 问题: '' },
                              ],
                            });
                          }}
                        >
                          补录同单物料
                        </button>
                        {(!line.ref ||
                          batch.lines.filter((r) => r.ref === line.ref).length > 1) && (
                          <button
                            className="plain"
                            onClick={() => {
                              select(0);
                              patch({ lines: batch.lines.filter((_, i) => i !== index) });
                            }}
                          >
                            移除此行
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </>
          )}
          {batch.confirmed && batch.id && (
            <TruckPlan
              key={batch.id}
              tables={tables}
              lines={batch.lines}
              access={{
                api: (suffix, data) =>
                  request('batches/' + batch.id + '/plans' + suffix, initial.token, data),
                url: (suffix) => endpoint('batches/' + batch.id + '/plans' + suffix, demo?.id),
              }}
              solve={(options, compare) =>
                request(
                  'batches/' + batch.id + (compare ? '/compare' : '/trucks'),
                  initial.token,
                  options,
                )
              }
            />
          )}
          {batch.groups?.map((g) => (
            <p className="notice" key={g.lines[0]}>
              {g.warehouse} · {g.province} · {g.temperature} · 共 {g.lines.length} 行 /{' '}
              {new Set(g.lines.map((n) => batch.lines[n - 1].收货点)).size} 个收货点
            </p>
          ))}
          <div className="tools footer">
            {locked ? (
              <button className="plain" onClick={() => open('主数据')}>
                查看主数据快照 V{batch.catalog_version}
              </button>
            ) : (
              <>
                <button
                  className="plain"
                  disabled={!batch.lines.length || changed}
                  onClick={() => run(() => save())}
                >
                  保存草稿并校验
                </button>
                <button
                  className="primary"
                  disabled={!batch.revision || !!count || dirty || changed || !batch.lines.length}
                  onClick={() => run(() => save(true))}
                >
                  确认并锁定批次
                </button>
              </>
            )}
          </div>
        </>
      )}
      {tab === '主数据' && (
        <>
          <div className="tools">
            <select aria-label="主数据类别" value={kind} onChange={(e) => choose(e.target.value)}>
              {Object.keys(initial.columns).map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
            <b>
              {locked ? '历史快照' : '当前主数据'} V
              {locked ? batch.catalog_version : masters.version}
            </b>
            {!locked && (
              <>
                <button className="plain" onClick={() => changeTable([...list, {}])}>
                  新增一行
                </button>
                <button
                  disabled={!changed}
                  className="primary"
                  onClick={() =>
                    run(async () => {
                      const next = await request<Masters>('masters', initial.token, masters);
                      setMasters(next);
                      edit(false);
                      if (batch.lines.length)
                        patch({ lines: batch.lines.map((r) => ({ ...r, 核对: '' })) });
                      say('已保存主数据，现有批次草稿请重新复核。');
                    })
                  }
                >
                  保存主数据
                </button>
                <button
                  className="plain"
                  disabled={!changed}
                  onClick={() =>
                    run(async () => {
                      setMasters((await request<Workspace>('workspace')).masters);
                      edit(false);
                    })
                  }
                >
                  撤销更改
                </button>
              </>
            )}
          </div>
          <p>
            {locked
              ? '新建批次可返回当前主数据。'
              : '首次初始化为合成示例，请先维护业务数据。尺寸用毫米，重量用克，朝向以英文逗号分隔。'}
          </p>
          {kind === '产品' && (
            <p>
              零担装箱方式可填整箱或拆箱，留空按整箱。拆箱须维护每箱内包装数、内长宽高及内重，并核定朝向和层数。
            </p>
          )}
          {kind === '温控箱' && (
            <p>
              随车使用须填写适用车温区、随车占位（单层上托）及每箱随车单价。留空不参与随车选箱。
            </p>
          )}
          {kind === '报价' && (
            <p>
              城市组合用英文逗号分隔。加点费从第二点起逐点收取，免费请填
              0。冷链车基价和附加费按车计。温控箱按单个目的城市配置，基价与附加费均按箱计。
            </p>
          )}
          <div className="sheet">
            <table>
              <thead>
                <tr>
                  {initial.columns[kind].map((c) => (
                    <th key={c}>{c}</th>
                  ))}
                  {!locked && <th>操作</th>}
                </tr>
              </thead>
              <tbody>
                {list.map((row, i) => (
                  <tr key={i}>
                    {initial.columns[kind].map((k) => (
                      <td key={k}>
                        <input
                          disabled={locked}
                          aria-label={k + ' 第' + (i + 1) + '行'}
                          value={row[k] ?? ''}
                          onChange={(e) =>
                            changeTable(
                              list.map((r, j) => (j === i ? { ...r, [k]: e.target.value } : r)),
                            )
                          }
                        />
                      </td>
                    ))}
                    {!locked && (
                      <td>
                        <button
                          className="plain"
                          onClick={() => changeTable(list.filter((_, j) => i !== j))}
                        >
                          移除
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {tab === '历史版本' && (
        <>
          {!history.length && (
            <div className="blank">保存草稿或确认批次后，可在这里查看每个版本。</div>
          )}
          {history.map((v, i) => {
            const readonly = !!v.confirmed || history.slice(0, i).some((r) => r.id === v.id);
            return (
              <div className="history-row" key={v.id + ':' + v.revision}>
                <b>{v.name}</b>
                <span>
                  {v.day} · {v.period}
                </span>
                <span>
                  V{v.revision} · {v.confirmed ? '已确认' : '草稿'}
                </span>
                <button
                  className="plain"
                  disabled={changed}
                  onClick={() =>
                    run(async () => {
                      if (dirty && !window.confirm('放弃未保存的修改并打开此版本？')) return;
                      const next = await request<Batch>(
                        'batches/' + v.id + '?revision=' + v.revision,
                      );
                      replaceBatch(next, readonly);
                      if (!readonly && next.catalog_version !== masters.version) {
                        setBatch({
                          ...next,
                          lines: next.lines.map((r) => ({ ...r, 核对: '' })),
                          groups: [],
                        });
                        mark(true);
                        say('主数据已变化，请重新核对。');
                      }
                    })
                  }
                >
                  {readonly ? '查看快照' : '继续编辑'}
                </button>
              </div>
            );
          })}
        </>
      )}
    </fieldset>
  );
}
