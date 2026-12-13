import { message } from 'antd';
import { useMemo, type ReactNode } from 'react';
import { ToastContext, type ToastContextValue } from './toastContext';

export function ToastProvider({ children }: { children: ReactNode }) {
  const [api, holder] = message.useMessage({ maxCount: 3 });
  const value = useMemo<ToastContextValue>(
    () => ({
      showToast(content, tone = 'info') {
        void api.open({ content, type: tone });
      },
    }),
    [api],
  );
  return (
    <ToastContext.Provider value={value}>
      {holder}
      {children}
    </ToastContext.Provider>
  );
}
