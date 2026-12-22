import { useEffect, useState } from 'react';
import { Popover, Button } from 'antd';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { account, request, selection, selectBatch } from '@/services/httpClient';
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

  async function act(job: Job, action: 'open' | 'cancel' | 'resume') {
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
        await request<Job>(jobsUrl + '/' + job.id + '/' + action, { method: 'POST' });
        await refetch();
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
          {isError ? '暂时无法查询，正在重试' : !data.length ? '暂无测算记录' : null}
          {data.map((job) => (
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
        {running.length
          ? label(running[0]) + (running.length > 1 ? ' · ' + running.length + ' 项' : '')
          : '我的测算'}
      </Button>
    </Popover>
  );
}
