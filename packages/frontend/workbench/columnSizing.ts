import { createContext, useState } from 'react';
export type Widths = number[];
type Resize = (widths?: Widths) => void;
export const ColumnResize = createContext<Resize | null>(null);

// Snapshot the browser's layout on the first drag so resizing one column keeps
// its neighbours stable, including columns with percentage or automatic widths.
export function useColumnSizing(scope = '') {
  const [layout, setLayout] = useState<{ scope: string; widths?: Widths }>();
  const widths = layout?.scope === scope ? layout.widths : undefined;
  const resize: Resize = (widths) => setLayout({ scope, widths });
  return { widths, resize, total: widths?.reduce((sum, width) => sum + width, 0) };
}
