import { useEffect, useState } from 'react';
import { Modal } from 'antd';
import './calculation-progress.css';

const steps = ['校验订单', '提交任务', '装箱与比价', '打开结果'];

export function CalculationProgress({
  phase,
  stage,
  count,
}: {
  phase: string;
  stage: number;
  count: number;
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
  return (
    <Modal
      open
      centered
      width={446}
      title="正在执行测算"
      footer={null}
      closable={false}
      keyboard={false}
      mask={{ closable: false }}
      className="calculation-progress"
    >
      <div className="calculation-status">
        <strong role="status">{phase}</strong>
        <time>已用 {seconds} 秒</time>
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
            {name}
          </span>
        ))}
      </div>
      <p>共 {count} 票，完成后自动打开结果。请勿重复提交。</p>
    </Modal>
  );
}
