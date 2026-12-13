import { useVirtualizer, defaultRangeExtractor } from '@tanstack/react-virtual';
import { Fragment, useCallback, type ReactNode, type RefObject } from 'react';
import type { OrderResult } from '@/services/api';

function Spacer({ height }: { height: number }) {
  return height > 0 ? (
    <tbody aria-hidden="true">
      <tr>
        <td colSpan={9} style={{ height, padding: 0, border: 0 }} />
      </tr>
    </tbody>
  ) : null;
}

export function VirtualOrders({
  expanded,
  orders,
  scroll,
  children,
}: {
  expanded: string | null;
  orders: OrderResult[];
  scroll: RefObject<HTMLDivElement | null>;
  children: (order: OrderResult) => ReactNode;
}) {
  const getItemKey = useCallback((i: number) => orders[i].order_id, [orders]);
  const pinned = expanded === null ? -1 : orders.findIndex((order) => order.order_id === expanded);
  const virtual = useVirtualizer({
    count: orders.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => 58,
    getItemKey,
    overscan: 7,
    // The box editor commits on blur. Keep its DOM node alive while scrolling.
    rangeExtractor(range) {
      const visible = defaultRangeExtractor(range);
      if (pinned < 0 || visible.includes(pinned)) return visible;
      return pinned < range.startIndex ? [pinned, ...visible] : [...visible, pinned];
    },
  });
  const items = virtual.getVirtualItems();
  return (
    <>
      {items.map(({ key, index, start }, i) => (
        <Fragment key={key}>
          <Spacer height={start - (items[i - 1]?.end ?? 0)} />
          <tbody ref={virtual.measureElement} data-index={index} id={'order-block-' + index}>
            {children(orders[index])}
          </tbody>
        </Fragment>
      ))}
      <Spacer height={virtual.getTotalSize() - (items.at(-1)?.end ?? 0)} />
    </>
  );
}
