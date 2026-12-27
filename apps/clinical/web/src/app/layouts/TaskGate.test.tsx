import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { account, selection } from '@/services/httpClient';
import { currentTask, editLease, type Task } from '@/services/tasks';
import { ToastProvider } from '@/shared/components/ToastProvider';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { WorkbenchLayout } from './WorkbenchLayout';

vi.mock('react-router-dom', async (original) => ({
  ...(await original<typeof import('react-router-dom')>()),
  useNavigation: () => ({ state: 'idle' }),
  useBlocker: () => ({ state: 'unblocked' }),
}));

vi.mock('@/services/tasks', () => ({
  currentTask: vi.fn(),
  editLease: vi.fn(),
  useTasks: () => ({}),
}));

function open(path: string) {
  account.id = 'operator';
  selection.batch = 'current';
  render(
    <MemoryRouter initialEntries={['/clinical' + path]} basename="/clinical">
      <ToastProvider>
        <Routes>
          <Route path="/" element={<WorkbenchLayout />}>
            <Route path="data-preparation" element={<p>配置页</p>} />
            <Route path="master-data" element={<p>维护页</p>} />
            <Route path="order-verification" element={<p>核对页</p>} />
            <Route path="simulation-results" element={<p>结果页</p>} />
          </Route>
        </Routes>
      </ToastProvider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  cleanup();
  account.id = '';
  account.maintain = true;
  selection.batch = '';
  useWorkbenchStore.setState({ sample: false });
  vi.resetAllMocks();
});

it.each(['/order-verification/', '/ORDER-VERIFICATION', '/order-verification?report=old'])(
  '核对页 %s 仍须领取编辑权，领取失败时只读',
  async (path) => {
    vi.mocked(currentTask).mockResolvedValue({ status: 'review' } as Task);
    vi.mocked(editLease).mockResolvedValue(false);
    open(path);
    expect((await screen.findByText('核对页')).closest('.task-view')).toHaveAttribute('inert');
    expect(editLease).toHaveBeenCalledWith('current', 'claim');
    expect(screen.getByRole('alert')).toHaveTextContent('当前页面只读');
  },
);

it('无维护权限时非标准路径也跳回配置页', async () => {
  account.maintain = false;
  open('/Master-Data/#geo');
  expect(await screen.findByText('配置页')).toBeVisible();
  expect(screen.queryByText('维护页')).toBeNull();
});

it('历史结果保留只读入口，无需领取当前任务编辑权', async () => {
  open('/Simulation-Results/?report=old');
  expect(await screen.findByText('结果页')).toBeVisible();
  expect(currentTask).not.toHaveBeenCalled();
  expect(editLease).not.toHaveBeenCalled();
});
