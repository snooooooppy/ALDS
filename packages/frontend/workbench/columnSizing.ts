import { createContext, useMemo, useState } from 'react';
export type Widths = number[];
type Resize = (widths?: Widths) => void;
export const ColumnResize = createContext<Resize | null>(null);

function restore(key: string): Widths | undefined {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(key) ?? 'null');
    if (
      Array.isArray(raw) &&
      raw.length > 0 &&
      raw.length < 256 &&
      raw.every((n) => Number.isInteger(n) && n > 0 && n <= 4096)
    )
      return raw;
  } catch {
    // Resizing remains available with unavailable storage or a malformed preference.
  }
}

// Only opted-in tables persist. The host supplies a per-account and per-page namespace.
// The scope separates tabs, column visibility and future changes to the column order.
export function useColumnSizing(scope = '', storageKey?: string) {
  const key = storageKey ? storageKey + ':columns:v1:' + scope : undefined;
  const restored = useMemo(() => (key ? restore(key) : undefined), [key]);
  const [layout, setLayout] = useState<{ scope: string; key?: string; widths?: Widths }>();
  const widths = layout?.scope === scope && layout.key === key ? layout.widths : restored;
  const resize: Resize = (widths) => {
    setLayout({ scope, key, widths });
    if (!key) return;
    try {
      if (widths) localStorage.setItem(key, JSON.stringify(widths));
      else localStorage.removeItem(key);
    } catch {
      // The in-memory layout still applies to the current table.
    }
  };
  return { widths, resize, total: widths?.reduce((sum, width) => sum + width, 0) };
}
