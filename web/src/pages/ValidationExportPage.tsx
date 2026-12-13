import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  commitSimulation,
  exportUrl,
  getSimulation,
  validateSimulation,
  type SimulationResponse,
  type ValidationResult,
} from '@/services/api';
import { useWorkbenchStore } from '@/stores/workbenchStore';
import { EmptyState, ErrorState, LoadingState } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';

export function ValidationExportPage() {
  const navigate = useNavigate();
  const store = useWorkbenchStore();
  const { showToast } = useToast();
  const [simulation, setSimulation] = useState<SimulationResponse | null>(null);
  const [validation, setValidation] = useState<ValidationResult | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const simulationId = store.simulationId;

  const load = async () => {
    if (!simulationId) {
      return;
    }
    try {
      const [simulationResponse, validationResponse] = await Promise.all([
        getSimulation(simulationId),
        validateSimulation(simulationId),
      ]);
      setSimulation(simulationResponse);
      setValidation(validationResponse);
      setError('');
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [simulationId]);

  if (!simulationId) {
    return (
      <section className="page">
        <EmptyState title="尚无模拟方案" description="请先运行模拟并完成校验。" />
        <div className="page__actions">
          <button type="button" className="button" onClick={() => navigate('/simulation-settings')}>
            去参数设置
          </button>
        </div>
      </section>
    );
  }

  if (error) {
    return (
      <section className="page">
        <ErrorState message={error} onRetry={() => void load()} />
      </section>
    );
  }

  if (!simulation || !validation) {
    return (
      <section className="page">
        <LoadingState />
      </section>
    );
  }

  const canCommit = validation.valid && !simulation.expired && !simulation.committed;
  const commit = async () => {
    setBusy(true);
    try {
      await commitSimulation(simulationId);
      showToast('方案已提交', 'success');
      await load();
    } catch (caught) {
      showToast(caught instanceof Error ? caught.message : String(caught), 'error');
    } finally {
      setBusy(false);
    }
  };

  const cost = simulation.cost_summary;

  return (
    <section className="page">
      <header className="page__header">
        <h1 className="page__title">校验与导出</h1>
        <p className="page__description">
          模拟编号 {simulation.simulation_id.slice(0, 8)} ·{' '}
          {simulation.committed ? '已提交' : '未提交'}
        </p>
      </header>

      <div className="cost-strip card">
        <span>
          最优 <strong>{cost.best}</strong>
        </span>
        <span>
          当前 <strong>{cost.current}</strong>
        </span>
        <span>
          最差 <strong>{cost.worst}</strong>
        </span>
        <span>
          覆盖 {cost.covered}/{cost.total} 票
        </span>
        <span>无方案 {cost.no_plan} 票</span>
        <span>红级 {cost.blocked} 票</span>
      </div>

      <div className="card page__body stack">
        <div className="section-card__head">
          <h2 className="section-title">校验结果</h2>
          <button type="button" className="button" onClick={() => navigate('/simulation-results')}>
            返回结果页
          </button>
        </div>
        {validation.valid ? (
          <div className="notice notice--ok">校验通过，可以提交方案并导出。</div>
        ) : (
          <ul className="blocker-list">
            {validation.blockers.map((blocker, index) => (
              <li key={`${blocker.code}-${index}`} className="blocker">
                <span className="tag tag--bad">{blocker.code}</span>
                {blocker.order_id ? <span className="mono">{blocker.order_id}</span> : null}
                <span>{blocker.message}</span>
              </li>
            ))}
          </ul>
        )}
        {simulation.expired ? (
          <div className="notice notice--warn">
            结果已过期，请返回参数设置重新模拟。
            <button
              type="button"
              className="button"
              onClick={() => navigate('/simulation-settings')}
            >
              去参数设置
            </button>
          </div>
        ) : null}
        <div className="form-row">
          <button
            type="button"
            className="button button--primary"
            disabled={!canCommit || busy}
            onClick={() => void commit()}
          >
            {simulation.committed ? '已提交' : '提交方案'}
          </button>
          {simulation.committed_at ? (
            <span className="page__hint">提交时间：{simulation.committed_at}</span>
          ) : null}
        </div>
      </div>

      <div className="card page__body stack">
        <h2 className="section-title">导出</h2>
        {simulation.committed ? (
          <div className="form-row">
            <a
              className="button button--primary"
              href={exportUrl(simulationId, 'simulation')}
              download
            >
              下载模拟结果
            </a>
            <a className="button" href={exportUrl(simulationId, 'appointment')} download>
              下载预约单
            </a>
          </div>
        ) : (
          <p className="page__hint">提交方案后才能导出；保存任何单票修改都会要求重新提交。</p>
        )}
      </div>
    </section>
  );
}
