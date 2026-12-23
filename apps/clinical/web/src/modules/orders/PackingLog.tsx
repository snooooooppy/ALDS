import { useEffect, useState } from 'react';
import { messageStream } from './packingMessages';

type Entry = { sequence: number; message: string };

export function PackingLog({ plans, active }: { plans: string[]; active: boolean }) {
  const [{ stream, initial }] = useState(() => {
    const stream = messageStream();
    const initial = { sequence: 0, message: stream.next().value };
    return { stream, initial };
  });
  const [entry, setEntry] = useState<Entry>(initial);
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => {
      const message = stream.next().value;
      setEntry((previous) => ({ sequence: previous.sequence + 1, message }));
    }, 3000);
    return () => window.clearInterval(timer);
  }, [active, stream]);
  if (!active) return null;
  const index = entry.sequence % plans.length;
  return (
    <section className="packing-log" aria-label="装箱算法">
      <ol aria-live="off">
        <li key={entry.sequence}>
          <b>
            [{index + 1}/{plans.length}]
          </b>
          <span title={plans[index]}>{plans[index]}</span>
          <span title={entry.message}>{entry.message}</span>
        </li>
      </ol>
    </section>
  );
}
