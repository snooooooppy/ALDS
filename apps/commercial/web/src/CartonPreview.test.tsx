import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import CartonPreview from './CartonPreview';

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
});
afterEach(() => {
  cleanup();
  sessionStorage.clear();
});

it('分数、零和盒数不通过完整外箱校验，试改只保留在当前预览', () => {
  const { unmount } = render(<CartonPreview onClose={vi.fn()} />);
  const input = screen.getByLabelText('DEMO-02 完整外箱数');
  for (const value of ['2.5', '0', '12盒', '-1', '', '1e2', '003']) {
    fireEvent.change(input, { target: { value } });
    expect(input.getAttribute('aria-invalid')).toBe(value === '003' ? 'false' : 'true');
  }
  expect(screen.getByRole('status').textContent).toContain('0 行待核对');
  unmount();
  render(<CartonPreview onClose={vi.fn()} />);
  expect(screen.getByDisplayValue('2.5').getAttribute('aria-invalid')).toBe('true');
});

it('商业化筛选只保存选择，临床会话保持原值', () => {
  sessionStorage.setItem('alds:clinical:workbench', 'clinical');
  render(<CartonPreview onClose={vi.fn()} />);
  fireEvent.change(screen.getByLabelText('筛选导入结果'), { target: { value: 'pending' } });
  expect(screen.queryByText('DEMO-01')).toBeNull();
  expect(screen.getByText('DEMO-02')).toBeTruthy();
  expect(sessionStorage.getItem('alds:commercial:example-filter')).toBe('pending');
  expect(sessionStorage.getItem('alds:clinical:workbench')).toBe('clinical');
  expect(sessionStorage.length).toBe(2);
});
