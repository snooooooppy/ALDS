import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { Inspection } from './PackingViewer';
import type { Bin, Item } from './sceneModel';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function inspect(weighted: boolean, placements?: Item[]) {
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
  if (placements) {
    bin.placements = placements;
    delete bin.layouts;
    bin.inner_size_mm = [297, 297, 280];
    bin.metrics.packed_count = placements.length;
  }
  render(<Inspection rows={[]} original={bin} box={0} total={1} />);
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

it('薄片和瓶装商品分别显示冻结的原始和摆放尺寸，筛选无结果时不显示其他商品', () => {
  inspect(false, [
    {
      instance_id: '1',
      sap_code: 'IM03-IBI128001',
      rotation: 'YXZ',
      oriented_size_mm: [135, 173, 10],
      position_mm: [0, 0, 0],
      supported_by: ['FLOOR'],
      step: 1,
    },
    {
      instance_id: '19-20',
      sap_code: 'CN04-IBI128004',
      rotation: 'ZXY',
      oriented_size_mm: [66, 35, 35],
      position_mm: [210, 198, 0],
      supported_by: ['FLOOR'],
      step: 2,
    },
    {
      instance_id: '19-21',
      sap_code: 'CN04-IBI128004',
      rotation: 'ZXY',
      oriented_size_mm: [66, 35, 35],
      position_mm: [210, 198, 35],
      supported_by: ['19-20'],
      step: 3,
    },
  ]);
  const title = screen.getByText('货物与逐件清单');
  fireEvent.click(title);
  const panel = title.closest('details')!;
  expect(panel).toHaveTextContent('原始尺寸 35 × 35 × 66 mm');
  expect(panel).toHaveTextContent('摆放尺寸 66 × 35 × 35 mm');
  fireEvent.change(screen.getByLabelText('高亮 SAP'), { target: { value: 'IM03-IBI128001' } });
  expect(panel.querySelector('strong')).toHaveTextContent('IM03-IBI128001');
  expect(panel).toHaveTextContent('原始尺寸 173 × 135 × 10 mm');
  fireEvent.click(screen.getByLabelText('仅显示选中 SAP'));
  fireEvent.click(screen.getByText('逐件清单'));
  expect(within(panel).getAllByRole('button')).toHaveLength(1);
  const rects = document.querySelectorAll('.pv-flat svg rect');
  expect(rects).toHaveLength(2);
  fireEvent.click(rects[1]);
  expect(panel).toHaveTextContent('选中货物 · 1');
  expect(within(panel).getByRole('button', { pressed: true })).toHaveTextContent('IM03-IBI128001');
  fireEvent.change(screen.getByLabelText('分层'), { target: { value: '35' } });
  expect(panel).toHaveTextContent('没有符合筛选条件的货物');
  expect(panel.querySelector('strong')).toBeNull();
  fireEvent.change(screen.getByLabelText('分层'), { target: { value: '' } });
  fireEvent.click(screen.getByLabelText('空箱'));
  expect(within(panel).queryByRole('button')).toBeNull();
  fireEvent.click(screen.getByLabelText('下一步'));
  expect(panel.querySelector('strong')).toHaveTextContent('IM03-IBI128001');
});
