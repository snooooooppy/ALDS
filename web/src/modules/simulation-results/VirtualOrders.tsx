import { useVirtualizer, defaultRangeExtractor } from '@tanstack/react-virtual';
import { Fragment, useCallback, useState, type ReactNode, type RefObject } from 'react';
import type { OrderResult } from '@/services/api';

function Spacer({ height }: { height: number }) {
  return height > 0 ? (
    <tbody aria-hidden="true">
      <tr>
        <td colSpan={8} style={{ height, padding: 0, border: 0 }} />
      </tr>
    </tbody>
  ) : null;
}

export function VirtualOrders({
  orders,
  scroll,
  children,
}: {
  orders: OrderResult[];
  scroll: RefObject<HTMLDivElement | null>;
  children: (order: OrderResult) => ReactNode;
}) {
  const getItemKey = useCallback((i: number) => orders[i].order_id, [orders]);
  const [focused, setFocused] = useState<string | null>(null);
  const pinned = focused === null ? -1 : orders.findIndex((order) => order.order_id === focused);
  const virtual = useVirtualizer({
    count: orders.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => 71,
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
          <tbody
            onFocus={(e) => {
              if (e.target instanceof HTMLInputElement && e.target.type === 'number')
                setFocused(orders[index].order_id);
            }}
            onBlur={() => setFocused(null)}
            ref={virtual.measureElement}
            data-index={index}
            id={'order-block-' + index}
          >
            {children(orders[index])}
          </tbody>
        </Fragment>
      ))}
      <Spacer height={virtual.getTotalSize() - (items.at(-1)?.end ?? 0)} />
    </>
  );
}
