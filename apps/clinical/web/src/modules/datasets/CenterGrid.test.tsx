import { afterEach, beforeEach, it, expect, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { account } from '@/services/httpClient';
import { CenterGrid } from './CenterGrid';
import { blank, pending, type Row, type Tables } from './center';
import { masterValue, fieldLabel } from './masterChanges';

const item = {
  id: 'geo0',
  supplier_id: 'S1',
  box_id: 'B1',
  temperature: '2-8℃',
  enabled: '1',
  inner_l_mm: '20',
  inner_w_mm: '20',
  inner_h_mm: '20',
};
const saved = new Map([[item.id, item]]);
const change = vi.fn();
const remove = vi.fn();
function grid(geo: Row[], readOnly = false) {
  const data: Tables = { geo, pv: [], quotes: [], zones: [] };
  return (
    <CenterGrid
      tab="geo"
      readOnly={readOnly}
      original={saved}
      data={data}
      rows={geo}
      errors={new Map()}
      blocked={pending('geo', geo, data)}
      change={change}
      remove={remove}
    />
  );
}

beforeEach(() => {
  account.id = 'test-maintainer';
  // jsdom cannot measure the scrollbar pseudo-element requested by rc-table.
  const computedStyle = window.getComputedStyle.bind(window);
  vi.stubGlobal('getComputedStyle', (element: Element) => computedStyle(element));
  vi.stubGlobal(
    'ResizeObserver',
    vi.fn(() => ({ observe: vi.fn(), unobserve: vi.fn(), disconnect: vi.fn() })),
  );
  vi.stubGlobal(
    'matchMedia',
    vi.fn(() => ({
      matches: false,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  );
});
afterEach(() => {
  cleanup();
  account.id = '';
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

it('账号维护箱型时，开关是唯一启停入口，新增行保留移除动作', () => {
  const { rerender } = render(grid([item]));
  const toggle = screen.getByRole('switch', { name: /S1 B1 2-8℃ 启用状态/ });
  expect(toggle).toHaveTextContent('已启用');
  expect(screen.queryByText('操作')).toBeNull();
  const all = screen.getByLabelText('全选筛选结果');
  expect(within(all.closest('th')!).queryByRole('separator')).toBeNull();
  fireEvent.click(all);
  expect(screen.queryByText('批量停用')).toBeNull();
  expect(screen.getByLabelText('批量修改字段')).toHaveTextContent('启用状态');
  fireEvent.click(toggle);
  expect(change).toHaveBeenCalledWith(item, 'enabled', '0');
  rerender(grid([{ ...item, enabled: '0' }]));
  expect(toggle).toHaveTextContent('待停用');
  expect(screen.getByText('不参与')).toBeVisible();
  const added = blank('geo');
  rerender(grid([item, added]));
  fireEvent.click(screen.getByLabelText('删除新增行 第2行'));
  expect(remove).toHaveBeenCalledWith([added]);
  rerender(grid([item], true));
  expect(screen.queryByRole('switch')).toBeNull();
  expect(screen.queryByRole('checkbox')).toBeNull();
  expect(screen.getByText('已启用')).toBeVisible();
});

it('操作日志和历史恢复使用相同的业务字段和精度', () => {
  expect(fieldLabel('cap', 'max_qty')).toBe('单箱数量上限');
  expect(masterValue('unit_price', '36.125')).toBe('¥36.125');
  expect(masterValue('enabled', '0')).toBe('已停用');
  expect(masterValue('rules', { duration_limit: { enabled: true } })).toContain(
    '箱型时效限制 启用状态 已启用',
  );
});
