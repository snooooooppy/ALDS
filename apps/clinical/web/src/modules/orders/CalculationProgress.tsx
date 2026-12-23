import { useEffect, useState } from 'react';
import { Modal } from 'antd';
import './calculation-progress.css';

const steps = ['校验订单', '提交任务', '装箱与比价', '打开结果'];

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
  const [detail, setDetail] = useState(false);
  useEffect(() => {
    setDetail(false);
    if (!packing || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const timer = window.setInterval(() => setDetail((v) => !v), 2600);
    return () => window.clearInterval(timer);
  }, [packing, phase]);
  const next =
    packing && detail
      ? count + ' 票订单 · ' + rowCount + ' 条商品行 · ' + supplierCount + ' 家参选供应商'
      : phase;
  const [line, setLine] = useState(next);
  useEffect(() => {
    if (line === next) return;
    const timer = window.setTimeout(() => setLine(next), packing ? 160 : 0);
    return () => window.clearTimeout(timer);
  }, [line, next, packing]);
  return (
    <Modal
      open
      centered
      width={482}
      title="正在执行测算"
      footer={null}
      closable={false}
      keyboard={false}
      mask={{ closable: false }}
      className="calculation-progress"
    >
      <div className="calculation-status">
        <strong>{steps[stage]}</strong>
        <time>已用 {seconds} 秒</time>
      </div>
      <div className="calculation-live" data-packing={packing}>
        <span aria-hidden className="activity">
          {[0, 1, 2, 3, 4].map((i) => (
            <i key={i} style={{ animationDelay: -(i * 170) + 'ms' }} />
          ))}
        </span>
        <span role="status">
          <span key={line} className={line === next ? 'enter' : 'leave'}>
            {line}
          </span>
        </span>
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
      <p>共 {count} 票，完成后自动打开结果。请勿重复提交。</p>
    </Modal>
  );
}
