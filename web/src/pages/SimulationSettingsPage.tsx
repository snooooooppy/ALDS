import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  createSimulation,
  getDatasets,
  getOrders,
  loadSampleOrders,
  previewDataset,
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
  const [busy, setBusy] = useState(false);

  const loadOrders = async () => {
    const orderResponse = await getOrders();
    setOrderCount(orderResponse.rows.length);
  };

  useEffect(() => {
    const load = async () => {
      try {
        const [datasetResponse, orderResponse] = await Promise.all([getDatasets(), getOrders()]);
        setDatasets(datasetResponse);
        setOrderCount(orderResponse.rows.length);
        if (datasetResponse.datasets.find((item) => item.kind === 'quotes')?.loaded) {
          const preview = await previewDataset('quotes');
          const index = preview.columns.indexOf('供应商编码');
          const ids =
            index >= 0
              ? Array.from(new Set(preview.rows.map((row) => row[index]).filter(Boolean)))
              : [];
          setSuppliers(ids);
          const remembered = store.suppliers.filter((supplier) => ids.includes(supplier));
          setSelected(remembered.length > 0 ? remembered : ids);
        }
      } catch (caught) {
        setError(caught instanceof Error ? caught.message : String(caught));
      }
    };
    void load();
    // 只在进入页面时读取一次当前配置
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggleSupplier = (supplier: string) => {
    setSelected((current) =>
      current.includes(supplier)
        ? current.filter((item) => item !== supplier)
        : [...current, supplier],
    );
  };

  const loadSample = async () => {
    setBusy(true);
    try {
      const result = await loadSampleOrders();
      await loadOrders();
      showToast(`已载入 ${result.imported} 行示例订单与三家示例报价`, 'success');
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
        default_origin_city: origin.trim() || '苏州',
        alpha: alpha.trim(),
      });
      store.setSimulation(
        simulation.simulation_id,
        selected,
        origin.trim() || '苏州',
        alpha.trim(),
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
              <span className="muted">
                已选 {selected.length}/{suppliers.length} 家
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

            <details className="adv" style={{ marginTop: '16px' }}>
              <summary>三量语义区分（三者不得互相代替）</summary>
              <div className="body">
                <table className="threecol">
                  <thead>
                    <tr>
                      <th>量</th>
                      <th>取值 / 位置</th>
                      <th>参与的计算</th>
                      <th>边界</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>箱型容积折减系数 α</td>
                      <td>0&lt;α≤1，批级统一，默认 0.80，参数设置页</td>
                      <td>有效容积、体积前置过滤、体积交叉校验、容量几何推导</td>
                      <td>只进体积链路；不参与落档查价、不参与选箱排序</td>
                    </tr>
                    <tr>
                      <td>数量装载率阈值</td>
                      <td>后端固定 0.50，仅用于冻结快照留痕</td>
                      <td>选箱排序中的冗余级，不改变选箱结果</td>
                      <td>参数页不再暴露；与 α 语义不同，不得互相代替</td>
                    </tr>
                    <tr>
                      <td>体积档上下限</td>
                      <td>供应商报价的「档位下限（L）/ 档位上限（L）」</td>
                      <td>按标称容积落档查询单价</td>
                      <td>与有效容积、α 无关；禁止用有效容积或 α 结果落档</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </details>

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
