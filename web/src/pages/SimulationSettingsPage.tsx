import { Form, Select, InputNumber } from 'antd';
import { useState, useEffect, useRef, lazy, Suspense } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { PackingRulesForm } from '@/modules/orders/PackingRulesForm';
import { buildRules, type RuleDraft } from '@/modules/orders/packingRules';
import { create } from 'zustand';
import { strategies } from '@/modules/simulation-results/strategies';
import type { ReviewHandle } from '@/modules/orders/ReviewGrid';
import { OrderFinder } from '@/modules/orders/OrderFinder';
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

const ReviewGrid = lazy(async () => ({
  default: (await import('@/modules/orders/ReviewGrid')).ReviewGrid,
}));

// Keep the draft across route changes, without writing order data to browser storage.
const useDraft = create<{ key: string; rows: Draft[]; dirty: boolean }>(() => ({
  key: '',
  rows: [],
  dirty: false,
}));
export function SimulationSettingsPage() {
  const client = useQueryClient();
  const [phase, setPhase] = useState('');
  const store = useWorkbenchStore(),
    navigate = useNavigate(),
    { showToast } = useToast();
  const [data, setData] = useState<DatasetStatusResponse>();
  const [source, setSource] = useState<OrderListResponse>();
  const [suppliers, setSuppliers] = useState<string[]>([]);
  const [hidden, setHidden] = useState<string[]>(defaultHidden);
  const [undo, setUndo] = useState<{ rows: Draft[]; dirty: boolean }>();
  const advanced = useRef<HTMLDetailsElement>(null);
  const grid = useRef<ReviewHandle>(null);
  const [columns, setColumns] = useState(false);
  const [form] = Form.useForm<
    RuleDraft & Pick<SimulationParameters, 'strategy' | 'mode'> & { alpha: string }
  >();
  const strategy: SimulationParameters['strategy'] =
    Form.useWatch('strategy', form) ?? store.strategy;
  const mode: SimulationParameters['mode'] = Form.useWatch('mode', form) ?? 'enforce_3d';
  const alpha: string = Form.useWatch('alpha', form) ?? store.alpha;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [attempt, retry] = useState(0);
  const { rows, dirty } = useDraft();
  useEffect(() => {
    let active = true;
    void Promise.all([getDatasets(), getOrders(), getSuppliers(), getPreferences()])
      .then(([dataset, orders, ids, prefs]) => {
        if (!active) return;
        useWorkbenchStore.setState({ sample: dataset.sample_mode });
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
      if (hidden.includes(problem.key)) setHidden(hidden.filter((k) => k !== problem.key));
      setError(problem.message);
      grid.current?.focusCell(problem.index, problem.key);
      return;
    }
    setBusy(true);
    setError('');
    try {
      if (run) {
        try {
          await form.validateFields();
        } catch {
          const panel = advanced.current;
          if (panel) {
            panel.open = true;
            const rules = panel.querySelector('details');
            if (rules) rules.open = true;
            panel.scrollIntoView({ block: 'center' });
          }
          throw Error('请检查高级测算设置中的标记字段');
        }
      }
      const parsed = run && mode !== 'scalar' ? buildRules(form.getFieldsValue(true)) : {};
      if (run && !(Number(alpha) > 0 && Number(alpha) <= 1))
        throw Error('容积折减系数须大于 0 且不超过 1');
      if (dirty) {
        setPhase('正在保存订单…');
        const saved = await saveOrders(
          rows.map((r) => ({ ...r, qty: Number(r.qty) })),
          source.revision,
        );
        setSource(saved);
        setUndo(undefined);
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
      setPhase('正在校验订单…');
      const issues = await validateDatasets(store.origin);
      if (
        issues.length &&
        !window.confirm(
          issues.slice(0, 5).join('\n') + '\n共 ' + issues.length + ' 项待核对，继续测算完整订单？',
        )
      )
        return;
      setPhase('正在装箱与比价 · ' + ticketCount + ' 票');
      const result = await createSimulation({
        default_origin_city: store.origin,
        suppliers,
        alpha,
        strategy,
        mode,
        rules: parsed,
      });
      client.setQueryData(['new-simulation', result.simulation_id], result);
      store.setSimulation(result.simulation_id, suppliers, store.origin, alpha, strategy);
      navigate('/simulation-results');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
      setPhase('');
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
        <OrderFinder
          rows={rows}
          original={source.rows}
          busy={busy}
          undo={
            undo
              ? () => {
                  useDraft.setState(undo);
                  setUndo(undefined);
                  setError('');
                }
              : undefined
          }
          jump={(i, key) => {
            if (hidden.includes(key)) setHidden(hidden.filter((k) => k !== key));
            grid.current?.focusCell(i, key);
          }}
        />
        <Suspense fallback={<LoadingState />}>
          <ReviewGrid
            ref={grid}
            rows={rows}
            original={source.rows}
            hidden={hidden}
            zones={data.temperatures}
            busy={busy}
            update={(next, pasted) => {
              setUndo(pasted ? { rows, dirty } : undefined);
              if (error) setError('');
              useDraft.setState({ rows: next, dirty: true });
            }}
          />
        </Suspense>
      </section>
      <details ref={advanced} className="advanced">
        <summary>高级测算设置 · {strategies[strategy].name}</summary>
        <Form
          form={form}
          layout="vertical"
          disabled={busy}
          initialValues={{
            alpha: store.alpha,
            strategy: store.strategy,
            mode: 'enforce_3d',
            products: [],
            boxes: [],
          }}
        >
          <div className="parameter-fields">
            <Form.Item
              name="alpha"
              label="容积折减系数 α"
              rules={[
                {
                  validator: (_, v) =>
                    Number(v) > 0 && Number(v) <= 1
                      ? Promise.resolve()
                      : Promise.reject(new Error('请填写大于 0 且不超过 1 的系数')),
                },
              ]}
            >
              <InputNumber stringMode step="0.01" changeOnBlur={false} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="strategy" label="推荐策略">
              <Select
                options={Object.entries(strategies).map(([value, item]) => ({
                  value,
                  label: item.name,
                }))}
              />
            </Form.Item>
            <Form.Item name="mode" label="装箱计算方式">
              <Select
                options={[
                  { value: 'preview_3d', label: '三维预览 · 按需计算，不改变推荐' },
                  { value: 'shadow_3d', label: '双引擎对照 · 全部方案自动检查' },
                  { value: 'enforce_3d', label: '三维强校验 · 正式发运推荐' },
                  { value: 'scalar', label: '标量模式 · 容积与单品数量校验' },
                ]}
              />
            </Form.Item>
          </div>
          <div>
            <p className="hint">{strategies[strategy].hint}</p>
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
              <PackingRulesForm
                zones={data.temperatures}
                suppliers={suppliers}
                saps={[...new Set(rows.map((r) => r.drug_sap))]}
              />
            </details>
          )}
        </Form>{' '}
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
            <span>
              <button
                className="plain"
                disabled={busy}
                onClick={() => {
                  const panel = advanced.current;
                  if (panel) {
                    panel.open = true;
                    panel.scrollIntoView({ block: 'center' });
                  }
                }}
              >
                {strategies[strategy].name} · α {alpha} ·{' '}
                {mode === 'enforce_3d'
                  ? '三维强校验'
                  : mode === 'scalar'
                    ? '标量模式'
                    : mode === 'shadow_3d'
                      ? '双引擎对照'
                      : '按需预览'}{' '}
                修改参数
              </button>
            </span>
          )}
          <button
            className="portal-btn primary"
            disabled={busy || blocked}
            onClick={() => void save(true)}
          >
            {busy ? phase || '处理中…' : '核对无误，开始执行测算 →'}
          </button>
        </div>
      </footer>
    </section>
  );
}
