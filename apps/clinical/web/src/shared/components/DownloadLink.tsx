import { useState, type ComponentProps } from 'react';
import { LONG_TIMEOUT_MS, request } from '@/services/httpClient';
import { useToast } from '@/shared/hooks/useToast';
import { PackingLoader } from './AsyncState';
import './download-link.css';

type Props = ComponentProps<'a'> & {
  href: string;
  onDownloadError?: (message: string) => void;
};

function attachmentName(disposition: string) {
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  if (encoded) return decodeURIComponent(encoded[1]);
  return /filename="?([^";]+)/i.exec(disposition)?.[1];
}

export function DownloadLink({
  children,
  className = '',
  href,
  download = true,
  onClick,
  onDownloadError,
  ...props
}: Props) {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      const { blob, disposition } = await request<{ blob: Blob; disposition: string }>(href, {
        responseType: 'download',
        timeoutMs: LONG_TIMEOUT_MS,
      });
      const link = document.createElement('a');
      link.download =
        attachmentName(disposition) || (typeof download === 'string' && download) || 'ALDS.xlsx';
      link.href = URL.createObjectURL(blob);
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      if (onDownloadError) onDownloadError(message);
      else showToast(message, 'error');
    } finally {
      setBusy(false);
    }
  }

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
        void save();
      }}
    >
      <span className="download-label">{children}</span>
      {busy && <PackingLoader />}
    </a>
  );
}
