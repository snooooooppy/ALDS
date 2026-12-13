import { useEffect, useRef, useState } from 'react';
import { ORDER_COLUMNS, orderKey } from '@/config/orderColumns';
import { DatasetCard } from '@/modules/datasets/DatasetCard';
import { OrderEditorDialog } from '@/modules/orders/OrderEditorDialog';
import {
  getDatasets,
  getOrders,
  getPreferences,
  importOrders,
  saveOrders,
  savePreferences,
  type DatasetStatusResponse,
  type OrderRow,
} from '@/services/api';
import { ErrorState, LoadingState } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';

export function DataPreparationPage() {
  const { showToast } = useToast();
  const [datasets, setDatasets] = useState<DatasetStatusResponse | null>(null);
  const [orders, setOrders] = useState<OrderRow[]>([]);
  const [hidden, setHidden] = useState<string[]>([]);
  const [editing, setEditing] = useState<{ row: OrderRow; index: number } | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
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

  const toggleColumn = async (key: string) => {
    const next = hidden.includes(key) ? hidden.filter((item) => item !== key) : [...hidden, key];
    setHidden(next);
    try {
      await savePreferences(next);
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
      showToast(`订单已导入 ${result.imported} 行`, 'success');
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

  const submitOrder = async (row: OrderRow) => {
    if (!editing) {
      return;
    }
    const next = orders.map((item, index) => (index === editing.index ? row : item));
    setBusy(true);
    try {
      await saveOrders(next);
      showToast(`订单 ${orderKey(row as unknown as Record<string, unknown>)} 已保存`, 'success');
      setEditing(null);
      await load();
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
  };

  const visibleColumns = ORDER_COLUMNS.filter((column) => !hidden.includes(column.key));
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
            导入供应商报价、箱型规格、产品体积、适配矩阵与四类基础字典；订单仅保留在本次运行中。
          </p>
        </div>
        <div className="right">
          <span className="pill blue">订单 {orders.length} 行</span>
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
          {datasets.missing.length > 0 ? (
            <div className="notice notice--warn">
              缺少必需数据：{missingLabels.join('、')}。请先导入后再运行模拟。
            </div>
          ) : null}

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

          <div className="card">
            <h2>
              <span className="bar" />
              待分析订单
            </h2>
            <p className="hint">当前 {orders.length} 行；旧 34 列文件可直接上传</p>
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
                导入订单
              </button>
            </div>

            <details className="adv" style={{ marginTop: '12px' }}>
              <summary>列显隐（已隐藏 {hidden.length} 列）</summary>
              <div className="body">
                <div className="colvis">
                  {ORDER_COLUMNS.map((column) => (
                    <label key={column.key}>
                      <input
                        type="checkbox"
                        checked={!hidden.includes(column.key)}
                        onChange={() => void toggleColumn(column.key)}
                      />
                      {column.label}
                    </label>
                  ))}
                </div>
              </div>
            </details>

            {orders.length === 0 ? (
              <p className="muted">尚未导入订单。</p>
            ) : (
              <div className="tblwrap">
                <table>
                  <thead>
                    <tr>
                      {visibleColumns.map((column) => (
                        <th key={column.key}>{column.label}</th>
                      ))}
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {orders.map((row, index) => (
                      <tr key={`${orderKey(row as unknown as Record<string, unknown>)}-${index}`}>
                        {visibleColumns.map((column) => (
                          <td key={column.key}>
                            {String((row as unknown as Record<string, unknown>)[column.key] ?? '')}
                          </td>
                        ))}
                        <td>
                          <button
                            type="button"
                            className="btn sm"
                            onClick={() => setEditing({ row, index })}
                          >
                            编辑
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}

      {editing ? (
        <OrderEditorDialog
          row={editing.row}
          onClose={() => setEditing(null)}
          onSubmit={(row) => void submitOrder(row)}
        />
      ) : null}
    </section>
  );
}
