import './landing.css';
import './decision.css';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { shutdownApplication } from '@/services/api';
import { useToast } from '@/shared/hooks/useToast';

const steps = [
  { index: 1, to: '/data-preparation', label: '发运配置首页' },
  { index: 2, to: '/order-verification', label: '订单明细核对' },
  { index: 3, to: '/simulation-results', label: '装箱与比价测算结果' },
];

export function WorkbenchLayout() {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);

  const shutdown = async () => {
    if (!window.confirm('退出后当次订单与模拟结果将被清除，确认退出？')) {
      return;
    }
    setBusy(true);
    try {
      await shutdownApplication();
      showToast('应用已退出，可关闭本页面', 'success');
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
  };

  const sample = useWorkbenchStore((s) => s.sample);
  const { pathname } = useLocation();

  return (
    <div className="landing">
      <header className="dispatch-header">
        <div className="dispatch-bar">
          <NavLink to="/data-preparation" className="dispatch-brand">
            <strong>AL</strong>
            <div>
              <b>ALDS Clinical Logistics</b>
              <small>临床冷链智能装箱与供应商比价平台</small>
            </div>
          </NavLink>
          <nav aria-label="操作流程">
            {steps.map((step) => (
              <NavLink key={step.to} to={step.to}>
                {step.index}. {step.label}
              </NavLink>
            ))}
          </nav>
          {sample && (
            <NavLink className="sample-flag" to="/data-preparation">
              示例模式
            </NavLink>
          )}
          <details className="operator">
            <summary>调度员：{import.meta.env.VITE_OPERATOR || '林舒雅'}</summary>
            <button className="dispatch-exit" disabled={busy} onClick={() => void shutdown()}>
              退出应用
            </button>
          </details>
        </div>
      </header>
      <main
        className={
          'dispatch-main' +
          (pathname.startsWith('/order-verification') ||
          pathname.startsWith('/simulation-results') ||
          pathname.startsWith('/master-data')
            ? ' wide'
            : '')
        }
      >
        <Outlet />
      </main>
    </div>
  );
}
