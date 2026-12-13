type EmptyStateProps = {
  title?: string;
  description?: string;
};

export function EmptyState({ title = '暂无数据', description }: EmptyStateProps) {
  return (
    <div className="async-state async-state--empty">
      <p className="async-state__title">{title}</p>
      {description ? <p className="async-state__description">{description}</p> : null}
    </div>
  );
}

export function LoadingState({ label = '加载中…' }: { label?: string }) {
  return (
    <div className="async-state async-state--loading" aria-busy="true">
      <p className="async-state__title">
        <span className="spin" /> {label}
      </p>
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
        <button type="button" className="btn sm" onClick={onRetry}>
          重试
        </button>
      ) : null}
    </div>
  );
}
