import './landing.css';
import './decision.css';
import { ReleaseNotes } from './ReleaseNotes';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { useState, useRef, useEffect } from 'react';
import { NavLink, Outlet, useLocation, useNavigation } from 'react-router-dom';
import { PackingLoader } from '@/shared/components/AsyncState';
import { AppstoreOutlined } from '@ant-design/icons';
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
  const navigation = useNavigation();
  const changingPage = navigation.location && navigation.location.pathname !== pathname;
  const gateway = import.meta.env.BASE_URL === '/clinical/';
  const portal = pathname === '/' && (!gateway || window.location.pathname === '/');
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
    <div className={portal ? 'landing logistics-hub' : 'landing'}>
      <title>{portal ? 'ALDS 智能物流门户' : 'ALDS 临床冷链箱型智能推荐工作台'}</title>
      <header className="dispatch-header">
        <div className="dispatch-bar">
          {portal ? (
            <div className="dispatch-brand">
              <strong>AL</strong>
              <b>ALDS</b>
              <h1>智能物流门户</h1>
            </div>
          ) : (
            <>
              <NavLink to="/data-preparation" className="dispatch-brand">
                <strong>AL</strong>
                <div>
                  <b>
                    ALDS<span> Clinical Logistics</span>
                  </b>
                  <small>临床冷链智能装箱与供应商比价平台</small>
                </div>
              </NavLink>
              <nav aria-label="操作流程">
                {steps.map((step) => (
                  <NavLink key={step.to} to={step.to}>
                    <span>{step.index}. </span>
                    {step.label}
                  </NavLink>
                ))}
              </nav>
              {sample && (
                <NavLink className="sample-flag" to="/data-preparation">
                  示例模式
                </NavLink>
              )}
              <a className="hub-return" href="/" title="返回应用门户" aria-label="返回应用门户">
                <AppstoreOutlined aria-hidden />
                <span>应用门户</span>
              </a>
            </>
          )}
          <ReleaseNotes />
          {(!gateway || !portal) && (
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
              <summary>
                <span>调度员：</span>
                {import.meta.env.VITE_OPERATOR || '测试001'}
              </summary>
              <div className="operator-menu">
                <NavLink
                  to="/master-data"
                  onClick={() => {
                    if (operator.current) operator.current.open = false;
                  }}
                >
                  主数据维护
                </NavLink>
                {!gateway && (
                  <button
                    disabled={busy}
                    onClick={() => {
                      if (operator.current) operator.current.open = false;
                      void shutdown();
                    }}
                  >
                    退出应用
                  </button>
                )}
              </div>
            </details>
          )}
        </div>
      </header>
      {(busy || changingPage) && (
        <PackingLoader
          className="packing-notice"
          label={busy ? '正在退出应用…' : '正在打开页面…'}
        />
      )}
      <main
        className={
          portal
            ? 'hub-main'
            : 'dispatch-main' +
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
