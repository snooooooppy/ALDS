import { useState } from 'react';
import { FilterTable } from '@alds/workbench/filter-table';
import { ImportPreview } from '@alds/workbench/preview';
import { storageKey } from '@alds/workbench/storage';
import example from './examples/cartons.json';

const rows = example.map((row, index) => ({ ...row, id: String(index + 2) }));
type Row = (typeof rows)[number];
const preference = storageKey('commercial', 'example-filter');
const valid = (row: Row) => /^0*[1-9][0-9]*$/.test(row.cartons.trim());

export default function CartonPreview({ onClose }: { onClose: () => void }) {
  const [batch, setBatch] = useState(rows);
  const [editing, setEditing] = useState<Row | null>(null);
  const pending = batch.filter((row) => !valid(row)).length;
  return (
    <ImportPreview
      title="完整外箱示例"
      rows={batch}
      rowKey={(row) => row.id}
      summary={
        <span role="status">
          共 {batch.length} 行，{pending} 行待核对。试改内容只在本次预览中有效。
        </span>
      }
      instructions="完整外箱数须为正整数。请核对原单，不要将尾箱凑整。"
      initialFilter={sessionStorage.getItem(preference) ?? ''}
      onFilterChange={(value) => sessionStorage.setItem(preference, value)}
      filters={[
        { value: 'pending', label: `待核对（${pending}）`, matches: (row) => !valid(row) },
        { value: 'valid', label: `已通过（${batch.length - pending}）`, matches: valid },
      ]}
      onClose={onClose}
      actions={
        <>
          <button className="plain" disabled={batch === rows} onClick={() => setBatch(rows)}>
            重置示例
          </button>
          <button className="primary" onClick={onClose}>
            关闭预览
          </button>
        </>
      }
    >
      {(visible) => (
        <FilterTable
          rows={visible}
          pageSize={20}
          columns={[
            { key: 'order', label: '原单号', read: (r) => r.order },
            { key: 'site', label: '来源 Site', read: (r) => r.site },
            { key: 'city', label: '目的城市', read: (r) => r.city },
            { key: 'sku', label: '物料编码', read: (r) => r.sku },
            {
              key: 'cartons',
              label: '完整外箱数',
              read: (r) => (editing?.id === r.id ? editing.cartons : r.cartons),
            },
          ]}
        >
          {(row) => (
            <tr key={row.id} data-row-key={row.id}>
              <td>{row.order}</td>
              <td>{row.site}</td>
              <td>{row.city}</td>
              <td>{row.sku}</td>
              <td>
                <input
                  aria-label={row.order + ' 完整外箱数'}
                  inputMode="numeric"
                  onFocus={() => setEditing(row)}
                  onBlur={() => setEditing(null)}
                  aria-invalid={!valid(row)}
                  value={row.cartons}
                  onChange={(event) => {
                    const cartons = event.target.value;
                    setBatch((current) =>
                      current.map((item) => (item.id === row.id ? { ...item, cartons } : item)),
                    );
                  }}
                />
                {!valid(row) && <small>待核对</small>}
              </td>
            </tr>
          )}
        </FilterTable>
      )}
    </ImportPreview>
  );
}
