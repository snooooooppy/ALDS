import { ConfigProvider } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { workbenchTheme } from '@/app/theme';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { openSession } from '@/services/httpClient';
import { ToastProvider } from '@/shared/components/ToastProvider';
import '@/app/styles/global.css';

const queryClient = new QueryClient();
const container = document.getElementById('root');

if (!container) {
  throw new Error('missing #root container');
}

const root = createRoot(container);
async function start() {
  const loggedIn = import.meta.env.VITE_ALDS_SERVER !== '1' || (await openSession());
  if (!loggedIn) {
    window.location.replace('/');
    return;
  }
  const { App } = await import('@/app/App');
  root.render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <ConfigProvider locale={zhCN} theme={workbenchTheme}>
          <ToastProvider>
            <App />
          </ToastProvider>
        </ConfigProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
}
void start().catch(() =>
  root.render(
    <p role="alert">
      工作台连接失败，请检查网络后 <button onClick={() => window.location.reload()}>重试</button>
    </p>,
  ),
);
