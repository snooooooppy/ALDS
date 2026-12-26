import { useNavigationGuard, allowLeave } from '@/shared/hooks/useLeaveGuard';
import { TaskGate } from './TaskGate';
import { useTasks, running, statusLabel } from '@/services/tasks';
import { ask } from '@/shared/components/decision';
import { account, request, selection, API_PREFIX, sessionChanged } from '@/services/httpClient';
import { WorkbenchFrame } from '@alds/workbench/layout';
import './landing.css';
import './decision.css';
import { ReleaseNotes } from '@alds/release-notes';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { useState, useRef, useEffect } from 'react';
import { NavLink, useLocation, useNavigation, useNavigate } from 'react-router-dom';
import { PackingLoader } from '@/shared/components/AsyncState';
import { AppstoreOutlined } from '@ant-design/icons';
import { shutdownApplication, exitSample, getDatasets } from '@/services/api';
import { useToast } from '@/shared/hooks/useToast';

const steps = [
  { index: 1, to: '/data-preparation', label: '发运配置' },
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
  useNavigationGuard();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const route = pathname.replace(/\/+$/, '');
  const stage = steps.find((s) => s.to === route)?.index || 0;
  const { data: tasks } = useTasks(!sample);
  const [finished, setFinished] = useState('');
  useEffect(() => {
    if (sample) return;
    for (const task of tasks || []) {
      const key = 'alds:clinical:watch.' + account.id + '.' + task.job_id;
      if (running(task.status)) sessionStorage.setItem(key, '1');
      else if (sessionStorage.getItem(key)) {
        sessionStorage.removeItem(key);
        if (
          task.id !== selection.batch ||
          (pathname !== '/order-verification' && pathname !== '/simulation-results')
        )
          setFinished(task.number + ' · ' + statusLabel[task.status]);
      }
    }
  }, [tasks, pathname, sample]);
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
      className={stage === 1 ? 'landing landing-preparation' : 'landing'}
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
      navigation={
        stage > 1 &&
        steps.map((step) => (
          <span
            className={'dispatch-step' + (stage > step.index ? ' done' : '')}
            key={step.index}
            aria-current={stage === step.index ? 'step' : undefined}
          >
            <span>{stage > step.index ? '✓' : step.index + '.'} </span>
            {step.label}
          </span>
        ))
      }
      indicator={
        sample && stage === 1 ? (
          <span className="sample-flag">示例模式</span>
        ) : (
          sample && (
            <button
              className="sample-flag"
              disabled={busy}
              onClick={async () => {
                if (!(await allowLeave())) return;
                setBusy(true);
                try {
                  await exitSample();
                  useWorkbenchStore.getState().exitDemo();
                  await getDatasets();
                  navigate('/data-preparation', { replace: true });
                } catch (e) {
                  showToast(String(e), 'error');
                } finally {
                  setBusy(false);
                }
              }}
            >
              示例模式 · 退出示例
            </button>
          )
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
                    if (!(await allowLeave())) return;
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
      {finished && !sample && (
        <div className="task-finished" role="status">
          {finished}
          <NavLink
            to={'/history?q=' + encodeURIComponent(finished.split(' ')[0])}
            onClick={() => setFinished('')}
          >
            查看任务
          </NavLink>
          <button className="plain" onClick={() => setFinished('')}>
            关闭
          </button>
        </div>
      )}
      <TaskGate />
    </WorkbenchFrame>
  );
}
