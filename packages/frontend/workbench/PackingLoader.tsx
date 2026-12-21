import './packing-loader.css';
export function PackingLoader({ label, className = '' }: { label?: string; className?: string }) {
  return (
    <span
      className={`packing-loader ${className}`}
      role="status"
      aria-label={label ? undefined : '加载中'}
    >
      <svg aria-hidden="true" viewBox="0 0 40 40" width="22" height="22">
        <g
          fill="none"
          stroke="currentColor"
          strokeWidth="2.3"
          strokeLinejoin="round"
          strokeLinecap="round"
        >
          <g className="packing-cargo">
            <rect x="14" y="3" width="12" height="11" rx="1.5" />
            <path d="M20 3v3" />
          </g>
          <path d="M7 19v15q0 2 2 2h22q2 0 2-2V19M12 31h5" />
          <path className="packing-flap-left" d="M7 19h13" />
          <path className="packing-flap-right" d="M33 19H20" />
        </g>
      </svg>
      {label}
    </span>
  );
}
