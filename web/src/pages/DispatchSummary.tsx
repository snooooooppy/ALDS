import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRightOutlined,
  ColumnWidthOutlined,
  ContainerOutlined,
  PayCircleOutlined,
  DownloadOutlined,
  HistoryOutlined,
  InboxOutlined,
  RightOutlined,
} from '@ant-design/icons';
import { reports, reportUrl, type DatasetStatusResponse, type Shipment } from '@/services/api';
import { LoadingState } from '@/shared/components/AsyncState';
import { DownloadLink } from '@/shared/components/DownloadLink';

const currency = new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' });
const timestamp = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });

function RecentBatches() {
  const [batches, setBatches] = useState<Shipment[] | null>(null);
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
    <section className="dispatch-panel prep-recent">
      <h2>
        <HistoryOutlined aria-hidden /> 近期已确认批次
      </h2>
      {batches?.map((batch) => (
        <div className="dispatch-batch" key={batch.simulation_id}>
          <div className="dispatch-row">
            <b>
              {batch.origin}仓 → {batch.destination}
            </b>
            <b>{currency.format(Number(batch.cost.current))}</b>
          </div>
          <small>
            {batch.order_ids.length} 票订单 · {batch.boxes.reduce((n, b) => n + b.count, 0)} 箱 ·{' '}
            {[...new Set(batch.boxes.map((b) => b.supplier))].join('、')}
          </small>
          <small>
            {batch.simulation_id.slice(0, 8)}
            {batch.committed_at && ' · ' + timestamp.format(new Date(batch.committed_at))}
          </small>
          <div className="prep-downloads">
            <DownloadLink href={reportUrl(batch.simulation_id, 'simulation')}>
              <DownloadOutlined aria-hidden />
              模拟结果
            </DownloadLink>
            <DownloadLink href={reportUrl(batch.simulation_id, 'appointment')}>
              <DownloadOutlined aria-hidden />
              预约单
            </DownloadLink>
          </div>
        </div>
      ))}
      {failed ? (
        <p role="alert">部分批次无法读取，请检查本地服务或刷新页面。</p>
      ) : !batches ? (
        <LoadingState label="正在读取已确认批次…" />
      ) : (
        !batches.length && (
          <div className="prep-empty">
            <InboxOutlined aria-hidden />
            <b>暂无已确认批次</b>
            <p>确认发运方案后，可在这里下载模拟结果和预约单。</p>
          </div>
        )
      )}
    </section>
  );
}

export function DispatchSummary({ data }: { data: DatasetStatusResponse }) {
  const items = [
    {
      kind: 'quotes',
      label: '供应商报价',
      icon: PayCircleOutlined,
      count: data.suppliers.length + ' 家承运商',
    },
    { kind: 'geo', label: '箱型规格', icon: ContainerOutlined, count: data.box_count + ' 款箱型' },
    {
      kind: 'pv',
      label: '物料尺寸',
      icon: ColumnWidthOutlined,
      count: data.sap_count + ' 个 SAP 码',
    },
  ];
  return (
    <aside className="dispatch-summary">
      <section className="dispatch-panel prep-data">
        <div className="dispatch-row">
          <h2>主数据维护</h2>
          <Link aria-label="主数据维护" to="/master-data">
            查看全部 <ArrowRightOutlined aria-hidden />
          </Link>
        </div>
        <div className="dispatch-links">
          {items.map(({ kind, label, icon: Icon, count }) => {
            const status = data.datasets.find((item) => item.kind === kind);
            return (
              <Link key={kind} to={'/master-data#' + kind}>
                <Icon aria-hidden />
                <b>{label}</b>
                <small>
                  {!status?.loaded
                    ? '待导入'
                    : status.blocked_count
                      ? `${(status.row_count ?? 0) - status.blocked_count} / ${status.row_count} 条可用`
                      : count}
                </small>
                <RightOutlined aria-hidden />
              </Link>
            );
          })}
        </div>
      </section>
      <RecentBatches />
    </aside>
  );
}
