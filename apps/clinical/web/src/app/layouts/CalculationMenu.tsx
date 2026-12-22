import { useEffect, useState } from 'react';
import { Popover, Button } from 'antd';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { API_PREFIX, account, request, selection, selectBatch } from '@/services/httpClient';
import { type Job, jobsKey, jobsUrl } from '@/services/calculations';
import { getSimulation } from '@/services/api';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { useToast } from '@/shared/hooks/useToast';

const active = (job: Job) => ['running', 'queued', 'cancelling'].includes(job.status);
function label(job: Job) {
  if (job.status === 'queued') return '排队第 ' + job.position + ' 位';
  if (job.status === 'running')
    return job.started && Date.now() / 1000 - job.started >= 120
      ? '已执行超过 2 分钟，可稍后查看'
      : '正在测算';
  return (
    (
      {
        succeeded: '已完成',
        ended: '已结束',
        expired: '报表已过期',
        cancelled: '已取消',
        cancelling: '取消中',
        failed: '失败',
        interrupted: '已中断',
        timeout: '超时',
      } as Record<string, string>
    )[job.status] ?? job.status
  );
}

export function CalculationMenu() {
  const [open, setOpen] = useState(false);
  const { showToast } = useToast();
  const navigate = useNavigate();
  const {
    data = [],
    refetch,
    isError,
  } = useQuery({
    queryKey: jobsKey,
    queryFn: () => request<Job[]>(jobsUrl),
    refetchInterval: 3000,
    retry: false,
  });
  const [offset, setOffset] = useState<number | null>(null);
  const history = useQuery({
    queryKey: [...jobsKey, 'ended', account.id, offset],
    queryFn: () => request<Job[]>(jobsUrl + '?ended=true&offset=' + offset),
    enabled: open && offset !== null,
  });
  const pageSize = 20;
  const visible = offset === null ? data : (history.data ?? []).slice(0, pageSize);
  const cache = useQueryClient();
  const governance = API_PREFIX + '/governance';
  const { data: health } = useQuery({
    queryKey: ['governance', account.id],
    queryFn: () =>
      request<{
        warning: boolean;
        critical: boolean;
        free_mib: number;
        reminders: number;
        oldest: { id: string; number: string }[];
        admin: boolean;
        last_backup: number | null;
        replicated: boolean;
      }>(governance),
    refetchInterval: 60000,
  });
  const overdue =
    health?.admin && (!health.last_backup || Date.now() / 1000 - health.last_backup > 36 * 3600);
  const running = data.filter(active);
  useEffect(() => {
    for (const job of data) {
      const key = 'alds:clinical:watch.' + account.id + '.' + job.id;
      if (active(job)) sessionStorage.setItem(key, '1');
      else if (sessionStorage.getItem(key)) {
        sessionStorage.removeItem(key);
        showToast(
          job.number + ' · ' + label(job) + (job.message ? ' · ' + job.message : ''),
          job.status === 'succeeded' ? 'success' : 'info',
        );
      }
    }
  }, [data, showToast]);

  async function act(job: Job, action: 'open' | 'cancel' | 'resume' | 'end' | 'reopen' | 'purge') {
    try {
      if (action === 'open') {
        if (job.batch !== selection.batch) {
          selectBatch(job.batch, job.id);
          return;
        }
        const result = await getSimulation(job.id);
        useWorkbenchStore
          .getState()
          .setSimulation(
            job.id,
            result.parameters.suppliers,
            result.parameters.default_origin_city,
          );
        setOpen(false);
        navigate('/simulation-results');
      } else {
        if (action === 'purge' && !window.confirm('永久清除此记录及其方案，无法撤销。继续？'))
          return;
        const discard = action === 'end' && job.stale && job.draft_count > 0;
        if (action === 'end') {
          const warning = discard
            ? '输入已更新，将永久放弃 ' + job.draft_count + ' 票未保存的调整，保留已保存版本。'
            : '';
          if (!window.confirm(warning + '结束后将按保留期自动清除，清除前可重新打开。继续？'))
            return;
        }
        const lifecycle = ['end', 'reopen', 'purge'].includes(action);
        await request(
          (lifecycle ? governance + '/plans' : jobsUrl) +
            '/' +
            job.id +
            '/' +
            action +
            (discard ? '?discard_stale_drafts=true' : ''),
          {
            method: 'POST',
          },
        );
        if (lifecycle) {
          if (action === 'end' && useWorkbenchStore.getState().simulationId === job.id)
            useWorkbenchStore.setState({ simulationId: null, shipmentDraft: undefined });
          if (offset !== null && visible.length === 1) setOffset(Math.max(0, offset - pageSize));
          void cache.invalidateQueries({ queryKey: [...jobsKey, 'ended'] });
          void cache.invalidateQueries({ queryKey: ['saved-plans'] });
          void cache.invalidateQueries({ queryKey: ['governance'] });
        }
        await refetch();
        if (action === 'reopen' && offset !== null) await act(job, 'open');
      }
    } catch (error) {
      showToast(error instanceof Error ? error.message : '操作失败', 'error');
    }
  }
  return (
    <Popover
      trigger="click"
      placement="bottomRight"
      open={open}
      onOpenChange={setOpen}
      title="我的测算"
      content={
        <div style={{ maxHeight: '55vh', overflow: 'auto', width: 'min(390px,78vw)' }}>
          {health?.warning && (
            <div role="alert" style={{ color: '#b42318' }}>
              剩余 {health.free_mib} MiB ·{' '}
              {health.critical ? '已暂停新增数据、测算及归档' : '磁盘空间偏低，请联系管理员'}
            </div>
          )}
          {health?.admin && (
            <div style={{ color: overdue ? '#b42318' : '#64748b' }}>
              最近备份 ·{' '}
              {health.last_backup
                ? new Date(health.last_backup * 1000).toLocaleString()
                : '尚无成功记录'}
              {overdue ? ' · 请检查备份服务' : ''}
              {health.replicated ? ' · 已复制' : ' · 无独立副本记录'}
            </div>
          )}
          {!!health?.reminders && (
            <div>
              有 {health.reminders} 个方案长期未操作，请核对是否结束。
              {health.oldest.map((plan) => (
                <div key={plan.id}>
                  {plan.number}
                  {(['open', 'end'] as const).map((action) => (
                    <Button
                      key={action}
                      size="small"
                      type="link"
                      onClick={() =>
                        void request<Job>(jobsUrl + '/' + plan.id)
                          .then((job) => act(job, action))
                          .catch(() => showToast('请刷新后重试', 'error'))
                      }
                    >
                      {action === 'open' ? '查看结果' : '结束方案'}
                    </Button>
                  ))}
                </div>
              ))}
            </div>
          )}
          <div>
            <Button size="small" onClick={() => setOffset(offset === null ? 0 : null)}>
              {offset === null ? '查看已结束方案' : '返回最近测算'}
            </Button>
            {offset !== null && (
              <>
                <Button
                  type="link"
                  size="small"
                  disabled={!offset}
                  onClick={() => setOffset(offset - pageSize)}
                >
                  上一页
                </Button>
                第 {offset / pageSize + 1} 页
                <Button
                  type="link"
                  size="small"
                  disabled={(history.data?.length ?? 0) <= pageSize}
                  onClick={() => setOffset(offset + pageSize)}
                >
                  下一页
                </Button>
              </>
            )}
          </div>
          {(offset === null ? isError : history.isError)
            ? '暂时无法查询'
            : offset !== null && history.isPending
              ? '加载中'
              : !visible.length
                ? '暂无测算记录'
                : null}
          {visible.map((job) => (
            <div key={job.id} style={{ padding: '10px 0', borderTop: '1px solid #e2e8f0' }}>
              <strong>
                {job.number} · 第 {job.revision} 版
              </strong>
              <div style={{ color: '#64748b' }}>
                {new Date(job.created * 1000).toLocaleString()} ·{' '}
                {job.plan_number || job.id.slice(0, 8)}
              </div>
              {label(job)}
              {job.stale ? ' · 输入已更新' : ''}
              {job.message && <div>{job.message}</div>}
              {job.status === 'succeeded' && (
                <Button type="link" size="small" onClick={() => void act(job, 'open')}>
                  查看结果
                </Button>
              )}
              {job.status === 'succeeded' && !job.confirmed && (
                <Button type="link" size="small" onClick={() => void act(job, 'end')}>
                  结束方案
                </Button>
              )}
              {job.status === 'ended' && (
                <Button type="link" size="small" onClick={() => void act(job, 'reopen')}>
                  重新打开
                </Button>
              )}
              {['ended', 'cancelled', 'failed', 'timeout'].includes(job.status) && (
                <Button danger type="link" size="small" onClick={() => void act(job, 'purge')}>
                  永久清除
                </Button>
              )}
              {job.status === 'interrupted' && (
                <Button type="link" size="small" onClick={() => void act(job, 'resume')}>
                  按原输入恢复
                </Button>
              )}
              {active(job) && job.status !== 'cancelling' && (
                <Button type="link" size="small" onClick={() => void act(job, 'cancel')}>
                  取消测算
                </Button>
              )}
            </div>
          ))}
        </div>
      }
    >
      <Button type="text">
        {health?.warning ? (
          <strong style={{ color: '#b42318' }}>磁盘不足 · </strong>
        ) : overdue ? (
          '备份待检查 · '
        ) : health?.reminders ? (
          '方案待核对 · '
        ) : null}
        {running.length
          ? label(running[0]) + (running.length > 1 ? ' · ' + running.length + ' 项' : '')
          : '我的测算'}
      </Button>
    </Popover>
  );
}
