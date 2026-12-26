import {
  columns,
  identity,
  issues,
  keys,
  numeric,
  type Row,
  type Tab,
  type Tables,
} from './center';

export type ImportChange = {
  action: '新增' | '更新' | '跳过' | '冲突';
  before?: Row;
};

// Compare decimal strings without rounding the source price or turning a blank into zero.
function comparable(field: string, value = '') {
  const v = value.trim();
  if (!numeric(field) || !/^\d+(\.\d+)?$/.test(v)) return v;
  const [integer, fraction = ''] = v.split('.');
  return integer.replace(/^0+(?=\d)/, '') + '.' + fraction.replace(/0+$/, '');
}

function differences(tab: Tab, before: Row, after: Row) {
  const diff: Row = {};
  for (const k of Object.keys(columns[tab])) {
    if (keys[tab].includes(k) || k === 'volume') continue;
    if (comparable(k, before[k]) !== comparable(k, after[k])) diff[k] = before[k] ?? '';
  }
  return diff;
}

export function reviewImport(tab: Tab, rows: Row[], data: Tables, saved = data) {
  const errors = issues(tab, rows, data, { importing: true, saved });
  const existing = new Map<string, Row>();
  const duplicate = new Set<string>();
  for (const row of data[tab]) {
    const key = identity(tab, row);
    if (existing.has(key)) duplicate.add(key);
    existing.set(key, row);
  }
  const groups = new Map<string, Row[]>();
  for (const row of rows) {
    const key = identity(tab, row);
    const group = groups.get(key);
    if (group) group.push(row);
    else groups.set(key, [row]);
  }
  const changes = new Map<string, ImportChange>();
  const additions: Row[] = [];
  const updates = new Map<string, Row>();
  let skipped = 0;
  for (const [key, group] of groups) {
    const [first, ...others] = group;
    const conflict = others.some((r) => Object.keys(differences(tab, first, r)).length);
    const inactive = existing.get(key)?.enabled === '0';
    const disabled = inactive || group.some((r) => r._disabled === key);
    if (disabled || conflict || duplicate.has(key)) {
      for (const row of group) {
        changes.set(row.id, { action: '冲突' });
        errors.set(row.id, {
          [keys[tab].at(-1)!]: disabled
            ? inactive
              ? '业务键已停用，请先在编辑表格中启用'
              : '业务键已停用，请先在记录与版本管理中恢复'
            : conflict
              ? '文件内同一业务键内容冲突'
              : '表格中业务键重复，请先修正',
          ...errors.get(row.id),
        });
      }
      continue;
    }

    const old = existing.get(key);
    if (!old) {
      changes.set(first.id, { action: '新增' });
      additions.push(first);
    } else {
      const before = differences(tab, old, first);
      if (Object.keys(before).length) {
        changes.set(first.id, { action: '更新', before });
        updates.set(old.id, { ...first, id: old.id });
      } else {
        changes.set(first.id, { action: '跳过' });
        skipped++;
      }
    }
    for (const row of others) {
      changes.set(row.id, { action: '跳过' });
      skipped++;
    }
  }
  return {
    errors,
    changes,
    added: additions.length,
    updated: updates.size,
    skipped,
    merge() {
      if (errors.size) throw new Error('请先修正导入错误与冲突');
      return additions.concat(data[tab].map((row) => updates.get(row.id) ?? row));
    },
  };
}
