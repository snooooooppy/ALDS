import { useCallback, useMemo, useEffect, useRef, useState } from 'react';
import { Segmented, Empty } from 'antd';
import { init, use as register } from 'echarts/core';
import { BarChart } from 'echarts/charts';
import { GridComponent, TooltipComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import type { Shipment, OrderResult } from '@/services/api';
import { ShipmentTotals, ReferenceTotals, type AnalysisScope } from './QuoteComparison';
import { money as currency, proposalOf } from './selectors';

register([BarChart, GridComponent, TooltipComponent, SVGRenderer]);
const views = ['承运费用', '承运票数', '箱型用量'] as const;
type View = (typeof views)[number];
function aggregate(batch: Shipment, orders: OrderResult[], view: View) {
  const totals = new Map<string, number>();
  const add = (key: string, n: number) => totals.set(key, (totals.get(key) ?? 0) + n);
  const selected = new Set(batch.order_ids);
  const costs = new Map(batch.cost.orders?.map((c) => [c.order_id, c]));
  let missing = 0;
  if (view === '箱型用量') {
    for (const b of batch.boxes) add(b.supplier + ' · ' + b.box, b.count);
  } else if (batch.carriers?.length) {
    // Use the same totals as the confirmation and the archived shipment.
    for (const carrier of batch.carriers)
      add(
        carrier.supplier,
        view === '承运票数' ? carrier.count : Math.round(Number(carrier.amount) * 1000),
      );
  } else
    for (const order of orders) {
      if (!selected.has(order.order_id)) continue;
      const supplier = proposalOf(order)?.supplier_name || order.selected_supplier_id || '未指定';
      const c = costs.get(order.order_id);
      if (view === '承运票数') add(supplier, 1);
      else if (c?.current == null) missing++;
      else add(supplier, Math.round(Number(c.current) * 1000));
    }
  const rows = [...totals].sort((a, b) => b[1] - a[1]);
  return { rows, missing };
}

export default function CostAnalysis({
  batch,
  orders,
  initialScope,
  preview,
  dirty,
  locked,
}: {
  preview?: boolean;
  dirty?: boolean;
  locked?: boolean;
  initialScope: AnalysisScope;
  batch: Shipment;
  orders: OrderResult[];
}) {
  const [scope, setScope] = useState(initialScope);
  const [view, set] = useState<View>('承运费用');
  const ref = useRef<HTMLDivElement>(null);
  const { rows, missing } = useMemo(() => aggregate(batch, orders, view), [batch, orders, view]);
  const money = view === '承运费用';
  const format = useCallback(
    (v: number) => (money ? currency(String(v / 1000)) : v + (view === '承运票数' ? ' 票' : ' 箱')),
    [view, money],
  );
  useEffect(() => {
    if (scope !== 'all') return;
    const el = ref.current;
    if (!el) return;
    const chart = init(el, null, { renderer: 'svg' });
    chart.setOption({
      baseOption: {
        animation: false,
        textStyle: {
          fontFamily: 'system-ui, "PingFang SC", "Microsoft YaHei", sans-serif',
          fontSize: 13,
          color: '#506680',
        },
        grid: { left: 12, right: 120, top: 12, bottom: 28, containLabel: true },
        tooltip: { trigger: 'axis', renderMode: 'richText', valueFormatter: format },
        xAxis: {
          type: 'value',
          minInterval: money ? 0 : 1,
          axisLabel: { formatter: (v: number) => (money ? v / 1000 : v) },
          splitLine: { lineStyle: { color: '#edf1f6' } },
        },
        yAxis: {
          type: 'category',
          inverse: true,
          data: rows.map(([label]) => label),
          axisTick: { show: false },
          axisLine: { show: false },
          axisLabel: { width: 140, overflow: 'truncate' },
        },
        series: [
          {
            type: 'bar',
            barMaxWidth: 16,
            itemStyle: {
              color: '#1478ad',
              borderRadius: [0, 4, 4, 0],
            },
            data: rows.map(([, n]) => n),
            label: {
              show: true,
              position: 'right',
              formatter: ({ value }: { value: number }) => format(value),
            },
          },
        ],
      },
      media: [
        {
          query: { maxWidth: 510 },
          option: {
            grid: { left: 0, right: 100, bottom: 12 },
            xAxis: { axisLabel: { show: false }, splitNumber: 3 },
            yAxis: { axisLabel: { width: 70, overflow: 'truncate' } },
          },
        },
      ],
    });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(el);
    return () => {
      observer.disconnect();
      chart.dispose();
    };
  }, [rows, format, money, view, scope]);
  return (
    <>
      <p className="cost-state">
        {batch.batch_number && <>任务 {batch.batch_number} · </>}
        {locked
          ? '已确认发运'
          : preview
            ? '调整预览，尚未保存'
            : dirty
              ? '发运范围未保存'
              : '当前发运范围'}
      </p>
      <ShipmentTotals batch={batch} label={locked ? '已确认发运' : '已勾选订单'} />
      <Segmented
        options={[
          { value: 'all', label: '全部已选' },
          { value: 'comparable', label: batch.cost.pool_count + ' 票可比' },
          {
            value: 'unavailable',
            label: batch.order_ids.length - batch.cost.pool_count + ' 票不可比',
          },
        ]}
        value={scope}
        onChange={setScope}
      />
      {scope !== 'all' ? (
        <QuoteRows batch={batch} orders={orders} comparable={scope === 'comparable'} />
      ) : (
        <>
          <div className="cost-view">
            <b>
              {view === '承运费用'
                ? '各承运商费用'
                : view === '承运票数'
                  ? '各承运商票数'
                  : '各承运商箱型用量'}
            </b>
            <Segmented options={[...views]} value={view} onChange={set} />
          </div>
          <p className="cost-description">
            {view === '承运费用'
              ? '按当前承运方案汇总运费，金额受承运票数影响。'
              : '按已勾选发运范围统计。'}
            {missing > 0 && '缺少有效金额的 ' + missing + ' 票未计入。'}
          </p>
          {rows.length ? (
            <div key={view} style={{ maxHeight: '50vh', overflow: 'auto' }}>
              <div
                role="img"
                aria-label={view + ' ' + rows.map(([k, n]) => k + format(n)).join('，')}
                ref={ref}
                style={{ height: Math.max(146, rows.length * 42 + 58) }}
              />
            </div>
          ) : (
            <Empty description="暂无可用数据" />
          )}
        </>
      )}
      <section className="cost-explanation">
        <ReferenceTotals cost={batch.cost} />
        <details>
          <summary>查看计算口径</summary>
          <p>
            同一票货物按相同线路和温区比较，各家可使用不同箱型和箱数。本轮竞价取其他参选供应商的最低有效整票合同价。节省金额为备选价减去该票执行费用，负值表示超出。不可比订单计入执行总费用。
          </p>
        </details>
      </section>
    </>
  );
}

function QuoteRows({
  batch,
  orders,
  comparable,
}: {
  batch: Shipment;
  orders: OrderResult[];
  comparable: boolean;
}) {
  const tickets = new Map(orders.map((order) => [order.order_id, order]));
  const selected = new Set(batch.order_ids);
  const rows = batch.cost.orders.filter(
    (item) => selected.has(item.order_id) && (item.pool_alternative != null) === comparable,
  );
  if (!rows.length) return <Empty description="此分类暂无订单" />;
  return (
    <div className="quote-comparison">
      <table>
        <thead>
          <tr>
            <th>订单</th>
            <th>执行费用</th>
            <th>{comparable ? '最低备选合同价' : '不可比原因'}</th>
            {comparable && <th>节省额</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((item) => {
            const order = tickets.get(item.order_id);
            const alternatives = item.quotes.filter(
              (q) => q.in_pool && q.supplier_id !== order?.selected_supplier_id,
            );
            return (
              <tr key={item.order_id}>
                <td>
                  {item.order_id}
                  <small>
                    {order && (proposalOf(order)?.supplier_name || order.selected_supplier_id)}
                  </small>
                </td>
                <td>{currency(item.current)}</td>
                {comparable ? (
                  <>
                    <td>
                      {currency(item.pool_alternative)}
                      <small>{item.pool_alternative_suppliers.join('、')}</small>
                    </td>
                    <td>{currency(item.pool_difference)}</td>
                  </>
                ) : (
                  <td>
                    {alternatives.length
                      ? alternatives.map((q) => (
                          <div key={q.supplier_id}>
                            {!q.reason?.startsWith(q.supplier_id) && q.supplier_id + ' · '}
                            {q.reason || '无有效整票报价'}
                          </div>
                        ))
                      : '本轮无其他参选承运商'}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
