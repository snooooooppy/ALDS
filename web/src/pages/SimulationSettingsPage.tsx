import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  createSimulation,
  getDatasets,
  getOrders,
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

  const run = async () => {
    setError('');
    const alphaValue = Number(alpha);
    if (!(alphaValue > 0 && alphaValue <= 1)) {
      setError('容积折减系数 α 必须在 (0, 1] 范围内');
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

  if (datasets === null && !error) {
    return (
      <section className="page">
        <header className="page__header">
          <h1 className="page__title">参数设置</h1>
        </header>
        <LoadingState />
      </section>
    );
  }

  return (
    <section className="page">
      <header className="page__header">
        <h1 className="page__title">参数设置</h1>
        <p className="page__description">选择供应商组合、默认起始城市与容积折减系数 α。</p>
      </header>

      {error ? <ErrorState message={error} /> : null}

      <div className="card page__body stack">
        {datasets && datasets.missing.length > 0 ? (
          <div className="notice notice--warn">
            缺少必需数据：{datasets.missing.join('、')}。
            <button type="button" className="button" onClick={() => navigate('/data-preparation')}>
              去数据准备
            </button>
          </div>
        ) : null}
        {orderCount === 0 ? (
          <div className="notice notice--warn">
            尚未导入订单。
            <button type="button" className="button" onClick={() => navigate('/data-preparation')}>
              去数据准备
            </button>
          </div>
        ) : null}

        <div className="field">
          <span className="field__label">供应商组合</span>
          <div className="checkbox-row">
            {suppliers.length === 0 ? (
              <span className="page__hint">尚无可用供应商报价。</span>
            ) : (
              suppliers.map((supplier) => (
                <label key={supplier} className="checkbox">
                  <input
                    type="checkbox"
                    checked={selected.includes(supplier)}
                    onChange={() => toggleSupplier(supplier)}
                  />
                  {supplier}
                </label>
              ))
            )}
          </div>
        </div>

        <div className="form-row">
          <label className="field">
            <span className="field__label">默认起始城市</span>
            <input
              className="input"
              value={origin}
              onChange={(event) => setOrigin(event.target.value)}
            />
          </label>
          <label className="field">
            <span className="field__label">容积折减系数 α</span>
            <input
              className="input"
              inputMode="decimal"
              value={alpha}
              onChange={(event) => setAlpha(event.target.value)}
            />
          </label>
        </div>

        <div className="form-row">
          <button
            type="button"
            className="button button--primary"
            disabled={busy || suppliers.length === 0 || orderCount === 0}
            onClick={() => void run()}
          >
            {busy ? '模拟中…' : '运行模拟'}
          </button>
          <span className="page__hint">参数变更后旧结果会过期，需要重新模拟。</span>
        </div>
      </div>
    </section>
  );
}
