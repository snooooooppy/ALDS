import { ColumnResize, useColumnSizing } from '@alds/workbench/column-sizing';
import { account } from '@/services/httpClient';
import type { ReactNode } from 'react';

// Keep existing per-user widths for the seven data columns. Legacy layouts also
// contain a resizable "发运" column. Its width is now determined solely by CSS.
const dataWidths = ['12%', undefined, '12%', '15%', '11%', '9%', '11%'];
const scope = JSON.stringify([null, dataWidths.length + 1]);

export function ResultTable({ locked, children }: { locked: boolean; children: ReactNode }) {
  const { widths, resize } = useColumnSizing(
    scope,
    'alds:clinical:results.' + (account.id || 'local'),
  );
  const data = widths?.length === dataWidths.length + 1 ? widths.slice(1) : widths;
  const saved = data?.length === dataWidths.length ? data : undefined;
  const total = saved?.reduce((sum, width) => sum + width, 0);
  return (
    <ColumnResize.Provider value={(measured) => resize(measured?.slice(1))}>
      <table
        className="result-table"
        data-locked={locked}
        data-adjusted={saved ? 'true' : undefined}
        style={
          total ? { width: 'calc(var(--result-first) + ' + total + 'px)', minWidth: 0 } : undefined
        }
      >
        <colgroup>
          <col style={{ width: 'var(--result-first)' }} />
          {(saved ?? dataWidths).map((width, index) => (
            <col key={index} style={{ width }} />
          ))}
        </colgroup>
        {children}
      </table>
    </ColumnResize.Provider>
  );
}
