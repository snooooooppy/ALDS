import { useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import { shutdownApplication } from '@/services/api';
import { useToast } from '@/shared/hooks/useToast';

const steps = [
  { index: 1, to: '/data-preparation', label: '数据准备' },
  { index: 2, to: '/simulation-settings', label: '参数设置' },
  { index: 3, to: '/simulation-results', label: '模拟结果' },
  { index: 4, to: '/validation-export', label: '校验与导出' },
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

  return (
    <div className="workbench">
      <aside className="workbench__nav">
        <div className="workbench__brand">ALDS</div>
        <p className="workbench__subtitle">临床冷链箱型智能推荐工作台</p>
        <nav className="workbench__steps">
          {steps.map((step) => (
            <NavLink
              key={step.to}
              to={step.to}
              className={({ isActive }) => `step${isActive ? ' step--active' : ''}`}
            >
              <span className="step__index">{step.index}</span>
              {step.label}
            </NavLink>
          ))}
        </nav>
        <div className="workbench__footer">
          <button
            type="button"
            className="button button--ghost"
            disabled={busy}
            onClick={() => void shutdown()}
          >
            退出应用
          </button>
        </div>
      </aside>
      <main className="workbench__main">
        <Outlet />
      </main>
    </div>
  );
}
