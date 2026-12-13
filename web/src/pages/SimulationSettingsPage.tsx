import { useState, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { create } from 'zustand';
import { strategies } from '@/modules/simulation-results/strategies';
import { ReviewGrid } from '@/modules/orders/ReviewGrid';
import { defaultHidden, firstError, type Draft } from '@/modules/orders/review';
import { ColumnSettingsDialog } from '@/modules/orders/ColumnSettingsDialog';
import { warehouse } from '@/config/warehouse';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import {
  getOrders,
  getDatasets,
  getPreferences,
  savePreferences,
  saveOrders,
  getSuppliers,
  createSimulation,
  validateDatasets,
  type SimulationParameters,
  type OrderListResponse,
  type DatasetStatusResponse,
} from '@/services/api';
import { LoadingState, ErrorState } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';

// Keep the draft across route changes, without writing order data to browser storage.
const useDraft = create<{ key: string; rows: Draft[]; dirty: boolean }>(() => ({
  key: '',
  rows: [],
  dirty: false,
}));
export function SimulationSettingsPage() {
  const store = useWorkbenchStore(),
    navigate = useNavigate(),
    { showToast } = useToast();
  const [data, setData] = useState<DatasetStatusResponse>();
  const [source, setSource] = useState<OrderListResponse>();
  const [suppliers, setSuppliers] = useState<string[]>([]);
  const [hidden, setHidden] = useState<string[]>(defaultHidden);
  const [columns, setColumns] = useState(false);
  const [alpha, setAlpha] = useState(store.alpha);
  const [strategy, setStrategy] = useState(store.strategy);
  const [mode, setMode] = useState<SimulationParameters['mode']>('enforce_3d');
  const [rules, setRules] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [attempt, retry] = useState(0);
  const { rows, dirty } = useDraft();
  useEffect(() => {
    let active = true;
    void Promise.all([getDatasets(), getOrders(), getSuppliers(), getPreferences()])
      .then(([dataset, orders, ids, prefs]) => {
        if (!active) return;
        const key = dataset.workspace_id + ':' + orders.revision;
        if (key !== useDraft.getState().key)
          useDraft.setState({
            key,
            rows: orders.rows.map((r) => ({ ...r, qty: String(r.qty) })),
            dirty: false,
          });
        const remembered = ids.filter((id) => useWorkbenchStore.getState().suppliers.includes(id));
        setSuppliers(remembered.length ? remembered : ids);
        const saved = prefs.preferences.hidden_order_columns;
        if (saved?.length || localStorage.getItem('alds-show-all') === '1') setHidden(saved ?? []);
        setData(dataset);
        setSource(orders);
        setError('');
      })
      .catch((e) => {
        if (active) setError(String(e));
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  if (!source || !data)
    return error ? (
      <ErrorState message={error} onRetry={() => retry(attempt + 1)} />
    ) : (
      <LoadingState />
    );
  if (!rows.length)
    return (
      <section className="dispatch-panel">
        <h1>订单明细核对</h1>
        <p>
          尚未导入订单。<Link to="/data-preparation">返回发运配置首页导入文件 →</Link>
        </p>
      </section>
    );
  const save = async (run: boolean) => {
    const problem = firstError(rows);
    if (problem) {
      setHidden(hidden.filter((k) => k !== problem.key));
      setError(problem.message);
      requestAnimationFrame(() =>
        document.querySelector<HTMLInputElement>('.review-input[aria-invalid=true]')?.focus(),
      );
      return;
    }
    setBusy(true);
    setError('');
    try {
      const parsed = run && rules.trim() ? JSON.parse(rules) : {};
      if (run && !(Number(alpha) > 0 && Number(alpha) <= 1))
        throw Error('容积折减系数须大于 0 且不超过 1');
      if (dirty) {
        const saved = await saveOrders(
          rows.map((r) => ({ ...r, qty: Number(r.qty) })),
          source.revision,
        );
        setSource(saved);
        useDraft.setState({
          key: data.workspace_id + ':' + saved.revision,
          rows: saved.rows.map((r) => ({ ...r, qty: String(r.qty) })),
          dirty: false,
        });
        useWorkbenchStore.setState({ simulationId: null });
      }
      if (!run) {
        showToast('订单已保存', 'success');
        return;
      }
      const issues = await validateDatasets(store.origin);
      if (
        issues.length &&
        !window.confirm(
          issues.slice(0, 5).join('\n') + '\n共 ' + issues.length + ' 项待核对，继续测算完整订单？',
        )
      )
        return;
      const result = await createSimulation({
        default_origin_city: store.origin,
        suppliers,
        alpha,
        strategy,
        mode,
        rules: parsed,
      });
      store.setSimulation(result.simulation_id, suppliers, store.origin, alpha, strategy);
      navigate('/simulation-results');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const ticketCount = new Set(
    rows.map((r) => [r.plan_id, r.center_id, r.center_sap].map((k) => k.trim()).join('|')),
  ).size;
  const blocked = !suppliers.length || data.missing.length > 0;
  return (
    <section className="portal-page">
      <div className="dispatch-panel portal-line file-info">
        <strong>{source.filename?.toLowerCase().endsWith('.csv') ? 'CSV' : 'XLS'}</strong>
        <div>
          <b>{source.filename || (data.sample_mode ? '示例发运订单.xlsx' : '当次发运订单')}</b>{' '}
          <span className="tag-ok">共 {rows.length} 条商品行</span>
          <p>
            始发地：<b>{warehouse(store.origin)}</b> · 参选供应商：
            <b>{suppliers.join('、') || '未配置'}</b>
          </p>
        </div>
        <Link className="portal-btn" to="/data-preparation">
          ← 修改始发地/供应商
        </Link>
      </div>
      {source.warnings?.map((w, i) => (
        <div className="notice notice--warn" key={i}>
          {w}
        </div>
      ))}
      <section className="dispatch-panel portal-sheet">
        <div className="portal-line sheet-title">
          <b>当次发运订单明细</b>
          <small>按方案编号、中心编号及收货中心 SAP 编号分为 {ticketCount} 票</small>
          <button className="plain" onClick={() => setColumns(true)}>
            列设置
          </button>
          <button className="plain" disabled={busy} onClick={() => void save(false)}>
            保存订单{dirty ? ' *' : ''}
          </button>
        </div>
        <ReviewGrid
          rows={rows}
          original={source.rows}
          hidden={hidden}
          zones={data.temperatures}
          busy={busy}
          update={(next) => useDraft.setState({ rows: next, dirty: true })}
        />
      </section>
      <details className="advanced">
        <summary>高级测算设置 · {strategies[strategy].name}</summary>
        <label>
          容积折减系数 α
          <input className="input" value={alpha} onChange={(e) => setAlpha(e.target.value)} />
        </label>
        <div className="field" style={{ marginTop: 16 }}>
          <label htmlFor="strategy">推荐策略</label>
          <select
            id="strategy"
            className="input"
            disabled={busy}
            value={strategy}
            onChange={(e) => setStrategy(e.target.value as SimulationParameters['strategy'])}
          >
            {Object.entries(strategies).map(([value, option]) => (
              <option key={value} value={value}>
                {option.name}
              </option>
            ))}
          </select>
          <p className="hint">{strategies[strategy].hint}</p>
        </div>
        <div className="field" style={{ marginTop: 16 }}>
          <label htmlFor="mode">装箱计算方式</label>
          <select
            id="mode"
            className="input"
            value={mode}
            onChange={(e) => setMode(e.target.value as SimulationParameters['mode'])}
          >
            <option value="preview_3d">三维预览 · 按需计算，不改变推荐</option>
            <option value="shadow_3d">双引擎对照 · 全部方案自动检查</option>
            <option value="enforce_3d">三维强校验 · 正式发运推荐</option>
            <option value="scalar">标量模式 · 容积与单品数量校验</option>
          </select>
          <p className="hint">
            {mode === 'enforce_3d'
              ? '仅推荐通过三维校验的方案。'
              : '此模式允许未通过三维校验的方案，正式发运建议切换到三维强校验。'}
            运费按箱型计价容积匹配报价闭区间。α
            仅限制可装体积。正式选箱默认保持原方向，预览优化默认尝试六种朝向。两者均要求完整底面支撑。
          </p>
        </div>
        {mode !== 'scalar' && (
          <details className="adv">
            <summary>高级三维规则（可选）</summary>
            <div className="body">
              <p>
                填写本批次的 JSON 规则，留空使用默认值。产品按 SAP
                配置允许方向、单重（克）、上方载荷（克）和最大层位。箱型可限制载重（克）、顶部预留高度和重心偏移（毫米）。
              </p>
              <textarea
                className="input"
                style={{ width: '100%', height: 145, fontFamily: 'monospace' }}
                aria-label="三维规则"
                value={rules}
                onChange={(e) => setRules(e.target.value)}
                placeholder={
                  '{"products":{"SAP1":{"rotations":["XYZ","YXZ"],"weight_g":100,"max_above_g":500,"max_layers":3}},"boxes":[{"supplier":"生生物流","box":"28L","temperature":"2-8℃","max_payload_g":8000,"reserved_height_mm":20,"max_offset_mm":100}]}'
                }
              />
            </div>
          </details>
        )}
      </details>
      {columns && (
        <ColumnSettingsDialog
          hidden={hidden}
          onClose={() => setColumns(false)}
          onSave={(next) => {
            void savePreferences(next)
              .then(() => {
                localStorage.setItem('alds-show-all', next.length ? '0' : '1');
                setHidden(next);
                setColumns(false);
              })
              .catch((e) => showToast(String(e), 'error'));
          }}
        />
      )}
      <footer className="portal-footer">
        <div>
          {error ? (
            <span role="alert">{error}</span>
          ) : blocked ? (
            <Link to="/master-data">请补齐报价与必需主数据</Link>
          ) : (
            <span>核对无误后，系统将按温区隔离规则执行装箱与多供应商比价</span>
          )}
          <button
            className="portal-btn primary"
            disabled={busy || blocked}
            onClick={() => void save(true)}
          >
            {busy ? '处理中…' : '⚡ 核对无误，开始执行测算 →'}
          </button>
        </div>
      </footer>
    </section>
  );
}
