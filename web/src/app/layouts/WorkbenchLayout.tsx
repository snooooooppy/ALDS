import { NavLink, Outlet } from 'react-router-dom';

const steps = [
  { index: 1, to: '/data-preparation', label: '数据准备' },
  { index: 2, to: '/simulation-settings', label: '参数设置' },
  { index: 3, to: '/simulation-results', label: '模拟结果' },
  { index: 4, to: '/validation-export', label: '校验与导出' },
];

export function WorkbenchLayout() {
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
      </aside>
      <main className="workbench__main">
        <Outlet />
      </main>
    </div>
  );
}
