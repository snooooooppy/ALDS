import { expect, it } from 'vitest';
import { messageStream, packingMessages } from './packingMessages';

it('每轮恰好 50 条不同演算文案，换轮后与上一屏不重复', () => {
  const stream = messageStream();
  expect(new Set(packingMessages).size).toBe(50);
  let last: string[] = [];
  for (let round = 0; round < 5; round++) {
    const messages = Array.from({ length: 50 }, () => stream.next().value);
    expect(new Set(messages)).toEqual(new Set(packingMessages));
    expect(messages.slice(0, 4).some((m) => last.includes(m))).toBe(false);
    last = messages.slice(-4);
  }
});
