/* eslint-disable */
/**
 * 工作台 v8 批量编排「函数级运行」验证（不依赖浏览器、不联网）。
 *
 * 从 workbench.html 原样抽出 batchApply / batchSave，配 DOM/网络桩后真的跑一遍：
 *   - 按温区批量箱型：多温区票两段一起改；无该温区/供应商不提供该箱型的票跳过并计原因；
 *   - 按温区批量箱数：只改指定温区，其他段保持；
 *   - 批量保存：只保存 dirty/blocked，按真实成败计数，失败订单可定位。
 */
const fs = require('fs');
const path = require('path');

const ROOT = __dirname;
const HTML = fs.readFileSync(path.join(ROOT, 'workbench.html'), 'utf8');
const RESULTS = [];

function chk(id, name, cond, detail) {
  RESULTS.push({ id, name, pass: !!cond, detail: String(detail === undefined ? '' : detail) });
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${id} ${name} :: ${detail === undefined ? '' : detail}`);
  return !!cond;
}
function extractFn(name) {
  const key = 'function ' + name + '(';
  let i = HTML.indexOf('async ' + key);
  if (i < 0) i = HTML.indexOf(key);
  if (i < 0) throw new Error('未找到函数 ' + name);
  let j = HTML.indexOf('{', i), depth = 0, k = j;
  for (; k < HTML.length; k++) {
    if (HTML[k] === '{') depth++;
    else if (HTML[k] === '}') { depth--; if (depth === 0) { k++; break; } }
  }
  return HTML.slice(i, k);
}

const S = {
  sim: { order_blocks: [], all_suppliers: ['S1', 'S2'] },
  blocks: {}, picked: new Set(),
  batch: { running: false, done: 0, total: 0, ok: 0, skip: 0, fail: 0, cancel: false },
  stale: false, lastCost: null, releases: {},
};
const els = {};
function $(id) {
  if (!els[id]) els[id] = { value: '', textContent: '', innerHTML: '', style: {}, disabled: false };
  return els[id];
}
function blockOf(oid) { return (S.sim.order_blocks || []).find(b => b.order_id === oid) || null; }
const calls = { recalc: [], save: [], reports: [], toasts: [] };
let recalcResult = {};
let saveResult = {};
function recalcOrder(oid, segs, sid, opts) {
  calls.recalc.push({ oid, segs: JSON.parse(JSON.stringify(segs || [])), sid: sid || '', opts: opts || {} });
  return Promise.resolve(recalcResult[oid] !== false);
}
function saveOneOrder(oid, opts) {
  calls.save.push({ oid, opts: opts || {} });
  return Promise.resolve(saveResult[oid] || { ok: true });
}
function batchHint() {}
function renderBatchReport(text, failed) { calls.reports.push({ text, failed: (failed || []).slice() }); }
function refreshSummaryUI() {}
function toast(m, bad) { calls.toasts.push([m, bad]); }

const SRC = extractFn('batchApply') + '\n' + extractFn('batchSave');
const M = new Function('S', '$', 'blockOf', 'recalcOrder', 'saveOneOrder',
  'batchHint', 'renderBatchReport', 'refreshSummaryUI', 'toast',
  SRC + '\nreturn {batchApply,batchSave};')(S, $, blockOf, recalcOrder, saveOneOrder,
  batchHint, renderBatchReport, refreshSummaryUI, toast);

function mkBlock(oid, zones) {
  return {
    order_id: oid, plan_no: oid, supplier_id: 'S2',
    supplier_options: [{ supplier_id: 'S2' }],
    segments: zones.map(([zid, box], i) => ({
      unit_id: oid + '#' + zid, zone_id: zid, zone_label: zid, box_id: box,
      n_boxes: 1, editable: true, row_start: i + 1, row_span: 1,
      box_options: [{ box_id: box, has_rate: true },
                    { box_id: 'BX56', has_rate: zid !== 'Z_2_8' || oid !== 'C' },
                    { box_id: 'BX130', has_rate: false }],
    })),
    status: { text: '完整', complete: true, manual_released: false },
  };
}

async function main() {
  console.log('\n=== G8-1 批量箱型（按温区） ===');
  S.sim.order_blocks = [
    mkBlock('A', [['Z_2_8', 'BX28']]),
    mkBlock('B', [['Z_2_8', 'BX28'], ['Z_15_25', 'BX70']]),
    mkBlock('C', [['Z_2_8', 'BX70']]), // BX56 报价标记为 false，但供应商提供该箱型
    mkBlock('D', []),                  // 无可用箱型段
  ];
  // E：供应商不提供 BX56 → 应跳过并给「该供应商无此箱型」
  const E = mkBlock('E', [['Z_2_8', 'BX70']]);
  E.segments[0].box_options = [{ box_id: 'BX70', has_rate: true }];
  S.sim.order_blocks.push(E);
  S.picked = new Set(['A', 'B', 'C', 'D', 'E']);
  $('bZone').value = ''; $('bBox').value = 'BX56'; $('bQty').value = ''; $('bSup').value = '';
  calls.recalc.length = 0;
  await M.batchApply('box');
  chk('G8-1', '批量箱型：A/B/C 成功（B 两段一起改），D/E 跳过',
    S.batch.ok === 3 && S.batch.skip === 2, `ok=${S.batch.ok} skip=${S.batch.skip}`);
  const bCall = calls.recalc.find(c => c.oid === 'B');
  chk('G8-2', '多温区票 B 一次提交两段，且都用 BX56',
    bCall && bCall.segs.length === 2 && bCall.segs.every(x => x.box_id === 'BX56'),
    JSON.stringify(bCall && bCall.segs));
  const reasonText = calls.reports[0].text;
  chk('G8-3', '跳过原因给出「该供应商无此箱型 / 无可用箱型段」',
    /该供应商无此箱型/.test(reasonText) && /无可用箱型段/.test(reasonText), reasonText);

  console.log('\n=== G8-2 批量箱数（按温区） ===');
  S.sim.order_blocks = [
    mkBlock('A', [['Z_2_8', 'BX28']]),
    mkBlock('B', [['Z_2_8', 'BX28'], ['Z_15_25', 'BX70']]),
  ];
  S.picked = new Set(['A', 'B']);
  $('bZone').value = ''; $('bQtyZone').value = 'Z_15_25'; $('bQty').value = '3';
  calls.recalc.length = 0;
  await M.batchApply('qty');
  chk('G8-4', '批量箱数只改 Z_15_25：A 跳过、B 成功',
    S.batch.ok === 1 && S.batch.skip === 1, `ok=${S.batch.ok} skip=${S.batch.skip}`);
  const bCall2 = calls.recalc.find(c => c.oid === 'B');
  chk('G8-5', 'B 两段都提交，Z_2_8 保持 1 箱、Z_15_25 改为 3 箱',
    bCall2 && bCall2.segs.length === 2
    && bCall2.segs.find(x => x.zone_id === 'Z_2_8').n_boxes === 1
    && bCall2.segs.find(x => x.zone_id === 'Z_15_25').n_boxes === 3,
    JSON.stringify(bCall2 && bCall2.segs));

  console.log('\n=== G8-3 批量保存真实成败 ===');
  S.sim.order_blocks = [mkBlock('A', [['Z_2_8', 'BX28']]), mkBlock('B', [['Z_2_8', 'BX28']])];
  S.picked = new Set(['A', 'B']);
  S.blocks = { A: { state: 'dirty' }, B: { state: 'dirty' } };
  saveResult = { A: { ok: true }, B: { ok: false, error: '该线路无报价' } };
  calls.save.length = 0;
  await M.batchSave();
  chk('G8-6', '批量保存：成功 1 / 失败 1，失败订单进入报告',
    S.batch.ok === 1 && S.batch.fail === 1
    && /失败/.test(calls.reports[calls.reports.length - 1].text),
    `ok=${S.batch.ok} fail=${S.batch.fail}`);
  chk('G8-7', '批量保存逐票串行、按接口真实结果计数',
    calls.save.length === 2 && calls.save.every(x => x.opts.batch === true),
    JSON.stringify(calls.save));

  console.log('\n=== G8-4 人工指定弹窗运行时（多温区不被强制成第一个温区） ===');
  const smSrc = extractFn('manualNeedsPrice') + '\n' + extractFn('saveManual');
  const manual = { segs: [], hints: [] };
  S.sim.order_blocks = [{ order_id: 'M1', plan_no: 'M1' }];
  S.blocks = { M1: { state: 'clean' } };
  const SM = new Function('S', '$', 'blockOf', 'recalcOrder', 'closeManual', 'toast',
    smSrc + '\nreturn {manualNeedsPrice,saveManual};')(
    S, $, blockOf,
    (oid, segs, sid, opts) => { manual.segs.push({ oid, segs: (opts.manual || {}).segments, sid, opts }); return Promise.resolve(true); },
    () => {}, () => {});
  S.manual = {
    oid: 'M1', assign: { missing_fields: [], requires_price_by_supplier: { S2: false },
      box_by_supplier: { S2: { Z_2_8: [{ box_id: 'BX28', has_rate: true }],
        Z_15_25: [{ box_id: 'BX28', has_rate: true }] } } },
    supplier: 'S2', needCity: false, needZone: false, city: '', price: '',
    manual: { source: '人工指定' },
    rows: [{ zone_id: 'Z_2_8', zone_label: '2-8℃', box_id: 'BX28', n_boxes: 1 },
           { zone_id: 'Z_15_25', zone_label: '15~25℃', box_id: 'BX28', n_boxes: 2 }],
  };
  $('mCity').value = ''; $('mPrice').value = '';
  await SM.saveManual();
  chk('G8-8', '多温区两行各自 zone_id 提交，不再都是第一个温区',
    manual.segs.length === 1
    && manual.segs[0].segs.map(x => x.zone_id).join(',') === 'Z_2_8,Z_15_25',
    JSON.stringify(manual.segs));
  chk('G8-9', '人工保存走 manualApply（A 档无单价，unit_price 为空）',
    manual.segs[0].opts.manualApply === true
    && manual.segs[0].segs.every(x => x.unit_price === ''),
    JSON.stringify(manual.segs[0].opts));

  manual.segs.length = 0;
  S.manual.rows[1].n_boxes = 0;
  await SM.saveManual();
  chk('G8-10', '任一行箱数为 0 → 不发请求并提示「箱数必须是正整数」',
    manual.segs.length === 0 && /箱数必须是正整数/.test($('manualHint').textContent),
    $('manualHint').textContent);

  manual.segs.length = 0;
  S.manual.rows[1].n_boxes = 2;
  S.manual.manual = { source: '人工填写单价' };
  $('mPrice').value = '500';
  await SM.saveManual();
  chk('G8-11', 'B 档保留人工单价：两段 unit_price 都是 500',
    manual.segs.length === 1 && manual.segs[0].segs.every(x => x.unit_price === '500'),
    JSON.stringify(manual.segs[0] && manual.segs[0].segs));

  const passed = RESULTS.filter(r => r.pass).length;
  const total = RESULTS.length;
  console.log('\n' + '='.repeat(70));
  console.log(`  v8 批量运行专项: ${passed}/${total} ${passed === total ? '全绿' : '有失败'}`);
  console.log('='.repeat(70));
  fs.mkdirSync(path.join(ROOT, 'output'), { recursive: true });
  fs.writeFileSync(path.join(ROOT, 'output', 'qa_v8_batch_results.json'),
    JSON.stringify({ passed, total, results: RESULTS }, null, 1));
  process.exit(passed === total ? 0 : 1);
}

main().catch(e => { console.error(e); process.exit(1); });
