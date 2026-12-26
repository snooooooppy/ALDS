import { useState } from 'react';
import { LONG_TIMEOUT_MS, request } from '@/services/httpClient';
import { useToast } from './useToast';

function attachmentName(disposition: string) {
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  if (encoded) return decodeURIComponent(encoded[1]);
  return /filename="?([^";]+)/i.exec(disposition)?.[1];
}

export function useDownload(onDownloadError?: (message: string) => void) {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);

  async function save(href: string, download?: boolean | string) {
    if (busy) return;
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

  return { busy, save };
}
