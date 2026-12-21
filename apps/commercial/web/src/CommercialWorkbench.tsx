import { Dispatch } from './Dispatch';
import { WorkbenchFrame } from '@alds/workbench/layout';
import { lazy, Suspense, useState } from 'react';
import example from './examples/cartons.xlsx?url';

const PalletPreview = lazy(() => import('./PalletPreview'));
const CartonPreview = lazy(() => import('./CartonPreview'));

export function CommercialWorkbench() {
  const [preview, setPreview] = useState<'carton' | 'pallet' | null>(null);
  return (
    <WorkbenchFrame
      title="ALDS 商业化物流智能助手"
      className="commercial"
      brand={
        <>
          <strong>AL</strong>
          <b>ALDS</b>
          <span>商业化物流</span>
        </>
      }
    >
      <section>
        <small>Commercial Logistics</small>
        <h1>商业化物流智能助手</h1>
      </section>
      <Dispatch />
      <section className="examples">
        <b>独立演示</b>
        <p>以下示例不加入发运批次。拼车测算与比价将在后续阶段开放。</p>
        <div className="example-actions">
          <button className="primary" onClick={() => setPreview('carton')}>
            预览外箱示例
          </button>
          <button className="plain" onClick={() => setPreview('pallet')}>
            3D 装车示例
          </button>
          <a href={example} download="商业化物流-完整外箱示例.xlsx">
            下载示例 Excel
          </a>
        </div>
      </section>
      <figure>
        <figcaption>同省跨市拼车示意</figcaption>
        <ol>
          <li>发货仓</li>
          <li>第一站</li>
          <li>第二站</li>
          <li>第三站</li>
        </ol>
        <p>按完整外箱录入。每车最多停靠三个收货点，同一收货点的多张订单只计一站。</p>
      </figure>
      {preview && (
        <Suspense fallback={<p role="status">正在打开示例…</p>}>
          {preview === 'carton' ? (
            <CartonPreview onClose={() => setPreview(null)} />
          ) : (
            <PalletPreview onClose={() => setPreview(null)} />
          )}
        </Suspense>
      )}
    </WorkbenchFrame>
  );
}
