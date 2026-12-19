import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ToastProvider } from '@/shared/components/ToastProvider';
import { DataPreparationPage } from './DataPreparationPage';

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('DataPreparationPage', () => {
  it('uses the dispatch summary without requesting full orders or a separate supplier list', async () => {
    const fetch = vi.fn(async (input: RequestInfo | URL) => {
      if (String(input).endsWith('/reports')) return json([]);
      return json({
        datasets: [{ kind: 'geo', loaded: true }],
        missing: [],
        workspace_id: 'test',
        temperatures: [],
        suppliers: ['承运商甲', '承运商乙'],
        order_summary: { filename: '测试.xlsx', row_count: 64, ticket_count: 50, revision: 1 },
      });
    });
    vi.stubGlobal('fetch', fetch);

    render(
      <MemoryRouter>
        <ToastProvider>
          <QueryClientProvider client={new QueryClient()}>
            <DataPreparationPage />
          </QueryClientProvider>
        </ToastProvider>
      </MemoryRouter>,
    );

    expect(
      await screen.findByRole('heading', { name: '新建发运装箱与比价决策' }),
    ).toBeInTheDocument();
    expect(screen.getByText('已载入 64 行 / 50 票订单')).toBeInTheDocument();
    expect(screen.getByText('测试.xlsx')).toBeInTheDocument();
    expect(screen.getByText('已选 2 家')).toBeInTheDocument();
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/v1/datasets', '/api/v1/reports']);
  });
});
