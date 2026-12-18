import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import type { DatasetStatusResponse } from '@/services/api';
import { reports, reportUrl, type Shipment } from '@/services/api';

const currency = new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' });

const timestamp = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });

function RecentBatches() {
  const [batches, setBatches] = useState<Shipment[]>([]);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let disposed = false;
    void reports()
      .then((data) => {
        if (!disposed) setBatches(Array.isArray(data) ? data : []);
      })
      .catch(() => {
        if (!disposed) setFailed(true);
      });
    return () => {
      disposed = true;
    };
  }, []);
  return (
    <section className="dispatch-panel">
      <h2>近期已确认批次</h2>
      {batches.map((batch) => (
        <div className="dispatch-batch" key={batch.simulation_id}>
          <div>
            <b>
              {batch.origin}仓 → {batch.destination} · {batch.order_ids.length} 票订单 ·{' '}
              {currency.format(Number(batch.cost.current))}
            </b>
            <small>
              {[...new Set(batch.boxes.map((b) => b.supplier))].join('、')} ·{' '}
              {batch.boxes.reduce((n, b) => n + b.count, 0)} 箱 · 已确认
            </small>
            <small>
              {batch.simulation_id.slice(0, 8)} ·{' '}
              {batch.committed_at && timestamp.format(new Date(batch.committed_at))}
            </small>
          </div>
          <a href={reportUrl(batch.simulation_id, 'simulation')} download>
            模拟结果
          </a>
          <a href={reportUrl(batch.simulation_id, 'appointment')} download>
            预约单
          </a>
        </div>
      ))}
      {failed && <p>部分批次无法读取，请检查本地服务或刷新页面。</p>}
      {!failed && !batches.length && (
        <p>本次会话暂无可导出的批次。校验并提交方案后，可在这里下载结果。</p>
      )}
    </section>
  );
}

export function DispatchSummary({
  data,
  supplierCount,
}: {
  data: DatasetStatusResponse;
  supplierCount: number;
}) {
  return (
    <aside className="dispatch-summary">
      <section className="dispatch-panel">
        <div className="dispatch-row">
          <h2>基础主数据维护</h2>
          <Link aria-label="主数据维护" to="/master-data">
            全部 →
          </Link>
        </div>
        <div className="dispatch-links">
          {(['quotes', 'geo', 'pv'] as const).map((kind) => {
            const status = data.datasets.find((item) => item.kind === kind);
            return (
              <Link key={kind} to={'/master-data#' + kind}>
                <b>{{ quotes: '供应商报价', geo: '箱型规格', pv: '物料尺寸' }[kind]}</b>
                <small>
                  {!status?.loaded
                    ? '待导入'
                    : status.blocked_count
                      ? `${(status.row_count ?? 0) - status.blocked_count} / ${status.row_count} 条可用`
                      : kind === 'quotes'
                        ? supplierCount + ' 家承运商'
                        : kind === 'geo'
                          ? data.box_count + ' 款箱型'
                          : data.sap_count + ' 个 SAP 码'}
                </small>
              </Link>
            );
          })}
        </div>
      </section>
      <RecentBatches />
    </aside>
  );
}
