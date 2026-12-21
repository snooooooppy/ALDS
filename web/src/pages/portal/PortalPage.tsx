import { ArrowRightOutlined, ClockCircleOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { PackingScene } from './PackingScene';
import delivery from './delivery.webp';
import './portal.css';

const gateway = import.meta.env.BASE_URL === '/clinical/';
const commercialPath = '/commercial/';

export function PortalPage() {
  const commercial = useQuery({
    queryKey: ['commercial-ready'],
    enabled: !gateway,
    queryFn: async ({ signal }) => {
      const response = await fetch(commercialPath, {
        method: 'HEAD',
        cache: 'no-store',
        redirect: 'error',
        signal: AbortSignal.any([signal, AbortSignal.timeout(2500)]),
      });
      return response.status === 204;
    },
    retry: false,
    refetchInterval: 3000,
    gcTime: 0,
  });
  const ready = gateway || (commercial.isSuccess && commercial.data);

  return (
    <>
      <Link
        className="clinical-entry"
        to={gateway ? '/clinical/' : '/data-preparation'}
        reloadDocument={gateway}
      >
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
      <a
        className="commercial-entry"
        href={ready ? commercialPath : undefined}
        aria-disabled={!ready}
      >
        <img src={delivery} width="450" height="300" alt="" />
        <h2>商业化物流智能助手</h2>
        <span aria-live="polite">
          {ready ? (
            <>
              进入工作台 <ArrowRightOutlined aria-hidden />
            </>
          ) : (
            <>
              <ClockCircleOutlined aria-hidden />
              {commercial.isPending ? '正在检查服务' : '服务暂不可用'}
            </>
          )}
        </span>
      </a>
    </>
  );
}
