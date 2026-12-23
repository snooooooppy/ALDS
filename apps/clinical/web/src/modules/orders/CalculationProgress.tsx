import { PackingLog } from './PackingLog';
import { useEffect, useState } from 'react';
import { Modal } from 'antd';
import { PackingBlueprint } from './PackingBlueprint';
import './calculation-progress.css';

const steps = ['校验订单', '提交任务', '装箱与比价', '打开结果'];

export function CalculationProgress({
  phase,
  stage,
  ticketCount,
  plans,
  supplierCount,
  rowCount,
}: {
  phase: string;
  stage: number;
  ticketCount: number;
  plans: string[];
  supplierCount: number;
  rowCount: number;
}) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const start = Date.now();
    const timer = window.setInterval(
      () => setSeconds(Math.floor((Date.now() - start) / 1000)),
      1000,
    );
    return () => window.clearInterval(timer);
  }, []);
  const packing = stage === 2 && !/重新连接|取消/.test(phase);
  return (
    <Modal
      open
      centered
      width={886}
      title={<span className="calculation-label">正在执行测算</span>}
      footer={null}
      closable={false}
      keyboard={false}
      mask={{ closable: false }}
      className="calculation-progress"
    >
      <div className="calculation-heading">
        <span>ALDS · SPATIAL SOLVER</span>
        <time>已用 {seconds} 秒</time>
      </div>
      <div className="calculation-live">
        <PackingBlueprint active={packing} />
        <div className="calculation-details">
          <h2>
            {packing ? '智能装箱计算中' : /取消|重新连接|排队中/.test(phase) ? phase : steps[stage]}
          </h2>
          <p>逐票演算三维堆叠方案，校验温区与箱型约束，比较各承运商的整票运费。</p>
          <dl className="calculation-stats">
            <div>
              <dt>批次订单</dt>
              <dd>{ticketCount} 票</dd>
            </div>
            <div>
              <dt>商品行</dt>
              <dd>{rowCount} 条</dd>
            </div>
            <div>
              <dt>参选供应商</dt>
              <dd>{supplierCount} 家</dd>
            </div>
          </dl>
          <div className="calculation-log" role="status">
            <span key={phase}>{phase}</span>
          </div>
          {plans.length > 0 && <PackingLog active={packing} plans={plans} />}
        </div>
      </div>
      <div
        className="calculation-track"
        role="progressbar"
        aria-label="测算阶段"
        aria-valuemin={1}
        aria-valuemax={steps.length}
        aria-valuenow={stage + 1}
        aria-valuetext={phase}
      >
        {steps.map((name, index) => (
          <span key={name} className={index < stage ? 'done' : index === stage ? 'current' : ''}>
            <span>{name}</span>
          </span>
        ))}
      </div>
    </Modal>
  );
}
