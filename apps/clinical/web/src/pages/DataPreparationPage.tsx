import { Modal } from 'antd';

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  DownloadOutlined,
  TableOutlined,
  ArrowRightOutlined,
  DownOutlined,
  EnvironmentOutlined,
  ExperimentOutlined,
  TruckOutlined,
} from '@ant-design/icons';
import { Link, useNavigate } from 'react-router-dom';
import { DispatchSummary } from './DispatchSummary';
import { DispatchScene, OrderSheet } from '@alds/workbench/illustrations';
import { warehouse } from '@/config/warehouse';
import {
  getDatasets,
  importOrders,
  exitSample,
  loadSampleOrders,
  orderTemplateUrl,
  type DatasetStatusResponse,
} from '@/services/api';
import { DownloadLink } from '@/shared/components/DownloadLink';
import { ErrorState, LoadingState } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';
import { seedDispatch, useWorkbenchStore } from '@/stores/workbenchStore';

import { account, selectBatch } from '@/services/httpClient';
import { ApiError } from '@/services/apiError';
import './preparation.css';
export function DataPreparationPage() {
  const navigate = useNavigate();
  const { showToast } = useToast();
  const store = useWorkbenchStore();
  const [datasets, setDatasets] = useState<DatasetStatusResponse | null>(null);
  const [error, setError] = useState('');

  const [importError, setImportError] = useState('');
  const [pendingFile, setPendingFile] = useState<File>();
  const [sheets, setSheets] = useState<string[]>();
  const submitting = useRef(false);
  const [origin, setOrigin] = useState('苏州');
  const [chosen, setChosen] = useState<string[]>([]);
  function configure(city: string, carriers: string[]) {
    setOrigin(city);
    setChosen(carriers);
    if (!account.id || datasets?.sample_mode) store.setDispatch(city, carriers);
  }
  const [activity, setActivity] = useState('');
  const busy = Boolean(activity);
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
      const datasetResponse = await getDatasets();
      if (id !== requestId.current) return;
      setDatasets(datasetResponse);
      useWorkbenchStore.setState({ sample: datasetResponse.sample_mode });
      setError('');
    } catch (caught) {
      if (id !== requestId.current) return;
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const selectOrderFile = (files: FileList | null) => {
    if (!files?.length || busy || sheets) return;
    if (datasets?.sample_mode) return showToast('请退出示例模式后导入订单', 'error');
    if (files.length !== 1) return showToast('每次只能导入一个订单文件，请重新选择', 'error');
    setImportError('');
    setPendingFile(files[0]);
  };

  const submitOrderFile = async (sheet?: string) => {
    if (!pendingFile || busy || submitting.current || datasets?.sample_mode) return;
    submitting.current = true;
    setSheets(undefined);
    setImportError('');
    setActivity('正在导入订单明细…');
    try {
      const result = await importOrders(pendingFile, sheet, origin, active);
      if (result.batch_id) {
        seedDispatch(result.batch_id, origin, active);
        selectBatch(result.batch_id, undefined, true);
        setPendingFile(undefined);
        return;
      }
      store.setDispatch(origin, active);
      showToast(`已载入 ${result.imported} 行订单`, 'success');
      if (result.imported) {
        setPendingFile(undefined);
        useWorkbenchStore.setState({ simulationId: null });
        navigate('/order-verification');
      }
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === 'SHEET_REQUIRED')
        setSheets(caught.details.map((d) => String(d.value)));
      else setImportError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      submitting.current = false;
      setActivity('');
    }
  };

  const loadSample = async (exit = false) => {
    setImportError('');
    setActivity(exit ? '正在恢复原数据…' : '正在载入示例数据…');
    try {
      const result = exit ? await exitSample() : await loadSampleOrders();
      if (exit) store.exitDemo();
      else store.enterDemo();
      setOrigin('苏州');
      setChosen([]);
      showToast(
        'imported' in result ? `已载入示例主数据和 ${result.imported} 行订单` : '已退出示例模式',
        'success',
      );
      await load();
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setActivity('');
    }
  };

  const missingLabels = datasets
    ? datasets.missing.map(
        (kind) => datasets.datasets.find((item) => item.kind === kind)?.label ?? kind,
      )
    : [];

  if (error)
    return (
      <ErrorState
        message={error}
        onRetry={() => {
          setDatasets(null);
          setError('');
          void load();
        }}
      />
    );
  if (!datasets) return <LoadingState label="正在读取发运配置…" />;

  const { suppliers, order_summary: orders } = datasets;
  // A saved batch belongs to its workbench, never prefill the next upload.
  const sampleReady = datasets.sample_mode && orders.row_count > 0;
  const maintain = account.maintain || datasets.sample_mode;
  const boxes = datasets.datasets.find((item) => item.kind === 'geo');
  const prices = datasets.datasets.find((item) => item.kind === 'quotes');
  const selected = suppliers.filter((id) => chosen.includes(id));
  const active = selected.length ? selected : suppliers;
  const chooseFile = () => orderFileRef.current?.click();

  return (
    <div className="preparation">
      <header className="prep-intro">
        <div>
          <h1>{account.id && !datasets.sample_mode ? '新建发运任务' : '新建发运装箱与比价决策'}</h1>
          <p>
            {datasets.sample_mode
              ? '当前为示例模式，退出后可继续处理正式任务。'
              : account.id
                ? '选择始发仓、参选供应商和订单文件，确认提交后创建发运任务。'
                : '选择始发仓、供应商和订单文件，确认提交后核对明细。'}
          </p>
        </div>
        <DispatchScene showCargo={false} />
      </header>

      <Modal
        open={!!sheets}
        title="选择要导入的工作表"
        footer={null}
        onCancel={() => setSheets(undefined)}
        centered
      >
        <div className="sheet-picker">
          <p>
            {pendingFile?.name} · 共 {sheets?.length} 张工作表
          </p>
          <div>
            {sheets?.map((sheet) => (
              <button
                type="button"
                key={sheet}
                disabled={busy}
                onClick={() => void submitOrderFile(sheet)}
              >
                <TableOutlined aria-hidden />
                {sheet}
                <ArrowRightOutlined aria-hidden />
              </button>
            ))}
          </div>
          <p>点击工作表即可导入并进入订单核对。每次只导入一张表。</p>
        </div>
      </Modal>
      <div className="dispatch-grid">
        <section className="dispatch-panel dispatch-form" aria-label="发运配置" aria-busy={busy}>
          <div className="dispatch-fields">
            <label>
              <span className="dispatch-row">
                发货始发仓{origin === '苏州' && <small>默认</small>}
              </span>
              <span className="dispatch-control">
                <EnvironmentOutlined aria-hidden />
                <select
                  aria-label="发货始发仓 / 城市"
                  value={origin}
                  disabled={busy || !!(sampleReady && store.simulationId)}
                  onChange={(e) => configure(e.target.value, chosen)}
                >
                  {[
                    ...new Set([
                      '苏州',
                      '上海',
                      '北京',
                      '广州',
                      ...(datasets.origins ?? []),
                      origin,
                    ]),
                  ].map((city) => (
                    <option key={city} value={city}>
                      {warehouse(city)}
                    </option>
                  ))}
                </select>
                <DownOutlined aria-hidden />
              </span>
            </label>
            <div>
              <div className="dispatch-row">
                参选供应商 <small>已选 {active.length} 家</small>
              </div>
              {suppliers.length ? (
                <details
                  className="dispatch-select"
                  ref={supplierMenu}
                  inert={busy || !!(sampleReady && store.simulationId)}
                  onKeyDown={(event) => {
                    if (event.key === 'Escape') event.currentTarget.open = false;
                  }}
                  onBlur={(event) => {
                    if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget))
                      event.currentTarget.open = false;
                  }}
                >
                  <summary className="dispatch-control" aria-label="选择参选供应商">
                    {suppliers.length > 1 ? (
                      <span className="prep-carrier-count" title="已选供应商数 / 可选供应商数">
                        {active.length}/{suppliers.length}
                      </span>
                    ) : (
                      <TruckOutlined aria-hidden />
                    )}
                    <b title={active.join('、')}>{active.join('、')}</b>
                    <DownOutlined aria-hidden />
                  </summary>
                  <div className="dispatch-options">
                    <button className="plain" onClick={() => configure(origin, suppliers)}>
                      全选
                    </button>
                    {suppliers.map((id) => (
                      <label key={id}>
                        <input
                          type="checkbox"
                          checked={active.includes(id)}
                          disabled={active.includes(id) && active.length === 1}
                          onChange={(event) =>
                            configure(
                              origin,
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
              ) : !maintain ? (
                <span className="dispatch-control">请联系维护员补充箱型</span>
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
              {!maintain ? (
                '请联系维护员核对报价。'
              ) : boxes?.loaded &&
                (boxes.available_count === 0 || boxes.blocked_count === boxes.row_count) ? (
                <>
                  请在<Link to="/master-data#geo">箱型规格</Link>中检查启用状态和有效内尺寸。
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
              缺少{missingLabels.join('、')}，请先
              {maintain ? <Link to="/master-data">补充主数据</Link> : '联系维护员补充主数据'}
              再运行模拟。
            </div>
          )}
          <div className="dispatch-row prep-order-heading">
            <h2>发运订单明细</h2>
            {!sampleReady && (
              <DownloadLink href={orderTemplateUrl()} download>
                <DownloadOutlined aria-hidden /> 下载订单模板
              </DownloadLink>
            )}
          </div>
          {!sampleReady && (
            <input
              type="file"
              id="dispatch-order-upload"
              accept=".xlsx,.xls,.csv"
              hidden
              ref={orderFileRef}
              disabled={busy}
              onChange={(event) => {
                selectOrderFile(event.currentTarget.files);
                event.currentTarget.value = '';
              }}
            />
          )}
          <div
            className={'prep-drop' + (dragging ? ' over' : '')}
            onDragOver={(event) => {
              event.preventDefault();
              if (!busy && !sampleReady) setDragging(true);
            }}
            onDragLeave={(event) => {
              if (!(
                event.relatedTarget instanceof Node &&
                event.currentTarget.contains(event.relatedTarget)
              ))
                setDragging(false);
            }}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              selectOrderFile(event.dataTransfer.files);
            }}
          >
            {pendingFile ? (
              <>
                <div className="prep-upload" role="status">
                  <OrderSheet loaded />
                  <b>{pendingFile.name}</b>
                  <span>
                    {pendingFile.size >= 1024 * 1024
                      ? `${(pendingFile.size / (1024 * 1024)).toFixed(1)} MB`
                      : `${Math.ceil(pendingFile.size / 1024)} KB`}{' '}
                    · {dragging ? '松开以更换文件' : '待提交'}
                  </span>
                </div>
                <div className="dispatch-actions prep-file-actions">
                  <button type="button" disabled={busy} onClick={chooseFile}>
                    更换文件
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setPendingFile(undefined);
                      setImportError('');
                    }}
                  >
                    移除文件
                  </button>
                </div>
                <button
                  type="button"
                  className="dispatch-next"
                  disabled={busy || !!sheets}
                  onClick={() => void submitOrderFile()}
                >
                  确认提交 <ArrowRightOutlined aria-hidden />
                </button>
              </>
            ) : (
              <button
                type="button"
                disabled={busy || sampleReady}
                className="prep-upload"
                onClick={chooseFile}
              >
                <OrderSheet loaded={sampleReady} />
                {sampleReady ? (
                  <>
                    <b>示例发运订单.xlsx</b>
                    <span>
                      已载入 {orders.row_count} 行 / {orders.ticket_count} 票订单
                    </span>
                  </>
                ) : (
                  <>
                    <b>{dragging ? '松开以选择文件' : '拖放订单文件至此'}</b>
                    <span>支持 .xlsx、.xls 和 .csv 格式</span>
                    <strong className="dispatch-next">选择文件</strong>
                  </>
                )}
              </button>
            )}
            {sampleReady && (
              <button
                className="dispatch-next"
                disabled={busy}
                onClick={() =>
                  navigate(store.simulationId ? '/simulation-results' : '/order-verification')
                }
              >
                {store.simulationId ? '查看示例结果' : '核对订单明细'} →
              </button>
            )}
            {busy && <LoadingState label={activity} />}
          </div>
          {importError && (
            <div className="import-error" role="alert">
              {importError}
            </div>
          )}
          {!pendingFile && (
            <div className="dispatch-actions">
              <span>
                {datasets.sample_mode ? '示例数据 · 退出后可导入正式订单' : '没有订单文件？'}
              </span>
              <button disabled={busy} onClick={() => void loadSample()}>
                <ExperimentOutlined aria-hidden />{' '}
                {datasets.sample_mode ? '重新载入示例' : '载入示例'}
              </button>
              {datasets.sample_mode && (
                <button disabled={busy} onClick={() => void loadSample(true)}>
                  退出示例
                </button>
              )}
            </div>
          )}
        </section>
        <DispatchSummary key={datasets.workspace_id} data={datasets} />
      </div>
    </div>
  );
}
