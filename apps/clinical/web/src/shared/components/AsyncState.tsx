import { Button } from 'antd';

export function PackingLoader({ label, className = '' }: { label?: string; className?: string }) {
  return (
    <span
      className={`packing-loader ${className}`}
      role="status"
      aria-label={label ? undefined : '加载中'}
    >
      <svg aria-hidden="true" width="22" height="22">
        <use href="#packing-box" />
      </svg>
      {label}
    </span>
  );
}

export function LoadingState({ label = '加载中…' }: { label?: string }) {
  return (
    <div className="packing-loading" aria-busy="true">
      <PackingLoader label={label} />
    </div>
  );
}

type ErrorStateProps = {
  message: string;
  onRetry?: () => void;
};

export function ErrorState({ message, onRetry }: ErrorStateProps) {
  return (
    <div className="async-state async-state--error" role="alert">
      <p className="async-state__title">{message}</p>
      {onRetry ? (
        <Button size="small" onClick={onRetry}>
          重试
        </Button>
      ) : null}
    </div>
  );
}
