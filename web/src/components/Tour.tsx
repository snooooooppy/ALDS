import { useEffect, useRef, useState, type CSSProperties } from "react";
import Icon from "./Icon";

export interface TourStep {
  title: string;
  body: string;
  principle?: string;
  target?: string;
  before?: () => void;
}

interface Spot {
  top: number;
  left: number;
  width: number;
  height: number;
}

interface Caret {
  placement: "top" | "bottom";
  left: number;
}

export default function Tour({
  steps,
  onClose,
}: {
  steps: TourStep[];
  onClose: () => void;
}) {
  const [index, setIndex] = useState(0);
  const [spot, setSpot] = useState<Spot | null>(null);
  const [tipStyle, setTipStyle] = useState<CSSProperties>({});
  const [caret, setCaret] = useState<Caret | null>(null);
  const tipRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  function measure() {
    const current = steps[index];
    const target = current?.target
      ? document.querySelector<HTMLElement>(current.target)
      : null;

    if (!target) {
      setSpot(null);
      setCaret(null);
      if (window.innerWidth > 640) {
        const width = Math.min(380, window.innerWidth - 32);
        setTipStyle({
          left: Math.max(16, (window.innerWidth - width) / 2),
          top: Math.max(16, (window.innerHeight - 300) / 2),
        });
      } else {
        setTipStyle({});
      }
      return;
    }

    const rect = target.getBoundingClientRect();
    const pad = 6;
    const nextSpot = {
      top: rect.top - pad,
      left: rect.left - pad,
      width: rect.width + pad * 2,
      height: rect.height + pad * 2,
    };
    setSpot(nextSpot);

    if (window.innerWidth <= 640) {
      setTipStyle({});
      setCaret(null);
      return;
    }

    const width = Math.min(380, window.innerWidth - 32);
    const estimatedHeight = 360;
    const below = nextSpot.top + nextSpot.height + 12;
    const above = nextSpot.top - 12 - estimatedHeight;
    const isBelow = below + estimatedHeight <= window.innerHeight - 16;
    const top = isBelow ? below : Math.max(16, above);
    const left = Math.min(
      Math.max(16, nextSpot.left + nextSpot.width / 2 - width / 2),
      window.innerWidth - width - 16,
    );
    const targetCenter = nextSpot.left + nextSpot.width / 2;
    setTipStyle({ top, left });
    setCaret({
      placement: isBelow ? "top" : "bottom",
      left: Math.min(Math.max(24, targetCenter - left), width - 24),
    });
  }

  useEffect(() => {
    const current = steps[index];
    current?.before?.();
    let frame = 0;
    frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => {
        const target = current?.target
          ? document.querySelector<HTMLElement>(current.target)
          : null;
        if (target) {
          if (window.innerWidth <= 640) {
            target.scrollIntoView({ block: "start", inline: "nearest" });
            window.scrollBy(0, -120);
          } else {
            target.scrollIntoView({ block: "center", inline: "nearest" });
          }
        }
        measure();
        frame = requestAnimationFrame(measure);
      });
    });

    const onViewport = () => measure();
    window.addEventListener("resize", onViewport);
    window.addEventListener("scroll", onViewport, true);
    const settleTimer = window.setTimeout(() => measure(), 300);
    return () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(settleTimer);
      window.removeEventListener("resize", onViewport);
      window.removeEventListener("scroll", onViewport, true);
    };
    // The steps array is re-created by the page; the index drives the target.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [index]);

  useEffect(() => {
    const previouslyFocused = document.activeElement as HTMLElement | null;
    const primary = tipRef.current?.querySelector<HTMLElement>(".btn--primary");
    (primary ?? tipRef.current)?.focus();

    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab" || !tipRef.current) return;
      const focusables = Array.from(
        tipRef.current.querySelectorAll<HTMLElement>(
          'button:not(:disabled), a[href], [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) => element.offsetParent !== null);
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      const fallback = document.querySelector<HTMLElement>(
        '[data-tour="guide-button"]',
      );
      const target =
        previouslyFocused &&
        previouslyFocused !== document.body &&
        previouslyFocused.isConnected
          ? previouslyFocused
          : fallback;
      target?.focus();
    };
  }, []);

  const step = steps[index];
  if (!step) return null;
  const isLast = index === steps.length - 1;

  return (
    <div className="tour" role="dialog" aria-modal="true" aria-labelledby="tour-title">
      <div
        className={`tour-blocker ${spot ? "" : "is-dim"}`}
        onClick={onClose}
      />
      {spot && <div className="tour-spot" style={spot} aria-hidden="true" />}
      <div
        ref={tipRef}
        className="tour-tip"
        style={tipStyle}
        tabIndex={-1}
        onClick={(event) => event.stopPropagation()}
      >
        {caret && (
          <span
            className={`tour-caret tour-caret--${caret.placement}`}
            style={{ left: caret.left }}
            aria-hidden="true"
          />
        )}
        <div className="tour-head">
          <span className="tour-counter">
            步骤 {index + 1} / {steps.length}
          </span>
          <button className="tour-close" onClick={onClose} aria-label="关闭导览">
            <Icon name="close" size={15} />
          </button>
        </div>
        <div className="tour-progress" aria-hidden="true">
          <span
            style={{ transform: `scaleX(${(index + 1) / steps.length})` }}
          />
        </div>
        <h2 id="tour-title">{step.title}</h2>
        <p className="tour-body">{step.body}</p>
        {step.principle && (
          <div className="tour-principle">
            <span className="tour-principle-label">原理</span>
            <p>{step.principle}</p>
          </div>
        )}
        <div className="tour-actions">
          <button className="btn btn--ghost btn--sm" onClick={onClose}>
            跳过
          </button>
          {index > 0 && (
            <button
              className="btn btn--secondary btn--sm"
              onClick={() => setIndex(index - 1)}
            >
              上一步
            </button>
          )}
          <button
            className="btn btn--primary btn--sm"
            onClick={() => (isLast ? onClose() : setIndex(index + 1))}
          >
            {isLast ? "完成" : "下一步"}
          </button>
        </div>
        <p className="sr-only" aria-live="polite">
          {step.title}
        </p>
      </div>
    </div>
  );
}
