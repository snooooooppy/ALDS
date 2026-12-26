import { fireEvent, render } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { SelectionCell } from './SelectionCell';

it('共享选择框切换半选、全选和只读，同时保留原生事件', () => {
  const toggle = vi.fn();
  const { getByRole, rerender, unmount } = render(
    <SelectionCell aria-label="全选当前结果" indeterminate checked={false} onChange={toggle} />,
  );
  const check = getByRole('checkbox', { name: '全选当前结果' });
  expect(check).toBePartiallyChecked();
  fireEvent.click(check);
  expect(toggle).toHaveBeenCalledOnce();
  rerender(<SelectionCell checked disabled />);
  expect(check).not.toBePartiallyChecked();
  expect(check).toBeChecked();
  expect(check).toBeDisabled();
  unmount();
});
