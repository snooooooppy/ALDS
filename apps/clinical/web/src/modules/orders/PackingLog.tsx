import { useEffect, useState } from 'react';
import { messageStream } from './packingMessages';

type Entry = { sequence: number; message: string };

export function PackingLog({ plans, active }: { plans: string[]; active: boolean }) {
  const [{ stream, initial }] = useState(() => {
    const stream = messageStream();
    const initial = Array.from({ length: Math.min(4, plans.length) }, (_, sequence) => ({
      sequence,
      message: stream.next().value,
    }));
    return { stream, initial };
  });
  const [paused, setPaused] = useState(false);
  const [entries, setEntries] = useState<Entry[]>(initial);
  useEffect(() => {
    if (!active || paused) return;
    const timer = window.setInterval(() => {
      const message = stream.next().value;
      setEntries((previous) => [
        ...previous.slice(-3),
        { sequence: previous[previous.length - 1].sequence + 1, message },
      ]);
    }, 1300);
    return () => window.clearInterval(timer);
  }, [active, paused, stream]);
  if (!active) return null;
  return (
    <section className="packing-log" aria-label="装箱演算示意">
      <header>
        演算示意 · 票序 / 参算票数
        <button type="button" onClick={() => setPaused(!paused)}>
          {paused ? '继续轮播' : '暂停轮播'}
        </button>
      </header>
      <ol aria-live="off">
        {entries.map(({ sequence, message }) => {
          const index = sequence % plans.length;
          return (
            <li key={sequence}>
              <b>
                [{index + 1}/{plans.length}]
              </b>
              <span title={plans[index]}>{plans[index]}</span>
              <span>{message}</span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
