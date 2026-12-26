import { useEffect, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ask } from '@/shared/components/decision';
import { ReportMenu } from '@/shared/components/ReportMenu';
import { Dropdown } from 'antd';
import { DownOutlined } from '@ant-design/icons';
import { LoadingState, ErrorState } from '@/shared/components/AsyncState';
import { account, API_PREFIX, request, selectBatch } from '@/services/httpClient';
import { money } from '@/modules/simulation-results/selectors';
import { jobsUrl } from '@/services/calculations';
import { editLease, running, statusLabel, taskUrl, useTasks, type Task } from '@/services/tasks';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { useToast } from '@/shared/hooks/useToast';
import './tasks.css';

const format = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
});
const date = (s: string | number) => format.format(new Date(s));
const day = (s: string) => new Date(s).toLocaleDateString('sv-SE');
const nextStep = (t: Task) =>
  t.status === 'pending' ? '继续调整' : running(t.status) ? '查看进度' : '继续核对';

function Health() {
  const { data: h } = useQuery({
    queryKey: ['governance', account.id],
    queryFn: () =>
      request<{
        warning: boolean;
        critical: boolean;
        free_mib: number;
        admin: boolean;
        last_backup: number | null;
        replicated: boolean;
      }>(API_PREFIX + '/governance'),
    refetchInterval: 60000,
  });
  return (
    <>
      {h?.warning && (
        <p role="alert">
          剩余 {h.free_mib} MiB ·{' '}
          {h.critical ? '已暂停新增数据、测算及归档' : '磁盘空间偏低，请联系管理员'}
        </p>
      )}
      {h?.admin && (
        <small>
          最近备份 · {h.last_backup ? date(h.last_backup * 1000) : '尚无成功记录'}
          {(!h.last_backup || Date.now() / 1000 - h.last_backup > 36 * 3600) && ' · 请检查备份服务'}
          {h.replicated ? ' · 已复制' : ' · 无独立副本记录'}
        </small>
      )}
    </>
  );
}

function RecordRow({
  t,
  refresh,
  compact = false,
}: {
  t: Task;
  refresh: () => Promise<unknown>;
  compact?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const { showToast } = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const job = t.job_id;
  const confirmed = t.status === 'confirmed';
  async function act(action: 'cancel' | 'resume' | 'abandon' | 'restore' | 'purge') {
    const warning = {
      cancel: '取消测算后保留订单，可在核对后重试。',
      abandon: '放弃任务后将从进行中移除，保留期内可以恢复。',
      purge: '永久删除任务及订单，删除后无法恢复。',
      restore: '',
      resume: '',
    }[action];
    if (warning && !(await ask(t.number + ' · ' + warning + '确定继续？'))) return;
    setBusy(true);
    try {
      if (!['restore', 'purge'].includes(action) && !(await editLease(t.id, 'claim')))
        throw new Error('其他页面正在编辑此任务，请先打开任务核对。');
      const base = ['cancel', 'resume'].includes(action)
        ? jobsUrl + '/' + job
        : taskUrl + '/' + t.id;
      await request(base + '/' + action, { method: 'POST' });
      await refresh();
    } catch (e) {
      showToast(e instanceof Error ? e.message : '操作失败，请重试', 'error');
    } finally {
      setBusy(false);
    }
  }
  const scope =
    t.included_count != null && t.status !== 'expired' ? (
      <>
        纳入 {t.included_count} 票 · 暂缓 {t.deferred_count ?? 0} 票
      </>
    ) : null;
  const more = (['cancel', 'abandon', 'purge'] as const)
    .filter((action) => t.actions.includes(action))
    .map((action) => ({
      key: action,
      danger: action !== 'cancel',
      label: { cancel: '取消测算', abandon: '放弃任务', purge: '永久删除' }[action],
      onClick: () => void act(action),
    }));
  return (
    <article className="task-row" aria-label={t.number}>
      <div className="task-file">
        <strong>{t.number}</strong>
        {compact && (
          <small>
            {date(t.created)} · {t.origin}仓
          </small>
        )}
        <div title={t.filename}>
          {t.filename}
          {!compact && ' · ' + t.origin + '仓'}
        </div>
        {compact && scope && <small>{scope}</small>}
      </div>
      {!compact && (
        <>
          <time dateTime={t.created}>{date(t.created)}</time>
          <div className="task-range">{scope ?? '—'}</div>
        </>
      )}
      <div className="task-status">
        <b className={'task-state ' + t.status}>{statusLabel[t.status]}</b>
        {t.confirmed_at && (
          <span className="task-total">
            {' '}
            {t.shipped} 票 · {money(t.amount)}
          </span>
        )}
        {t.reminder && <span> · 长期未操作</span>}
        {t.purge_at && <small>{date(t.purge_at * 1000)} 后清理</small>}
        {t.confirmed_at && <small>{date(t.confirmed_at)} 确认</small>}
        {t.expires_at && confirmed && <small>报表保留至 {date(t.expires_at * 1000)}</small>}
        {!compact && t.message && <small>{t.message}</small>}
        {!compact && !t.message && t.status === 'pending' && (
          <small>可调整承运商、箱型和发运范围</small>
        )}
      </div>
      <div className="task-actions">
        {confirmed && job && (
          <>
            <button
              onClick={() => {
                sessionStorage.setItem('alds:history:scroll.' + account.id, String(window.scrollY));
                const params = new URLSearchParams({
                  report: job,
                  from: 'history',
                  returnTo: location.pathname + location.search,
                });
                navigate('/simulation-results?' + params);
              }}
            >
              查看结果
            </button>
            <ReportMenu id={job} files={t.files} />
          </>
        )}
        {!['confirmed', 'expired', 'abandoned', 'interrupted'].includes(t.status) && (
          <button
            disabled={busy}
            onClick={() =>
              selectBatch(t.id, t.status === 'pending' ? (job ?? undefined) : undefined)
            }
          >
            {nextStep(t)}
          </button>
        )}
        {t.status === 'interrupted' && (
          <button disabled={busy} onClick={() => void act('resume')}>
            按原输入恢复
          </button>
        )}
        {!compact && t.actions.includes('restore') && (
          <button disabled={busy} onClick={() => void act('restore')}>
            恢复任务
          </button>
        )}
        {!compact && more.length > 0 && (
          <Dropdown autoFocus trigger={['click']} menu={{ items: more }} disabled={busy}>
            <button className="more-tasks" disabled={busy} aria-haspopup="menu">
              更多 <DownOutlined aria-hidden />
            </button>
          </Dropdown>
        )}
      </div>
    </article>
  );
}

export function ActiveTasks() {
  const { data, isError, refetch } = useTasks();
  const open = data?.filter((t) => !['confirmed', 'abandoned', 'expired'].includes(t.status)) ?? [];
  return (
    <section className="dispatch-panel task-strip" aria-label="进行中的任务">
      <div className="dispatch-row">
        <h2>进行中的任务{open.length ? '（' + open.length + '）' : ''}</h2>
        <Link to="/history">全部历史 →</Link>
      </div>
      {isError ? (
        <button onClick={() => void refetch()}>读取失败，点击重试</button>
      ) : !data ? (
        '正在读取任务…'
      ) : !open.length ? (
        <small>暂无进行中的任务</small>
      ) : (
        <div className="task-scroll">
          {open.map((t) => (
            <RecordRow key={t.job_id || t.id} t={t} refresh={refetch} compact />
          ))}
        </div>
      )}
    </section>
  );
}

export function HistoryPage() {
  const sample = useWorkbenchStore((s) => s.sample);
  return account.id && !sample ? <Records /> : <Navigate replace to="/data-preparation" />;
}

function Records() {
  const { data, refetch, isError } = useTasks();
  const [p, set] = useSearchParams();
  const get = (key: string) => p.get(key) || '';
  const filter = (key: string, value: string) => {
    const next = new URLSearchParams(p);
    if (key !== 'page') next.delete('page');
    if (value) next.set(key, value);
    else next.delete(key);
    set(next, { replace: true });
  };
  const q = get('q').trim().toLowerCase();
  const matches = (data || []).filter(
    (t) =>
      (!get('date') || day(t.created) === get('date')) &&
      (!get('status') || t.status === get('status')) &&
      [t.filename, t.number, t.origin + '仓'].some((value) => value.toLowerCase().includes(q)),
  );
  const pages = Math.max(1, Math.ceil(matches.length / 20));
  const page = Math.min(pages, Math.max(1, Number.parseInt(get('page')) || 1));
  useEffect(() => {
    if (!data) return;
    const key = 'alds:history:scroll.' + account.id;
    const y = sessionStorage.getItem(key);
    if (y) {
      window.scrollTo(0, Number(y));
      sessionStorage.removeItem(key);
    }
  }, [data]);
  return (
    <section className="calculation-history">
      <div className="dispatch-row">
        <h1>历史记录</h1>
        <Link to="/data-preparation">返回工作台</Link>
      </div>
      <Health />
      <div className="record-list">
        <div className="task-filters">
          <input
            type="search"
            value={get('q')}
            onChange={(e) => filter('q', e.target.value)}
            aria-label="搜索任务"
            placeholder="任务编号、文件名或始发仓"
          />
          <select
            aria-label="任务状态"
            value={get('status')}
            onChange={(e) => filter('status', e.target.value)}
          >
            <option value="">全部状态</option>
            {Object.entries(statusLabel).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
          <input
            aria-label="上传日期"
            type="date"
            value={get('date')}
            onChange={(e) => filter('date', e.target.value)}
          />
          <button className="plain" onClick={() => set({})}>
            清除筛选
          </button>
          <span>共 {matches.length} 项</span>
        </div>
        {isError ? (
          <ErrorState message="暂时无法查询任务" onRetry={() => void refetch()} />
        ) : !data ? (
          <LoadingState label="正在读取任务…" />
        ) : matches.length ? (
          <>
            <div className="task-columns" aria-hidden="true">
              <span>任务编号 / 文件名</span>
              <span>创建时间</span>
              <span>测算范围</span>
              <span>状态与发运结果</span>
              <span>操作</span>
            </div>
            {matches.slice((page - 1) * 20, page * 20).map((t) => (
              <RecordRow key={t.job_id || t.id} t={t} refresh={refetch} />
            ))}
          </>
        ) : (
          <p>
            {data.length
              ? '暂无匹配的任务，请调整或清除筛选条件。'
              : '暂无任务，返回工作台导入一份订单即可开始。'}
          </p>
        )}
      </div>
      {pages > 1 && (
        <div className="task-actions">
          <button disabled={page === 1} onClick={() => filter('page', String(page - 1))}>
            上一页
          </button>
          第 {page} / {pages} 页
          <button disabled={page === pages} onClick={() => filter('page', String(page + 1))}>
            下一页
          </button>
        </div>
      )}
    </section>
  );
}
