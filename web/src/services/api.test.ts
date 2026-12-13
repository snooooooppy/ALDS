import { expect, it, vi } from 'vitest';
import { batchOperation } from './api';
import { request } from './httpClient';
vi.mock('./httpClient', () => ({
  API_PREFIX: '/api/v1',
  request: vi.fn(),
  LONG_TIMEOUT_MS: 120000,
}));

it('stops after the active order and reports its actual outcome', async () => {
  const controller = new AbortController();
  const items = ['A', 'B'].map((order_id) => ({
    order_id,
    expected_revision: 0,
    segments: [],
    supplier_id: null,
    draft_id: 'draft',
  }));
  vi.mocked(request).mockImplementationOnce(async () => {
    controller.abort();
    return {
      mode: 'save',
      total: 1,
      succeeded: 1,
      failed: 0,
      skipped: 0,
      items: [{ order_id: 'A', status: 'saved' }],
    };
  });
  const result = await batchOperation('sid', 'save', items, controller.signal);
  expect(request).toHaveBeenCalledTimes(1);
  expect(result).toMatchObject({
    total: 2,
    succeeded: 1,
    skipped: 1,
    items: [{ order_id: 'A', status: 'saved' }],
  });
});
