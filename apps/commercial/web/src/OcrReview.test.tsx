import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { OcrReview } from './OcrReview';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const line = {
  ref: 'ocr-example-1:0',
  OCR版本: '1',
  OCR疑点: '疑似跨页续行，请核对',
  原文: '164 盒',
  OCR证据: JSON.stringify(
    [1, 2].map((page) => ({
      page,
      route: 'scan',
      width: 400,
      height: 200,
      boxes: [
        [
          [0, 0],
          [90, 0],
          [90, 40],
          [0, 40],
        ],
      ],
    })),
  ),
};

it('核对全部关联页及疑点后才可确认，保留每页回执', async () => {
  const approve = vi.fn();
  const page = vi.fn(
    async (_id: string, n: number) =>
      new Response('image', { headers: { 'X-Page-Proof': 'receipt-' + n } }),
  );
  render(<OcrReview line={line} locked={false} access={{ page, approve }} />);
  const button = screen.getByRole('button', { name: '确认本行与完整外箱数' }) as HTMLButtonElement;
  const image = await screen.findByAltText('PDF 原件第 1 页');
  expect(image.getAttribute('src')).toMatch(/^data:image\/png;base64,/);
  fireEvent.load(image);
  fireEvent.click(screen.getByRole('checkbox'));
  expect(button.disabled).toBe(true);
  fireEvent.click(screen.getByRole('button', { name: '第 2 页' }));
  fireEvent.load(await screen.findByAltText('PDF 原件第 2 页'));
  expect(button.disabled).toBe(false);
  fireEvent.click(button);
  expect(approve).toHaveBeenCalledWith(line, { '1': 'receipt-1', '2': 'receipt-2' }, true);
});

it('原图加载失败时不能确认，锁定后没有可操作的确认入口', async () => {
  const access = { page: async () => new Response(null, { status: 503 }), approve: vi.fn() };
  const { rerender } = render(<OcrReview line={line} locked={false} access={access} />);
  await screen.findByText('原图加载失败，重试');
  expect((screen.getByText('确认本行与完整外箱数') as HTMLButtonElement).disabled).toBe(true);
  rerender(<OcrReview line={line} locked={true} access={access} />);
  expect(screen.queryByText('确认本行与完整外箱数')).toBeNull();
  expect(screen.queryByRole('checkbox')).toBeNull();
});
