import { useCommercialReady } from './useCommercialReady';
import { ArrowRightOutlined, ClockCircleOutlined } from '@ant-design/icons';
import { ReleaseNotes } from '@alds/release-notes';
import { PackingScene } from './PackingScene';
import delivery from './delivery.webp';
import './portal.css';

export function PortalPage({
  account,
  error,
  maintain = true,
}: {
  maintain?: boolean;
  account?: React.ReactNode;
  error?: string;
}) {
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
          {account}
          {maintain && (
            <a className="master-link" href="/clinical/master-data">
              临床主数据
            </a>
          )}
        </div>
      </header>
      {error && <p role="alert">{error}</p>}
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
          href={ready ? '/commercial/' : undefined}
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
