import { render, screen, waitFor } from '@testing-library/react';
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
  vi.unstubAllGlobals();
});

describe('DataPreparationPage', () => {
  it('renders the step title', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/orders')) {
          return json({ rows: [] });
        }
        if (url.includes('/preferences')) {
          return json({ preferences: { hidden_order_columns: [] } });
        }
        return json({ datasets: [], missing: [], workspace_id: 'test', temperatures: [] });
      }),
    );

    render(
      <MemoryRouter>
        <ToastProvider>
          <DataPreparationPage />
        </ToastProvider>
      </MemoryRouter>,
    );

    expect(
      await screen.findByRole('heading', { name: '新建发运装箱与比价决策' }),
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText('加载中…')).not.toBeInTheDocument());
  });
});
