import { useCallback, useMemo, useEffect, useRef, useState } from 'react';
import { Segmented, Empty } from 'antd';
import { init, use as register } from 'echarts/core';
import { BarChart } from 'echarts/charts';
import { GridComponent, TooltipComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import type { Shipment, OrderResult } from '@/services/api';
import { ReferenceTotals } from './QuoteComparison';
import { proposalOf } from './selectors';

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
  } else
    for (const order of orders) {
      if (!selected.has(order.order_id)) continue;
      const supplier = proposalOf(order)?.supplier_name || order.selected_supplier_id || '未指定';
      const c = costs.get(order.order_id);
      if (view === '承运票数') add(supplier, 1);
      else if (c?.current == null) missing++;
      else add(supplier, Math.round(Number(c.current) * 100));
    }
  const rows = [...totals].sort((a, b) => b[1] - a[1]);
  return { rows, missing };
}

export default function CostAnalysis({
  batch,
  orders,
}: {
  batch: Shipment;
  orders: OrderResult[];
}) {
  const [view, set] = useState<View>('承运费用');
  const ref = useRef<HTMLDivElement>(null);
  const { rows, missing } = useMemo(() => aggregate(batch, orders, view), [batch, orders, view]);
  const money = view === '承运费用';
  const format = useCallback(
    (v: number) =>
      money
        ? '¥' +
          (v / 100).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
        : v + (view === '承运票数' ? ' 票' : ' 箱'),
    [view, money],
  );
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const chart = init(el, null, { renderer: 'svg' });
    chart.setOption({
      animation: false,
      grid: { left: 12, right: 120, top: 12, bottom: 28, containLabel: true },
      tooltip: { trigger: 'axis', renderMode: 'richText', valueFormatter: format },
      xAxis: {
        type: 'value',
        axisLabel: { formatter: (v: number) => (money ? v / 100 : v) },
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
          barMaxWidth: 24,
          itemStyle: {
            color: '#346aa3',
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
    });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(el);
    return () => {
      observer.disconnect();
      chart.dispose();
    };
  }, [rows, format, money, view]);
  return (
    <>
      <section className="cost-explanation">
        <ReferenceTotals cost={batch.cost} />
        <p>
          同一票货物按相同线路和温区比较，各家可使用不同箱型和箱数。本轮竞价取其他参选供应商的最低有效整票合同价。市场基准取全库至少两家有效整票合同价的算术平均值，每家计一次，含执行方原合同价。两项均减去该票执行费用，负值表示超出，人工调价不改变合同基准。
        </p>
      </section>
      <Segmented options={[...views]} value={view} onChange={set} />
      <p>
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
            style={{ height: Math.max(220, rows.length * 42 + 58) }}
          />
        </div>
      ) : (
        <Empty description="暂无可用数据" />
      )}
    </>
  );
}
