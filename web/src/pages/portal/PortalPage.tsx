import { ArrowRightOutlined, ClockCircleOutlined } from '@ant-design/icons';
import { Link } from 'react-router-dom';
import { PackingScene } from './PackingScene';
import delivery from './delivery.webp';
import './portal.css';

export function PortalPage() {
  return (
    <>
      <Link className="clinical-entry" to="/data-preparation">
        <div className="clinical-copy">
          <span lang="en">Clinical Logistics</span>
          <h2>临床冷链智能装箱</h2>
          <p>核对发运订单，模拟装箱并比较承运商报价。</p>
          <span className="clinical-action">
            进入工作台 <ArrowRightOutlined aria-hidden />
          </span>
        </div>
        <PackingScene />
      </Link>
      <section className="commercial-entry" aria-labelledby="commercial-title" aria-disabled="true">
        <img src={delivery} width="450" height="300" alt="" />
        <h2 id="commercial-title">商业化物流智能助手</h2>
        <span>
          <ClockCircleOutlined aria-hidden />
          即将开放
        </span>
      </section>
    </>
  );
}
