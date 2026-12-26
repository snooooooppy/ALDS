import { useEffect, useState } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { account, selection, selectBatch } from '@/services/httpClient';
import { ApiError } from '@/services/apiError';
import { currentTask, editLease, type Task } from '@/services/tasks';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { LoadingState, ErrorState } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';
import { ask } from '@/shared/components/decision';

export function TaskGate() {
  const { pathname, search } = useLocation();
  const sample = useWorkbenchStore((s) => s.sample);
  const sid = useWorkbenchStore((s) => s.simulationId);
  const report = new URLSearchParams(search).get('report');
  if (pathname === '/master-data' && !account.maintain && !sample)
    return <Navigate replace to="/data-preparation" />;
  if (!['/order-verification', '/simulation-results'].includes(pathname)) return <Outlet />;
  if (sample && report) return <Navigate replace to="/data-preparation" />;
  if (report) return <Outlet />;
  if (!account.id || sample) {
    if (pathname === '/simulation-results' && !sid)
      return <Navigate replace to="/data-preparation" />;
    if (sample && sid && pathname === '/order-verification')
      return <Navigate replace to="/simulation-results" />;
    return <Outlet />;
  }
  if (!selection.batch) return <Navigate replace to="/data-preparation" />;
  return <PersonalTask key={pathname + search} />;
}

function PersonalTask() {
  const { pathname, search } = useLocation();
  const [task, setTask] = useState<Task>();
  const [error, setError] = useState('');
  const [attempt, retry] = useState(0);
  const [readOnly, lock] = useState(false);
  const { showToast } = useToast();
  const batch = selection.batch;
  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    const params = new URLSearchParams(search);
    const requested = params.get('task');
    function lost() {
      lock(true);
    }
    async function load() {
      setError('');
      if (requested && requested !== batch && /^[a-f0-9]{32}$/.test(requested)) {
        selectBatch(requested, params.get('result') || undefined);
        return;
      }
      const t = await currentTask(params.get('result'));
      if (!active) return;
      if (!['confirmed', 'expired', 'abandoned'].includes(t.status)) {
        const ok = await editLease(batch, 'claim');
        if (!active) return;
        lock(!ok);
        if (ok)
          timer = window.setInterval(() => {
            void editLease(batch, 'renew')
              .then(async (held) => {
                if (!active || held) return;
                const latest = await currentTask(t.job_id);
                if (active && latest.status !== 'confirmed') lost();
              })
              .catch(() => {
                if (active) lost();
              });
          }, 20000);
      }
      const newKey = 'alds:clinical:batch.' + account.id + '.new';
      if (sessionStorage.getItem(newKey) === batch) {
        showToast('已新建任务 ' + t.number, 'success');
        sessionStorage.removeItem(newKey);
      }
      if (t.job_id && ['pending', 'confirmed'].includes(t.status))
        useWorkbenchStore.getState().setSimulation(t.job_id, t.suppliers, t.origin);
      setTask(t);
    }
    window.addEventListener('alds:lost-editor', lost);
    void load().catch((e) => {
      if (!active) return;
      if (e instanceof ApiError && e.code === 'BATCH_NOT_FOUND') {
        sessionStorage.removeItem('alds:clinical:batch.' + account.id);
        window.location.replace(import.meta.env.BASE_URL);
      } else setError(String(e));
    });
    return () => {
      active = false;
      clearInterval(timer);
      window.removeEventListener('alds:lost-editor', lost);
    };
  }, [attempt, batch, search, showToast]);
  if (error)
    return <ErrorState message={'任务状态待核实。' + error} onRetry={() => retry((n) => n + 1)} />;
  if (!task) return <LoadingState label="正在核实任务状态…" />;
  if (task.status === 'expired' || task.status === 'abandoned')
    return <Navigate replace to={'/history?q=' + encodeURIComponent(task.number)} />;
  const result = ['pending', 'confirmed'].includes(task.status);
  if (result && pathname !== '/simulation-results')
    return <Navigate replace to={'/simulation-results' + search} />;
  if (!result && pathname !== '/order-verification')
    return <Navigate replace to={'/order-verification' + search} />;
  return (
    <>
      {readOnly && (
        <div className="editor-locked" role="alert">
          编辑权在其他页面或已到期。当前页面只读，接管后将重新读取已保存的内容。
          <button
            className="portal-btn"
            onClick={async () => {
              if (!(await ask('接管编辑会重新载入本任务。请先复制本页需要保留的未保存输入。')))
                return;
              try {
                if (await editLease(batch, 'takeover')) window.location.reload();
                else setError('任务已锁定');
              } catch (e) {
                showToast(String(e), 'error');
              }
            }}
          >
            接管编辑
          </button>
        </div>
      )}
      <div className="task-view" inert={readOnly}>
        <Outlet />
      </div>
    </>
  );
}
