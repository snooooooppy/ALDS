import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useHeaderFilters } from '@alds/workbench/table';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const source = [
  { id: 'A', amount: '2.2', boxes: ['12L', '28L'] },
  { id: 'B', amount: '10', boxes: ['56L'] },
  { id: 'C', amount: '', boxes: [] },
  { id: 'D', amount: '2.15', boxes: ['28L'] },
];

function Fixture() {
  const table = useHeaderFilters(source, {
    amount: (row) => row.amount,
    boxes: (row) => row.boxes,
  });
  return (
    <>
      {table.header('amount', '金额')}
      {table.header('boxes', '箱型')}
      <button onClick={table.clearSort}>清除排序</button>
      <button onClick={table.reset}>全部重置</button>
      <output>{table.rows.map((r) => r.id).join('')}</output>
    </>
  );
}

async function filter(column: string, ...values: string[]) {
  fireEvent.click(screen.getByLabelText('筛选' + column));
  const menu = within(await screen.findByLabelText(column + '筛选选项'));
  for (const value of values) fireEvent.click(menu.getByLabelText(value));
  fireEvent.click(menu.getByText('确定'));
}

it('按小数值升降序切换，空值始终靠后，第三次点击恢复源顺序', () => {
  render(<Fixture />);
  const rows = screen.getByRole('status');
  const sort = screen.getByLabelText('按金额排序');
  fireEvent.click(sort);
  expect(rows).toHaveTextContent('DABC');
  fireEvent.click(sort);
  expect(rows).toHaveTextContent('BADC');
  fireEvent.click(sort);
  expect(rows).toHaveTextContent('ABCD');
});

it('整票任一箱型命中即保留，各列同时生效，单独清除排序不影响筛选', async () => {
  vi.stubGlobal(
    'ResizeObserver',
    vi.fn(() => ({ observe: vi.fn(), unobserve: vi.fn() })),
  );
  render(<Fixture />);
  const rows = screen.getByRole('status');
  await filter('箱型', '28L', '56L');
  expect(rows).toHaveTextContent('ABD');
  await filter('金额', '2.15', '2.2', '（空白）');
  expect(rows).toHaveTextContent('AD');
  fireEvent.click(screen.getByLabelText('按金额排序'));
  expect(rows).toHaveTextContent('DA');
  fireEvent.click(screen.getByText('清除排序'));
  expect(rows).toHaveTextContent('AD');
  fireEvent.click(screen.getByText('全部重置'));
  expect(rows).toHaveTextContent('ABCD');
  expect(screen.getByLabelText('筛选箱型')).toHaveAttribute('aria-pressed', 'false');
});
