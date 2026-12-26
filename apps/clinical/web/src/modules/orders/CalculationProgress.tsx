import { ClockCircleOutlined, CheckOutlined } from '@ant-design/icons';
import { useEffect, useState, type ReactNode } from 'react';
import { Modal } from 'antd';
import { PackingBlueprint } from './PackingBlueprint';
import { usePackingLog } from './usePackingLog';
import './calculation-progress.css';

export function CalculationProgress({
  phase,
  stage,
  ticketCount,
  plans,
  supplierCount,
  rowCount,
  controls,
  number,
  filename,
  included,
  deferred,
  created,
}: {
  controls?: ReactNode;
  number?: string;
  filename?: string;
  included?: number | null;
  deferred?: number | null;
  created?: number;
  phase: string;
  stage: number;
  ticketCount: number;
  plans: string[];
  supplierCount: number;
  rowCount: number;
}) {
  const [started] = useState(Date.now);
  const [now, tick] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => tick(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((now - (created ? created * 1000 : started)) / 1000));
  const paused = /重新连接|取消|状态待核实|执行中断/.test(phase);
  const packing = stage === 2 && !!phase && !paused;
  const log = usePackingLog(packing, plans);
  const queued = stage === 1 && phase.includes('排队中');
  const steps = ['校验订单', queued ? '等待测算' : '提交任务', '装箱与比价', '打开结果'];
  const title = phase.includes('汇总')
    ? '正在汇总结果'
    : /逐票比较|票比价|已完成比价/.test(phase)
      ? '正在逐票比价'
      : '智能装箱计算中';
  return (
    <Modal
      open
      centered
      width={790}
      title={<span className="calculation-label">正在执行测算</span>}
      footer={null}
      closable={false}
      keyboard={false}
      mask={{ closable: false }}
      className="calculation-progress"
    >
      <div className="calculation-heading">
        <h2 aria-live="polite">{packing ? title : phase || steps[stage]}</h2>
        <time>
          <ClockCircleOutlined aria-hidden /> 已用 {seconds} 秒
        </time>
      </div>
      {(number || filename) && (
        <p className="calculation-file">{[number, filename].filter(Boolean).join(' · ')}</p>
      )}
      {!paused && (
        <div
          className="calculation-track"
          role="progressbar"
          aria-label="测算阶段"
          aria-valuemin={1}
          aria-valuemax={steps.length}
          aria-valuenow={stage + 1}
          aria-valuetext={phase || steps[stage]}
        >
          {steps.map((name, index) => (
            <span key={name} className={index < stage ? 'done' : index === stage ? 'current' : ''}>
              <b>{index < stage ? <CheckOutlined aria-hidden /> : index + 1}</b>
              {name}
            </span>
          ))}
        </div>
      )}
      <div className="calculation-live">
        <div className="calculation-details">
          {(included != null || log?.plan) && (
            <p className="calculation-range">
              {included != null && (
                <span>
                  <b>本次纳入 {included} 票</b>，暂缓 {deferred ?? ticketCount - included} 票
                </span>
              )}
              {log?.plan && (
                <span className="calculation-plan" title={log.plan}>
                  {log.plan}
                </span>
              )}
            </p>
          )}
          <div className="calculation-status">
            <span
              role="status"
              className={queued || (packing && phase !== title) ? undefined : 'calculation-label'}
            >
              {queued ? '轮到本任务后，系统将逐票计算装箱方案并比较整票运费。' : phase}
            </span>
            {log && (
              <span className="packing-log" aria-live="off">
                {log.message}
              </span>
            )}
          </div>
          <dl className="calculation-stats">
            <div>
              <dt>原单</dt>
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
        </div>
        <PackingBlueprint active={packing} />
      </div>
      {controls && <div className="calculation-controls">{controls}</div>}
    </Modal>
  );
}
