import { ActiveTasks } from './HistoryPage';
import { account } from '@/services/httpClient';
import { useLayoutEffect, useRef } from 'react';
import { useInfiniteQuery } from '@tanstack/react-query';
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
import { LoadingState, PackingLoader } from '@/shared/components/AsyncState';
import { DownloadLink } from '@/shared/components/DownloadLink';

const currency = new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' });
const timestamp = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });

function BatchRow({ batch }: { batch: Shipment }) {
  return (
    <div className="dispatch-batch">
      <div className="dispatch-row">
        <b>
          {batch.origin}仓 → {batch.destination}
        </b>
        <b>{currency.format(Number(batch.cost.current))}</b>
      </div>
      {!batch.expired && (
        <small>
          {batch.order_ids.length} 票订单 · {batch.boxes.reduce((n, b) => n + b.count, 0)} 箱 ·{' '}
          {[...new Set(batch.boxes.map((b) => b.supplier))].join('、')}
        </small>
      )}
      <small>
        任务 {batch.batch_number || batch.report_id || batch.simulation_id.slice(0, 8)}
        {batch.filename && ' · ' + batch.filename}
        {batch.committed_at && ' · ' + timestamp.format(new Date(batch.committed_at))}
      </small>
      {batch.expired ? (
        <span>报表已过保留期，已确认原票仍锁定</span>
      ) : (
        <div className="prep-downloads">
          <Link to={'/simulation-results?report=' + encodeURIComponent(batch.simulation_id)}>
            查看结果
          </Link>
          {batch.files?.includes('remaining') && (
            <DownloadLink href={reportUrl(batch.simulation_id, 'remaining')}>
              <DownloadOutlined aria-hidden />
              下载剩余订单
            </DownloadLink>
          )}
          <DownloadLink href={reportUrl(batch.simulation_id, 'zip')}>
            <DownloadOutlined aria-hidden />
            下载报表
          </DownloadLink>
          <DownloadLink href={reportUrl(batch.simulation_id, 'simulation')}>
            <DownloadOutlined aria-hidden />
            模拟结果
          </DownloadLink>
          <DownloadLink href={reportUrl(batch.simulation_id, 'appointment')}>
            <DownloadOutlined aria-hidden />
            预约单
          </DownloadLink>
        </div>
      )}
    </div>
  );
}

function RecentBatches({ workspace }: { workspace: string }) {
  const list = useRef<HTMLDivElement>(null);
  const firstPage = useRef<HTMLDivElement>(null);
  const { data, isPending, isError, isFetchingNextPage, hasNextPage, fetchNextPage, refetch } =
    useInfiniteQuery({
      queryKey: ['recent-batches', workspace],
      initialPageParam: null as string | null,
      queryFn: ({ pageParam, signal }) => reports(pageParam, signal),
      getNextPageParam: (page) => page.next,
      retry: false,
      gcTime: 0,
      staleTime: Infinity,
    });
  const first = data?.pages[0];
  useLayoutEffect(() => {
    const viewport = list.current;
    const page = firstPage.current;
    if (!viewport || !page) return;
    const resize = () => {
      viewport.style.maxHeight = Math.ceil(page.getBoundingClientRect().height) + 'px';
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(page);
    return () => observer.disconnect();
  }, [first]);

  return (
    <section className="dispatch-panel prep-recent">
      <h2 id="recent-batches">
        <HistoryOutlined aria-hidden /> 近期已确认
      </h2>
      {isPending ? (
        <LoadingState label="正在读取已确认…" />
      ) : !data ? (
        <button className="plain" onClick={() => void refetch()}>
          记录读取失败，点击重试
        </button>
      ) : !first?.batches.length ? (
        <div className="prep-empty">
          <InboxOutlined aria-hidden />
          <b>暂无已确认任务</b>
          <p>确认发运方案后，可在这里查看结果、下载模拟结果和预约单。</p>
        </div>
      ) : (
        <div
          className="batch-scroll"
          ref={list}
          role="region"
          aria-labelledby="recent-batches"
          tabIndex={0}
          onScroll={({ currentTarget: el }) => {
            if (
              hasNextPage &&
              !isFetchingNextPage &&
              !isError &&
              el.scrollTop > 0 &&
              el.scrollHeight - el.scrollTop - el.clientHeight < 32
            ) {
              void fetchNextPage({ cancelRefetch: false });
            }
          }}
        >
          {data.pages.map((page, index) => (
            <div
              className="batch-page"
              key={page.batches[0]?.simulation_id ?? 'empty'}
              ref={index === 0 ? firstPage : undefined}
            >
              {page.batches.map((batch) => (
                <BatchRow key={batch.simulation_id} batch={batch} />
              ))}
            </div>
          ))}
          {hasNextPage && (
            <button
              className="plain batch-more"
              disabled={isFetchingNextPage}
              onClick={() => void fetchNextPage({ cancelRefetch: false })}
            >
              {isFetchingNextPage ? (
                <PackingLoader label="正在读取更早记录…" />
              ) : isError ? (
                '读取失败，点击重试'
              ) : (
                '加载更早记录'
              )}
            </button>
          )}
        </div>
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
      {account.id && !data.sample_mode && <ActiveTasks />}
      {(account.maintain || data.sample_mode) && (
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
      )}
      {!data.sample_mode && <RecentBatches workspace={data.workspace_id} />}
    </aside>
  );
}
