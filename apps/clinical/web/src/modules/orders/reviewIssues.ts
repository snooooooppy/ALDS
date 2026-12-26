import { orderKey, ORDER_COLUMNS } from '@/config/orderColumns';
import type { OrderIssue } from '@/services/api';
import { invalidFields, type Draft, type Key } from './review';

export type Severity = 'warning' | 'deferred' | 'invalid';
export type Issue = {
  index: number;
  key: Key;
  message: string;
  master: OrderIssue['master'];
  severity: Severity;
};
export type Ticket = {
  id: string;
  status: Severity | 'ready';
  problems: Map<string, Issue[]>;
  rows: number[];
};

// 旧导入记录以中文表头记录无缓存公式。保留完整定位，同时只计一个必改项。
const formulaFields = [...ORDER_COLUMNS].sort((a, b) => b.label.length - a.label.length);
function warningField(label: string) {
  if (label.includes('编码连号')) return 'serial_requirement';
  if (label.includes('效期要求')) return 'expiry_requirement';
  return formulaFields.find((column) => label.startsWith(column.label))?.key ?? 'backup_receiver';
}
const priority = { ready: 0, warning: 1, deferred: 2, invalid: 3 };

export function describeReview(
  rows: Draft[],
  remote: OrderIssue[],
  source?: { source_rows?: number[]; warnings?: string[] },
) {
  const issues: Issue[] = [];
  const cells = new Map<string, string>();
  const tickets = new Map<string, Ticket>();
  const byRow: Ticket[] = [];
  const cities = new Map<string, Set<string>>();
  const requiredIssues = new Map<string, Issue>();
  function append(issue: Issue) {
    const id = issue.index + ':' + issue.key;
    if (issue.severity === 'invalid') requiredIssues.set(id, issue);
    const prev = cells.get(id);
    cells.set(id, prev ? prev + '；' + issue.message : issue.message);
    issues.push(issue);
    const ticket = byRow[issue.index];
    if (priority[issue.severity] > priority[ticket.status]) ticket.status = issue.severity;
    // Product-size messages include the individual SAP code. Group the reason per ticket
    // while keeping the source message and index on each affected row.
    const key = issue.master === 'pv' ? 'missing-size' : issue.key + ':' + issue.message;
    const problem = ticket.problems.get(key);
    if (problem) problem.push(issue);
    else ticket.problems.set(key, [issue]);
  }
  rows.forEach((row, index) => {
    const id = orderKey(row);
    let ticket = tickets.get(id);
    if (!ticket) {
      ticket = { id, status: 'ready', problems: new Map(), rows: [] };
      tickets.set(id, ticket);
      cities.set(id, new Set());
    }
    ticket.rows.push(index);
    byRow.push(ticket);
    const city = row.hospital_city.trim();
    if (city) cities.get(id)!.add(city.length > 2 ? city.replace(/市$/, '') : city);
    for (const key of invalidFields(row)) {
      append({
        index,
        key,
        master: null,
        severity: 'invalid',
        message: key === 'qty' ? '数量必须为正整数' : '不能为空且最多 128 个字符',
      });
    }
  });
  for (const [id, values] of cities) {
    if (values.size > 1)
      for (const index of tickets.get(id)!.rows) {
        append({
          index,
          key: 'hospital_city',
          master: null,
          severity: 'invalid',
          message: '同票收货城市不一致，请核对城市或拆票',
        });
      }
  }
  for (const { row, field, message, master } of remote) {
    const index = row - 1;
    if (rows[index] && !invalidFields(rows[index]).includes(field))
      append({ index, key: field, message, master, severity: 'deferred' });
  }
  if (source?.warnings?.length) {
    const positions = new Map(source.source_rows?.map((line, i) => [line, i]));
    for (const warning of source.warnings) {
      const line = warning.match(/第 (\d+) 行/);
      if (!line) continue;
      const index = positions.get(Number(line[1])) ?? Number(line[1]) - 2;
      const label = warning.match(/行「(.+?)」/)?.[1];
      const key = warningField(label ?? '');
      if (!rows[index] || (label && rows[index][key]) || (!label && rows[index].backup_contact))
        continue;
      const cell = index + ':' + key;
      const existing = requiredIssues.get(cell);
      if (existing) {
        existing.message = warning + '。' + existing.message;
        cells.set(cell, existing.message);
      } else append({ index, key, severity: 'warning', master: null, message: warning });
    }
  }
  const tracked = [...tickets.values()];
  const affected = tracked.filter((ticket) => ticket.problems.size);
  const eligible = tracked.filter((ticket) => priority[ticket.status] < priority.deferred);
  const deferred = tracked.filter((ticket) => ticket.status === 'deferred');
  const invalid = tracked.filter((ticket) => ticket.status === 'invalid');
  return { issues, cells, affected, eligible, deferred, invalid, byRow, total: tickets.size };
}

export type Review = ReturnType<typeof describeReview>;

export function ticketChanges(before: Ticket[], after: Ticket[]) {
  const a = new Set(before.map((ticket) => ticket.id));
  const b = new Set(after.map((ticket) => ticket.id));
  return {
    added: [...b].filter((id) => !a.has(id)),
    removed: [...a].filter((id) => !b.has(id)),
  };
}

export function reasonLabel(issue: Issue) {
  if (issue.severity === 'warning') return '提醒核实';
  if (issue.severity === 'invalid')
    return issue.key === 'qty'
      ? '数量非法'
      : issue.key === 'hospital_city' && issue.message.includes('不一致')
        ? '城市冲突'
        : '必填项或格式错误';
  if (issue.master === 'pv') return '缺少尺寸';
  if (issue.master === 'geo') return '箱型不足';
  if (issue.master === 'quotes') return '线路或报价';
  if (issue.master === 'zones') return '温区无法匹配';
  if (issue.key === 'hospital_address') return '收货地址冲突';
  if (issue.key === 'arrival_time') return '到货时间冲突';
  return '包装单位冲突';
}

export function reasonCounts(tickets: Ticket[], severity?: Severity) {
  const counts = new Map<string, number>();
  for (const ticket of tickets) {
    const reasons = new Set(
      [...ticket.problems.values()]
        .filter(([issue]) => !severity || issue.severity === severity)
        .map(([issue]) => reasonLabel(issue)),
    );
    for (const reason of reasons) counts.set(reason, (counts.get(reason) ?? 0) + 1);
  }
  return [...counts.entries()];
}

export const statuses = { ready: '可测算', invalid: '需修正', deferred: '暂缓', warning: '提醒' };
