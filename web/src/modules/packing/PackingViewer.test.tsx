import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { Inspection } from './PackingViewer';
import type { Bin, Item } from './sceneModel';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function inspect(weighted: boolean) {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
  const flat = [0, 20, 40].map<Item>((x, i) => ({
    instance_id: String(i + 1),
    sap_code: 'A',
    rotation: 'XYZ',
    oriented_size_mm: [20, 10, 10],
    position_mm: [x, 0, 0],
    supported_by: ['FLOOR'],
    step: i + 1,
  }));
  const stacked: Item[] = [
    flat[0],
    { ...flat[1], rotation: 'YXZ', oriented_size_mm: [10, 20, 10] },
    { ...flat[2], position_mm: [0, 0, 10], supported_by: ['1'] },
  ];
  const metrics = (height: number, spread: number, center: number, count: number) => ({
    height_mm: height,
    max_stack_layers: height / 10,
    column_height_spread_mm: spread,
    center_height_mm: center,
    floor_count: count,
    ...(weighted ? { center_of_gravity_mm: [30, 5, center] as [number, number, number] } : {}),
  });
  const bin: Bin = {
    bin_id: '1',
    box_type: 'B',
    engine: 'Packvium 1.13.0',
    inner_size_mm: [100, 100, 100],
    temperature: 'T',
    revision: 1,
    schema_version: '1.1',
    sequence_mode: 'verified_loading',
    billing_volume_l: '1',
    unit_price: null,
    checks: { uniform_rotation: 'PASS', rotation: 'PASS' },
    placements: flat,
    metrics: {
      packed_count: 3,
      packed_volume_l: 0.006,
      geometric_utilization: 0.006,
      effective_utilization: 0.006,
    },
    layouts: {
      variant_1: { layout_source: 'packvium', placements: flat, metrics: metrics(10, 0, 5, 3) },
      variant_2: {
        layout_source: 'packvium',
        placements: stacked,
        metrics: metrics(20, 10, 25 / 3, 2),
      },
    },
  };
  render(<Inspection rows={[]} originals={[bin]} box={0} setBox={() => {}} />);
}

it('旧箱体数据不再将同款同向列为硬性校验，仍显示允许方向校验', () => {
  inspect(false);
  fireEvent.click(screen.getByText('校验明细'));
  expect(screen.getByText('允许方向')).toBeVisible();
  expect(screen.queryByText(/同款朝向一致|uniform_rotation/)).not.toBeInTheDocument();
});

it.each([
  [true, '重心高度'],
  [false, '体积中心高度'],
] as const)('切换摆法时同步展示柱顶高差和中心高度，重量齐全为 %s', (weighted, center) => {
  inspect(weighted);
  fireEvent.click(screen.getByText('摆放与空间参数'));
  fireEvent.click(screen.getByText(/同箱对比/));
  const table = within(screen.getByRole('table'));
  expect(table.getByText('柱顶高差')).toBeVisible();
  expect(table.getByText('叠层')).toBeVisible();
  expect(table.getByText(center)).toBeVisible();
  expect(screen.getByText('柱顶高差', { selector: '.pv-check' })).toHaveTextContent('0 mm');
  fireEvent.click(screen.getByRole('button', { name: '摆放方式 1/2' }));
  expect(screen.getByText('柱顶高差', { selector: '.pv-check' })).toHaveTextContent('10 mm');
  expect(screen.getByText(center, { selector: '.pv-check' })).toHaveTextContent('8.3 mm');
  const chosen = table.getByRole('row', { current: true });
  expect(within(chosen).getAllByRole('cell')[1]).toHaveTextContent('2');
  expect(within(chosen).getByText('10')).toBeVisible();
  expect(within(chosen).getByText('8.3')).toBeVisible();
});
