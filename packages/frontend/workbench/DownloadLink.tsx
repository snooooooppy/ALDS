import { useState, type ComponentProps } from 'react';
import { PackingLoader } from './PackingLoader';

type Props = ComponentProps<'a'> & { href: string };

function attachmentName(disposition: string) {
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  if (encoded) return decodeURIComponent(encoded[1]);
  return /filename="?([^";]+)/i.exec(disposition)?.[1];
}

export function DownloadLink({ children, href, download = true, onClick, ...props }: Props) {
  const [status, setStatus] = useState<'idle' | 'busy' | 'error'>('idle');
  const busy = status === 'busy';
  async function save() {
    setStatus('busy');
    try {
      const response = await fetch(href, { signal: AbortSignal.timeout(120000) });
      if (!response.ok || response.headers.get('content-type')?.includes('text/html'))
        throw Error();
      const link = document.createElement('a');
      link.download =
        attachmentName(response.headers.get('content-disposition') ?? '') ||
        (typeof download === 'string' && download) ||
        'ALDS.xlsx';
      link.href = URL.createObjectURL(await response.blob());
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      setStatus('idle');
    } catch {
      setStatus('error');
    }
  }
  return (
    <>
      <a
        {...props}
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
            event.ctrlKey ||
            event.metaKey ||
            event.shiftKey ||
            event.altKey
          )
            return;
          event.preventDefault();
          void save();
        }}
      >
        {busy && <PackingLoader />}
        {children}
      </a>
      {status === 'error' && <span role="alert">下载失败，请重新点击下载。</span>}
    </>
  );
}
