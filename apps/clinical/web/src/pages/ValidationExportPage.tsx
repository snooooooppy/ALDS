import { useRef, useLayoutEffect, useState } from 'react';
import {
  reportUrl,
  type Shipment,
  type OrderResult,
  type SimulationResponse,
} from '@/services/api';
import { CheckCircleOutlined, FileExcelOutlined, LockOutlined } from '@ant-design/icons';
import { ShipmentTotals, ReferenceTotals } from '@/modules/simulation-results/QuoteComparison';
import { canShip, money } from '@/modules/simulation-results/selectors';
import { warehouse } from '@/config/warehouse';
import { PackingLoader } from '@/shared/components/AsyncState';
import { DownloadLink } from '@/shared/components/DownloadLink';

type Review = {
  excluded: OrderResult[];
  manual: number;
  pending: Record<string, string[]>;
  scalar: boolean;
  error?: string | null;
  busy: boolean;
  disabled: boolean;
  confirm: () => void;
};
function Reasons({ title, rows }: { title: string; rows: string[] }) {
  if (!rows.length)
    return (
      <div className="dispatch-row">
        {title}
        <b>0 票</b>
      </div>
    );
  return (
    <details>
      <summary>
        {title} · {rows.length} 票
      </summary>
      <div className="excluded-list">
        {rows.map((text) => (
          <div key={text}>{text}</div>
        ))}
      </div>
    </details>
  );
}

const downloads = [
  [
    'simulation',
    '模拟与比价结果.xlsx',
    '下载模拟结果 Excel',
    '含整批待维护信息，费用仅计确认发运的订单。',
  ],
  [
    'appointment',
    '供应商发运预约单.xlsx',
    '下载预约单 Excel',
    '汇总所有承运商的发运信息和预约箱型。',
  ],
  ['remaining', '剩余订单.xlsx', '下载剩余订单', '包含全部未发运的商品行。重新上传将新建任务。'],
] as const;

export function ExportDialog({
  batch,
  archived,
  filename,
  close,
  review,
}: {
  batch?: Shipment;
  archived?: SimulationResponse;
  filename: string;
  close: () => void;
  review?: Review;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [downloadError, setDownloadError] = useState('');
  const record = batch ?? archived;
  const visible = Boolean(record);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    node.showModal();
    return () => {
      node.close();
      document.body.style.overflow = overflow;
    };
  }, [visible]);
  if (!record) return null;
  const id = record.simulation_id;
  const files = record.files ?? ['simulation', 'appointment'];
  const label = (order: OrderResult) => order.order_id + ' · ' + order.hospital_name;
  const available = downloads.filter(([kind]) => files.includes(kind));
  const pending = Object.entries(review?.pending ?? {});
  const carrierTable = batch && !!batch.carriers?.length && (
    <table className="shipment-carriers">
      <thead>
        <tr>
          <th>承运商</th>
          <th>发运票数</th>
          <th>预约箱数</th>
          <th>执行费用</th>
        </tr>
      </thead>
      <tbody>
        {batch.carriers.map((c) => (
          <tr key={c.supplier}>
            <th scope="row">{c.supplier}</th>
            <td>{c.count} 票</td>
            <td>{c.boxes} 箱</td>
            <td>{money(c.amount)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
  return (
    <dialog
      ref={ref}
      aria-label={review ? '确认发运范围' : '下载报表'}
      onCancel={(e) => {
        e.preventDefault();
        if (!review?.busy) close();
      }}
      onClick={(event) => {
        if (event.target !== event.currentTarget || review?.busy) return;
        const rect = event.currentTarget.getBoundingClientRect();
        if (
          event.clientX < rect.left ||
          event.clientX > rect.right ||
          event.clientY < rect.top ||
          event.clientY > rect.bottom
        )
          close();
      }}
      className="export-dialog"
    >
      <header>
        <button
          type="button"
          className="plain"
          onClick={close}
          disabled={review?.busy}
          aria-label="关闭"
        >
          ×
        </button>
        <h2>{review ? '确认发运范围' : '下载报表'}</h2>
        <p>
          任务 {record.batch_number || id.slice(0, 8)}
          {filename && ' · ' + filename}
        </p>
      </header>
      <div className="shipment-body">
        {!review && (
          <div className="shipment-success">
            <CheckCircleOutlined aria-hidden />
            发运方案已确认锁定
          </div>
        )}
        {batch && (
          <>
            <ShipmentTotals label={review ? '确认发运订单' : '已确认发运'} batch={batch} />
            <div className="shipment-origin">
              <span>始发仓</span>
              <b>{warehouse(batch.origin)}</b>
            </div>
            {review ? (
              <>
                <details className="box-list">
                  <summary>预约箱型汇总明细</summary>
                  {batch.boxes.map(({ supplier, box, count }) => (
                    <div key={JSON.stringify([supplier, box])}>
                      {supplier} · {box} × {count}箱
                    </div>
                  ))}
                </details>
                {carrierTable}
                <div className="excluded-title">
                  <h3>本次未发运 {review.excluded.length + pending.length} 票</h3>
                  <span>已选票中人工调整 {review.manual} 票</span>
                </div>
                <div className="excluded-reasons">
                  <Reasons title="主动未选" rows={review.excluded.filter(canShip).map(label)} />
                  <Reasons
                    title="暂缓"
                    rows={pending.map(([id, reasons]) => id + ' · ' + reasons.join('、'))}
                  />
                  <Reasons
                    title="复核未通过"
                    rows={review.excluded.filter((o) => !canShip(o)).map(label)}
                  />
                </div>
                <ReferenceTotals cost={batch.cost} />
                {review.scalar && <div className="notice notice--warn">本次未启用三维强校验。</div>}
                <p>请核对载荷、重心和顶部预留等三维规则。未配置的项目不能视为已验证。</p>
              </>
            ) : (
              carrierTable && (
                <details className="carrier-list">
                  <summary>查看承运商明细</summary>
                  {carrierTable}
                </details>
              )
            )}
          </>
        )}
        {!review && (
          <div className="shipment-files">
            {available.map(([kind, title, action, hint]) => (
              <article key={kind}>
                <FileExcelOutlined aria-hidden />
                <div>
                  <b>{title}</b>
                  <p>
                    {batch && kind === 'remaining' && batch.remaining > 0
                      ? '含未发运的 ' + batch.remaining + ' 票全部商品行。重新上传将新建任务。'
                      : batch && kind === 'simulation'
                        ? '含整批待维护信息，费用仅统计已确认的 ' + batch.order_ids.length + ' 票。'
                        : batch && kind === 'appointment' && batch.carriers?.length
                          ? '汇总 ' + batch.carriers.length + ' 家承运商的发运信息和预约箱型。'
                          : hint}
                  </p>
                </div>
                <DownloadLink
                  href={reportUrl(id, kind)}
                  onClick={() => setDownloadError('')}
                  onDownloadError={setDownloadError}
                >
                  {action}
                </DownloadLink>
              </article>
            ))}
          </div>
        )}
      </div>
      <footer>
        {review?.error && <p role="alert">{review.error}</p>}
        {downloadError && <p role="alert">{downloadError}</p>}
        <div className="review-actions">
          {review && batch ? (
            <>
              <span>
                <LockOutlined aria-hidden /> 确认后方案将锁定，无法修改
              </span>
              <button className="portal-btn" disabled={review.busy} onClick={close}>
                返回修改
              </button>
              <button
                disabled={review.disabled || review.busy}
                aria-busy={review.busy}
                className="portal-btn primary"
                onClick={review.confirm}
              >
                {review.busy ? (
                  <PackingLoader label="正在锁定方案…" />
                ) : (
                  '确认并锁定 ' + batch.order_ids.length + ' 票'
                )}
              </button>
            </>
          ) : (
            <>
              <small>共 {available.length} 个文件</small>
              {!!available.length && (
                <DownloadLink
                  href={reportUrl(id, 'zip')}
                  onClick={() => setDownloadError('')}
                  onDownloadError={setDownloadError}
                  className="portal-btn primary"
                >
                  全部下载 ZIP
                </DownloadLink>
              )}
            </>
          )}
        </div>
      </footer>
    </dialog>
  );
}
