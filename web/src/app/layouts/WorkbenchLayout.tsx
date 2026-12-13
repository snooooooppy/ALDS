import './landing.css';
import './decision.css';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { useState, useRef, useEffect } from 'react';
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
  const operator = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    function dismiss(event: PointerEvent) {
      if (operator.current && !operator.current.contains(event.target as Node))
        operator.current.open = false;
    }
    document.addEventListener('pointerdown', dismiss);
    return () => document.removeEventListener('pointerdown', dismiss);
  }, []);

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
          <details
            className="operator"
            ref={operator}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                e.currentTarget.open = false;
                e.currentTarget.querySelector('summary')?.focus();
              }
            }}
          >
            <summary>调度员：{import.meta.env.VITE_OPERATOR || '测试001'}</summary>
            <div className="operator-menu">
              <NavLink
                to="/master-data"
                onClick={() => {
                  if (operator.current) operator.current.open = false;
                }}
              >
                主数据维护
              </NavLink>
              <button
                disabled={busy}
                onClick={() => {
                  if (operator.current) operator.current.open = false;
                  void shutdown();
                }}
              >
                退出应用
              </button>
            </div>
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
