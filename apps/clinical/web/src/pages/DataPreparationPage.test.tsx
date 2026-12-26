import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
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

function renderPage() {
  const fetch = vi.fn<typeof globalThis.fetch>(async (input) => {
    if (String(input).endsWith('/reports')) return json([]);
    if (String(input).endsWith('/session')) return json({ token: 'test' });
    if (String(input).includes('/orders/import')) return json({ imported: 1 });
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
          <Routes>
            <Route path="/" element={<DataPreparationPage />} />
            <Route path="/order-verification" element={<h1>订单核对</h1>} />
          </Routes>
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
  return fetch;
}

describe('DataPreparationPage', () => {
  it('uses the dispatch summary without requesting full orders or a separate supplier list', async () => {
    const fetch = renderPage();
    expect(
      await screen.findByRole('heading', { name: '新建发运装箱与比价决策' }),
    ).toBeInTheDocument();
    expect(screen.queryByText('已载入 64 行 / 50 票订单')).toBeNull();
    expect(screen.queryByText('测试.xlsx')).toBeNull();
    expect(screen.getByRole('button', { name: /选择文件/ })).toBeEnabled();
    expect(screen.queryByText('核对订单明细 →')).toBeNull();
    expect(screen.getByText('已选 2 家')).toBeInTheDocument();
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/v1/datasets', '/api/v1/reports']);
  });

  it('选择、移除和替换文件不发起导入，确认后只提交最后的文件和当前发运配置', async () => {
    const fetch = renderPage();
    const imports = () =>
      fetch.mock.calls.filter(([url]) => String(url).includes('/orders/import'));
    const first = new File(['A'], '初版.xlsx');
    const latest = new File(['B'], '修订.csv');
    const select = (...files: File[]) =>
      fireEvent.change(document.getElementById('dispatch-order-upload')!, {
        target: { files },
      });

    const picker = await screen.findByRole('button', { name: /选择文件/ });
    fireEvent.drop(picker, { dataTransfer: { files: [first] } });
    expect(screen.getByText(first.name)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '移除文件' }));
    expect(screen.queryByText(first.name)).toBeNull();
    expect(screen.getByRole('button', { name: /选择文件/ })).toBeEnabled();

    select(first);
    fireEvent.click(screen.getByRole('button', { name: '更换文件' }));
    select();
    expect(screen.getByText(first.name)).toBeInTheDocument();
    select(latest);
    expect(screen.queryByText(first.name)).toBeNull();
    expect(screen.getByText(latest.name)).toBeInTheDocument();
    fireEvent.change(screen.getByRole('combobox', { name: '发货始发仓 / 城市' }), {
      target: { value: '上海' },
    });
    fireEvent.click(screen.getByLabelText('选择参选供应商'));
    fireEvent.click(screen.getByLabelText('承运商乙'));
    expect(imports()).toHaveLength(0);

    const submit = screen.getByRole('button', { name: '确认提交' });
    fireEvent.click(submit);
    expect(submit).toBeDisabled();
    fireEvent.click(submit);
    expect(await screen.findByRole('heading', { name: '订单核对' })).toBeInTheDocument();
    expect(imports()).toHaveLength(1);
    const [[url, request]] = imports();
    const params = new URL(String(url), location.origin).searchParams;
    expect(params.get('origin')).toBe('上海');
    expect(params.getAll('supplier')).toEqual(['承运商甲']);
    expect((request?.body as FormData).get('file')).toBe(latest);
  });
});

it('新批次只继承本次发运配置，重新进入已有批次不覆盖草稿', async () => {
  const { account } = await import('@/services/httpClient');
  const { seedDispatch } = await import('@/stores/workbenchStore');
  const original = account.id;
  const key = 'alds:clinical:workbench.upload-test.new';
  try {
    account.id = 'upload-test';
    seedDispatch('new', '上海', ['供应商甲']);
    expect(JSON.parse(sessionStorage.getItem(key)!).state).toEqual({
      origin: '上海',
      suppliers: ['供应商甲'],
    });
    sessionStorage.setItem(key, 'existing draft');
    seedDispatch('new', '广州', ['供应商乙']);
    expect(sessionStorage.getItem(key)).toBe('existing draft');
  } finally {
    account.id = original;
    sessionStorage.removeItem(key);
  }
});
