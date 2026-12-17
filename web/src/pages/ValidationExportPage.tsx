import { useRef, useEffect } from 'react';
import { reportUrl, type Shipment, type OrderResult } from '@/services/api';
import { gapText } from '@/modules/simulation-results/selectors';
import { warehouse } from '@/config/warehouse';

type Review = {
  excluded: OrderResult[];
  manual: number;
  pending: number;
  scalar: boolean;
  error?: string | null;
  busy: boolean;
  disabled: boolean;
  confirm: () => void;
};
export function ExportDialog({
  batch,
  close,
  review,
}: {
  batch: Shipment;
  close: () => void;
  review?: Review;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = ref.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={review ? '确认发运范围' : '导出模拟分析结果与供应商预约单'}
      onCancel={(e) => {
        e.preventDefault();
        if (!review?.busy) close();
      }}
      className="export-dialog"
    >
      <button className="plain" onClick={close} disabled={review?.busy} aria-label="关闭">
        ×
      </button>
      {review ? (
        <>
          <span className="tag-warn">锁定前复核</span>
          <h2>确认发运范围</h2>
          <p>锁定后无法修改本次方案。如需更改，请重新测算。</p>
        </>
      ) : (
        <>
          <span className="tag-ok">方案已锁定确认</span>
          <h2>导出模拟分析结果与供应商预约单</h2>
          <p>以下两份 Excel 文件已按当前确认的箱型、箱数与承运商报价生成</p>
        </>
      )}
      <section>
        <div className="dispatch-row">
          始发仓<b>{warehouse(batch.origin)}</b>
        </div>
        <div className="dispatch-row">
          确认发运订单
          <b>
            {batch.order_ids.length} 票 · 预计总费用 ¥{batch.cost.current}
          </b>
        </div>
        {review && (
          <>
            <div className="dispatch-row">
              未勾选 / 待维护
              <b>
                {review.excluded.length} 票 / {review.pending} 票
              </b>
            </div>
            {review.excluded.length > 0 && (
              <details>
                <summary>查看未勾选订单</summary>
                <div className="excluded-list">
                  {review.excluded.map((o) => (
                    <div key={o.order_id}>
                      {o.order_id} · {o.hospital_name}
                      {o.draft_id ? ' · 有未保存修改' : ''}
                    </div>
                  ))}
                </div>
              </details>
            )}
            <div className="dispatch-row">
              人工调整或重算<b>{review.manual} 票</b>
            </div>
            <div className="dispatch-row">
              与全部供应商最低价差额（{batch.comparable_count} 票可比）<b>{gapText(batch.cost)}</b>
            </div>
            <div className="dispatch-row">
              预约箱数<b>{batch.boxes.reduce((sum, b) => sum + b.count, 0)} 箱</b>
            </div>
            {review.scalar && <div className="notice notice--warn">本批未启用三维强校验。</div>}
            <small>请核对载荷、重心和顶部预留等三维规则。未配置的项目不能视为已验证。</small>
          </>
        )}
        <hr />
        预约箱型汇总明细
        <div>
          {batch.boxes.map(({ supplier, box, count }) => (
            <strong key={JSON.stringify([supplier, box])}>
              {supplier} · {box} × {count}箱
            </strong>
          ))}
        </div>
      </section>
      {review?.error && <p role="alert">{review.error}</p>}
      {review ? (
        <div className="review-actions">
          <button className="portal-btn" disabled={review.busy} onClick={close}>
            返回修改
          </button>
          <button
            disabled={review.disabled || review.busy}
            className="portal-btn primary"
            onClick={review.confirm}
          >
            {review.busy ? '正在锁定…' : '锁定 ' + batch.order_ids.length + ' 票并生成报表'}
          </button>
        </div>
      ) : (
        <div className="download-pair">
          <article>
            <b>1. 模拟与比价结果.xlsx</b>
            <p>包含全批待维护记录，以及确认发运范围内的比价明细和成本汇总。</p>
            <a
              download
              href={reportUrl(batch.simulation_id, 'simulation')}
              className="portal-btn dark"
            >
              下载模拟结果 Excel
            </a>
          </article>
          <article>
            <b>2. 供应商发运预约单.xlsx</b>
            <p>按订单列出药品明细、各温区箱型、箱数、单箱金额和整票金额。</p>
            <a
              download
              href={reportUrl(batch.simulation_id, 'appointment')}
              className="portal-btn primary"
            >
              下载预约单 Excel
            </a>
          </article>
        </div>
      )}
    </dialog>
  );
}
