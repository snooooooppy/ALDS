import { DownloadLink } from '@alds/workbench/download';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { it, expect, vi, afterEach } from 'vitest';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it('切换原文件中止下载，即使旧响应迟到也不会自动下载或污染新链接', async () => {
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  const fetcher = vi.fn<typeof fetch>().mockReturnValue(pending);
  vi.stubGlobal('fetch', fetcher);
  const trigger = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  const { rerender } = render(<DownloadLink href="/a">A</DownloadLink>);
  fireEvent.click(screen.getByRole('link', { name: 'A' }));
  const signal = fetcher.mock.calls[0][1]?.signal;
  expect(signal?.aborted).toBe(false);
  rerender(<DownloadLink href="/b">B</DownloadLink>);
  expect(signal?.aborted).toBe(true);
  await act(async () => {
    finish(new Response('old'));
    await pending;
  });
  expect(trigger).not.toHaveBeenCalled();
  expect(screen.getByRole('link', { name: 'B' }).getAttribute('aria-busy')).toBe('false');
  expect(screen.queryByRole('alert')).toBeNull();
});
