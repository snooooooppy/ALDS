import { ask } from '@/shared/components/decision';
import { account, request, API_PREFIX, sessionChanged } from '@/services/httpClient';
import { WorkbenchFrame } from '@alds/workbench/layout';
import './landing.css';
import './decision.css';
import { ReleaseNotes } from '@alds/release-notes';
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
    if (!(await ask('退出后当次订单与模拟结果将被清除，确认退出？'))) {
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
  const changingPage =
    navigation.location &&
    navigation.location.pathname !== import.meta.env.BASE_URL.slice(0, -1) + pathname;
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
    <WorkbenchFrame
      className="landing"
      title="ALDS 临床冷链箱型智能推荐工作台"
      brand={
        <NavLink to="/data-preparation" className="dispatch-brand">
          <strong>AL</strong>
          <div>
            <b>
              ALDS<span> Clinical Logistics</span>
            </b>
            <small>临床冷链智能装箱与供应商比价平台</small>
          </div>
        </NavLink>
      }
      navigation={steps.map((step) => (
        <NavLink
          key={step.to}
          to={step.to}
          onClick={(event) => {
            if (pathname === '/data-preparation' && step.to === '/order-verification') {
              const input = document.getElementById('dispatch-order-upload');
              if (input?.dataset.requireUpload === 'false') return;
              event.preventDefault();
              input?.click();
            }
          }}
        >
          <span>{step.index}. </span>
          {step.label}
        </NavLink>
      ))}
      indicator={
        sample && (
          <NavLink className="sample-flag" to="/data-preparation">
            示例模式
          </NavLink>
        )
      }
      portalLabel={
        <>
          <AppstoreOutlined aria-hidden />
          <span>应用门户</span>
        </>
      }
      actions={
        <>
          <ReleaseNotes />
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
              {account.name || import.meta.env.VITE_OPERATOR || '测试001'}
            </summary>
            <div className="operator-menu">
              {account.id && !sample && (
                <NavLink
                  to="/history"
                  onClick={() => {
                    if (operator.current) operator.current.open = false;
                  }}
                >
                  历史记录
                </NavLink>
              )}
              {(account.maintain || sample) && (
                <NavLink
                  to="/master-data"
                  onClick={() => {
                    if (operator.current) operator.current.open = false;
                  }}
                >
                  主数据维护
                </NavLink>
              )}
              {account.id && (
                <button
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      await request(API_PREFIX + '/session/logout', { method: 'POST' });
                      await useWorkbenchStore.persist.clearStorage();
                      sessionChanged();
                    } catch {
                      setBusy(false);
                      showToast('退出失败，请重试', 'error');
                    }
                  }}
                >
                  退出登录
                </button>
              )}
              {import.meta.env.VITE_ALDS_SERVER !== '1' && (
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
        </>
      }
      notice={
        (busy || changingPage) && (
          <PackingLoader
            className="packing-notice"
            label={busy ? '正在退出应用…' : '正在打开页面…'}
          />
        )
      }
      wide={
        pathname.startsWith('/order-verification') ||
        pathname.startsWith('/simulation-results') ||
        pathname.startsWith('/master-data')
      }
    >
      <Outlet />
    </WorkbenchFrame>
  );
}
