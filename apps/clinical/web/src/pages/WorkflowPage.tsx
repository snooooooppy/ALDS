import type { ReactNode } from 'react';
import './workflow.css';

type Props = {
  step: 'review' | 'results';
  title?: string;
  meta?: ReactNode;
  summary?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
};

export function WorkflowPage({ step, title, meta, summary, footer, children }: Props) {
  const review = step === 'review';
  return (
    <section className={review ? 'portal-page verification' : 'portal-page decision'}>
      <div className="workflow-body">
        <header className={review ? 'workflow-header file-info' : 'workflow-header result-bar'}>
          <div className="workflow-intro">
            <h1>{title ?? (review ? '订单明细核对' : '装箱与比价测算结果')}</h1>
            {meta && (
              <div className={review ? 'workflow-meta' : 'workflow-meta run-info'}>{meta}</div>
            )}
          </div>
          {summary}
          <StageScene review={review} />
        </header>
        {children}
      </div>
      {footer && (
        <footer className="portal-footer">
          <div>{footer}</div>
        </footer>
      )}
    </section>
  );
}

// Continue the depot illustration on a shorter horizon, leaving room for the grid.
function StageScene({ review }: { review: boolean }) {
  return (
    <svg
      className="workflow-scene"
      viewBox="0 0 248 94"
      aria-hidden="true"
      fill="none"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <g fill="#d8eafa">
        <path d="M5 77V59h14V43h12v34h6V32h17v9h10v36h112V39h19V24h14v53h6V49h16v28Z" />
        <path d="M75 18H27q4-7 13-5c4-10 18-10 22 0q8-2 13 5" fill="white" />
      </g>
      <path d="M5 78h234m-217 5h53m12 4h45m34-4h53" stroke="#a9cfea" strokeWidth="1.5" />
      <path d="M50 44Q115-12 193 23" stroke="#76b5e3" strokeWidth="1.5" strokeDasharray="3 6" />
      <circle cx="193" cy="23" r="3.5" fill="white" stroke="#4d9bd4" strokeWidth="2" />
      <g strokeWidth="1.6" stroke="#5e9fd3">
        {review ? (
          <g transform="rotate(8 137 43)">
            <rect x="108" y="12" width="57" height="64" rx="5" fill="#acd6f9" />
            <rect x="113" y="17" width="47" height="54" rx="2" fill="white" stroke="#91bfe6" />
            <rect x="126" y="8" width="21" height="12" rx="3" fill="#6baee3" />
            <path
              d="M119 31l3 3 6-6m-9 15 3 3 6-6m-9 15 3 3 6-6"
              stroke="#1082c6"
              strokeWidth="2"
            />
            <path d="M134 32h18m-18 12h16m-16 12h18" stroke="#a0cbee" strokeWidth="2.4" />
          </g>
        ) : (
          <g>
            <rect x="112" y="49" width="14" height="27" rx="2" fill="#cee7fe" />
            <rect x="134" y="38" width="14" height="38" rx="2" fill="#9bcff8" />
            <rect x="156" y="23" width="14" height="53" rx="2" fill="#68afe7" />
            <path d="M104 44l23-19 12 3 26-22m-11 0h11v11" stroke="#2186ce" strokeWidth="2.5" />
          </g>
        )}
        <path d="M55 45h62v29q0 4-4 4H59q-4 0-4-4Z" fill="#f9fdff" />
        <path d="M98 46h19v28q0 4-4 4H98Z" fill="#abd6f6" />
        <rect x="52" y="38" width="68" height="10" rx="3" fill="#8dc9f7" />
        <path d="M98 38v10m5 8h9" />
        <g stroke="#198bcd">
          {[0, 60, 120, 180, 240, 300].map((angle) => (
            <path
              key={angle}
              transform={`translate(77 63) rotate(${angle})`}
              d="M0 0v-9m-3 1 3 3 3-3"
            />
          ))}
        </g>
        <path d="M157 56h31v22h-31z" fill="#f8fcff" />
        <path d="M169 56h7v9h-7z" fill="#98cff9" />
        <path d="M162 73h6" />
      </g>
    </svg>
  );
}
