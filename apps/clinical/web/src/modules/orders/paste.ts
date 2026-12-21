import type { Draft, Key } from './review';

// Excel quotes fields containing tabs, quotes or line breaks. Keep codes as strings.
export function parseTsv(text: string): string[][] {
  const lines: string[][] = [];
  let row: string[] = [],
    value = '',
    quoted = false;
  text = text.replace(/\r\n?/g, '\n');
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') value += c;
      else if (text[i + 1] === '"') {
        value += '"';
        i++;
      } else quoted = false;
    } else if (c === '"' && !value) quoted = true;
    else if (c === '\t' || c === '\n') {
      row.push(value);
      value = '';
      if (c === '\n') {
        lines.push(row);
        row = [];
      }
    } else value += c;
  }
  if (quoted) throw new Error('粘贴内容的引号不完整，请重新复制');
  if (row.length || !text.endsWith('\n')) lines.push([...row, value]);
  return lines;
}

export function pasteRows(
  rows: Draft[],
  fields: Key[],
  start: number,
  key: Key,
  text: string,
  visible?: number[],
) {
  const offset = fields.indexOf(key);
  const matrix = parseTsv(text);
  if (
    start < 0 ||
    offset < 0 ||
    start + matrix.length > (visible ?? rows).length ||
    matrix.some((line) => line.length + offset > fields.length)
  ) {
    throw new Error('粘贴范围超过当前可见列或订单行数');
  }
  const next = rows.slice();
  matrix.forEach((line, r) => {
    const index = visible ? visible[start + r] : start + r;
    const draft = { ...rows[index] };
    line.forEach((value, c) => {
      draft[fields[offset + c]] = value;
    });
    next[index] = draft;
  });
  return next;
}
