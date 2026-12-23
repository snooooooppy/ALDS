import { useEffect, useState } from 'react';
import { Modal } from 'antd';
import './calculation-progress.css';

const steps = ['校验订单', '提交任务', '装箱与比价', '打开结果'];

// Project a 2 x 2 x 2 stack in back-to-front order. The model illustrates
// placement only. The status and stage below come from the actual task.
function PackingStack({ active }: { active: boolean }) {
  return (
    <svg
      aria-hidden="true"
      className="packing-stack"
      data-active={active}
      viewBox="0 0 128 116"
      fill="none"
      strokeLinejoin="round"
    >
      <path d="M8 76 64 48 120 76 64 104Z" fill="#d4e6f5" stroke="#7ba7c8" />
      <path d="M8 76V38L64 10 120 38V76M64 10V48" stroke="#729abd" strokeDasharray="3 3" />
      {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => {
        const x = i % 2,
          y = Math.floor(i / 2) % 2,
          z = Math.floor(i / 4);
        return (
          <g key={i} transform={`translate(${64 + (x - y) * 27} ${31 + (x + y) * 13.5 - z * 19})`}>
            <g
              className="packing-parcel"
              style={{
                animationTimingFunction: `linear(0 0%, 0 ${i * 9}%, .8 ${i * 9 + 6}%, 1 ${i * 9 + 9}%, 1 100%)`,
              }}
            >
              <path d="M-26 13 0 26V44L-26 31Z" fill="#287bb6" />
              <path d="M26 13 0 26V44L26 31Z" fill="#15568d" />
              <path d="M0 0 26 13 0 26-26 13Z" fill="#79c3f1" />
              <path d="M-15 7 11 20V25L16 22.5V17.5L-10 4.5Z" fill="#d6f1ff" />
              <path d="M-22 20 -12 25V30L-22 25Z" fill="#ecf8ff" />
            </g>
          </g>
        );
      })}
      <path
        d="M8 38 64 66 120 38V76L64 104 8 76Z"
        fill="#c5e9ff"
        fillOpacity=".16"
        stroke="#6596ba"
      />
      <path d="M64 66V104" stroke="#9ac4e2" />
    </svg>
  );
}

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
        <PackingStack active={packing} />
        <div>
          <div className="calculation-status">
            <strong>{steps[stage]}</strong>
            <time>已用 {seconds} 秒</time>
          </div>
          <div role="status">
            <span key={phase}>{phase}</span>
          </div>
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
