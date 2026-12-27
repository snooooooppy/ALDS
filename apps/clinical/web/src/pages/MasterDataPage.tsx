import { ask, notice } from '@/shared/components/decision';
import { useLeaveGuard } from '@/shared/hooks/useLeaveGuard';
import { useQuotePage } from '@/modules/datasets/useQuotePage';
import { MasterRecovery } from '@/modules/datasets/MasterRecovery';
import { account, request } from '@/services/httpClient';
import { useEffect, useLayoutEffect, useRef, useState, useMemo } from 'react';
import { Form, Modal } from 'antd';
import { checkImpact } from '@/modules/datasets/impact';
import { CalculationForm } from '@/modules/datasets/CalculationForm';
import { buildRules, settingsDraft, type SettingsDraft } from '@/modules/orders/packingRules';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ErrorState, LoadingState, PackingLoader } from '@/shared/components/AsyncState';
import { DownloadLink } from '@/shared/components/DownloadLink';
import { useToast } from '@/shared/hooks/useToast';
import { OperationHistory } from '@/modules/datasets/OperationHistory';
import { ImportReview } from '@/modules/datasets/ImportReview';
import { CenterGrid, Icon } from '@/modules/datasets/CenterGrid';
import {
  active,
  blank,
  dimensionLossWarning,
  issues,
  kinds,
  preview,
  pending,
  referenceWarning,
  zoneReferences,
  suppliers,
  snapshot,
  quoteChanges,
  tabs,
  url,
  type Row,
  type Snapshot,
} from '@/modules/datasets/center';
import './master.css';

function confirmImpact(warnings: string[], lines: string[]) {
  return new Promise<boolean>((resolve) => {
    Modal.confirm({
      title: '确认本次主数据修改的影响',
      content: (
        <>
          {warnings.map((w) => (
            <p key={w}>{w}</p>
          ))}
          {lines.length > 0 && (
            <details>
              <summary>查看影响明细</summary>
              <ul style={{ maxHeight: '35vh', overflow: 'auto' }}>
                {lines.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </details>
          )}
        </>
      ),
      okText: '确认保存',
      cancelText: '返回检查',
      centered: true,
      onOk: () => resolve(true),
      onCancel: () => resolve(false),
    });
  });
}

export function MasterDataPage() {
  const [generation, resetEditor] = useState(0);
  const [base, setBase] = useState<Snapshot>(),
    [error, setError] = useState('');
  async function load() {
    try {
      setError('');
      setBase(await snapshot());
    } catch (e) {
      setError(String(e));
    }
  }
  useEffect(() => {
    void load();
  }, []);
  if (error) return <ErrorState message={error} onRetry={() => void load()} />;
  return base ? (
    <Editor
      key={generation}
      base={base}
      saved={(data, restore) => {
        setBase(data);
        if (restore) resetEditor((n) => n + 1);
      }}
    />
  ) : (
    <LoadingState label="正在加载主数据…" />
  );
}
function Editor({
  base,
  saved,
}: {
  base: Snapshot;
  saved: (s: Snapshot, restore?: boolean) => void;
}) {
  const location = useLocation();
  const navigate = useNavigate();
  const [locate, setLocate] = useState<string>();
  const source = useRef((location.state as { from?: string } | null)?.from);
  const returnTo =
    source.current === '/order-verification' ? '/order-verification' : '/data-preparation';
  const hash = location.hash.slice(1),
    calculation = hash === 'calculation',
    tab = kinds.find((t) => t === hash) ?? 'quotes';
  const { showToast } = useToast();
  const pageKey = 'alds:clinical:master.pageSize.' + (account.id || 'local');
  const [pageSize, setPageSize] = useState(() => {
    const size = Number(localStorage.getItem(pageKey));
    return [20, 50, 100].includes(size) ? size : 20;
  });
  const [form] = Form.useForm<SettingsDraft>();
  const initial = useMemo(() => settingsDraft(base.settings), [base.settings]);
  const [settingsDirty, setSettingsDirty] = useState(false);
  function changed() {
    setSettingsDirty(JSON.stringify(form.getFieldsValue(true)) !== JSON.stringify(initial));
    setFailure('');
  }
  function revert() {
    setKnown(base.data.quotes);
    setComplete(base.quote_count === undefined);
    quotes.reset();
    setData(base.data);
    form.resetFields();
    setSettingsDirty(false);
    setRemoved(undefined);
    reset();
    setFailure('');
  }
  const [data, setData] = useState(base.data),
    [operation, setOperation] = useState<'save' | 'preview' | null>(null),
    [failure, setFailure] = useState('');
  const [known, setKnown] = useState(base.data.quotes);
  const [complete, setComplete] = useState(base.quote_count === undefined);
  const paged = !complete;
  const baseline = useMemo(() => ({ ...base.data, quotes: known }), [base, known]);
  const quoting = paged && tab === 'quotes' && !calculation;
  const busy = operation !== null;
  const readOnly = !account.maintain && !base.sample;
  const [search, find] = useState(''),
    [supplier, choose] = useState(''),
    [zone, filter] = useState(''),
    [state, filterState] = useState('');
  const [batch, setBatch] = useState<{
    tab: typeof tab;
    rows: Row[];
    filename: string;
    signal: AbortSignal;
  } | null>(null);
  const previewRequest = useRef<AbortController | null>(null);
  useLayoutEffect(() => {
    setBatch(null);
    setOperation((current) => (current === 'preview' ? null : current));
    return () => previewRequest.current?.abort();
  }, [tab, calculation]);
  const upload = useRef<HTMLInputElement>(null);
  const imported = useRef(new WeakSet<Row>());
  const [history, showHistory] = useState(false);
  const [removed, setRemoved] = useState<{
    parked: boolean;
    tab: typeof tab;
    items: { row: Row; index: number }[];
  }>();
  const [editing, focusRow] = useState('');
  const original = useMemo(
    () => new Map(kinds.flatMap((k) => baseline[k]).map((r) => [r.id, r])),
    [baseline],
  );
  const { dirty, present } = useMemo(() => {
    const dirty = new Set<string>(),
      present = new Set<string>();
    for (const k of kinds)
      for (const r of data[k]) {
        present.add(r.id);
        const old = original.get(r.id);
        if (old !== r && JSON.stringify(r) !== JSON.stringify(old)) dirty.add(r.id);
      }
    return { dirty, present };
  }, [original, data]);
  const tableCount = dirty.size + [...original.keys()].filter((id) => !present.has(id)).length;
  const count = tableCount + Number(settingsDirty);
  const unsaved = !!count || !!batch;
  const tabDirty = (kind: typeof tab) =>
    data[kind].some((row) => dirty.has(row.id)) ||
    baseline[kind].some((row) => !present.has(row.id));
  useLeaveGuard(
    unsaved,
    () => save(),
    () => revert(),
    busy || !!batch,
  );
  async function undoCurrent() {
    if (
      !(await ask(
        '撤销' + (calculation ? '高级测算设置' : tabs[tab]) + '的未保存修改？其他页签将保留。',
      ))
    )
      return;
    if (calculation) {
      form.resetFields();
      setSettingsDirty(false);
    } else {
      setData({ ...data, [tab]: baseline[tab] });
      if (tab === 'quotes') quotes.reset();
      if (removed?.tab === tab) setRemoved(undefined);
    }
    setFailure('');
  }
  function reset() {
    find('');
    choose('');
    filter('');
    filterState('');
  }
  useEffect(() => {
    reset();
    if (locate && tab === locate) filterState('errors');
  }, [tab, calculation, locate]);
  const errors = useMemo(
    () => issues(tab, data[tab], data, { saved: baseline }),
    [tab, data, baseline],
  );
  const changes = useMemo(
    () => quoteChanges(known, data.quotes, dirty),
    [known, data.quotes, dirty],
  );
  const impact = useMemo(
    () => ({
      workspace: base.workspace,
      revision: base.revision,
      geo: data.geo !== base.data.geo ? data.geo : undefined,
      quotes: !paged && data.quotes !== base.data.quotes ? data.quotes : undefined,
      quote_changes:
        paged && (changes.added.length || Object.keys(changes.edits).length) ? changes : undefined,
    }),
    [base, data.geo, data.quotes, paged, changes],
  );
  const quotes = useQuotePage(
    quoting
      ? {
          revision: base.revision,
          page_size: pageSize,
          search,
          supplier,
          zone,
          state,
          changes,
          geo: data.geo === base.data.geo ? undefined : data.geo,
          errors: [...errors.keys()],
        }
      : null,
    editing,
    base.workspace,
  );
  const page = quotes.result;
  useEffect(() => {
    if (tab !== locate || quotes.loading) return;
    const id = window.setTimeout(() => {
      const field = document.querySelector<HTMLElement>('.mc-table [aria-invalid=true]');
      if (field) {
        field.focus();
        field.scrollIntoView({ block: 'center', inline: 'center' });
      }
    }, 150);
    return () => clearTimeout(id);
  }, [tab, locate, quotes.loading, page]);
  const modified = new Map(data.quotes.map((r) => [r.id, r]));
  const pageRows = new Map(page?.rows.map((r) => [r.id, r]));
  const shown = quoting
    ? Object.keys(page?.indices ?? {}).flatMap((id) => {
        const row = modified.get(id) ?? (original.has(id) ? undefined : pageRows.get(id));
        return row ? [row] : [];
      })
    : data[tab];
  const blocked = pending(tab, shown, data);
  const pendingCount = quoting
    ? (page?.blocked ?? 0)
    : [...blocked.keys()].filter((id) => !errors.has(id)).length;
  // Preserve draft row positions until a filter is reapplied or the server returns a new revision.
  const filterKey = JSON.stringify([tab, base.revision, state, search, supplier, zone]);
  const [captured, capture] = useState({ filterKey, data, errors, blocked });
  if (captured.filterKey !== filterKey) capture({ filterKey, data, errors, blocked });
  const totalQuotes = paged
    ? (base.quote_count ?? 0) + data.quotes.length - known.length
    : data.quotes.length;
  async function readAllQuotes(signal: AbortSignal) {
    const full = await request<Snapshot>(url, { timeoutMs: 120000, signal });
    if (full.workspace !== base.workspace || full.revision !== base.revision)
      throw new Error('主数据已变化，请刷新后重新核对');
    return full.data.quotes.map((r, i) => ({ ...r, id: 'quotes' + i }));
  }
  function include(rows: Row[]) {
    if (!quoting) return data[tab];
    const unseen = rows.filter((r) => !original.has(r.id) && !modified.has(r.id));
    if (unseen.length) setKnown([...known, ...unseen]);
    return data.quotes.concat(unseen);
  }
  const carriers = useMemo(() => suppliers(data), [data]);
  const links = useMemo(
    () =>
      tab === 'zones'
        ? zoneReferences(data, paged ? base.quote_refs : undefined, known)
        : undefined,
    [tab, data, paged, base.quote_refs, known],
  );
  const allCarriers = useMemo(
    () =>
      [
        ...new Set([...data.geo, ...base.data.geo].map((row) => row.supplier_id).filter(Boolean)),
      ].sort(),
    [data.geo, base.data.geo],
  );
  const fixed = useMemo(() => new Map(captured.data[tab].map((r) => [r.id, r])), [captured, tab]);
  const searchText = search.toLowerCase().replace(/\s/g, '');
  const visible = quoting
    ? shown
    : data[tab].filter((current) => {
        const r = fixed.get(current.id) ?? current;
        const error = captured.errors.has(r.id);
        if (state === 'errors' && !error) return false;
        if (state === 'blocked' && (error || !captured.blocked.has(r.id))) return false;
        return (
          (!supplier || r.supplier_id === supplier) &&
          (!zone || (tab === 'zones' ? r.enabled : r.temperature) === zone) &&
          (!searchText ||
            Object.entries(r)
              .filter(([k]) => k !== 'id')
              .map(([, v]) => v)
              .join(' ')
              .toLowerCase()
              .replace(/\s/g, '')
              .includes(searchText))
        );
      });
  function paste(rows: Row[], patches: Row[]) {
    const values = new Map(rows.map((r, i) => [r.id, patches[i]]));
    update(
      include(rows).map((row) => {
        const patch = values.get(row.id);
        if (!patch) return row;
        const next = { ...row, ...patch };
        if (
          tab === 'quotes' &&
          patch.box_id === undefined &&
          (row.temperature !== next.temperature || row.supplier_id !== next.supplier_id)
        )
          next.box_id = '';
        return next;
      }),
    );
  }
  function update(rows: Row[]) {
    setFailure('');
    setData({ ...data, [tab]: rows });
  }
  function edit(rows: Row[], k: string, v: string) {
    if (tab === 'zones' && k === 'enabled' && v === '0') {
      const warning = referenceWarning(tab, rows, data, paged ? base.quote_refs : undefined, known);
      if (warning) return notice(warning);
    }
    const selected = new Set(rows.map((r) => r.id));
    update(
      include(rows).map((row) => {
        if (!selected.has(row.id) || row[k] === v) return row;
        const next = { ...row, [k]: v };
        if (tab === 'quotes' && (k === 'temperature' || k === 'supplier_id')) next.box_id = '';
        return next;
      }),
    );
  }
  async function remove(rows: Row[]) {
    const parked = !!account.id && rows.some((r) => r.id.startsWith(tab));
    if (parked && rows.some((r) => !r.id.startsWith(tab)))
      return notice('请分别选择已保存记录和新增行。');
    if (parked && (tab === 'zones' || tab === 'geo')) return;
    const warning = referenceWarning(tab, rows, data, paged ? base.quote_refs : undefined, known);
    if (warning) return notice(warning);
    if (
      (rows.length > 1 || original.has(rows[0].id) || rows[0].id.startsWith('quotes')) &&
      !(await ask(
        '确认' +
          (parked ? '停用' : '删除') +
          rows.length +
          ' 条' +
          tabs[tab] +
          '记录？保存全部更改后生效。',
      ))
    )
      return;
    const selected = new Set(rows.map((r) => r.id));
    const current = include(rows);
    const items = current.flatMap((row, index) => (selected.has(row.id) ? [{ row, index }] : []));
    setRemoved({ tab, items, parked });
    focusRow('');
    quotes.grid.select([]);
    update(current.filter((row) => !selected.has(row.id)));
  }
  async function save() {
    if (readOnly || !count || busy || batch) return false;
    if (tableCount)
      for (const k of kinds) {
        const n = issues(k, data[k], data, { saved: baseline }).size;
        if (n) {
          reset();
          quotes.reset();
          filterState('errors');
          setLocate(k);
          if (k !== tab || calculation)
            void navigate('#' + k, { replace: true, state: location.state });
          setFailure(tabs[k] + '有 ' + n + ' 行需要修正，请核对标红的单元格。');
          return false;
        }
      }
    setOperation('save');
    try {
      let settings;
      if (settingsDirty) {
        try {
          await form.validateFields();
        } catch {
          const details = document.querySelector<HTMLDetailsElement>('.mc-calculation details.adv');
          if (
            details &&
            form
              .getFieldsError()
              .some(
                ({ name, errors }) =>
                  errors.length && ['products', 'boxes'].includes(String(name[0])),
              )
          )
            details.open = true;
          void navigate('#calculation', { replace: true, state: location.state });
          throw new Error('请检查高级测算设置中标红的字段。');
        }
        const values = form.getFieldsValue(true) as SettingsDraft;
        try {
          settings = {
            alpha: values.alpha,
            strategy: 'cost' as const,
            mode: values.mode,
            rules: buildRules(values),
          };
        } catch (error) {
          const details = document.querySelector<HTMLDetailsElement>('.mc-calculation details.adv');
          if (details) details.open = true;
          void navigate('#calculation', { replace: true, state: location.state });
          throw error;
        }
      }
      const warnings: string[] = [];
      let lost: string[] = [];
      const loss = dimensionLossWarning(base.data.pv, data.pv);
      if (loss) warnings.push(loss);
      const limit = (settings ?? base.settings).rules?.duration_limit;
      if (settingsDirty || impact.geo || impact.quotes || impact.quote_changes) {
        const summary = await checkImpact(impact, limit ?? { enabled: false, rules: [] });
        lost = summary.lost ?? [];
        if (lost.length) warnings.push('新增 ' + lost.length + ' 条线路无可用箱型。');
        warnings.push(...(summary.new_warnings || []));
      }
      if (warnings.length && !(await confirmImpact(warnings, lost))) return false;
      const result = await snapshot(
        base,
        tableCount ? data : undefined,
        settings,
        imported.current,
        paged ? changes : undefined,
      );
      setSettingsDirty(false);
      // Keep active filters across a normal save, reset selection against the new revision.
      focusRow('');
      setData(result.data);
      setKnown(result.data.quotes);
      setComplete(result.quote_count === undefined);
      quotes.acceptRevision();
      imported.current = new WeakSet<Row>();
      if (state === 'errors') filterState('');
      saved(result);
      setRemoved(undefined);
      setLocate(undefined);
      const filtering =
        search || supplier || zone || state || Object.keys(quotes.grid.criteria.filters).length;
      showToast(
        '主数据已保存，将用于后续测算' + (filtering ? '。已按当前筛选更新列表。' : ''),
        'success',
      );
      return true;
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
      return false;
    } finally {
      setOperation(null);
    }
  }
  async function read(file: File) {
    previewRequest.current?.abort();
    previewRequest.current = new AbortController();
    const { signal } = previewRequest.current;
    setOperation('preview');
    setFailure('');
    try {
      const rows = await preview(tab, file, signal);
      if (signal.aborted) return;
      if (quoting) {
        const all = await readAllQuotes(signal);
        if (signal.aborted) return;
        setKnown(all);
        setComplete(true);
        setData({
          ...data,
          quotes: [
            ...changes.added,
            ...all.flatMap((r) => {
              const next = modified.get(r.id);
              return next ? [next] : original.has(r.id) ? [] : [r];
            }),
          ],
        });
      }
      setBatch({ tab, rows, filename: file.name, signal });
    } catch (e) {
      if (!signal.aborted) setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      if (!signal.aborted) setOperation(null);
    }
  }
  return (
    <fieldset
      className="mc"
      disabled={busy}
      onFocus={(e) => focusRow((e.target as HTMLElement).closest('tr')?.dataset.rowKey ?? '')}
      onBlur={() => focusRow('')}
    >
      <div className="mc-head">
        <div>
          <h1>基础主数据维护中心 {base.sample && <span>示例模式</span>}</h1>
          <p>
            {returnTo === '/order-verification' && <b>来自订单明细核对 · </b>}
            {base.sample ? '更改仅在当前示例中生效。' : ''}
            {!calculation &&
              {
                pv: '按最小包装单位填写尺寸。如只需临时补录，请返回订单明细核对。',
                geo: '请填写箱型的有效内尺寸。尺寸缺失或为零时，箱型不能参与测算。',
                quotes: '单价最多三位小数。报价须匹配有效箱型并填写线路时效，才能参与比价。',
                zones: '温区编码由系统生成。温度范围重叠的温区不会自动混装。',
              }[tab]}
            更改仅用于后续测算。
          </p>
        </div>
        <div className="mc-tools">
          <Link className="portal-btn" to={returnTo}>
            {returnTo === '/data-preparation' ? '返回工作台' : '返回来源页'}
          </Link>
          {(calculation ? settingsDirty : tabDirty(tab)) && (
            <button className="portal-btn" onClick={() => void undoCurrent()}>
              撤销当前页签
            </button>
          )}
          {account.id && account.maintain && !base.sample && (
            <MasterRecovery
              initial={calculation ? 'settings' : tab}
              disabled={unsaved || busy}
              saved={(data) => saved(data, true)}
            />
          )}
          <button className="portal-btn" onClick={() => showHistory(true)}>
            <Icon name="history" /> 操作日志
          </button>
          {!readOnly && !calculation && tab !== 'zones' && (
            <>
              <DownloadLink className="portal-btn" href={url + '/' + tab + '/template'} download>
                <Icon name="download" />
                下载标准模板
              </DownloadLink>
              <input
                hidden
                ref={upload}
                type="file"
                accept=".xlsx,.xls,.csv"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void read(f);
                  e.target.value = '';
                }}
              />
              <button
                className="portal-btn"
                aria-busy={operation === 'preview'}
                onClick={() => upload.current?.click()}
              >
                {operation === 'preview' ? <PackingLoader /> : <Icon name="upload" />}
                <span className="mc-upload-label">
                  {operation === 'preview' ? '正在读取文件' : '批量导入 Excel'}
                </span>
              </button>
            </>
          )}
          {!readOnly && !calculation && (
            <button
              className="portal-btn"
              onClick={() => {
                reset();
                quotes.reset();
                update([blank(tab), ...data[tab]]);
              }}
            >
              <Icon name="add" />
              新增一行
            </button>
          )}
          {calculation && count > 0 && (
            <button
              className="portal-btn"
              onClick={async () => {
                if (await ask('撤销所有未保存的更改？')) revert();
              }}
            >
              撤销全部更改
            </button>
          )}
          {readOnly ? (
            <span>只读</span>
          ) : (
            <button
              className="portal-btn primary"
              disabled={!count}
              aria-busy={operation === 'save'}
              onClick={() => void save()}
            >
              {operation === 'save' ? <PackingLoader /> : <Icon name="save" />}
              {operation === 'save' ? '正在保存更改' : '保存全部更改'}
              {count > 0 && '（' + count + '）'}
            </button>
          )}
        </div>
      </div>
      {removed && !batch && (
        <div className="notice" role="status">
          已标记{removed.parked ? '停用' : '删除'} {removed.items.length} 条{tabs[removed.tab]}记录{' '}
          <button
            className="plain"
            disabled={busy}
            onClick={() => {
              const restored = data[removed.tab].slice();
              for (const item of removed.items) restored.splice(item.index, 0, item.row);
              setData({ ...data, [removed.tab]: restored });
              setRemoved(undefined);
              setFailure('');
            }}
          >
            撤销{removed.parked ? '停用' : '删除'}
          </button>
        </div>
      )}
      {failure && <div role="alert">{failure}</div>}
      <section className="mc-card">
        <nav aria-label="基础主数据">
          {kinds.map((t) => (
            <Link
              key={t}
              to={'#' + t}
              state={location.state}
              aria-current={!calculation && tab === t ? 'page' : undefined}
            >
              <Icon name={t} />
              {tabs[t]}
              {tabDirty(t) && ' *'}
              <b>{t === 'quotes' ? totalQuotes : data[t].length}</b>
            </Link>
          ))}
          <Link
            to="#calculation"
            state={location.state}
            aria-current={calculation ? 'page' : undefined}
          >
            高级测算设置{settingsDirty && <b>未保存</b>}
          </Link>
        </nav>
        <div hidden={!calculation}>
          <CalculationForm
            impact={calculation ? impact : undefined}
            form={form}
            initial={initial}
            data={data}
            options={data.geo
              .filter((b) => b.enabled !== '0')
              .map((r) => ({ supplier: r.supplier_id, box: r.box_id, temperature: r.temperature }))
              .filter((b) => b.box && b.supplier && b.temperature)}
            suppliers={carriers}
            busy={readOnly || busy}
            changed={changed}
          />
        </div>
        {!calculation && (
          <>
            <div className="mc-filter">
              <label>
                <Icon name="search" />
                <input
                  type="search"
                  aria-label="搜索"
                  placeholder={
                    '搜索' +
                    {
                      quotes: '供应商、城市或箱型',
                      geo: '供应商、箱型或温区',
                      pv: '物料编码或名称',
                      zones: '温区标签或名称',
                    }[tab]
                  }
                  value={search}
                  onChange={(e) => find(e.target.value)}
                />
              </label>
              {(tab === 'quotes' || tab === 'geo') && (
                <select
                  aria-label="筛选供应商"
                  value={supplier}
                  onChange={(e) => choose(e.target.value)}
                >
                  <option value="">全部供应商</option>
                  {allCarriers.map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </select>
              )}
              <select
                aria-label="筛选温区或状态"
                value={zone}
                onChange={(e) => filter(e.target.value)}
              >
                <option value="">{tab === 'zones' ? '全部状态' : '全部温区'}</option>
                {tab === 'zones' ? (
                  <>
                    <option value="1">已启用</option>
                    <option value="0">已停用</option>
                  </>
                ) : (
                  active(data).map((z) => <option key={z}>{z}</option>)
                )}
              </select>
              {(errors.size > 0 || pendingCount > 0 || state) && (
                <select
                  aria-label="筛选测算状态"
                  value={state}
                  onChange={(e) => filterState(e.target.value)}
                >
                  <option value="">全部记录</option>
                  <option value="errors">待修正（{errors.size}）</option>
                  {tab !== 'zones' && <option value="blocked">待补（{pendingCount}）</option>}
                </select>
              )}
              {(search || zone || supplier || state) && (
                <button className="plain" onClick={reset}>
                  重置
                </button>
              )}
              <span role="status">
                {errors.size > 0 && <b className="mc-danger">{errors.size} 行待修正</b>}
                {count ? (
                  <>
                    <i /> 已修改 {count} 条，保存后生效{' '}
                    <button
                      className="plain"
                      onClick={async () => {
                        if (await ask('撤销所有未保存的更改？')) {
                          revert();
                        }
                      }}
                    >
                      撤销全部更改
                    </button>
                  </>
                ) : tab === 'quotes' && !data.geo.length ? (
                  <>
                    新增报价前请先
                    <Link to="#geo" state={location.state}>
                      维护箱型规格 →
                    </Link>
                  </>
                ) : (
                  '暂无未保存更改'
                )}
              </span>
            </div>
            {quotes.failure && (
              <div role="alert">
                {quotes.failure}
                <button type="button" onClick={quotes.retry}>
                  重试
                </button>
              </div>
            )}

            <CenterGrid
              links={links}
              readOnly={readOnly}
              remote={quoting ? quotes.grid : undefined}
              loading={quotes.loading}
              key={[tab, state, quoting ? 'paged' : data[tab].length].join(':')}
              scope={filterKey}
              tab={tab}
              rows={visible}
              original={original}
              paste={paste}
              pageSize={pageSize}
              resizePage={(size) => {
                localStorage.setItem(pageKey, String(size));
                focusRow('');
                setPageSize(size);
                quotes.reset();
              }}
              data={data}
              errors={errors}
              blocked={blocked}
              dirty={dirty}
              change={(r, k, v) => edit([r], k, v)}
              bulkEdit={edit}
              remove={remove}
            />
          </>
        )}
      </section>
      {history && <OperationHistory onClose={() => showHistory(false)} />}
      {batch && batch.tab === tab && !calculation && (
        <ImportReview
          filename={batch.filename}
          initial={batch.rows}
          saved={baseline}
          tab={tab}
          data={data}
          onClose={() => {
            if (!batch.signal.aborted) setBatch(null);
          }}
          onMerge={(rows) => {
            if (batch.signal.aborted) return;
            // Changes made online after import replace the row object and count as online edits.
            const existing = new Set(data[tab]);
            for (const row of rows) if (!existing.has(row)) imported.current.add(row);
            reset();
            update(rows);
            setBatch(null);
          }}
        />
      )}
    </fieldset>
  );
}
