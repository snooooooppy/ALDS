import { useRef, useState } from 'react';
import { changeTypes, releases } from './releaseHistory';
import './release-notes.css';

const filters = ['全部', ...changeTypes] as const;

export function ReleaseNotes() {
  const dialog = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [filter, setFilter] = useState<(typeof filters)[number]>('全部');

  return (
    <>
      <button
        type="button"
        className="updates-trigger"
        aria-haspopup="dialog"
        aria-label="更新日志"
        title="更新日志"
        onClick={() => {
          setFilter('全部');
          dialog.current?.showModal();
          list.current?.scrollTo(0, 0);
        }}
      >
        <svg
          width="17"
          height="17"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l3 2" />
        </svg>
        <span>更新日志</span>
      </button>
      <dialog ref={dialog} className="updates-dialog" aria-labelledby="updates-title">
        <header>
          <h2 id="updates-title">更新日志</h2>
          <button type="button" aria-label="关闭更新日志" onClick={() => dialog.current?.close()}>
            ×
          </button>
        </header>
        <div role="group" aria-label="更新类型" className="updates-filters">
          {filters.map((type) => (
            <button
              key={type}
              type="button"
              aria-pressed={filter === type}
              onClick={() => {
                setFilter(type);
                list.current?.scrollTo(0, 0);
              }}
            >
              {type}
            </button>
          ))}
        </div>
        <div className="updates-list" ref={list}>
          {releases.map(({ date, title, changes }) => {
            const visible = changes.filter(([type]) => filter === '全部' || filter === type);
            if (!visible.length) return null;
            return (
              <article key={date + title}>
                <time dateTime={date}>{date.replace('-', ' 年 ').replace('-', ' 月 ')} 日</time>
                <h3>{title}</h3>
                <ul>
                  {visible.map(([type, text]) => (
                    <li key={text}>
                      <span data-kind={type}>{type}</span>
                      {text}
                    </li>
                  ))}
                </ul>
              </article>
            );
          })}
        </div>
      </dialog>
    </>
  );
}
