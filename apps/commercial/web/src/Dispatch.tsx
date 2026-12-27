import { CommercialWorkbench, Examples, Recent } from './CommercialWorkbench';
import {
  AppstoreOutlined,
  ArrowDownOutlined,
  ArrowRightOutlined,
  CheckCircleFilled,
  CloseOutlined,
  CopyOutlined,
  DownloadOutlined,
  EditOutlined,
  ExclamationCircleFilled,
  ExperimentOutlined,
  FileTextOutlined,
  LockOutlined,
  SaveOutlined,
  UploadOutlined,
} from '@ant-design/icons';
import { PackingLoader } from '@alds/workbench/loading';
import { DownloadLink } from '@alds/workbench/download';
import { OrderSheet } from '@alds/workbench/illustrations';
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import type { components } from './services/generated/api-types';
import type { PlanAccess } from './Delivery';
import { OrderReview } from './OrderReview';
import { unresolved } from './orders';

const TruckPlan = lazy(() => import('./TruckPlan').then((m) => ({ default: m.TruckPlan })));
const Catalog = lazy(() => import('./Catalog').then((m) => ({ default: m.Catalog })));
const History = lazy(() => import('./Catalog').then((m) => ({ default: m.History })));

type Masters = components['schemas']['Masters'];
type Draft = components['schemas']['Draft'] & { sources: string[] };
type Row = Record<string, string>;
export type Version = {
  id: string;
  revision: number;
  name: string;
  day: string;
  period: string;
  confirmed: number;
};
type Workspace = {
  max_sources: number;
  ocr_review?: boolean;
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
    headers: token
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

function resetReview(batch: Batch, version: number): Batch {
  return {
    ...batch,
    catalog_version: version,
    groups: [],
    lines: batch.lines.map((r) => ({
      ...r,
      核对: '',
      核对版本: '',
      修订确认: '',
      修订时间: '',
      问题: '',
    })),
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
  // Keep the live React tree mounted, but detach its controls and datalist IDs
  // from the document while the isolated sample owns the screen.
  const [liveHost] = useState(() => document.createElement('div'));
  const attachLive = useCallback(
    (slot: HTMLDivElement | null) => {
      if (!slot) return;
      slot.append(liveHost);
      return () => liveHost.remove();
    },
    [liveHost],
  );
  const [attempt, retry] = useState(0);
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
  }, [attempt]);

  if (!data)
    return (
      <CommercialWorkbench>
        {error ? (
          <div className="home-grid">
            <div role="alert" className="panel service-state">
              <p>批次服务未连接，请检查 8501 入口。</p>
              <button
                className="plain"
                onClick={() => {
                  setError('');
                  retry((n) => n + 1);
                }}
              >
                重新连接
              </button>
            </div>
            <Examples />
          </div>
        ) : (
          <div className="panel service-state">
            <PackingLoader label="正在读取批次…" />
          </div>
        )}
      </CommercialWorkbench>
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
      window.scrollTo({ top: 0 });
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
    window.scrollTo({ top: 0 });
  }
  return (
    <>
      {!demo && <div ref={attachLive} />}
      {createPortal(
        <Desk initial={data} restoreMessage={error} switchDemo={switchDemo} />,
        liveHost,
      )}
      {demo && <Desk key={demo.id} initial={demo.workspace} demo={demo} switchDemo={switchDemo} />}
    </>
  );
}

function Desk({
  initial,
  restoreMessage,
  demo,
  switchDemo,
}: {
  initial: Workspace;
  restoreMessage?: string;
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
  const [pendingSources, setPendingSources] = useState<string[]>([]);
  const sourceLimit = batch.sources.length >= initial.max_sources;
  const [locked, lock] = useState(!!demo?.batch.confirmed);
  const [dirty, mark] = useState(false);
  const [planEdited, setPlanEdited] = useState(false);
  const [changed, edit] = useState(false);
  const [busy, wait] = useState('');
  const [failure, fail] = useState(false);
  const plan = useRef<HTMLDivElement>(null);
  const [dragging, drag] = useState(false);
  const [message, say] = useState('');
  const [kind, choose] = useState('产品');
  const [selected, select] = useState(0);
  const [issueOnly, filter] = useState(false);
  const tables = locked && batch.catalog ? batch.catalog : masters.tables;
  const list = tables[kind];
  const count = batch.lines.filter(unresolved).length;
  const nextPending = issueOnly
    ? batch.lines.findIndex((row, i) => i >= selected && unresolved(row))
    : -1;
  const index =
    issueOnly && count
      ? nextPending < 0
        ? batch.lines.findIndex(unresolved)
        : nextPending
      : selected;
  const access = useMemo<PlanAccess>(() => {
    const path = 'batches/' + batch.id + '/plans';
    return {
      setEdited: setPlanEdited,
      api: (suffix, data) => send(demo?.id ?? '', path + suffix, initial.token, data),
      url: (suffix) => endpoint(path + suffix, demo?.id),
    };
  }, [batch.id, demo?.id, initial.token]);
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (dirty || changed || planEdited) {
        event.preventDefault();
        event.returnValue = true;
      }
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty, changed, planEdited]);
  async function run(action: () => Promise<void>, label = '正在处理…') {
    if (busy) return;
    wait(label);
    fail(false);
    say('');
    try {
      await action();
    } catch (e) {
      fail(true);
      say(e instanceof Error ? e.message : String(e));
    } finally {
      wait('');
    }
  }
  function patch(value: Partial<Batch>) {
    mark(true);
    say('');
    setBatch({ ...batch, ...value, groups: [] });
  }
  function updateLine(fields: Row) {
    const shared = '人工物料清单' in fields;
    const ref = batch.lines[index].ref;
    patch({
      lines: batch.lines.map((row, i) => {
        if (i !== index && !(shared && ref && row.ref === ref)) return row;
        const checking = '核对' in fields;
        return {
          ...row,
          核对: '',
          ...(row.OCR版本 ? { OCR回执: '' } : {}),
          核对版本: fields.核对 === '是' ? String(masters.version) : '',
          问题: '',
          修订时间: '',
          修订确认: checking ? row.修订确认 : '',
          ...fields,
        };
      }),
    });
  }
  function replaceBatch(next: Batch, readonly: boolean) {
    setPendingSources([]);
    const frozen = !initial.ocr_review && next.sources.some((id) => id.startsWith('ocr-'));
    readonly = readonly || frozen;
    const stale =
      !readonly &&
      (next.catalog_version !== masters.version ||
        next.lines.some((r) => r.核对 === '是' && r.核对版本 !== String(masters.version)));
    setBatch(stale ? resetReview(next, masters.version) : next);
    lock(readonly);
    select(0);
    filter(false);
    mark(stale);
    go('发运批次');
    if (frozen) say('新版 OCR 已停用，相关批次仅供查看，恢复服务后可继续复核。');
    else if (stale) say('主数据版本已变化或原核对版本缺失，请重新核对。');
  }
  function applyMasters(next: Masters, saved: boolean) {
    setMasters(next);
    edit(false);
    const changedVersion = next.version !== masters.version;
    if (changedVersion && !locked && batch.lines.length) {
      setBatch(resetReview(batch, next.version));
      mark(true);
      filter(false);
    }
    say(
      (saved ? '已保存主数据。' : '已撤销主数据更改。') +
        (changedVersion && batch.lines.length ? '主数据版本已变化，请重新核对原单。' : ''),
    );
  }
  const page = useCallback(
    (source: string, no: number) =>
      fetch(endpoint('ocr/review/' + source + '/pages/' + no, demo?.id), {
        headers: { 'X-Commercial-Token': initial.token },
      }),
    [demo?.id, initial.token],
  );
  const reviewAccess = initial.ocr_review
    ? {
        page,
        approve: (line: Row, pages: Record<number, string>, resolved: boolean) =>
          void run(async () => {
            const [source, n] = line.ref.split(':');
            const { proof } = await request<{ proof: string }>(
              'ocr/review/' + source + '/lines/' + n,
              initial.token,
              { line, pages, resolved, verified: true, catalog_version: masters.version },
            );
            updateLine({ 核对: '是', OCR回执: proof });
            say('本行已核对，请保存草稿并校验。');
          }, '正在核对原单…'),
      }
    : undefined;

  async function recognize(body: FormData) {
    const { task: submitted, sid } = await request<{ task: string; sid: string }>(
      'ocr/import',
      initial.token,
      body,
    );
    let task = submitted;
    if (batch.sources.some((s) => s.startsWith('ocr-' + sid + '-')))
      throw Error('该文件已在本批次中');
    const end = Date.now() + 600000;
    let refreshed = false;
    while (Date.now() < end) {
      const status = await request<{
        state: string;
        version: number;
        catalog_version: number;
        done: number;
        total: number;
        failed_page?: number;
        error?: string;
      }>('ocr/jobs/' + task, initial.token);
      if (status.state === 'completed') {
        if (status.catalog_version !== masters.version && !refreshed) {
          const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) =>
            n.toString(16).padStart(2, '0'),
          ).join('');
          task = (
            await request<{ task: string }>(
              'ocr/jobs?sid=' + sid + '&reprocess=' + id,
              initial.token,
              {},
            )
          ).task;
          refreshed = true;
          continue;
        }
        return request<{ id: string; lines: Row[] }>(
          'ocr/review/ocr-' + sid + '-' + status.version,
          initial.token,
        );
      }
      if (status.error === 'storage_full') throw Error('商业化 OCR 存储空间不足，请联系管理员。');
      if (['failed', 'cancelled'].includes(status.state))
        throw Error(
          (status.failed_page ? '第 ' + status.failed_page + ' 页' : '文件') +
            '识别未完成，请检查原件或重试。',
        );
      wait(
        status.state === 'queued'
          ? 'PDF 等待识别…'
          : '正在读取 PDF · ' + status.done + ' / ' + (status.total || '…') + ' 页',
      );
      await new Promise((resolve) => setTimeout(resolve, 400));
    }
    throw Error('识别等待超时，请稍后重新导入。');
  }

  async function append(file: File) {
    if (sourceLimit)
      throw Error(
        '单批最多 ' + initial.max_sources + ' 个来源文件，请移除未保存的文件或新建批次。',
      );
    const body = new FormData();
    body.append('file', file);
    const result =
      reviewAccess && /\.pdf$/i.test(file.name)
        ? await recognize(body)
        : await request<{ id: string; lines: Row[] }>('sources', initial.token, body);
    if (batch.sources.includes(result.id)) throw Error('该文件已在本批次中');
    if (batch.lines.length + result.lines.length > 1000)
      throw Error('单批最多 1000 行，请分批处理');
    select(batch.lines.length);
    filter(false);
    setPendingSources([...pendingSources, result.id]);
    patch({ lines: [...batch.lines, ...result.lines], sources: [...batch.sources, result.id] });
    window.scrollTo({ top: 0 });
    say('已读取 ' + result.lines.length + ' 行，请逐行对照原单。');
  }
  function removeSource(id: string) {
    if (locked || !pendingSources.includes(id)) return;
    const belongs = (row: Row) => row.ref?.startsWith(id + ':');
    const related = batch.lines.filter(belongs);
    if (
      !related.length ||
      !window.confirm(
        '从本批次移除「' +
          related[0].文件 +
          '」及其 ' +
          related.length +
          ' 行明细？补录和修改也会移除。',
      )
    )
      return;
    const lines = batch.lines.filter((row) => !belongs(row));
    select(Math.max(0, Math.min(index, lines.length - 1)));
    filter(false);
    setPendingSources(pendingSources.filter((s) => s !== id));
    patch({ lines, sources: batch.sources.filter((s) => s !== id) });
    say('已从本批次移除「' + related[0].文件 + '」及其 ' + related.length + ' 行明细。');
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
        Object.fromEntries(
          [
            ...initial.fields,
            '核对',
            '核对版本',
            '修订原因',
            '修订确认',
            '人工物料清单',
            ...(row.OCR版本 ? ['OCR回执'] : []),
            'ref',
          ].map((k) => [k, row[k] ?? '']),
        ),
      ),
    });
    setBatch(next);
    setPendingSources([]);
    window.scrollTo({ top: 0 });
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
  function canReplace(action: string, target?: Version) {
    const sameVersion = target && target.id === batch.id && target.revision === batch.revision;
    if (!dirty && (!planEdited || sameVersion)) return true;
    return window.confirm(
      '放弃未保存的' + (planEdited ? '调度调整' : '明细') + '并' + action + '？',
    );
  }
  const newBatch = () => {
    if (canReplace('新建批次')) replaceBatch(fresh(masters.version), false);
  };

  function go(next: string) {
    open(next);
    say('');
    window.scrollTo({ top: 0 });
  }
  function importFile(file: File) {
    return run(async () => {
      if (!/\.(xlsx|pdf|json)$/i.test(file.name)) throw Error('请使用 XLSX、PDF 或 JSON 文件。');
      if (file.size === 0 || file.size > 12 * 1024 * 1024)
        throw Error('请选择非空且不超过 12 MB 的文件。');
      await append(file);
    }, '正在读取订单文件…');
  }
  const openVersion = (v: Version, readonly: boolean) =>
    run(async () => {
      if (!canReplace('打开此版本', v)) return;
      const next = await request<Batch>('batches/' + v.id + '?revision=' + v.revision);
      replaceBatch(next, readonly);
    }, '正在打开批次…');

  const home = tab === '发运批次' && !batch.lines.length;
  const state = batch.confirmed ? '已确认' : locked ? '历史快照' : dirty ? '未保存' : '草稿';
  const intro =
    tab === '主数据'
      ? {
          title: '主数据',
          subtitle: locked
            ? '查看批次锁定时的主数据快照。'
            : '维护仓库、收货点、装载规格和运输报价。',
        }
      : tab === '历史版本'
        ? { title: '历史版本', subtitle: '继续编辑最近的草稿，或打开已保存的批次快照。' }
        : home
          ? {}
          : batch.confirmed
            ? {
                title: '运输方案与调度',
                subtitle: '按当前批次的订单和主数据快照试算运费、复核装载并导出约车表。',
              }
            : {
                title: '发运明细核对',
                subtitle: '逐行核对原单与完整外箱数，保存草稿并校验后再锁定批次。',
              };
  const loadDemo = () => run(() => switchDemo(), '正在载入示例…');
  const upload = (
    <label
      className={'upload' + (home ? ' drop-zone' : ' plain')}
      data-dragging={dragging}
      onDragOver={(event) => {
        event.preventDefault();
        if (!busy && !sourceLimit) drag(true);
      }}
      onDragLeave={() => drag(false)}
      onDrop={(event) => {
        event.preventDefault();
        drag(false);
        if (busy) return;
        const files = event.dataTransfer.files;
        if (files.length > 1) {
          fail(true);
          say('请每次导入一个文件，可以依次追加。');
        } else if (files[0]) void importFile(files[0]);
      }}
    >
      <input
        aria-label="导入订单文件"
        disabled={sourceLimit}
        type="file"
        accept=".xlsx,.pdf,.json"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = '';
          if (file) void importFile(file);
        }}
      />
      {home ? (
        <>
          <OrderSheet loaded={false} />
          <b>{dragging ? '松开以导入订单' : '拖放订单文件至此'}</b>
          <span>单表 XLSX、拣货单 PDF 或 OCR JSON，每个文件不超过 12 MB</span>
          <span className="primary">
            <UploadOutlined aria-hidden />
            选择文件并导入
          </span>
        </>
      ) : (
        <>
          <UploadOutlined aria-hidden />
          {sourceLimit ? '文件数已达上限' : '追加文件'}
        </>
      )}
    </label>
  );
  const manual = (
    <button
      className={home ? 'text-action' : 'plain'}
      aria-label="＋ 手工录入"
      disabled={batch.lines.length >= 1000}
      onClick={() => {
        select(batch.lines.length);
        patch({ lines: [...batch.lines, {}] });
      }}
    >
      <EditOutlined aria-hidden />
      手工录入
    </button>
  );
  const downloads = (
    <>
      <DownloadLink href={api + 'template'}>
        <DownloadOutlined aria-hidden />
        下载订单模板
      </DownloadLink>
      <DownloadLink href={api + 'template?sample=true'}>
        <DownloadOutlined aria-hidden />
        下载复核样例
      </DownloadLink>
    </>
  );
  const meta = (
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
    </div>
  );
  const badge = (
    <span className={'state-badge' + (locked ? ' locked' : '')}>
      {locked && <LockOutlined aria-hidden />}
      {state}
      {batch.revision > 0 && ' · V' + batch.revision}
    </span>
  );
  const snapshot = locked && (
    <button className="text-action" onClick={() => go('主数据')}>
      <AppstoreOutlined aria-hidden />
      查看主数据快照 V{batch.catalog_version}
    </button>
  );
  const review = (
    <OrderReview
      lines={batch.lines}
      ocr={reviewAccess}
      fields={initial.fields}
      tables={tables}
      locked={locked}
      dirty={dirty}
      count={count}
      issueOnly={issueOnly}
      filter={filter}
      index={index}
      select={select}
      updateLine={updateLine}
      changeLines={(lines) => patch({ lines })}
      sourceUrl={(id) => endpoint('sources/' + id, demo?.id)}
      sourceCount={batch.sources.length}
      maxSources={initial.max_sources}
      pendingSources={pendingSources}
      removeSource={removeSource}
      tools={
        <>
          {downloads}
          {manual}
          {upload}
        </>
      }
    />
  );
  return (
    <CommercialWorkbench
      active={!home}
      tab={tab}
      demo={!!demo}
      busy={!!busy}
      changed={changed}
      onTab={go}
      onNew={newBatch}
      onDemo={!demo && !home ? loadDemo : undefined}
      {...intro}
    >
      <fieldset className="operations" disabled={!!busy}>
        {demo && (
          <div className="demo-banner panel">
            <div>
              <strong>示例场景</strong>
              <span>示例与正式数据隔离，重新载入或退出将清除示例修改。</span>
            </div>
            <div className="tools">
              <button className="plain" onClick={() => run(() => switchDemo())}>
                重新载入示例
              </button>
              <button className="plain" onClick={() => run(() => switchDemo(true))}>
                退出示例
              </button>
            </div>
            <div className="tools scenario-list">
              {demo.workspace.history.slice(-4).map((v) => (
                <button
                  className="case-choice"
                  aria-pressed={batch.id === v.id}
                  disabled={changed}
                  key={v.id}
                  onClick={() =>
                    run(async () => {
                      if (!canReplace('切换示例', v)) return;
                      const next = await request<Batch>('batches/' + v.id);
                      replaceBatch(next, !!next.confirmed);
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
                  if (!canReplace('复制为草稿')) return;
                  replaceBatch(
                    {
                      ...fresh(masters.version),
                      name: batch.name + ' · 副本',
                      sources: batch.sources,
                      lines: batch.lines,
                      catalog_version: batch.catalog_version,
                    },
                    false,
                  );
                  mark(true);
                }}
              >
                <CopyOutlined aria-hidden />
                复制为可编辑草稿
              </button>
            )}
            {tab === '发运批次' && batch.confirmed && (
              <button
                className="primary"
                onClick={() => plan.current?.scrollIntoView({ block: 'start' })}
              >
                <ArrowDownOutlined aria-hidden />
                前往冷链车试算
              </button>
            )}
          </div>
        )}

        {busy && <PackingLoader className="action-progress" label={busy} />}
        {restoreMessage && (
          <p className="notice" role="status">
            {restoreMessage}
          </p>
        )}
        {message && (
          <div
            role={failure ? 'alert' : 'status'}
            className={failure ? 'problem batch-notice' : 'notice batch-notice'}
          >
            {failure ? <ExclamationCircleFilled aria-hidden /> : <CheckCircleFilled aria-hidden />}
            <span className="batch-message">{message}</span>
            <button aria-label="关闭提示" className="text-action" onClick={() => say('')}>
              <CloseOutlined aria-hidden />
            </button>
          </div>
        )}
        {changed && <p className="notice">主数据尚未保存，请先在主数据页保存或撤销。</p>}
        <Suspense
          fallback={
            <div className="panel service-state">
              <PackingLoader label="正在打开工作区…" />
            </div>
          }
        >
          {home && (
            <div className="home-grid">
              <section className="panel batch-start">
                <div className="bar-title">
                  <h2>发运批次</h2>
                  {badge}
                </div>
                {meta}
                <div className="bar-title import-title">
                  <h2>发运订单明细</h2>
                  <div className="tools">{downloads}</div>
                </div>
                {upload}
                <div className="start-options">
                  {manual}
                  {!demo && (
                    <button className="text-action" onClick={loadDemo}>
                      <ExperimentOutlined aria-hidden />
                      载入示例
                    </button>
                  )}
                </div>
                <p className="start-note">
                  每批最多 {initial.max_sources} 个来源文件，共 1000
                  行。请按完整外箱数录入，盒数和尾箱不会自动换算。
                </p>
              </section>
              <aside>
                <Examples />
                <Recent
                  history={history}
                  onView={() => go('历史版本')}
                  changed={changed}
                  onOpen={openVersion}
                />
              </aside>
            </div>
          )}
          {tab === '发运批次' && !home && (
            <>
              <section className="panel batch-overview">
                {meta}
                {badge}
                {snapshot}
              </section>
              {batch.groups?.map((g) => (
                <p key={g.lines[0]} className="group-info">
                  {g.warehouse} · {g.province} / {g.temperature}，共 {g.lines.length} 行 /{' '}
                  {new Set(g.lines.map((n) => batch.lines[n - 1].收货点)).size} 个收货点
                </p>
              ))}
              {batch.confirmed ? (
                <details key={batch.id} className="panel locked-review">
                  <summary>
                    <FileTextOutlined aria-hidden />
                    查看已确认原单（{batch.lines.length} 行）
                  </summary>
                  {review}
                </details>
              ) : (
                <section className="panel order-review">{review}</section>
              )}
              {!locked && (
                <div className="tools footer">
                  <span>
                    {count
                      ? '还有 ' + count + ' 行待核对'
                      : dirty || !batch.revision
                        ? '请保存草稿并校验'
                        : '校验通过，确认后将锁定原单和主数据'}
                  </span>
                  <button
                    className="plain"
                    disabled={changed}
                    onClick={() => run(() => save(), '正在校验订单…')}
                  >
                    <SaveOutlined aria-hidden />
                    保存草稿并校验
                  </button>
                  <button
                    className="primary"
                    disabled={!batch.revision || !!count || dirty || changed}
                    onClick={() => run(() => save(true), '正在确认批次…')}
                  >
                    确认并锁定批次
                    <ArrowRightOutlined aria-hidden />
                  </button>
                </div>
              )}
            </>
          )}
          {batch.confirmed && batch.id && (
            <div className="planning-wrapper" ref={plan} hidden={tab !== '发运批次'}>
              <TruckPlan
                key={batch.id}
                tables={tables}
                lines={batch.lines}
                access={access}
                solve={(options, compare) =>
                  request(
                    'batches/' + batch.id + (compare ? '/compare' : '/trucks'),
                    initial.token,
                    options,
                  )
                }
              />
            </div>
          )}
          {tab === '主数据' && (
            <Catalog
              rows={list}
              columns={initial.columns}
              kind={kind}
              version={locked ? batch.catalog_version : masters.version}
              locked={locked}
              changed={changed}
              onSelect={choose}
              onChange={changeTable}
              templateUrl={endpoint('masters/template', demo?.id)}
              onImport={(file) =>
                run(async () => {
                  const form = new FormData();
                  form.append('file', file);
                  const result = await request<{
                    tables: Masters['tables'];
                    changes: Record<string, { added: number; matched: number }>;
                  }>('masters/preview?version=' + masters.version, initial.token, form);
                  setMasters({ ...masters, tables: result.tables });
                  edit(true);
                  choose(Object.keys(result.changes)[0]);
                  const summary = Object.entries(result.changes)
                    .map(
                      ([name, counts]) =>
                        name + '新增 ' + counts.added + ' 条，匹配已有 ' + counts.matched + ' 条',
                    )
                    .join('。');
                  say('校验通过，尚未保存。' + summary + '。请复核后保存或撤销。');
                }, '正在校验主数据…')
              }
              onSave={() =>
                run(async () => {
                  const next = await request<Masters>('masters', initial.token, masters);
                  applyMasters(next, true);
                }, '正在保存主数据…')
              }
              onReset={() =>
                run(async () => {
                  applyMasters((await request<Workspace>('workspace')).masters, false);
                }, '正在恢复主数据…')
              }
            />
          )}
          {tab === '历史版本' && (
            <History history={history} changed={changed} onOpen={openVersion} />
          )}
        </Suspense>
      </fieldset>
    </CommercialWorkbench>
  );
}
