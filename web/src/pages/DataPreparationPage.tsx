import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { orderKey } from '@/config/orderColumns';
import { DatasetCard } from '@/modules/datasets/DatasetCard';
import { ColumnSettingsDialog } from '@/modules/orders/ColumnSettingsDialog';
import { OrderTableDialog } from '@/modules/orders/OrderTableDialog';
import {
  getDatasets,
  getOrders,
  getPreferences,
  importOrders,
  loadSampleOrders,
  orderTemplateUrl,
  saveOrders,
  savePreferences,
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
  const [orders, setOrders] = useState<OrderRow[]>([]);
  const [hidden, setHidden] = useState<string[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [orderDialogOpen, setOrderDialogOpen] = useState(false);
  const [columnDialogOpen, setColumnDialogOpen] = useState(false);
  const orderFileRef = useRef<HTMLInputElement>(null);

  const load = async () => {
    try {
      const [datasetResponse, orderResponse, preferenceResponse] = await Promise.all([
        getDatasets(),
        getOrders(),
        getPreferences(),
      ]);
      setDatasets(datasetResponse);
      setOrders(orderResponse.rows);
      setHidden(preferenceResponse.preferences.hidden_order_columns ?? []);
      setError('');
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const saveHidden = async (next: string[]) => {
    setHidden(next);
    setColumnDialogOpen(false);
    try {
      await savePreferences(next);
      showToast('列显示设置已保存并记住', 'success');
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    }
  };

  const importOrderFile = async (files: FileList | null) => {
    if (!files || files.length === 0) {
      return;
    }
    setBusy(true);
    try {
      const result = await importOrders(files[0]);
      showToast(`订单已载入：${result.imported} 行 / 35 列`, 'success');
      await load();
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
      if (orderFileRef.current) {
        orderFileRef.current.value = '';
      }
    }
  };

  const loadSample = async () => {
    setBusy(true);
    try {
      const result = await loadSampleOrders();
      showToast(`已载入 ${result.imported} 行示例订单与三家示例报价`, 'success');
      await load();
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
  };

  const submitOrders = async (rows: OrderRow[]) => {
    setBusy(true);
    try {
      await saveOrders(rows);
      showToast('订单已保存；结果已过期，请重新运行模拟', 'success');
      setOrderDialogOpen(false);
      await load();
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
  };

  const tickets = new Set(orders.map((row) => orderKey(row as unknown as Record<string, unknown>)))
    .size;
  const missingLabels = datasets
    ? datasets.missing.map(
        (kind) => datasets.datasets.find((item) => item.kind === kind)?.label ?? kind,
      )
    : [];

  return (
    <section>
      <header className="top">
        <div>
          <h1>数据准备</h1>
          <p>当次订单置顶，配套数据上传后自动记忆。</p>
        </div>
        <div className="right">
          <span className="pill">
            {orders.length ? `订单 ${orders.length} 行` : '尚未载入订单'}
          </span>
          <span className="pill blue">α：{store.alpha}</span>
          {datasets && datasets.missing.length > 0 ? (
            <span className="pill">缺 {datasets.missing.length} 项</span>
          ) : null}
        </div>
      </header>

      {error ? (
        <ErrorState message={error} onRetry={() => void load()} />
      ) : datasets === null ? (
        <LoadingState />
      ) : (
        <>
          <div className="card" id="orderCard">
            <h2>
              <span className="bar" />
              待分析订单信息 <span className="badge blue">每次上传</span>
            </h2>
            <p className="hint">
              模板与 35 列新表头一致（Backup 已拆成「Backup收货人 / Backup联系方式」两个独立列）。
              35 列全部展示、全部可在网页编辑；历史 34
              列合并表头上传时自动拆列，英文旧表头自动映射。
            </p>
            <div className="row">
              <input
                ref={orderFileRef}
                type="file"
                accept=".csv,.xlsx"
                hidden
                onChange={(event) => void importOrderFile(event.target.files)}
              />
              <button
                type="button"
                className="btn primary"
                disabled={busy}
                onClick={() => orderFileRef.current?.click()}
              >
                上传订单
              </button>
              <a className="btn" href={orderTemplateUrl()} download>
                下载订单模板
              </a>
              <button
                type="button"
                className="btn"
                disabled={orders.length === 0}
                onClick={() => setOrderDialogOpen(true)}
              >
                在线查看 / 编辑
              </button>
              <button type="button" className="btn" onClick={() => setColumnDialogOpen(true)}>
                列设置
              </button>
              <button
                type="button"
                className="btn primary"
                disabled={busy}
                onClick={() => void loadSample()}
              >
                载入示例
              </button>
              <span className="muted">
                {orders.length ? `已载入 ${orders.length} 行 / ${tickets} 票订单` : '尚未载入订单'}
              </span>
            </div>
            <p className="hint" style={{ margin: '10px 0 0' }}>
              「载入示例」一次载入 <b>50 票订单（64 行）+ 三家示例报价</b>，可反复载入。
            </p>
            <div
              className={`drop${dragging ? ' over' : ''}`}
              style={{ marginTop: '13px' }}
              onClick={() => orderFileRef.current?.click()}
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragging(false);
                void importOrderFile(event.dataTransfer.files);
              }}
            >
              将订单文件拖到此处，或点击选择（.xlsx / .csv）
            </div>
          </div>

          {datasets.missing.length > 0 ? (
            <div className="notice notice--warn">
              缺少必需数据：{missingLabels.join('、')}。请先导入后再运行模拟。
            </div>
          ) : null}

          <details className="adv" open>
            <summary>配套数据（上传后自动记忆，整类替换）</summary>
            <div className="body">
              <div className="notice">
                只保留四类高频基础数据：供应商报价 12 列、箱型规格 8 列、产品体积主数据 10
                列、适配矩阵 5 列。温区字典、城市映射、箱型白名单、体积档映射由系统内置维护。
                容积折减系数统一在参数设置页填写。
              </div>
              <div className="grid2">
                {datasets.datasets.map((status) => (
                  <DatasetCard
                    key={status.kind}
                    status={status}
                    notify={showToast}
                    onChanged={() => void load()}
                  />
                ))}
              </div>
            </div>
          </details>

          <div className="row">
            <button
              type="button"
              className="btn primary"
              onClick={() => navigate('/simulation-settings')}
            >
              下一步：参数设置
            </button>
            <span className="muted">订单不会写入上传目录；四类配套数据保存在本机。</span>
          </div>
        </>
      )}

      {orderDialogOpen ? (
        <OrderTableDialog
          rows={orders}
          hidden={hidden}
          onClose={() => setOrderDialogOpen(false)}
          onSave={(rows) => void submitOrders(rows)}
          onOpenColumns={() => setColumnDialogOpen(true)}
        />
      ) : null}
      {columnDialogOpen ? (
        <ColumnSettingsDialog
          hidden={hidden}
          onClose={() => setColumnDialogOpen(false)}
          onSave={(next) => void saveHidden(next)}
        />
      ) : null}
    </section>
  );
}
