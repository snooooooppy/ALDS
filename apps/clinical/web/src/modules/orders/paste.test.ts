import { expect, it } from 'vitest';
import { parseTsv, pasteRows } from './paste';
import type { Draft, Key } from './review';
const fields: Key[] = ['submitter', 'plan_id', 'qty'];
const rows = Array.from(
  { length: 1280 },
  () => ({ plan_id: '原值', center_id: '隐藏', qty: '5' }) as Draft,
);
it('keeps leading zeros, empty fields, embedded tabs, newlines and quotes', () => {
  expect(parseTsv('001\t\t"甲\t乙"\r\n"多\n行"\t"含""号"\t\r\n')).toEqual([
    ['001', '', '甲\t乙'],
    ['多\n行', '含"号', ''],
  ]);
});
it('writes through the last virtual row without touching hidden fields or the source', () => {
  const next = pasteRows(rows, fields, 1278, 'plan_id', '001\t2\r\n002\t3\r\n');
  expect(next[1277]).toBe(rows[1277]);
  expect(next[1279]).toEqual({ plan_id: '002', center_id: '隐藏', qty: '3' });
  expect(rows[1278].plan_id).toBe('原值');
});
it('rejects overflow or incomplete quoted data before writing', () => {
  for (const text of ['A\tB\tC', '1\n2', '"a\nb'])
    expect(() => pasteRows(rows, fields, 1279, 'plan_id', text)).toThrow();
  expect(rows[1279].plan_id).toBe('原值');
});

it('maps filtered paste to displayed source indices only', () => {
  const next = pasteRows(rows, fields, 0, 'plan_id', '001\n002', [1, 5]);
  expect(next[1].plan_id).toBe('001');
  expect(next[5].plan_id).toBe('002');
  expect(next[2]).toBe(rows[2]);
  expect(() => pasteRows(rows, fields, 1, 'plan_id', '001\n002', [1, 5])).toThrow();
});
