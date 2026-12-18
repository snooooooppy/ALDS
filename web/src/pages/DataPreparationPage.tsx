import { useCallback, useEffect, useRef, useState } from 'react';

import { Link, useNavigate } from 'react-router-dom';
import { orderKey } from '@/config/orderColumns';
import { DispatchSummary } from './DispatchSummary';
import { warehouse } from '@/config/warehouse';
import {
  getDatasets,
  getSuppliers,
  getOrders,
  importOrders,
  exitSample,
  loadSampleOrders,
  orderTemplateUrl,
  type DatasetStatusResponse,
  type OrderRow,
} from '@/services/api';
import { ErrorState, LoadingState } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';
import { useWorkbenchStore } from '@/stores/workbenchStore';

export function DataPreparationPage() {
  const navigate = useNavigate();
  const { showToast } = useToast();
  const store = useWorkbenchStore();
  const [datasets, setDatasets] = useState<DatasetStatusResponse | null>(null);
  const [suppliers, setSuppliers] = useState<string[]>([]);
  const [filename, setFilename] = useState('');
  const [orders, setOrders] = useState<OrderRow[]>([]);
  const [error, setError] = useState('');

  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);

  const orderFileRef = useRef<HTMLInputElement>(null);

  const supplierMenu = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const closeOutside = (event: PointerEvent) => {
      const menu = supplierMenu.current;
      if (menu?.open && !menu.contains(event.target as Node)) menu.open = false;
    };
    document.addEventListener('pointerdown', closeOutside);
    return () => document.removeEventListener('pointerdown', closeOutside);
  }, []);

  const requestId = useRef(0);
  const load = useCallback(async () => {
    const id = ++requestId.current;
    try {
      const [datasetResponse, orderResponse] = await Promise.all([getDatasets(), getOrders()]);
      const ids = datasetResponse.datasets.some((item) => item.kind === 'geo' && item.loaded)
        ? await getSuppliers()
        : [];
      if (id !== requestId.current) return;
      setSuppliers(ids);
      setDatasets(datasetResponse);
      useWorkbenchStore.setState({ sample: datasetResponse.sample_mode });
      setFilename(orderResponse.filename ?? '');
      setOrders(orderResponse.rows);
      setError('');
    } catch (caught) {
      if (id !== requestId.current) return;
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const importOrderFile = async (files: FileList | null) => {
    if (!files || files.length === 0) {
      return;
    }
    setBusy(true);
    try {
      const result = await importOrders(files[0]);
      showToast(`已载入 ${result.imported} 行订单`, 'success');
      if (result.imported) {
        useWorkbenchStore.setState({ simulationId: null });
        navigate('/order-verification');
      }
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
      if (orderFileRef.current) {
        orderFileRef.current.value = '';
      }
    }
  };

  const loadSample = async (exit = false) => {
    setBusy(true);
    try {
      const result = exit ? await exitSample() : await loadSampleOrders();
      store.reset();
      showToast(
        'imported' in result
          ? `已载入示例主数据和 ${result.imported} 行订单`
          : '已恢复原主数据和订单',
        'success',
      );
      await load();
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
  };

  const tickets = new Set(orders.map(orderKey)).size;
  const missingLabels = datasets
    ? datasets.missing.map(
        (kind) => datasets.datasets.find((item) => item.kind === kind)?.label ?? kind,
      )
    : [];

  if (error) return <ErrorState message={error} onRetry={() => void load()} />;
  if (!datasets) return <LoadingState />;

  const boxes = datasets.datasets.find((item) => item.kind === 'geo');
  const prices = datasets.datasets.find((item) => item.kind === 'quotes');
  const selected = suppliers.filter((id) => store.suppliers.includes(id));
  const active = selected.length ? selected : suppliers;
  const chooseFile = () => orderFileRef.current?.click();

  return (
    <div className="dispatch-grid">
      <section className="dispatch-panel dispatch-form">
        <div className="dispatch-row">
          <div>
            <h1>新建发运装箱与比价决策</h1>
            <p>设置始发仓与参选承运商范围，导入当次订单明细即可测算</p>
          </div>
          <a href={orderTemplateUrl()} download>
            下载订单模板
          </a>
        </div>
        <div className="dispatch-fields">
          <label>
            发货始发仓 / 城市
            <span className="dispatch-control">
              {store.origin === '苏州' && <span>默认</span>}
              <select
                aria-label="发货始发仓 / 城市"
                value={store.origin}
                disabled={busy}
                onChange={(e) => store.setDispatch(e.target.value, store.suppliers)}
              >
                {[
                  ...new Set([
                    '苏州',
                    '上海',
                    '北京',
                    '广州',
                    ...(datasets.origins ?? []),
                    store.origin,
                  ]),
                ].map((city) => (
                  <option key={city} value={city}>
                    {warehouse(city)}
                  </option>
                ))}
              </select>
            </span>
          </label>
          <div>
            <div className="dispatch-row">
              参选供应商范围 <small>已选 {active.length} 家</small>
            </div>
            {suppliers.length ? (
              <details
                className="dispatch-select"
                ref={supplierMenu}
                onKeyDown={(event) => {
                  if (event.key === 'Escape') event.currentTarget.open = false;
                }}
                onBlur={(event) => {
                  if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget))
                    event.currentTarget.open = false;
                }}
              >
                <summary className="dispatch-control" aria-label="选择参选供应商">
                  <span>
                    {active.length}/{suppliers.length}
                  </span>
                  <b>{active.join('、')}</b>
                </summary>
                <div className="dispatch-options">
                  <button
                    className="plain"
                    onClick={() => store.setDispatch(store.origin, suppliers)}
                  >
                    全选
                  </button>
                  {suppliers.map((id) => (
                    <label key={id}>
                      <input
                        type="checkbox"
                        checked={active.includes(id)}
                        disabled={active.includes(id) && active.length === 1}
                        onChange={(event) =>
                          store.setDispatch(
                            store.origin,
                            event.target.checked
                              ? [...active, id]
                              : active.filter((item) => item !== id),
                          )
                        }
                      />
                      {id}
                    </label>
                  ))}
                </div>
              </details>
            ) : (
              <Link className="dispatch-control" to="/master-data#geo">
                维护供应商箱型 →
              </Link>
            )}
          </div>
        </div>
        {!missingLabels.length && prices?.loaded && prices.blocked_count === prices.row_count && (
          <div className="notice notice--warn">
            当前没有可参与测算的报价。
            {boxes?.loaded && boxes.blocked_count === boxes.row_count ? (
              <>
                请先补齐<Link to="/master-data#geo">箱型规格</Link>中的有效内尺寸。
              </>
            ) : (
              <>
                请核对<Link to="/master-data#quotes">报价的关联箱型和线路时效</Link>。
              </>
            )}
          </div>
        )}
        {missingLabels.length > 0 && (
          <div className="notice notice--warn">
            缺少{missingLabels.join('、')}，请先<Link to="/master-data">补充主数据</Link>
            再运行模拟。
          </div>
        )}
        <input
          type="file"
          accept=".xlsx,.xls,.csv"
          hidden
          ref={orderFileRef}
          disabled={busy}
          onChange={(event) => void importOrderFile(event.target.files)}
        />
        <button
          type="button"
          disabled={busy}
          className={
            'dispatch-upload' + (orders.length ? ' has-file' : '') + (dragging ? ' over' : '')
          }
          onClick={chooseFile}
          onDragOver={(event) => {
            event.preventDefault();
            if (!busy) setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            if (!busy) void importOrderFile(event.dataTransfer.files);
          }}
        >
          {orders.length ? (
            <>
              <b>{filename || (datasets.sample_mode ? '示例发运订单.xlsx' : '已载入订单')}</b>
              <span>{busy ? '处理中…' : '更换文件'}</span>
            </>
          ) : (
            <>
              <b>点击导入发运订单明细 (.xlsx / .xls / .csv)</b>
              <span>支持拖拽上传，导入后核对订单明细</span>
              <strong>{busy ? '处理中…' : '导入并核对订单明细 →'}</strong>
            </>
          )}
        </button>
        {orders.length > 0 && (
          <div className="dispatch-actions">
            <b>
              已载入 {orders.length} 行 / {tickets} 票订单
            </b>
            <button
              className="dispatch-next"
              disabled={busy}
              onClick={() => navigate('/order-verification')}
            >
              核对订单明细 →
            </button>
          </div>
        )}
        <div className="dispatch-actions">
          <span>{datasets.sample_mode ? '示例数据 · 退出后恢复原数据' : '没有订单文件？'}</span>
          <button disabled={busy} onClick={() => void loadSample()}>
            载入示例
          </button>
          {datasets.sample_mode && (
            <button disabled={busy} onClick={() => void loadSample(true)}>
              退出示例
            </button>
          )}
        </div>
      </section>
      <DispatchSummary
        key={datasets.workspace_id}
        data={datasets}
        supplierCount={suppliers.length}
      />
    </div>
  );
}
