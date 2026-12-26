import { useEffect, useState } from 'react';
import { messageStream } from './packingMessages';

export function usePackingLog(active: boolean, plans: string[]) {
  const [{ stream, initial }] = useState(() => {
    const stream = messageStream();
    return { stream, initial: { sequence: 0, message: stream.next().value } };
  });
  const [entry, setEntry] = useState(initial);
  useEffect(() => {
    if (!active) return;
    let timer: number;
    function schedule() {
      const delay = 1000 + Math.floor(Math.random() * 2001);
      timer = window.setTimeout(() => {
        const message = stream.next().value;
        setEntry((previous) => ({ sequence: previous.sequence + 1, message }));
        schedule();
      }, delay);
    }
    schedule();
    return () => window.clearTimeout(timer);
  }, [active, stream]);

  if (!active) return null;
  const plan = plans.length ? plans[entry.sequence % plans.length] : undefined;
  return { plan, message: entry.message };
}
