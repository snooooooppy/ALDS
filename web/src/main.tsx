import { ConfigProvider } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { workbenchTheme } from '@/app/theme';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from '@/app/App';
import { ToastProvider } from '@/shared/components/ToastProvider';
import '@/app/styles/global.css';

const queryClient = new QueryClient();
const container = document.getElementById('root');

if (!container) {
  throw new Error('missing #root container');
}

createRoot(container).render(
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
