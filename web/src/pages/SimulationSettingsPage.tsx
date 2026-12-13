import { strategies } from '@/modules/simulation-results/strategies';
import { useEffect, useRef, useState } from 'react';

import { useNavigate } from 'react-router-dom';
import {
  createSimulation,
  getDatasets,
  getSuppliers,
  getOrders,
  exitSample,
  loadSampleOrders,
  type SimulationParameters,
  type DatasetStatusResponse,
} from '@/services/api';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { ErrorState, LoadingState } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';

export function SimulationSettingsPage() {
  const navigate = useNavigate();
  const { showToast } = useToast();
  const store = useWorkbenchStore();
  const [datasets, setDatasets] = useState<DatasetStatusResponse | null>(null);
  const [orderCount, setOrderCount] = useState(0);
  const [suppliers, setSuppliers] = useState<string[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [origin, setOrigin] = useState(store.origin);
  const [alpha, setAlpha] = useState(store.alpha);
  const [error, setError] = useState('');
  const [strategy, setStrategy] = useState<SimulationParameters['strategy']>(store.strategy);
  const [mode, setMode] = useState<SimulationParameters['mode']>('enforce_3d');
  const [rules, setRules] = useState('');
  const [busy, setBusy] = useState(false);

  const requestId = useRef(0);
  useEffect(() => {
    let disposed = false;
    const id = ++requestId.current;
    const load = async () => {
      try {
        const [datasetResponse, orderResponse] = await Promise.all([getDatasets(), getOrders()]);
        if (disposed || id !== requestId.current) return;
        setDatasets(datasetResponse);
        setOrderCount(orderResponse.rows.length);
        if (datasetResponse.datasets.find((item) => item.kind === 'quotes')?.loaded) {
          const ids = await getSuppliers();
          if (disposed || id !== requestId.current) return;
          setSuppliers(ids);
          const remembered = useWorkbenchStore
            .getState()
            .suppliers.filter((supplier) => ids.includes(supplier));
          setSelected(remembered.length > 0 ? remembered : ids);
        }
      } catch (caught) {
        if (disposed || id !== requestId.current) return;
        setError(caught instanceof Error ? caught.message : String(caught));
      }
    };
    void load();
    return () => {
      disposed = true;
    };
  }, []);

  const toggleSupplier = (supplier: string) => {
    setSelected((current) =>
      current.includes(supplier)
        ? current.filter((item) => item !== supplier)
        : [...current, supplier],
    );
  };

  const loadSample = async (exit = false) => {
    requestId.current++;
    setBusy(true);
    try {
      const result = exit ? await exitSample() : await loadSampleOrders();
      store.reset();
      setOrderCount('orders' in result ? result.orders.length : result.rows.length);
      setOrigin(useWorkbenchStore.getState().origin);
      setAlpha(useWorkbenchStore.getState().alpha);
      setMode('enforce_3d');
      setStrategy('boxes');
      setRules('');
      setError('');
      const ids = await getSuppliers();
      setSuppliers(ids);
      setSelected(ids);
      setDatasets(await getDatasets());
      showToast(
        'imported' in result
          ? `已载入示例主数据和 ${result.imported} 行订单`
          : '已恢复原主数据和订单',
        'success',
      );
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
  };

  const run = async () => {
    setError('');
    const alphaValue = Number(alpha);
    if (!(alphaValue > 0 && alphaValue <= 1)) {
      setError('箱型容积折减系数 α 必须是 0<α≤1 的数字');
      return;
    }
    if (selected.length === 0) {
      setError('请至少勾选一家供应商');
      return;
    }
    setBusy(true);
    try {
      const simulation = await createSimulation({
        suppliers: selected,
        strategy,
        mode,
        rules: rules.trim() ? JSON.parse(rules) : {},
        default_origin_city: origin.trim() || '苏州',
        alpha: alpha.trim(),
      });
      store.setSimulation(
        simulation.simulation_id,
        selected,
        origin.trim() || '苏州',
        alpha.trim(),
        strategy,
      );
      showToast('模拟完成', 'success');
      navigate('/simulation-results');
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section>
      <header className="top">
        <div>
          <h1>参数设置</h1>
          <p>勾选供应商组合、设置默认起始城市与箱型容积折减系数 α。</p>
        </div>
        <div className="right">
          <span className="pill">订单 {orderCount} 行</span>
          <span className="pill blue">α：{alpha || '0.80'}</span>
          {datasets && datasets.missing.length > 0 ? (
            <span className="pill">缺 {datasets.missing.length} 项</span>
          ) : null}
        </div>
      </header>

      {error ? <ErrorState message={error} /> : null}
      {datasets === null && !error ? <LoadingState /> : null}

      {datasets ? (
        <>
          {datasets.missing.length > 0 ? (
            <div className="notice notice--warn">
              缺少必需数据：
              {datasets.missing
                .map((kind) => datasets.datasets.find((item) => item.kind === kind)?.label ?? kind)
                .join('、')}
              。
              <button
                type="button"
                className="btn sm"
                onClick={() => navigate('/data-preparation')}
              >
                去数据准备
              </button>
            </div>
          ) : null}
          {orderCount === 0 ? (
            <div className="notice notice--warn">
              尚未载入订单。
              <button
                type="button"
                className="btn sm"
                onClick={() => navigate('/data-preparation')}
              >
                去数据准备
              </button>
            </div>
          ) : null}

          <div className="card">
            <h2>
              <span className="bar" />
              供应商范围
            </h2>
            <p className="hint">
              可自由勾选任意组合；改动后需点「运行分配模拟」才生成新方案（不再自动重算）。
              单家仅使用该家箱型；多家并列比价，整票推荐金额最低的一家（一票不拆多家）。
            </p>
            <div className="chips">
              {suppliers.length === 0 ? (
                <span className="muted">
                  当前没有可见报价：点「载入示例」载入三家示例报价，或上传自有报价。
                </span>
              ) : (
                suppliers.map((supplier) => (
                  <button
                    key={supplier}
                    type="button"
                    className={`chip${selected.includes(supplier) ? ' on' : ''}`}
                    onClick={() => toggleSupplier(supplier)}
                  >
                    {selected.includes(supplier) ? '✓ ' : ''}
                    {supplier}
                  </button>
                ))
              )}
            </div>
            <div className="row" style={{ marginTop: '10px' }}>
              <button type="button" className="btn sm" onClick={() => setSelected([...suppliers])}>
                全选
              </button>
              <button type="button" className="btn sm" onClick={() => setSelected([])}>
                清空
              </button>
              <button
                type="button"
                className="btn sm"
                disabled={busy}
                onClick={() => void loadSample()}
              >
                载入示例
              </button>
              {datasets?.sample_mode && (
                <button
                  type="button"
                  className="btn sm"
                  disabled={busy}
                  onClick={() => void loadSample(true)}
                >
                  退出示例
                </button>
              )}
              <span className="muted">
                {datasets?.sample_mode && '示例模式 · '}已选 {selected.length}/{suppliers.length} 家
              </span>
            </div>
          </div>

          <div className="card">
            <h2>
              <span className="bar" />
              分析参数
            </h2>
            <div className="fields">
              <div className="field">
                <label>默认起始城市</label>
                <input
                  className="input"
                  value={origin}
                  onChange={(event) => setOrigin(event.target.value)}
                />
              </div>
              <div className="field">
                <label>箱型容积折减系数 α（批级统一值，全批生效）</label>
                <input
                  className="input"
                  inputMode="decimal"
                  value={alpha}
                  onChange={(event) => setAlpha(event.target.value)}
                />
                <span className="muted" style={{ fontSize: '11.5px' }}>
                  取值 0&lt;α≤1，默认 0.80；修改后需点「运行分配模拟」生效
                </span>
              </div>
            </div>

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
                仅限制可装体积。三维计算默认保持产品原方向并要求完整底面支撑。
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
            <div className="row" style={{ marginTop: '16px' }}>
              <button
                type="button"
                className="btn primary"
                disabled={busy || suppliers.length === 0 || orderCount === 0}
                onClick={() => void run()}
              >
                {busy ? '计算中…' : '运行分配模拟'}
              </button>
              <span className="muted">尚未运行</span>
            </div>
          </div>
        </>
      ) : null}
    </section>
  );
}
