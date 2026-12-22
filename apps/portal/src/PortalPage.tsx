import { useEffect, useState } from 'react';
import { ArrowRightOutlined, ClockCircleOutlined } from '@ant-design/icons';
import { ReleaseNotes } from '@alds/release-notes';
import { PackingScene } from './PackingScene';
import delivery from './delivery.webp';
import './portal.css';

const commercialPath = '/commercial/';
const gateway = import.meta.env.VITE_ALDS_SERVER === '1';

function useCommercialReady() {
  const [ready, setReady] = useState<boolean | undefined>(gateway ? true : undefined);
  useEffect(() => {
    // The offline gateway serves Streamlit directly. Only the launcher uses HEAD 204.
    if (gateway) return;
    const controller = new AbortController();
    async function check() {
      try {
        const response = await fetch(commercialPath, {
          method: 'HEAD',
          cache: 'no-store',
          redirect: 'error',
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(2500)]),
        });
        if (!controller.signal.aborted) setReady(response.status === 204);
      } catch {
        if (!controller.signal.aborted) setReady(false);
      }
    }
    void check();
    const timer = window.setInterval(check, 3000);
    return () => {
      window.clearInterval(timer);
      controller.abort();
    };
  }, []);
  return ready;
}

export function PortalPage() {
  const ready = useCommercialReady();
  return (
    <div className="logistics-hub">
      <header className="dispatch-header">
        <div className="dispatch-bar">
          <div className="dispatch-brand">
            <strong>AL</strong>
            <b>ALDS</b>
            <h1>智能物流门户</h1>
          </div>
          <ReleaseNotes />
          <a className="master-link" href="/clinical/master-data">
            临床主数据
          </a>
        </div>
      </header>
      <main className="hub-main">
        <a className="clinical-entry" href="/clinical/">
          <div className="clinical-copy">
            <span lang="en">Clinical Logistics</span>
            <h2>临床冷链智能装箱</h2>
            <p>核对发运订单，模拟装箱并比较承运商报价。</p>
            <span className="clinical-action">
              进入工作台 <ArrowRightOutlined aria-hidden />
            </span>
          </div>
          <PackingScene />
        </a>
        <a
          className="commercial-entry"
          href={ready ? commercialPath : undefined}
          aria-disabled={!ready}
        >
          <img src={delivery} width="450" height="300" alt="" />
          <h2 id="commercial-title">商业化物流智能助手</h2>
          <span aria-live="polite">
            {ready ? (
              <>
                进入工作台 <ArrowRightOutlined aria-hidden />
              </>
            ) : (
              <>
                <ClockCircleOutlined aria-hidden />
                {ready === undefined ? '正在检查服务' : '服务暂不可用'}
              </>
            )}
          </span>
        </a>
      </main>
    </div>
  );
}
