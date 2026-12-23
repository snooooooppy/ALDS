import { useEffect, useState } from 'react';
import { Modal } from 'antd';
import './calculation-progress.css';

const steps = ['校验订单', '提交任务', '装箱与比价', '打开结果'];

// Independent speeds keep the decorative streams out of sync with job polling.
const streams = Array.from({ length: 28 }, (_, i) => ({
  duration: 1800 + ((i * 719) % 2400),
  delay: -((i * 1379) % 4200),
  text: Array.from(
    { length: 10 },
    (_, j) => '01Σア7タX3キ9サ2Δ6ナ5'[(i * 7 + j * j + 3 * j + i * j) % 16],
  ).join(''),
}));

export function CalculationProgress({
  phase,
  stage,
  count,
  supplierCount,
  rowCount,
}: {
  phase: string;
  stage: number;
  count: number;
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
      width={496}
      title="正在执行测算"
      footer={null}
      closable={false}
      keyboard={false}
      mask={{ closable: false }}
      className="calculation-progress"
    >
      <div className="calculation-live">
        {packing && (
          <div className="calculation-rain" aria-hidden="true">
            {streams.map(({ duration, delay, text }, i) => (
              <i
                key={i}
                style={{ animationDuration: duration + 'ms', animationDelay: delay + 'ms' }}
              >
                {text}
              </i>
            ))}
          </div>
        )}
        <div className="calculation-status">
          <strong>{steps[stage]}</strong>
          <time>已用 {seconds} 秒</time>
        </div>
        <div role="status">
          <span key={phase}>{phase}</span>
        </div>
      </div>
      <dl className="calculation-stats">
        <div>
          <dt>订单</dt>
          <dd>{count} 票</dd>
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
      <p>测算完成后自动打开结果。请勿重复提交。</p>
    </Modal>
  );
}
