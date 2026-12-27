import { saveAttachment } from '@alds/workbench/save-attachment';
import { useState } from 'react';
import { LONG_TIMEOUT_MS, request } from '@/services/httpClient';
import { useToast } from './useToast';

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
      saveAttachment(blob, disposition, download);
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
