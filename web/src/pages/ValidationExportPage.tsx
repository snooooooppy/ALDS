import { useRef, useEffect } from 'react';
import { reportUrl, type Shipment } from '@/services/api';
import { warehouse } from '@/config/warehouse';

export function ExportDialog({ batch, close }: { batch: Shipment; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = ref.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label="导出模拟分析结果与供应商预约单"
      onCancel={close}
      className="export-dialog"
    >
      <button className="plain" onClick={close} aria-label="关闭">
        ×
      </button>
      <span className="tag-ok">方案已锁定确认</span>
      <h2>导出模拟分析结果与供应商预约单</h2>
      <p>以下两份 Excel 文件已按当前确认的箱型、箱数与承运商报价生成</p>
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
      <div className="download-pair">
        <article>
          <b>1. 模拟与比价结果.xlsx</b>
          <p>包含异常明细、多供应商逐单比价矩阵和整批成本节省汇总。</p>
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
          <p>包含订单推荐承运商、各收货中心预约明细和箱型数量汇总。</p>
          <a
            download
            href={reportUrl(batch.simulation_id, 'appointment')}
            className="portal-btn primary"
          >
            下载预约单 Excel
          </a>
        </article>
      </div>
    </dialog>
  );
}
