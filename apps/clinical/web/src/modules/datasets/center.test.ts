import { describe, expect, it, vi } from 'vitest';
import {
  blank,
  calculationStatus,
  enabledLabel,
  removalAction,
  identity,
  dimensionLossWarning,
  issues,
  pending,
  referenceWarning,
  serialize,
  suppliers,
  volume,
  type Row,
  type Tables,
} from './center';
import { reviewImport } from './importDraft';

const pv: Row = {
  id: 'pv',
  sap_code: '10001',
  name: '试剂',
  temperature: '2-8℃',
  length_mm: '100',
  width_mm: '50',
  height_mm: '10',
};
const box: Row = {
  id: 'geo',
  enabled: '1',
  supplier_id: '甲',
  box_id: '12L',
  inner_l_mm: '200',
  inner_w_mm: '200',
  inner_h_mm: '300',
  temperature: '2-8℃',
};
const quote: Row = {
  id: 'q',
  supplier_id: '甲',
  box_id: '12L',
  origin_city: '苏州',
  dest_city: '杭州',
  temperature: '2-8℃',
  unit_price: '123.456',
  duration_hours: '24',
};
const data: Tables = {
  pv: [pv],
  geo: [box],
  quotes: [quote],
  zones: ['2-8℃', '15-25℃', '干冰'].map((temperature) => ({
    id: temperature,
    temperature,
    name: temperature,
    enabled: '1',
    low: '',
    high: '',
    note: '',
  })),
};

describe('主数据的业务键和待维护状态', () => {
  it('内网 HTTP 没有 randomUUID 时仍能新增和复制主数据行', () => {
    vi.stubGlobal('crypto', { getRandomValues: crypto.getRandomValues.bind(crypto) });
    try {
      const row = blank('zones');
      expect(row.enabled).toBe('1');
      expect(row.id).toBeTruthy();
      expect(blank('zones', row).id).not.toBe(row.id);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('允许不同供应商或温区分别维护相同箱名和尺寸，按三键检查引用', () => {
    const otherSupplier = { ...box, supplier_id: '乙', id: 'b' };
    const otherZone = { ...box, temperature: '15-25℃', id: 'c' };
    const geo = [box, otherSupplier, otherZone];
    expect(issues('geo', geo, data).size).toBe(0);
    expect(suppliers({ ...data, geo })).toEqual(expect.arrayContaining(['甲', '乙']));
    expect(referenceWarning('geo', [otherSupplier, otherZone], data)).toBe('');
    expect(referenceWarning('geo', [box], data)).toContain('共 1 条');
    const unseen = { ...data, quotes: [] };
    const refs: [string, string, string, number][] = [
      [box.supplier_id, box.box_id, box.temperature, 1],
    ];
    expect(referenceWarning('geo', [box], unseen, refs)).toContain('共 1 条');
    expect(referenceWarning('geo', [box], unseen, refs, [quote])).toBe('');
    expect(referenceWarning('zones', [data.zones[0]], unseen, refs)).toContain('3 条');
    expect(referenceWarning('zones', [data.zones[0]], data)).toContain('3 条');
    expect(volume(box, 'geo')).toBe('12');
    const duplicates = issues('geo', [box, { ...box, id: 'd', inner_l_mm: '210' }], data);
    expect(duplicates.size).toBe(2);
  });

  it('缺尺寸可保存为待补，干冰无需虚构温度上下限', () => {
    for (const height_mm of ['0', '']) {
      const rows = [{ ...pv, height_mm }];
      expect(issues('pv', rows, data).size).toBe(0);
      expect(pending('pv', rows, data).get('pv')).toBe('待补尺寸');
      expect(volume(rows[0], 'pv')).toBe('—');
    }
    const geo = [{ ...box, inner_h_mm: '' }];
    expect(issues('geo', geo, data).size).toBe(0);
    expect(pending('geo', geo, data).get('geo')).toBe('待补尺寸');
    expect(pending('geo', [box], data).size).toBe(0);
    expect(issues('zones', [data.zones[2]], data).size).toBe(0);
  });

  it('报价需匹配有效箱型并填写正数线路时效', () => {
    for (const [duration_hours, status] of [
      ['24', undefined],
      ['36', undefined],
      ['120', undefined],
      ['', '待补时效'],
    ] as const) {
      const rows: Row[] = [{ ...quote, duration_hours }];
      expect(issues('quotes', rows, data).size).toBe(duration_hours ? 0 : 1);
      expect(issues('quotes', rows, { ...data, quotes: rows }).size).toBe(0);
      expect(pending('quotes', rows, data).get('q')).toBe(status);
    }
    for (const geo of [
      [{ ...box, supplier_id: '乙' }],
      [{ ...box, temperature: '15-25℃' }],
      [{ ...box, box_id: '28L' }],
    ]) {
      expect(pending('quotes', [quote], { ...data, geo }).get('q')).toBe('待补箱型');
    }
    expect(blank('geo').enabled).toBe('1');
    const disabled = [{ ...box, enabled: '0' }];
    expect(pending('quotes', [quote], { ...data, geo: disabled }).get('q')).toBe('箱型已停用');
    const geo = [{ ...box, inner_l_mm: '0' }];
    expect(pending('quotes', [quote], { ...data, geo }).get('q')).toBe('箱型待补尺寸');
  });

  it('单价最多三位小数，超出时提示修正并保留原始值', () => {
    const row = { ...quote, unit_price: '123.4567' };
    expect(issues('quotes', [row], data).get('q')?.unit_price).toContain('三位小数');
    expect(row.unit_price).toBe('123.4567');
    expect(issues('quotes', [{ ...quote, unit_price: '0' }], data).size).toBe(1);
  });

  it('拒绝不合法的数值及未启用温区', () => {
    const rows = [{ ...quote, unit_price: '-1', duration_hours: '-2', temperature: '未录入' }];
    expect(Object.keys(issues('quotes', rows, data).get('q')!)).toEqual(
      expect.arrayContaining(['unit_price', 'duration_hours', 'temperature']),
    );
    expect(issues('pv', [{ ...pv, length_mm: 'abc' }], data).get('pv')?.length_mm).toBeTruthy();
  });
});

describe('增量导入草稿', () => {
  it('提交业务字段与导入来源，保留温区编码，剔除临时 ID 和只读容积', () => {
    const zones = [{ ...data.zones[0], zone_id: 'Z01' }];
    const payload = serialize({ ...data, zones }, new WeakSet([quote]));
    expect(payload.imported_keys).toEqual({ quotes: ['["甲","苏州","杭州","2-8℃","12L"]'] });
    expect(payload.data.zones[0].zone_id).toBe('Z01');
    expect(Object.keys(payload.data.geo[0])).toEqual([
      'supplier_id',
      'box_id',
      'inner_l_mm',
      'inner_w_mm',
      'inner_h_mm',
      'temperature',
      'enabled',
    ]);
    expect(Object.keys(payload.data.pv[0])).toHaveLength(6);
    expect(Object.keys(payload.data.quotes[0])).toHaveLength(7);
    expect(payload.data.geo[0]).not.toHaveProperty('id');
    expect(payload.data.pv[0]).not.toHaveProperty('volume');
  });
  it('仅允许已存在的待补报价缺时效', () => {
    const row = { ...quote, duration_hours: '' };
    expect(reviewImport('quotes', [row], data).errors.get('q')?.duration_hours).toBe('必填项');
    const saved = { ...data, quotes: [row] };
    expect(reviewImport('quotes', [row], saved).errors.size).toBe(0);
    expect(reviewImport('quotes', [{ ...row, dest_city: '上海' }], saved).errors.size).toBe(1);
  });
  it('按五键匹配城市，保留三位小数、旧记录 ID 和未导入的记录，跳过相同内容', () => {
    const untouched = { ...quote, id: 'other', dest_city: '广州' };
    const changed = { ...quote, id: 'in', origin_city: '苏州市', unit_price: '123.457' };
    const added = { ...quote, id: 'new', dest_city: '上海市' };
    const copy = { ...added, id: 'copy', dest_city: '上海', unit_price: '123.4560' };
    const result = reviewImport('quotes', [changed, added, copy], {
      ...data,
      quotes: [quote, untouched],
    });
    expect(identity('quotes', changed)).toBe(identity('quotes', quote));
    expect(result).toMatchObject({ added: 1, updated: 1, skipped: 1 });
    expect(result.changes.get('in')).toEqual({ action: '更新', before: { unit_price: '123.456' } });
    expect(result.merge()).toEqual([added, { ...changed, id: quote.id }, untouched]);
    expect(quote.unit_price).toBe('123.456');
  });

  it('文件内冲突全部标红，删除冲突行后可重新核对，零与空值有区别', () => {
    const zero = { ...pv, id: 'a', width_mm: '0' };
    const blank = { ...pv, id: 'b', width_mm: '' };
    const result = reviewImport('pv', [zero, blank], data);
    expect(result.errors.size).toBe(2);
    expect(result.changes.get('a')?.action).toBe('冲突');
    expect(result.changes.get('b')?.action).toBe('冲突');
    expect(result.merge).toThrow();
    const resolved = reviewImport('pv', [blank], data);
    expect(resolved.errors.size).toBe(0);
    expect(resolved.merge()).toEqual([{ ...pv, width_mm: '' }]);
  });

  it('跳过重复文件，合并不会抹掉已编辑的草稿', () => {
    const edited = { ...box, inner_h_mm: '310' };
    const rows = [{ ...edited, id: 'upload', inner_h_mm: '310.00' }];
    const result = reviewImport('geo', rows, { ...data, geo: [edited] });
    expect(result).toMatchObject({ added: 0, updated: 0, skipped: 1 });
    expect(result.merge()[0]).toBe(edited);
  });
});

it.each(['0', ''])('仅提示原本有效的商品尺寸被 %s 覆盖', (width_mm) => {
  const incomplete = { ...pv, width_mm };
  expect(dimensionLossWarning([pv], [{ ...incomplete, sap_code: ' 10001 ' }])).toContain(
    '1 个 SAP 的有效尺寸将被零值或空值覆盖（10001）',
  );
  expect(dimensionLossWarning([incomplete], [incomplete])).toBe('');
  expect(dimensionLossWarning([pv], [pv, { ...incomplete, sap_code: '20002' }])).toBe('');
  expect(dimensionLossWarning([pv], [])).toBe('');
});

it('预览阻止覆盖已停用的报价和箱型，允许改为新业务键', () => {
  const disabled = { ...quote, _disabled: identity('quotes', quote) };
  const parked = reviewImport('quotes', [disabled], { ...data, quotes: [] });
  expect(parked.changes.get(quote.id)?.action).toBe('冲突');
  expect(parked.errors.get(quote.id)?.box_id).toContain('停用');
  const changed = reviewImport('quotes', [{ ...disabled, dest_city: '南京' }], {
    ...data,
    quotes: [],
  });
  expect(changed.changes.get(quote.id)?.action).toBe('新增');
  const inactive = reviewImport('geo', [box], { ...data, geo: [{ ...box, enabled: '0' }] });
  expect(inactive.changes.get(box.id)?.action).toBe('冲突');
});

it('箱型停用仍保留校验，待补计数和资格按当前开关重新计算', () => {
  const status = (r: Row) =>
    calculationStatus('geo', r, issues('geo', [r], data), pending('geo', [r], data));
  const disabled = { ...box, enabled: '0', inner_l_mm: '0' };
  expect(enabledLabel(disabled, box)).toBe('待停用');
  expect(enabledLabel(disabled, disabled)).toBe('已停用');
  expect(enabledLabel(box, disabled)).toBe('待启用');
  expect(enabledLabel(box, box)).toBe('已启用');
  expect(pending('geo', [disabled], data).size).toBe(0);
  expect(status(disabled)).toBe('不参与');
  expect(status({ ...disabled, enabled: '1' })).toBe('待补尺寸');
  const invalid = { ...disabled, inner_l_mm: 'abc' };
  expect(issues('geo', [invalid], data).size).toBe(1);
  expect(status(invalid)).toBe('不参与');
  expect(status({ ...invalid, enabled: '1' })).toBe('待修正');
  expect(status(box)).toBe('可用');
});
it('按登录模式、表类型及新增和导入上下文区分移除能力', () => {
  for (const tab of ['zones', 'geo', 'pv', 'quotes'] as const) {
    const row = { id: tab + '0' };
    expect(removalAction(tab, row, true)).toBe(['pv', 'quotes'].includes(tab) ? '停用' : null);
    expect(removalAction(tab, row, false)).toBe('删除');
    expect(removalAction(tab, blank(tab), true)).toBe('删除新增行');
    expect(removalAction(tab, row, true, true)).toBe('从本次导入移除');
  }
});
