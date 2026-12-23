import { useEffect, useState } from 'react';

const commercialPath = '/commercial/';
const gateway = import.meta.env.VITE_ALDS_SERVER === '1';

export function useCommercialReady() {
  const [ready, setReady] = useState<boolean | undefined>(gateway ? true : undefined);
  useEffect(() => {
    // The offline gateway serves Streamlit directly. Only the launcher uses HEAD 204.
    if (gateway) return;
    const controller = new AbortController();
    async function check() {
      try {
        const response = await fetch(commercialPath, {
          method: 'HEAD',
          cache: 'no-store',
          redirect: 'error',
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(2500)]),
        });
        if (!controller.signal.aborted) setReady(response.status === 204);
      } catch {
        if (!controller.signal.aborted) setReady(false);
      }
    }
    void check();
    const timer = window.setInterval(check, 3000);
    return () => {
      window.clearInterval(timer);
      controller.abort();
    };
  }, []);
  return ready;
}
