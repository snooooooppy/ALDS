import { useCallback, useEffect, useRef, useState } from 'react';

import { useNavigate } from 'react-router-dom';
import { orderKey } from '@/config/orderColumns';
import { DatasetCard } from '@/modules/datasets/DatasetCard';
import { ColumnSettingsDialog } from '@/modules/orders/ColumnSettingsDialog';
import { OrderTableDialog } from '@/modules/orders/OrderTableDialog';
import {
  getDatasets,
  validateDatasets,
  getOrders,
  getPreferences,
  importOrders,
  exitSample,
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
  const [importWarnings, setImportWarnings] = useState<string[]>([]);
  const [hidden, setHidden] = useState<string[]>([]);
  const [error, setError] = useState('');
  const [checks, setChecks] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [orderDialogOpen, setOrderDialogOpen] = useState(false);
  const [columnDialogOpen, setColumnDialogOpen] = useState(false);
  const orderFileRef = useRef<HTMLInputElement>(null);

  const requestId = useRef(0);
  const load = useCallback(async () => {
    const id = ++requestId.current;
    try {
      const [datasetResponse, orderResponse, preferenceResponse] = await Promise.all([
        getDatasets(),
        getOrders(),
        getPreferences(),
      ]);
      let messages: string[] | null = null;
      if (!datasetResponse.missing.length && orderResponse.rows.length) {
        try {
          messages = await validateDatasets(useWorkbenchStore.getState().origin || '苏州');
        } catch (e) {
          messages = [String(e)];
        }
      }
      if (id !== requestId.current) return;
      setChecks(messages);
      setDatasets(datasetResponse);
      setOrders(orderResponse.rows);
      setHidden(preferenceResponse.preferences.hidden_order_columns ?? []);
      setError('');
    } catch (caught) {
      if (id !== requestId.current) return;
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const saveHidden = async (next: string[]) => {
    try {
      await savePreferences(next);
      setHidden(next);
      setColumnDialogOpen(false);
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
      setImportWarnings(result.warnings ?? []);
      showToast(`已载入 ${result.imported} 行订单`, 'success');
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

  const loadSample = async (exit = false) => {
    setBusy(true);
    try {
      const result = exit ? await exitSample() : await loadSampleOrders();
      setImportWarnings([]);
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

  const submitOrders = async (rows: OrderRow[]) => {
    setBusy(true);
    try {
      await saveOrders(rows);
      setImportWarnings([]);
      showToast('订单已保存；结果已过期，请重新运行模拟', 'success');
      setOrderDialogOpen(false);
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

  return (
    <section>
      <header className="top">
        <div>
          <h1>数据准备</h1>
          <p>
            {datasets?.sample_mode
              ? '示例模式 · 订单和主数据的修改仅在本次示例中有效。'
              : '当次订单置顶，配套数据上传后自动记忆。'}
          </p>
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
              支持 35 列模板和 34 列原始订单。导入时自动拆分备用收货人和联系方式。
            </p>
            {importWarnings.length > 0 && (
              <details>
                <summary>有 {importWarnings.length} 行备用联系方式待复核</summary>
                {importWarnings.map((warning) => (
                  <p key={warning}>{warning}</p>
                ))}
              </details>
            )}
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
                {orders.length ? `已载入 ${orders.length} 行 / ${tickets} 票订单` : '尚未载入订单'}
              </span>
            </div>
            <p className="hint" style={{ margin: '10px 0 0' }}>
              {datasets.sample_mode
                ? '再次载入会重置示例。退出示例可恢复原主数据和订单。'
                : '载入示例可试用 50 票订单和配套主数据，原数据会保留。'}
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
            <summary>
              {datasets.sample_mode
                ? '配套数据（示例模式，临时修改）'
                : '配套数据（上传后自动记忆，整类替换）'}
            </summary>
            <div className="body">
              <div className="notice">
                <button className="btn sm" type="button" onClick={() => navigate('/master-data')}>
                  维护温区与主数据
                </button>{' '}
                每行填写一个标准温区。尺寸统一用毫米，计价容积按供应商报价填写，与折减后的装箱容量分开计算。
              </div>
              <div className="grid2">
                {datasets.datasets
                  .filter((s) => s.required)
                  .map((status) => (
                    <DatasetCard
                      key={datasets.workspace_id + status.kind}
                      workspace={datasets.workspace_id}
                      status={status}
                      sampleMode={datasets.sample_mode}
                      notify={showToast}
                      onChanged={() => void load()}
                    />
                  ))}
              </div>
              {checks && (
                <details
                  open={checks.length > 0 && checks.length <= 5}
                  className={checks.length ? 'notice notice--warn' : 'notice'}
                >
                  <summary>
                    {checks.length
                      ? '订单匹配检查 · ' + checks.length + ' 项待核对，可继续模拟其他完整订单'
                      : '✓ 产品、温区及线路匹配通过'}
                  </summary>
                  {checks.map((issue, i) => (
                    <div key={i}>{issue}</div>
                  ))}
                </details>
              )}
              <details className="adv">
                <summary>高级规则 · 可选装箱数量限制</summary>
                {datasets.datasets
                  .filter((s) => s.kind === 'cap')
                  .map((status) => (
                    <DatasetCard
                      key={datasets.workspace_id + status.kind}
                      workspace={datasets.workspace_id}
                      status={status}
                      sampleMode={datasets.sample_mode}
                      notify={showToast}
                      onChanged={() => void load()}
                    />
                  ))}
              </details>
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
            <span className="muted">
              {datasets.sample_mode
                ? '示例订单和主数据仅保存在内存中。'
                : '订单不会写入上传目录，主数据保存在本机。'}
            </span>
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
