import { useEffect, useState } from 'react';
import { messageStream } from './packingMessages';

export function usePackingLog(active: boolean) {
  const [{ stream, initial }] = useState(() => {
    const stream = messageStream();
    return { stream, initial: stream.next().value };
  });
  const [message, setMessage] = useState(initial);
  useEffect(() => {
    if (!active) return;
    let timer: number;
    function schedule() {
      const delay = 1000 + Math.floor(Math.random() * 2001);
      timer = window.setTimeout(() => {
        setMessage(stream.next().value);
        schedule();
      }, delay);
    }
    schedule();
    return () => window.clearTimeout(timer);
  }, [active, stream]);

  return active ? message : null;
}
