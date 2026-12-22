import { useEffect, useState } from 'react';
import type { OrderLine } from './orders';
import './ocr-review.css';

type Evidence = {
  page: number;
  width: number | null;
  height: number | null;
  boxes: number[][][];
  route: string;
};

export type ReviewAccess = {
  page: (source: string, page: number) => Promise<Response>;
  approve: (line: OrderLine, pages: Record<number, string>, resolved: boolean) => void;
};

export function OcrReview({
  line,
  locked,
  access,
}: {
  line: OrderLine;
  locked: boolean;
  access: ReviewAccess;
}) {
  const evidence = JSON.parse(line.OCR证据) as Evidence[];
  const [source] = line.ref.split(':');
  const [index, setIndex] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [retry, setRetry] = useState(0);
  const [image, setImage] = useState<{ url: string; proof: string }>();
  const [viewed, setViewed] = useState<Record<number, string>>({});
  const [error, setError] = useState(false);
  const [resolved, setResolved] = useState(false);
  const current = evidence[index];
  const load = access.page;
  useEffect(() => {
    let active = true;
    const reader = new FileReader();
    setImage(undefined);
    setError(false);
    load(source, current.page)
      .then(async (response) => {
        const proof = response.headers.get('X-Page-Proof');
        if (!response.ok || !proof) throw Error();
        const bytes = await response.arrayBuffer();
        if (!active) return;
        // The gateway allows data: images but blocks blob: URLs.
        reader.onload = () => {
          if (active && typeof reader.result === 'string') setImage({ url: reader.result, proof });
        };
        reader.onerror = () => {
          if (active) setError(true);
        };
        reader.readAsDataURL(new Blob([bytes], { type: 'image/png' }));
      })
      .catch(() => {
        if (active) setError(true);
      });
    return () => {
      active = false;
      reader.abort();
    };
  }, [source, current.page, load, retry]);
  const verified = line.核对 === '是';
  const ready = evidence.every((item) => viewed[item.page]);
  const needsResolution = !!line.OCR疑点;
  return (
    <section className="ocr-evidence" aria-label="PDF 原图核对">
      <div className="ocr-toolbar">
        <b>原件 · 第 {current.page} 页</b>
        <span>
          {current.route === 'text' ? '文字层' : current.route === 'mixed' ? '图文混排' : '扫描件'}
        </span>
        <button type="button" className="plain" onClick={() => setZoom(zoom === 1 ? 2 : 1)}>
          {zoom === 1 ? '放大原图' : '适应宽度'}
        </button>
      </div>
      {evidence.length > 1 && (
        <nav aria-label="关联页面">
          {evidence.map((e, i) => (
            <button
              key={e.page}
              className="plain"
              aria-pressed={i === index}
              onClick={() => {
                if (i === index) return;
                setIndex(i);
                setImage(undefined);
              }}
            >
              第 {e.page} 页{viewed[e.page] ? ' ✓' : ''}
            </button>
          ))}
        </nav>
      )}
      <div className="ocr-scroll" tabIndex={0} aria-label="滚动查看原件">
        {error ? (
          <button className="plain" onClick={() => setRetry((n) => n + 1)}>
            原图加载失败，重试
          </button>
        ) : image ? (
          <div className="ocr-paper" style={{ width: zoom * 100 + '%' }}>
            <img
              src={image.url}
              alt={'PDF 原件第 ' + current.page + ' 页'}
              onLoad={(event) => {
                const panel = event.currentTarget.closest('.ocr-scroll');
                if (panel && current.height && current.boxes.length) {
                  const y = Math.min(...current.boxes.flat().map((point) => point[1]));
                  panel.scrollTop = Math.max(
                    0,
                    (y / current.height) * event.currentTarget.clientHeight -
                      panel.clientHeight / 3,
                  );
                }
                setViewed((old) => ({ ...old, [current.page]: image.proof }));
              }}
              onError={() => setError(true)}
            />
            {current.boxes.length > 0 && (
              <svg aria-hidden viewBox={'0 0 ' + current.width + ' ' + current.height}>
                {current.boxes.map((box, i) => (
                  <polygon key={i} points={box.map((p) => p.join(',')).join(' ')} />
                ))}
              </svg>
            )}
          </div>
        ) : (
          <span role="status">正在加载原图…</span>
        )}
      </div>
      <div className="ocr-candidate">
        <b>原单识别值</b>
        <p>{line.原文}</p>
      </div>
      {needsResolution && (
        <div className="ocr-warnings">
          <b>{verified ? '已核实的疑点' : '待核实的疑点'}</b>
          <p>{line.OCR疑点}</p>
          {!locked && !verified && (
            <label>
              <input
                type="checkbox"
                checked={resolved}
                onChange={(e) => setResolved(e.target.checked)}
              />{' '}
              已逐项核实上述疑点
            </label>
          )}
        </div>
      )}
      {!locked && !verified && (
        <>
          {!ready && evidence.length > 1 && <small>请查看本行的全部关联页。</small>}
          <button
            className="primary"
            disabled={error || !ready || !image || (needsResolution && !resolved)}
            onClick={() => access.approve(line, viewed, resolved)}
          >
            确认本行与完整外箱数
          </button>
        </>
      )}
      {verified && <strong className="ocr-verified">已核对 · 识别版本 V{line.OCR版本}</strong>}
    </section>
  );
}
