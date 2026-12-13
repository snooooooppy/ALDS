import { PendingOrders } from '@/modules/simulation-results/PendingOrders';
import { strategies } from '@/modules/simulation-results/strategies';
import { useCallback, useEffect, useState } from 'react';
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

  const load = useCallback(async () => {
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
  }, [simulationId]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!simulationId) {
    return (
      <section>
        <header className="top">
          <div>
            <h1>校验与导出</h1>
            <p>尚无模拟方案。</p>
          </div>
        </header>
        <EmptyState title="尚无模拟方案" description="请先运行模拟并完成校验。" />
        <div className="page__actions">
          <button
            type="button"
            className="btn primary"
            onClick={() => navigate('/simulation-settings')}
          >
            去参数设置
          </button>
        </div>
      </section>
    );
  }

  if (error) {
    return (
      <section>
        <header className="top">
          <div>
            <h1>校验与导出</h1>
          </div>
        </header>
        <ErrorState message={error} onRetry={() => void load()} />
      </section>
    );
  }

  if (!simulation || !validation) {
    return (
      <section>
        <header className="top">
          <div>
            <h1>校验与导出</h1>
          </div>
        </header>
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
    <section>
      <header className="top">
        <div>
          <h1>校验与导出</h1>
          <p>只保留方案校验与两类导出。</p>
        </div>
        <div className="right">
          <span className="pill">模拟 {simulation.simulation_id.slice(0, 8)}</span>
          <span className="pill" title={strategies[simulation.parameters.strategy].hint}>
            {strategies[simulation.parameters.strategy].name}
          </span>
          {simulation.parameters.mode === 'enforce_3d' ? (
            <span className="pill blue">三维强校验</span>
          ) : (
            <span className="pill">未启用三维强校验</span>
          )}
          {simulation.committed ? (
            <span className="pill blue">已提交</span>
          ) : (
            <span className="pill">未提交</span>
          )}
          {simulation.expired ? <span className="pill">结果已过期</span> : null}
          <button type="button" className="btn sm" onClick={() => navigate('/simulation-results')}>
            返回结果页
          </button>
        </div>
      </header>
      <PendingOrders simulation={simulation} />

      <div className="kpis">
        <div className="kpi">
          <div className="lb">最优</div>
          <div className="vl">{cost.comparable ? cost.best : '无可比方案'}</div>
        </div>
        <div className="kpi">
          <div className="lb">当前</div>
          <div className="vl">{cost.comparable ? cost.current : '无可比方案'}</div>
        </div>
        <div className="kpi">
          <div className="lb">最差</div>
          <div className="vl">{cost.comparable ? cost.worst : '无可比方案'}</div>
        </div>
        <div className="kpi">
          <div className="lb">覆盖</div>
          <div className="vl">
            {cost.covered}/{cost.total}
          </div>
        </div>
        <div className="kpi">
          <div className="lb">无方案 / 红级</div>
          <div className="vl">
            {cost.no_plan} / {cost.blocked}
          </div>
        </div>
      </div>

      <div className="card">
        <h2>
          <span className="bar" />
          校验结果
        </h2>
        <p className="hint">
          检查方案完整性、人工指定计费与回归自检。人工指定票按页面上填写的箱型/箱数/单价计费，回写只影响本票本次会话。
        </p>
        {validation.valid ? (
          <div className="notice notice--ok">校验通过，可以提交方案并导出。</div>
        ) : (
          <ul className="blocker-list">
            {validation.blockers.map((blocker, index) => (
              <li key={`${blocker.code}-${index}`} className="blocker">
                <span className="tag bad">{blocker.code}</span>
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
              className="btn sm"
              onClick={() => navigate('/simulation-settings')}
            >
              去参数设置
            </button>
          </div>
        ) : null}
        <div className="row" style={{ marginTop: '12px' }}>
          <button
            type="button"
            className="btn primary"
            disabled={!canCommit || busy}
            onClick={() => void commit()}
          >
            {simulation.committed ? '已提交' : '提交方案'}
          </button>
          {simulation.committed_at ? (
            <span className="muted">提交时间：{simulation.committed_at}</span>
          ) : null}
        </div>
      </div>

      <div className="card">
        <h2>
          <span className="bar" />
          导出
        </h2>
        <p className="hint">
          模拟结果按异常、比价、成本最优、成本最差分工作表展示；预约单包含原订单推荐信息、供应商预约明细与箱型数量汇总，统一
          35 列两列表头。结果已过期时导出暂停。
        </p>
        {simulation.committed ? (
          <div className="row">
            <a className="btn primary" href={exportUrl(simulationId, 'simulation')} download>
              导出模拟结果
            </a>
            <a className="btn" href={exportUrl(simulationId, 'appointment')} download>
              导出预约单
            </a>
          </div>
        ) : (
          <p className="hint">提交方案后才能导出；保存任何单票修改都会要求重新提交。</p>
        )}
      </div>
    </section>
  );
}
