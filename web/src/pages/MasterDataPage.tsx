import { useEffect, useRef, useState, useMemo } from 'react';
import { Form } from 'antd';
import { CalculationForm } from '@/modules/datasets/CalculationForm';
import { buildRules, settingsDraft, type SettingsDraft } from '@/modules/orders/packingRules';
import { Link, useLocation, useBlocker } from 'react-router-dom';
import { ErrorState, LoadingState } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';
import { CenterGrid, Icon } from '@/modules/datasets/CenterGrid';
import {
  active,
  blank,
  issues,
  kinds,
  preview,
  references,
  size,
  snapshot,
  tabs,
  url,
  type Row,
  type Snapshot,
} from '@/modules/datasets/center';
import './master.css';

export function MasterDataPage() {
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
  return base ? <Editor key={base.revision} base={base} saved={setBase} /> : <LoadingState />;
}
function Editor({ base, saved }: { base: Snapshot; saved: (s: Snapshot) => void }) {
  const hash = useLocation().hash.slice(1),
    calculation = hash === 'calculation',
    tab = kinds.find((t) => t === hash) ?? 'quotes';
  const { showToast } = useToast();
  const [form] = Form.useForm<SettingsDraft>();
  const initial = useMemo(() => settingsDraft(base.settings), [base.settings]);
  const [settingsDirty, setSettingsDirty] = useState(false);
  function changed() {
    setSettingsDirty(JSON.stringify(form.getFieldsValue(true)) !== JSON.stringify(initial));
    setFailure('');
  }
  function revert() {
    setData(base.data);
    form.resetFields();
    setSettingsDirty(false);
    setRemoved(undefined);
    reset();
    setFailure('');
  }
  const [data, setData] = useState(base.data),
    [busy, setBusy] = useState(false),
    [failure, setFailure] = useState('');
  const [search, find] = useState(''),
    [supplier, choose] = useState(''),
    [zone, filter] = useState(''),
    [onlyErrors, toggle] = useState(false);
  const [batch, setBatch] = useState<Row[] | null>(null),
    [filename, fileName] = useState(''),
    [invalidOnly, showInvalid] = useState(false);
  const upload = useRef<HTMLInputElement>(null),
    dialog = useRef<HTMLDialogElement>(null);
  const [removed, setRemoved] = useState<{ tab: typeof tab; row: Row; index: number }>();
  const [editing, focusRow] = useState('');
  const original = useMemo(
    () => new Map(kinds.flatMap((k) => base.data[k]).map((r) => [r.id, r])),
    [base],
  );
  const dirty = new Set<string>(),
    present = new Set<string>();
  for (const k of kinds)
    for (const r of data[k]) {
      present.add(r.id);
      const old = original.get(r.id);
      if (old !== r && JSON.stringify(r) !== JSON.stringify(old)) dirty.add(r.id);
    }
  const tableCount = dirty.size + [...original.keys()].filter((id) => !present.has(id)).length;
  const count = tableCount + Number(settingsDirty);
  const unsaved = !!count || !!batch;
  useBlocker(
    ({ currentLocation, nextLocation }) =>
      busy ||
      !!batch ||
      (unsaved &&
        !window.confirm(
          currentLocation.pathname === nextLocation.pathname
            ? '还有未保存的修改。切换后会保留本页草稿，继续吗？'
            : '还有未保存的修改，离开将丢弃草稿。确认离开？',
        )),
  );
  useEffect(() => {
    if (!unsaved) return;
    function warn(e: BeforeUnloadEvent) {
      e.preventDefault();
      e.returnValue = true;
    }
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [unsaved]);
  function reset() {
    find('');
    choose('');
    filter('');
    toggle(false);
  }
  useEffect(() => {
    reset();
  }, [tab, calculation]);
  const errors = useMemo(() => issues(tab, data[tab], data, original), [tab, data, original]);
  const bad = batch ? issues(tab, batch, data, original, true) : new Map<string, Row>();
  const carriers = [...new Set(data.quotes.map((r) => r.supplier_id).filter(Boolean))].sort();
  const sizes = new Map(data.geo.map((b) => [b.box_ref, size(b)]));
  const visible = data[tab].filter(
    (r) =>
      r.id === editing ||
      ((!onlyErrors || errors.has(r.id)) &&
        (!supplier || r.supplier_id === supplier) &&
        (!zone || (tab === 'zones' ? r.enabled : r.temperature) === zone) &&
        (!search ||
          [
            ...Object.entries(r)
              .filter(([k]) => !['id', 'links', 'box_ref'].includes(k))
              .map(([, v]) => v),
            ...references(r).map((ref) => sizes.get(ref)),
          ]
            .join(' ')
            .toLowerCase()
            .replace(/\s/g, '')
            .includes(search.toLowerCase().replace(/\s/g, '')))),
  );
  function update(rows: Row[]) {
    setFailure('');
    setData({ ...data, [tab]: rows });
  }
  function change(r: Row, k: string, v: string) {
    if (
      !batch &&
      tab === 'zones' &&
      k === 'enabled' &&
      v === '0' &&
      r.temperature &&
      [...data.geo, ...data.quotes, ...data.pv].some((a) => a.temperature === r.temperature)
    )
      return window.alert('此温区正在使用，请先解除箱型、报价和物料引用后再停用。');
    if (r[k] === v) return;
    const next = { ...r, [k]: v };
    if (tab === 'quotes' && k === 'temperature') {
      next.box_ref = '';
      delete next.volume_range;
      delete next.links;
    }
    if (tab === 'quotes' && k === 'box_ref') {
      delete next.volume_range;
      delete next.links;
    }
    const rows = (batch ?? data[tab]).map((a) => (a === r ? next : a));
    if (batch) setBatch(rows);
    else update(rows);
  }
  function remove(r: Row) {
    if (batch) {
      setBatch(batch.filter((a) => a !== r));
      return;
    }
    if (tab === 'geo' && data.quotes.some((q) => references(q).includes(r.box_ref)))
      return window.alert('此箱型正在被供应商报价引用，请先调整相关报价再删除。');
    if (
      tab === 'zones' &&
      r.temperature &&
      [...data.geo, ...data.quotes, ...data.pv].some((a) => a.temperature === r.temperature)
    )
      return window.alert('此温区正在被箱型、报价或物料引用，请先解除引用。');
    if (
      !original.has(r.id) ||
      window.confirm('确认删除这条' + tabs[tab] + '记录？保存全部更改后生效。')
    ) {
      setRemoved({ tab, row: r, index: data[tab].indexOf(r) });
      update(data[tab].filter((a) => a !== r));
    }
  }
  async function save() {
    if (tableCount)
      for (const k of kinds) {
        const n = issues(k, data[k], data, original).size;
        if (n) {
          if (k === tab) {
            reset();
            toggle(true);
          }
          setFailure(tabs[k] + '有 ' + n + ' 行需要修正，请核对标红的单元格。');
          return;
        }
      }
    setBusy(true);
    try {
      let settings;
      if (settingsDirty) {
        try {
          await form.validateFields();
        } catch {
          const details = document.querySelector<HTMLDetailsElement>('.mc-calculation details');
          if (details) details.open = true;
          throw new Error('请检查高级测算设置中标红的字段。');
        }
        const values = form.getFieldsValue(true) as SettingsDraft;
        settings = {
          alpha: values.alpha,
          strategy: values.strategy,
          mode: values.mode,
          rules: buildRules(values),
        };
      }
      const result = await snapshot(base, tableCount ? data : undefined, settings);
      setSettingsDirty(false);
      setData(result.data);
      saved(result);
      setRemoved(undefined);
      showToast('主数据已保存，请重新执行测算', 'success');
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  async function read(file: File) {
    setBusy(true);
    setFailure('');
    try {
      const rows = await preview(tab, file, data.geo);
      fileName(file.name);
      setBatch(rows);
      showInvalid(false);
      dialog.current?.showModal();
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  function close() {
    if (window.confirm('关闭将丢弃本次导入预览，继续吗？')) {
      dialog.current?.close();
      setBatch(null);
    }
  }
  return (
    <fieldset
      className="mc"
      disabled={busy}
      onFocus={(e) => focusRow((e.target as HTMLElement).closest('tr')?.dataset.row ?? '')}
      onBlur={() => focusRow('')}
    >
      <div className="mc-head">
        <div>
          <h1>基础主数据维护中心 {base.sample && <span>示例模式</span>}</h1>
          <p>
            {base.sample ? '更改仅在当前示例中生效。' : ''}
            保存后将直接影响后续装箱与比价结果，请重新执行测算。
          </p>
        </div>
        <div className="mc-tools">
          {!calculation && (
            <>
              <a className="portal-btn" href={url + '/' + tab + '/template'} download>
                <Icon name="download" />
                下载标准模板
              </a>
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
              <button className="portal-btn" onClick={() => upload.current?.click()}>
                <Icon name="upload" />
                批量导入 Excel
              </button>
              <button
                className="portal-btn"
                onClick={() => {
                  reset();
                  update([blank(tab), ...data[tab]]);
                }}
              >
                <Icon name="add" />
                新增一行
              </button>
            </>
          )}
          {calculation && count > 0 && (
            <button
              className="portal-btn"
              onClick={() => {
                if (window.confirm('撤销所有未保存的更改？')) revert();
              }}
            >
              撤销全部
            </button>
          )}
          <button className="portal-btn primary" disabled={!count} onClick={() => void save()}>
            <Icon name="save" />
            {busy ? '处理中…' : '保存全部更改'}
            {count > 0 && '（' + count + '）'}
          </button>
        </div>
      </div>
      {removed && !batch && (
        <div className="notice" role="status">
          已从草稿删除 1 条{tabs[removed.tab]}记录{' '}
          <button
            className="plain"
            disabled={busy}
            onClick={() => {
              const restored = data[removed.tab].slice();
              restored.splice(removed.index, 0, removed.row);
              setData({ ...data, [removed.tab]: restored });
              setRemoved(undefined);
              setFailure('');
            }}
          >
            撤销删除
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
              aria-current={!calculation && tab === t ? 'page' : undefined}
            >
              <Icon name={t} />
              {tabs[t]}
              <b>{data[t].length}</b>
            </Link>
          ))}
          <Link to="#calculation" aria-current={calculation ? 'page' : undefined}>
            高级测算设置{settingsDirty && <b>未保存</b>}
          </Link>
        </nav>
        <div hidden={!calculation}>
          <CalculationForm
            form={form}
            initial={initial}
            data={data}
            options={base.box_options}
            suppliers={carriers}
            busy={busy}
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
                      quotes: '承运商、城市或箱型',
                      geo: '尺寸或温区',
                      pv: '物料编码或名称',
                      zones: '温区标签或名称',
                    }[tab]
                  }
                  value={search}
                  onChange={(e) => find(e.target.value)}
                />
              </label>
              {tab === 'quotes' && (
                <select
                  aria-label="筛选承运商"
                  value={supplier}
                  onChange={(e) => choose(e.target.value)}
                >
                  <option value="">全部承运商</option>
                  {carriers.map((c) => (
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
              {(search || zone || supplier || onlyErrors) && (
                <button className="plain" onClick={reset}>
                  重置
                </button>
              )}
              {errors.size > 0 && (
                <button className="plain" onClick={() => toggle(!onlyErrors)}>
                  {onlyErrors ? '查看全部' : errors.size + ' 行待修正'}
                </button>
              )}
              <span>
                {count ? (
                  <>
                    <i /> {count} 条未保存{' '}
                    <button
                      className="plain"
                      onClick={() => {
                        if (window.confirm('撤销所有未保存的更改？')) {
                          revert();
                        }
                      }}
                    >
                      撤销全部
                    </button>
                  </>
                ) : tab === 'quotes' && !data.geo.length ? (
                  <>
                    新增报价前请先<Link to="#geo">维护箱型规格 →</Link>
                  </>
                ) : (
                  '点击单元格直接编辑'
                )}
              </span>
            </div>
            <CenterGrid
              key={[tab, search, supplier, zone, onlyErrors, data[tab].length].join(':')}
              tab={tab}
              rows={visible}
              data={data}
              errors={errors}
              dirty={dirty}
              change={change}
              remove={remove}
            />
          </>
        )}
      </section>
      <dialog
        ref={dialog}
        aria-label="批量导入预览"
        onCancel={(e) => {
          e.preventDefault();
          close();
        }}
      >
        {batch && (
          <>
            <div className="mc-head">
              <div>
                <h1>批量导入预览 · {tabs[tab]}</h1>
                <p>
                  {filename} · 共 {batch.length} 条，{bad.size} 行待修正
                </p>
              </div>
              <button className="plain" aria-label="关闭" onClick={close}>
                <Icon name="close" />
              </button>
            </div>
            <div className="mc-filter">
              {tab === 'quotes' && !data.geo.length
                ? '暂无箱型，请先在「箱型规格」维护对应温区和尺寸，再导入报价。'
                : '请直接修正红框内的内容。导入将追加到草稿，保存后生效。'}
              <label>
                <input
                  type="checkbox"
                  checked={invalidOnly}
                  onChange={(e) => showInvalid(e.target.checked)}
                />
                仅看错误行
              </label>
            </div>
            <CenterGrid
              key={String(invalidOnly)}
              preview
              tab={tab}
              rows={invalidOnly ? batch.filter((r) => bad.has(r.id) || r.id === editing) : batch}
              data={data}
              errors={bad}
              dirty={new Set()}
              change={change}
              remove={remove}
            />
            <div className="mc-tools">
              <button className="portal-btn" onClick={close}>
                取消
              </button>
              <button
                className="portal-btn primary"
                disabled={!!bad.size || !batch.length}
                onClick={() => {
                  reset();
                  update([...batch, ...data[tab]]);
                  setBatch(null);
                  dialog.current?.close();
                }}
              >
                导入 {batch.length} 条记录
              </button>
            </div>
          </>
        )}
      </dialog>
    </fieldset>
  );
}
