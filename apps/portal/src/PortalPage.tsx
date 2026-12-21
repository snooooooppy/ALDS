import { ArrowRightOutlined } from '@ant-design/icons';
import { ReleaseNotes } from '@alds/release-notes';
import { PackingScene } from './PackingScene';
import delivery from './delivery.webp';
import './portal.css';

export function PortalPage() {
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
        <a className="commercial-entry" href="/commercial/">
          <img src={delivery} width="450" height="300" alt="" />
          <h2 id="commercial-title">商业化物流智能助手</h2>
          <span>
            进入工作台 <ArrowRightOutlined aria-hidden />
          </span>
        </a>
      </main>
    </div>
  );
}
