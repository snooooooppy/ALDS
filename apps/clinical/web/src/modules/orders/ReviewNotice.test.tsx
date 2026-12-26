import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { ReviewNotice } from './ReviewNotice';
import { describeReview } from './reviewIssues';
import type { Draft } from './review';

afterEach(cleanup);

it('按票列出缺尺寸原因，筛选后仍能给同票的第二个物料补录并返回源行', async () => {
  const rows = ['NEW0', 'NEW1'].map(
    (drug_sap) =>
      ({
        plan_id: 'T039',
        center_id: '01',
        center_sap: '0001',
        drug_sap,
        drug_name: '示例药品',
        unit: '盒',
        hospital_city: '上海',
        hospital_name: '示例医院',
        zone_raw: '干冰',
        qty: '1',
      }) as Draft,
  );
  const review = describeReview(rows, [
    { row: 1, field: 'drug_sap', message: '缺少产品尺寸 NEW0', master: 'pv' },
    { row: 2, field: 'drug_sap', message: '缺少产品尺寸 NEW1', master: 'pv' },
    { row: 2, field: 'hospital_address', message: '同票收货地址不一致', master: null },
  ]);
  const onDimensions = vi.fn();
  render(
    <MemoryRouter>
      <ReviewNotice
        review={{ ...review, checking: false, retry: vi.fn() }}
        rows={rows}
        sourceRows={[80, 81]}
        jump={vi.fn()}
        busy={false}
        missing={[]}
        downloading={false}
        onDimensions={onDimensions}
        maintain
        onMaintenance={vi.fn()}
        select={vi.fn()}
      />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole('button', { name: '查看问题清单' }));
  const dialog = await screen.findByRole('dialog');
  const drawer = within(dialog);
  expect(drawer.getByText('暂缓 1 票，共 3 处问题')).toBeTruthy();
  expect(drawer.getByText('缺少 2 个物料的包装尺寸')).toBeTruthy();
  expect(drawer.getByRole('option', { name: '缺少尺寸（1 票）' })).toBeTruthy();
  fireEvent.change(drawer.getByRole('combobox'), { target: { value: '缺少尺寸' } });
  expect(drawer.queryByText('同票收货地址不一致')).toBeNull();
  expect(drawer.getByRole('button', { name: '第 81 行「SAP 编码」' })).toBeEnabled();
  expect(
    drawer.getByRole('link', { name: /维护产品包装尺寸/ }).closest('.issue-drawer'),
  ).toBeTruthy();
  fireEvent.click(drawer.getAllByRole('button', { name: '补录尺寸' })[1]);
  expect(onDimensions).toHaveBeenCalledWith('NEW1', 1);
});
