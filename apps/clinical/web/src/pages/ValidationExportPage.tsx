import { useRef, useLayoutEffect, useState } from 'react';
import {
  reportUrl,
  type Shipment,
  type OrderResult,
  type SimulationResponse,
} from '@/services/api';
import { ReferenceTotals } from '@/modules/simulation-results/QuoteComparison';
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
  useLayoutEffect(() => {
    const node = ref.current!;
    node.showModal();
    return () => node.close();
  }, []);
  const record = batch ?? archived;
  if (!record) return null;
  const id = record.simulation_id;
  const files = record.files ?? ['simulation', 'appointment'];
  const label = (order: OrderResult) => order.order_id + ' · ' + order.hospital_name;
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
      <button className="plain" onClick={close} disabled={review?.busy} aria-label="关闭">
        ×
      </button>
      <span className={review ? 'tag-warn' : 'tag-ok'}>{review ? '锁定前复核' : '已确认锁定'}</span>
      <h2>{review ? '确认发运范围' : '下载报表'}</h2>
      <p>
        任务 {record.batch_number || id.slice(0, 8)}
        {filename && ' · ' + filename}
      </p>
      {batch && (
        <section>
          <div className="dispatch-row">
            始发仓<b>{warehouse(batch.origin)}</b>
          </div>
          <div className="dispatch-row">
            确认发运订单
            <b>
              {batch.order_ids.length} 票 · 执行总费用 {money(batch.cost.current)}
            </b>
          </div>
          <div className="dispatch-row">
            预约箱数<b>{batch.boxes.reduce((sum, b) => sum + b.count, 0)} 箱</b>
          </div>
          {batch.carriers?.map((carrier) => (
            <div key={carrier.supplier} className="dispatch-row">
              {carrier.supplier}
              <b>
                {carrier.count} 票 · {carrier.boxes} 箱 · {money(carrier.amount)}
              </b>
            </div>
          ))}
          {review && (
            <>
              <hr />
              <Reasons title="主动未选" rows={review.excluded.filter(canShip).map(label)} />
              <Reasons
                title="暂缓"
                rows={Object.entries(review.pending).map(
                  ([id, reasons]) => id + ' · ' + reasons.join('；'),
                )}
              />
              <Reasons
                title="复核未通过"
                rows={review.excluded.filter((order) => !canShip(order)).map(label)}
              />
              <div className="dispatch-row">
                已选票中人工调整<b>{review.manual} 票</b>
              </div>
              {review.scalar && <div className="notice notice--warn">本次未启用三维强校验。</div>}
              <small>请核对载荷、重心和顶部预留等三维规则。未配置的项目不能视为已验证。</small>
              <ReferenceTotals cost={batch.cost} />
              <details>
                <summary>预约箱型汇总明细</summary>
                {batch.boxes.map(({ supplier, box, count }) => (
                  <strong key={JSON.stringify([supplier, box])}>
                    {supplier} · {box} × {count}箱
                  </strong>
                ))}
              </details>
            </>
          )}
        </section>
      )}
      {review?.error && <p role="alert">{review.error}</p>}
      {review && batch ? (
        <div className="review-actions">
          <span>确认后方案将锁定，无法修改</span>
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
        </div>
      ) : (
        <>
          <div className="download-pair">
            {downloads
              .filter(([kind]) => files.includes(kind))
              .map(([kind, title, action, hint]) => (
                <article key={kind}>
                  <b>{title}</b>
                  <p>{hint}</p>
                  <DownloadLink
                    href={reportUrl(id, kind)}
                    onClick={() => setDownloadError('')}
                    onDownloadError={setDownloadError}
                    className="portal-btn dark"
                  >
                    {action}
                  </DownloadLink>
                </article>
              ))}
          </div>
          <div className="review-actions">
            <DownloadLink
              href={reportUrl(id, 'zip')}
              onClick={() => setDownloadError('')}
              onDownloadError={setDownloadError}
              className="portal-btn primary"
            >
              全部下载 ZIP
            </DownloadLink>
          </div>
        </>
      )}
      {downloadError && <p role="alert">{downloadError}</p>}
    </dialog>
  );
}
