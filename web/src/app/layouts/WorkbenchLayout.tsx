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
    <div>
      <aside className="side">
        <div className="brand">
          <b>箱型推荐工作台</b>
          <p>
            装箱模拟 · 多供应商比价
            <br />
            本地运行，数据不出本机
          </p>
        </div>
        <nav className="nav">
          <div className="cap">操作流程</div>
          {steps.map((step) => (
            <NavLink
              key={step.to}
              to={step.to}
              className={({ isActive }) => `navitem${isActive ? ' on' : ''}`}
            >
              <span className="no">{step.index}</span>
              <span className="tx">{step.label}</span>
            </NavLink>
          ))}
          <div className="cap">数据管理</div>
          <NavLink
            to="/master-data"
            className={({ isActive }) => (isActive ? 'navitem on' : 'navitem')}
          >
            <span className="no" aria-hidden="true">
              ≡
            </span>
            <span className="tx">主数据维护</span>
          </NavLink>
        </nav>
        <div className="sidefoot">
          配套数据自动记忆
          <br />
          订单数据每次上传
          <button
            type="button"
            className="btn sm"
            style={{ marginTop: '10px' }}
            disabled={busy}
            onClick={() => void shutdown()}
          >
            退出应用
          </button>
        </div>
      </aside>
      <main className="main">
        <Outlet />
      </main>
    </div>
  );
}
