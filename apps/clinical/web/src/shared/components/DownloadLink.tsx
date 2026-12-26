import type { ComponentProps } from 'react';
import { useDownload } from '@/shared/hooks/useDownload';
import { PackingLoader } from './AsyncState';
import './download-link.css';

type Props = ComponentProps<'a'> & {
  href: string;
  onDownloadError?: (message: string) => void;
};

export function DownloadLink({
  children,
  className = '',
  href,
  download = true,
  onClick,
  onDownloadError,
  ...props
}: Props) {
  const { busy, save } = useDownload(onDownloadError);
  return (
    <a
      {...props}
      className={`download-link ${className}`}
      href={href}
      download={download}
      aria-busy={busy}
      aria-disabled={busy || undefined}
      onClick={(event) => {
        if (busy) {
          event.preventDefault();
          return;
        }
        onClick?.(event);
        if (
          event.defaultPrevented ||
          event.metaKey ||
          event.ctrlKey ||
          event.shiftKey ||
          event.altKey
        )
          return;
        event.preventDefault();
        void save(href, download);
      }}
    >
      <span className="download-label">{children}</span>
      {busy && <PackingLoader />}
    </a>
  );
}
