import { useCallback, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Button } from 'antd';
import { getSimulation, type SimulationResponse } from '@/services/api';
import {
  batchCalculation,
  changeCalculation,
  getCalculation,
  jobsKey,
  waitForCalculation,
  type Job,
} from '@/services/calculations';
import { ApiError } from '@/services/apiError';
import { account, selection } from '@/services/httpClient';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { useToast } from '@/shared/hooks/useToast';

export function calculationFailure(job: Job) {
  return (
    job.message ||
    (job.status === 'cancelled'
      ? '测算已取消，订单已保留'
      : job.status === 'timeout'
        ? '测算超时，请核对后重试'
        : '测算失败，请核对后重试')
  );
}

export function isRecoverable(job: Job) {
  return ['queued', 'running', 'cancelling', 'interrupted', 'succeeded'].includes(job.status);
}

export function useCalculation() {
  const [job, setJob] = useState<Job>();
  const [phase, setPhase] = useState('');
  const [unknown, setUnknown] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const navigate = useNavigate();
  const { showToast } = useToast();
  const client = useQueryClient();
  const action = useRef<AbortController | null>(null);
  const openResult = useCallback(
    (ready: SimulationResponse, batch?: string) => {
      client.setQueryData(['new-simulation', ready.simulation_id], ready);
      useWorkbenchStore
        .getState()
        .setSimulation(
          ready.simulation_id,
          ready.parameters.suppliers,
          ready.parameters.default_origin_city,
        );
      void navigate(
        '/simulation-results' +
          (batch
            ? '?task=' +
              encodeURIComponent(batch) +
              '&result=' +
              encodeURIComponent(ready.simulation_id)
            : ''),
        { replace: true },
      );
    },
    [client, navigate],
  );
  useEffect(() => {
    if (!job || pending || unknown || job.status === 'interrupted') return;
    const ctrl = new AbortController();
    const { signal } = ctrl;
    async function watch(active: Job) {
      try {
        const result = await waitForCalculation(
          active,
          active.included_count ?? 0,
          setPhase,
          signal,
        );
        if (signal.aborted || !result || result.batch !== selection.batch) return;
        void client.invalidateQueries({ queryKey: jobsKey });
        setConfirmCancel(false);
        if (result.status === 'interrupted') {
          setJob(result);
          return;
        }
        if (result.status !== 'succeeded') {
          setError(calculationFailure(result));
          setJob(undefined);
          return;
        }
        setPhase('正在打开测算结果…');
        const ready = await getSimulation(result.id);
        if (!signal.aborted && result.batch === selection.batch) openResult(ready, result.batch);
      } catch (e) {
        if (signal.aborted) return;
        setPhase(
          (e instanceof Error ? e.message : String(e)) + '。请重新连接原任务，无需再次提交。',
        );
        setUnknown(true);
      }
    }
    void watch(job);
    return () => ctrl.abort();
  }, [job, pending, unknown, client, openResult]);
  useEffect(() => () => action.current?.abort(), []);

  const observe = useCallback((latest: Job) => {
    setJob(latest);
    setUnknown(false);
    setConfirmCancel(false);
    setError('');
  }, []);
  async function change(actionName?: 'resume' | 'cancel') {
    if (action.current) return;
    const ctrl = new AbortController();
    action.current = ctrl;
    setPending(true);
    setConfirmCancel(false);
    try {
      let active: Job | undefined;
      if (actionName && job) {
        try {
          active = await changeCalculation(job.id, actionName);
        } catch (error) {
          // A simultaneous success wins over cancellation. Retrieve that exact job.
          if (!(error instanceof ApiError) || error.code !== 'JOB_FINISHED') throw error;
          active = await getCalculation(job.id, ctrl.signal);
        }
      } else {
        active = job
          ? await getCalculation(job.id, ctrl.signal)
          : await batchCalculation(selection.batch, ctrl.signal);
      }
      if (ctrl.signal.aborted) return;
      if (active) observe(active);
      else {
        setJob(undefined);
        setUnknown(false);
        setError('未查到已受理的测算，请重新核对订单。');
      }
    } catch (e) {
      if (ctrl.signal.aborted) return;
      setPhase(e instanceof Error ? e.message : String(e));
      setUnknown(true);
    } finally {
      action.current = null;
      setPending(false);
    }
  }
  function background() {
    if (job) sessionStorage.setItem('alds:clinical:watch.' + account.id + '.' + job.id, '1');
    void client.invalidateQueries({ queryKey: ['tasks'] });
    showToast('可在工作台的「进行中的任务」查看' + (job ? ' · ' + job.number : ''));
    void navigate('/data-preparation');
  }
  const cancelling = job?.status === 'cancelling' || phase.includes('正在取消');
  const interrupted = job?.status === 'interrupted';
  const opening = job?.status === 'succeeded' || phase === '正在打开测算结果…';
  const controls = unknown ? (
    <Button type="primary" loading={pending} onClick={() => void change()}>
      重新连接原任务
    </Button>
  ) : job && !opening ? (
    confirmCancel ? (
      <>
        <strong>确定取消测算并保留订单？</strong>
        <Button onClick={() => setConfirmCancel(false)}>继续等待</Button>
        <Button danger onClick={() => void change('cancel')}>
          确认取消
        </Button>
      </>
    ) : (
      <>
        <span className="calculation-hint">转入后台后，可在工作台的「进行中的任务」查看进度。</span>
        <Button
          type="text"
          danger
          onClick={() => setConfirmCancel(true)}
          disabled={pending || cancelling}
        >
          {cancelling ? '正在取消' : '取消测算'}
        </Button>
        <Button type={interrupted ? 'default' : 'primary'} onClick={background} disabled={pending}>
          转入后台
        </Button>
        {interrupted && (
          <Button type="primary" onClick={() => void change('resume')} disabled={pending}>
            按原输入恢复
          </Button>
        )}
      </>
    )
  ) : null;
  const display = unknown
    ? '状态待核实 · ' + phase
    : interrupted
      ? '执行中断，请恢复或取消原任务'
      : phase;
  return {
    job,
    observe,
    controls,
    phase: display,
    stage: opening
      ? 3
      : phase.includes('排队中') || (!phase && job?.status === 'queued') || unknown || interrupted
        ? 1
        : 2,
    active: !!job || unknown,
    error,
    setError,
    openResult,
    uncertain: () => {
      setPhase('提交响应未收到，请查询服务端状态');
      setUnknown(true);
    },
  };
}
