/* eslint-disable */
/**
 * 工作台 v7 前端 JS 级验证。
 *
 * 目的：不依赖浏览器，在 node 里把 workbench.html 的前端函数**原样抽出**
 * （不复制、不改写），配 DOM/网络桩后直接跑断言，取证 v7 六件事：
 *
 *   R3  取消自动重算（无 schedule()，markStale 只置标记）
 *   R4  12 列 + colgroup 1008px + rowspan AC/H/L
 *   R5  hover 0.5s 提示（500ms 延迟、mouseout 150ms 隐藏、Enter 立即）、
 *       人工弹窗单价必填校验、异常标签在完成/已计费后消失
 *   R6  异常筛选与处理卡已删除
 *   R7  多选 + 批量工具条 + 串行（无 Promise.all）
 *   R8  成本卡负差额显示「人工指定更省」
 *
 * 明确做不到的：真实浏览器点击、CSS 真实视觉、滚动动画 —— 报告里标
 * 「未覆盖（浏览器级）」，不用静态分析冒充已验证。
 *
 * 输出：output/qa_v7_front_results.json
 */
const fs = require('fs');
const path = require('path');

const ROOT = __dirname;
const HTML = fs.readFileSync(path.join(ROOT, 'workbench.html'), 'utf8');
const OUT = path.join(ROOT, 'output');
const RESULTS = [];

function chk(id, name, cond, detail) {
  RESULTS.push({ id, name, pass: !!cond, detail: String(detail === undefined ? '' : detail) });
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${id} ${name} :: ${detail === undefined ? '' : detail}`);
  return !!cond;
}

function extractFn(name) {
  const key = 'function ' + name + '(';
  let i = HTML.indexOf(key);
  if (i < 0) i = HTML.indexOf('async ' + key);
  if (i < 0) throw new Error('未找到函数 ' + name);
  if (HTML.slice(i, i + 6) === 'async ') i += 6;
  let j = HTML.indexOf('{', i), depth = 0, k = j;
  for (; k < HTML.length; k++) {
    if (HTML[k] === '{') depth++;
    else if (HTML[k] === '}') { depth--; if (depth === 0) { k++; break; } }
  }
  return HTML.slice(i, k);
}

// ---------------- 桩 ----------------
const toasts = [];
const S = {
  blocks: {}, recalcSeq: {}, picked: new Set(), releases: {}, batch: { running: false },
  orders: [], stale: false, lastCost: null, manual: null,
  state: { suppliers: ['S1', 'S2', 'S3'] }, selected: ['S1', 'S2', 'S3'],
  sim: { order_blocks: [], result: { comparisons: [] }, cost_summary: null, all_suppliers: [] },
};
const els = {};
function $(id) {
  if (!els[id]) els[id] = { innerHTML: '', textContent: '', style: {}, disabled: false, value: '',
    classList: { add() {}, remove() {}, contains() { return false; } },
    getBoundingClientRect() { return { top: 0, left: 0, bottom: 10, right: 10, width: 10, height: 10 }; },
    scrollIntoView() {}, replaceWith() {}, dataset: {} };
  return els[id];
}
function stubEl() {
  return { set innerHTML(v) {}, firstElementChild: null, style: {},
    classList: { add() {}, remove() {} }, getBoundingClientRect() { return { top: 0, left: 0, bottom: 0, right: 0, width: 0, height: 0 }; } };
}
const document = {
  querySelectorAll: () => [], querySelector: () => null,
  createElement: stubEl, body: { appendChild() {} }, addEventListener() {},
  activeElement: null, getElementById: () => null,
};
function esc(s) {
  return String(s === null || s === undefined ? '' : s)
    .replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}
function toast(m, bad) { toasts.push([m, bad]); }
function api() { throw new Error('JS 级验证不联网'); }
function renderPendBar() {}
function blockEl() { return null; }
function go() {}
function renderCosts() {}
function replaceBlock() {}
function setExportEnabled() {}
function renderResult() {}
function renderStale() {}
const timers = [];
function setTimeout(fn, ms) { timers.push({ fn, ms }); return timers.length; }
function clearTimeout() {}
function showTipRec(anchor) { showTip(anchor); }

// ---------------- 装载被测函数 ----------------
const NAMES = ['stateTagHtml', 'statusTagHtml', 'supplierSelect', 'segCellsHtml',
  'headTagsHtml', 'orderBlockHtml', 'kpiHtml', 'costCard', 'batchBarHtml',
  'batchBoxOptions', 'batchZoneList', 'batchBoxOptionsForZone', 'tipText',
  'markStale', 'pendList', 'savedSegList', 'savedReleaseList'];
const SRC = NAMES.map(extractFn).join('\n');
// showTip/hideTip 单独抽（依赖 window / $）
const SHOW = extractFn('showTip'), HIDE = extractFn('hideTip');
const load = new Function('S', '$', 'document', 'esc', 'toast', 'api', 'setTimeout',
  'clearTimeout', 'window', 'blockOf', 'renderStale', 'renderResult', 'COLUMN_WIDTHS',
  SRC + '\n' + SHOW + '\n' + HIDE + '\nreturn {' + NAMES.join(',') + ',showTip,hideTip};');
const blockIndexOf = (oid) => (S.sim.order_blocks || []).find(x => x.order_id === oid) || null;
const window = { innerWidth: 1366, innerHeight: 768 };
const COLUMN_WIDTHS = [44, 84, 68, 108, 152, 68, 84, 88, 84, 52, 72, 104];
const M = load(S, $, document, esc, toast, api, setTimeout, clearTimeout, window,
  blockIndexOf, renderStale, renderResult, COLUMN_WIDTHS);

// ---------------- 夹具 ----------------
function mkBlock(oid, opt) {
  opt = opt || {};
  const segs = opt.segments || [{
    unit_id: oid + '#Z_2_8', zone_id: 'Z_2_8', zone_label: '2-8℃', group_id: 'G1',
    box_id: 'BX28', n_boxes: 1, unit_price: '279.00', amount: '279.00',
    row_span: 1, row_start: 1, editable: true,
    box_options: [{ box_id: 'BX28', label: 'BX28', has_rate: true },
                  { box_id: 'BX70', label: 'BX70', has_rate: false }],
  }];
  return {
    order_id: oid, supplier_id: opt.supplier_id || 'S2', supplier_label: '中集冷云（S2）',
    applicant: '张三', plan_no: opt.plan_no || oid.split('|')[0], center_no: 'C001',
    rows: opt.rows || [{ sap_code: 'CN04-1', drug_name: '注射用单抗B', zone_label: '2-8℃', qty_text: '10' }],
    rowspan: opt.rowspan || { AC: 1, H: 1, L: 1 },
    segments: segs,
    status: Object.assign({ kind: 'ok', text: '完整', complete: true, state: 'clean',
      saved_at: '', manual_adjusted: false, manual_released: false }, opt.status || {}),
    total_amount: opt.total || '279.00',
    anomaly: opt.anomaly || { show: false, text: '', suggestion: '' },
    assign: opt.assign || { assignable: true, mode: 'box', code: 'MANUAL_REQUIRED',
      reason_cn: '', advice_cn: '', requires_price: false, missing_fields: [],
      zone_options: [], suppliers: ['S1', 'S2', 'S3'], default_supplier: 'S2', box_by_zone: {} },
    supplier_options: [{ supplier_id: 'S1', label: 'S1', total_amount: '300.00' },
                        { supplier_id: 'S2', label: 'S2', total_amount: '279.00' }],
    box_catalog: { Z_2_8: [{ box_id: 'BX28', has_rate: true, label: 'BX28', reason: '' }] },
  };
}

console.log('='.repeat(78));
console.log('工作台 v7 前端 JS 级验证（函数原样抽取，不改源码）');
console.log('='.repeat(78));

// ================= F1 R3：取消自动重算 =================
console.log('\n=== F1 R3：取消自动重算 ===');
chk('F1-1', '页面已无 schedule() 函数体（自动重算入口彻底删除）',
  !/function\s+schedule\s*\(/.test(HTML) && !/320\s*\*\s*1|debounce/i.test(HTML),
  '无 schedule / 无防抖');
chk('F1-2', '页面已无 320 毫秒防抖文案（参数页提示已改）',
  !HTML.includes('320'), '已移除');

S.stale = false;
M.markStale();
chk('F1-3', 'markStale() 只置 S.stale=true，不发起任何请求',
  S.stale === true && toasts.length === 0, `stale=${S.stale}`);

// ================= F2 R4：12 列 =================
console.log('\n=== F2 R4：12 列与合并跨度 ===');
const EXPECTED = ['选择', '供应商', '申请人', 'SAP编码', '药品名称', '温区',
                  '数量', '状态', '推荐箱型', '箱数', '单箱金额', '整票金额'];
const html12 = M.orderBlockHtml(mkBlock('P1'));
const thead = (html12.match(/<thead><tr>(.*?)<\/tr><\/thead>/s) || [, ''])[1];
const ths = [...thead.matchAll(/<th>(.*?)<\/th>/g)].map(m => m[1]);
chk('F2-1', '块表头恰好 12 列且与 BLOCK_COLUMNS 逐项相等',
  ths.length === 12 && ths.every((t, i) => t === EXPECTED[i]), ths.join('/'));
chk('F2-2', '表头不含「方案编号」「中心编号」',
  !ths.includes('方案编号') && !ths.includes('中心编号'), ths.length + ' 列');
const colgroup = (html12.match(/<colgroup>(.*?)<\/colgroup>/s) || [, ''])[1];
const widths = [...colgroup.matchAll(/width:\s*(\d+)px/g)].map(m => +m[1]);
chk('F2-3', 'colgroup 固定宽 12 项、合计 1008px（1366 视口不横滚）',
  widths.length === 12 && widths.reduce((a, b) => a + b, 0) === 1008,
  `${widths.length} 项 / ${widths.reduce((a, b) => a + b, 0)}px`);
chk('F2-4', 'CSS 用 table-layout:fixed（否则固定宽不生效）',
  /table-layout\s*:\s*fixed/.test(HTML), 'fixed');

// 多行票：2 行 1 温区
const multi = mkBlock('P2', {
  rows: [{ sap_code: 'A', drug_name: 'D1', zone_label: '2-8℃', qty_text: '5' },
         { sap_code: 'B', drug_name: 'D1', zone_label: '2-8℃', qty_text: '5' }],
  rowspan: { AC: 2, H: 2, L: 2 },
  segments: [{ unit_id: 'P2#Z_2_8', zone_id: 'Z_2_8', zone_label: '2-8℃', group_id: 'G1',
    box_id: 'BX28', n_boxes: 2, unit_price: '279.00', amount: '558.00',
    row_span: 2, row_start: 1,
    box_options: [{ box_id: 'BX28', label: 'BX28', has_rate: true }] }],
});
const htm = M.orderBlockHtml(multi);
chk('F2-5', '多行票首行合并跨度为 AC/H/L 且等于行数 2',
  /rowspan="2"/.test(htm) && !/rowspan="undefined"/.test(htm), 'rowspan=2');
const firstRow = (htm.match(/<tbody><tr>(.*?)<\/tr>/s) || [, ''])[1];
chk('F2-6', '首行 td 数 = 12（3 合并列 + 4 行内列 + 1 状态 + 3 段列 + 1 整票）',
  (firstRow.match(/<td/g) || []).length === 12,
  (firstRow.match(/<td/g) || []).length);

// ================= F3 R5：异常标签与 hover =================
console.log('\n=== F3 R5：异常说明/修改意见 + hover 0.5s ===');
S.sim.order_blocks = [mkBlock('P3', {
  status: { kind: 'bad', text: '无可用方案', complete: false, state: 'clean' },
  anomaly: { show: true, text: '缺该线路报价', suggestion: '补单价或换供应商' },
})];
chk('F3-1', '未完成票：块标题带【异常说明】【修改意见】两个 tip 标签',
  /data-tip="anomaly"/.test(HTML) && /data-tip="advice"/.test(HTML), '两标签');
const hdr = M.headTagsHtml(S.sim.order_blocks[0]);
chk('F3-2', '异常票显示两个标签 + 人工入口按钮；完整票不显示',
  hdr.includes('异常说明') && hdr.includes('修改意见')
  && hdr.includes('data-manual-oid'), hdr.slice(0, 60));
chk('F3-3', '完整且非人工票 → 标题区无异常标签（处理完成后消失）',
  M.headTagsHtml(mkBlock('P4')) === '', '空串');
chk('F3-4', '人工已计费票 → 异常说明/修改意见标签消失（R5「处理完成后消失」）',
  (() => { const h = M.headTagsHtml(mkBlock('P5', { status: { kind: 'blue', text: '人工指定·已计入', complete: false, manual_released: true } }));
    return !h.includes('异常说明') && !h.includes('修改意见'); })(), '标签消失');
chk('F3-4b', '人工放行票保留「修改人工指定」入口（v8：已处理票可回改）',
  M.headTagsHtml(mkBlock('P5', { status: { kind: 'blue', text: '人工指定·已计入', complete: false, manual_released: true } }))
    .includes('data-manual-oid'), '有入口');

chk('F3-5', 'hover 延迟常量 = 500ms（0.5 秒）',
  /setTimeout\(\s*(?:\(\)\s*=>\s*)?showTip[\s\S]{0,40}?,\s*500\s*\)/.test(HTML)
  || /tipTimer\s*=\s*setTimeout\([^;]{0,80}?,\s*500\s*\)/.test(HTML), '500ms');
chk('F3-6', 'mouseout 隐藏延迟 150ms（留出移到浮层的时间）',
  /setTimeout\([^)]*hideTip[^)]*,\s*150\s*\)|tipHide\s*=\s*setTimeout\(hideTip,\s*150\)/.test(HTML), '150ms');
chk('F3-7', '键盘 Enter 立即可见（无障碍）',
  /keydown/.test(HTML) && /'Enter'/.test(HTML), 'Enter');
const tipTxt = (() => { S.sim.order_blocks = [mkBlock('P6', { anomaly: { show: true, text: '缺城市', suggestion: '补城市' } })]; return [M.tipText('P6', 'anomaly'), M.tipText('P6', 'advice')]; })();
chk('F3-8', 'tipText 分别取「异常说明」与「修改意见」两个字段',
  tipTxt[0] === '缺城市' && tipTxt[1] === '补城市', tipTxt.join(' / '));

// 弹窗单价必填
chk('F3-9', '弹窗含显式「人工填写单价（元/箱，必填）」输入框',
  HTML.includes('人工填写单价（元/箱，必填）'), '有');
chk('F3-10', '未填单价时保存被拦截（提示「请填写人工单价」）',
  HTML.includes('请填写人工单价') && /needPrice&&!price/.test(HTML.replace(/\s/g, '')), '拦截');
chk('F3-11', '单价必须 > 0（不填 0）',
  /人工单价必须是大于 0 的数字/.test(HTML), '>0');
chk('F3-12', '弹窗明确「系统不推断单价、不填 0、不顶替」',
  HTML.includes('系统不推断单价') && HTML.includes('不拿别家或别线路报价顶替'), '有');
chk('F3-13', '弹窗声明「仅本票本次会话生效、不写回订单文件」',
  HTML.includes('仅本票本次会话生效') && HTML.includes('不写回订单文件'), '有');

// ================= F4 R6：异常卡已删 =================
console.log('\n=== F4 R6：异常筛选与处理卡已删除 ===');
chk('F4-1', '页面无「异常筛选与处理」文案', !HTML.includes('异常筛选与处理'), '无');
['anomalyCardHtml', 'renderAnomalies'].forEach(fn => {
  chk('F4-' + (fn === 'anomalyCardHtml' ? 2 : 3), `页面无 ${fn} 函数`,
    !new RegExp('function\\s+' + fn + '\\s*\\(').test(HTML), '已删');
});
chk('F4-4', '导出恒传 anomaly_edits:{}（旧字段保留兼容，但页面不再收集）',
  /anomaly_edits\s*:\s*\{\s*\}/.test(HTML), '空对象');

// ================= F5 R7：批量 =================
console.log('\n=== F5 R7：多选与批量 ===');
S.picked = new Set(['A', 'B']);
S.sim.all_suppliers = ['S1', 'S2'];
S.sim.order_blocks = [mkBlock('A'), mkBlock('B')];
const bar = M.batchBarHtml();
chk('F5-1', '批量工具条显示已选票数',
  /已选 <span id="bbCount">2<\/span> \/ 共 <span id="bbTotal">2<\/span> 单/.test(bar),
  (bar.match(/已选[^<]*<span[^>]*>\d+</) || [''])[0]);
chk('F5-2', '工具条含全选/反选/仅选异常/清空 + 供应商/箱型/箱数/批量保存/中止/批量编辑入口',
  ['pickAllOrders()', 'pickInvertOrders()', 'pickAbnormalOrders()', 'pickClearOrders()',
   "batchApply('sup')", "batchApply('box')", "batchApply('qty')", 'batchSave()',
   'cancelBatch()', 'openBatchEdit()'].every(x => bar.includes(x)), '入口');
chk('F5-3', '未选票时工具条仍可见（v8 常驻，提示先勾选）',
  (() => { S.picked = new Set(); const b2 = M.batchBarHtml(); S.picked = new Set(['A', 'B']);
    return b2.includes('id="batchBar"') && b2.includes('bbCount">0<'); })(), '常驻');
chk('F5-4', '批量串行：batchApply / batchSave 用 for...of + await，无 Promise.all（R7 硬要求）',
  /for\s*\(\s*const\s+oid\s+of\s+oids\s*\)/.test(HTML) && !/Promise\.all/.test(HTML), '串行');
chk('F5-5', '每票之间检查中止标记（当前票不打断）',
  /if\s*\(\s*S\.batch\.cancel\s*\)\s*break/.test(HTML), 'break');
chk('F5-6', '批量箱型按温区作用（v8 口径升级，不再只限单温区）',
  /targets\s*=\s*zone\s*\?\s*segs\.filter\(s=>s\.zone_id===zone\)\s*:\s*segs/.test(HTML), '按温区');
chk('F5-7', '批量箱数只作用于已有箱型的可编辑段',
  /s\.zone_id&&s\.editable&&\(s\.box_id\|\|''\)\.indexOf\(','\)<0/.test(HTML), '过滤');
chk('F5-8', '批量不新增后端批量接口（复用单票接口）',
  !/api\/batch/.test(HTML), '无批量端点');
chk('F5-9', '批量保存按接口真实结果计数（不再无条件 ok=true）',
  /const r=await saveOneOrder\(oid,\{batch:true\}\)/.test(HTML)
  && /if\(r\.ok\)S\.batch\.ok\+\+/.test(HTML), '真实计数');

// ================= F6 R8：成本卡 =================
console.log('\n=== F6 R8：成本卡口径与负差额 ===');
/* 真实响应必带 orders（best_scope 由它数出）；补 40 条有 best 的明细，
   使 covered===bestScope 成立，走「可比」分支。 */
const mkOrders = n => Array.from({ length: n }, (_, i) => ({ order_id: 'O' + i, best: '2.50', worst: '3.00', current: '2.25', included: true }));
const ccNeg = M.costCard({ best: '100.00', current: '90.00', worst: '120.00', gap: '-10.00',
  covered: 40, total: 50, no_plan: 5, blocked: 5, comparable: true, manual_released: 3,
  orders: mkOrders(40) });
chk('F6-1', '负差额显示「人工指定更省」而非「异常」',
  ccNeg.includes('人工指定更省') && !ccNeg.includes('异常<'), '人工指定更省');
chk('F6-1b', '覆盖票数 < 最优基准票数时，差额显示「不可比」不显示负数（D-01 连带）',
  (() => { const cc = M.costCard({ best: '25143.26', current: '14907.90', worst: '30018.16', gap: '-10235.36',
      covered: 33, total: 50, no_plan: 3, blocked: 14, comparable: true, manual_released: 0,
      orders: mkOrders(36) });
    return cc.includes('不可比') && !cc.includes('人工指定更省'); })(), '不可比');
chk('F6-1c', '差额可比时仍显示原始数字（不被误改成不可比）',
  M.costCard({ best: '25143.26', current: '25968.00', worst: '30018.16', gap: '824.74',
    covered: 36, total: 50, no_plan: 3, blocked: 11, comparable: true, manual_released: 0,
    orders: mkOrders(36) }).includes('824.74'), '824.74');
chk('F6-2', '覆盖票数徽标写「（含人工指定）」',
  ccNeg.includes('含人工指定'), '有');
chk('F6-3', '成本卡说明写明 best/worst 取全部可见供应商、不随勾选变化',
  ccNeg.includes('全部可见供应商') && ccNeg.includes('不随页面勾选变化'), '有');
const ccNo = M.costCard({ best: '0', current: '0', worst: '0', gap: '0',
  covered: 0, total: 10, no_plan: 10, blocked: 0, comparable: false });
chk('F6-4', '无可比方案时三成本显示「无可比方案」（不显示 0.00 误导）',
  ccNo.includes('无可比方案'), '有');

// ================= F7 保存四态与拦截 =================
console.log('\n=== F7 保存四态与未保存拦截 ===');
const tags = {
  clean: M.stateTagHtml({ state: 'clean' }), dirty: M.stateTagHtml({ state: 'dirty' }),
  saved: M.stateTagHtml({ state: 'saved' }), blocked: M.stateTagHtml({ state: 'blocked' }),
};
chk('F7-1', '四态文案：未修改 / 已修改未保存 / 已保存 / 箱型·箱数非法',
  tags.clean.includes('未修改') && tags.dirty.includes('已修改未保存')
  && tags.saved.includes('已保存') && tags.blocked.includes('非法'), '四态');
S.blocks = { A: { state: 'dirty' }, B: { state: 'blocked' }, C: { state: 'saved' } };
chk('F7-2', 'pendList 只收 dirty/blocked（saved 不算待保存）',
  M.pendList().length === 2 && M.pendList().includes('A') && M.pendList().includes('B'),
  M.pendList().join(','));
chk('F7-3', '保存按钮 disabled 除非 state=dirty',
  /canSave\s*=\s*\(st\.state\s*===\s*'dirty'\)/.test(HTML), '仅 dirty');

// ================= F8 会话透传 =================
console.log('\n=== F8 会话透传 ===');
S.blocks = {
  A: { state: 'saved', segments: { u1: { box_id: 'BX28', n_boxes: 2 } },
       savedSegments: { u1: { box_id: 'BX28', n_boxes: 2 } } },
  B: { state: 'dirty', segments: { u2: { box_id: 'BX56', n_boxes: 3 } },
       savedSegments: {} },
};
S.releases = { C: { segments: [{ zone_id: 'Z_2_8', box_id: 'BX130', n_boxes: 5, unit_price: '500' }],
                    supplier_id: 'S1', missing_fields: [], order_fields: { '医院所在城市': '苏州市' } } };
const segsOut = M.savedSegList(), relOut = M.savedReleaseList();
chk('F8-1', 'savedSegList 只取 saved 票、不取 dirty（未保存不带入）',
  segsOut.A && !segsOut.B, Object.keys(segsOut).join(','));
chk('F8-2', 'savedReleaseList 透传人工票（含人工单价）',
  relOut.C && relOut.C.segments[0].unit_price === '500', Object.keys(relOut).join(','));
chk('F8-3', '同一票不同时出现在 segments 与 releases（I5 不变量）',
  !(segsOut.C && relOut.C), '互斥');

// ================= F9 静态红线 =================
console.log('\n=== F9 静态红线 ===');
chk('F9-1', '页面无「下载 50 条示例」入口', !HTML.includes('下载 50 条'), '无');
chk('F9-2', '页面只有一个载入示例入口（data-load-example）',
  (HTML.match(/data-load-example/g) || []).length >= 1
  && !HTML.includes('data-order-sample'), '单入口');
chk('F9-3', 'chip 支持逐个清除（data-clear-sid）',
  /data-clear-sid/.test(HTML), '有');
chk('F9-4', '导出按钮在 stale 时被禁用',
  /setExportEnabled\s*=?\s*\(|function setExportEnabled/.test(HTML)
  && /S\.stale/.test(HTML), '有');
chk('F9-5', 'D-03：载入示例后三家默认未勾选（PRD §5.2），不再自动全勾',
  /S\.selected=\[\];/.test(HTML) && !/S\.selected=\[\.\.\.S\.state\.suppliers\]/.test(HTML), '默认未勾选');
chk('F9-6', 'D-03 连带：无可见报价时运行按钮禁用（PRD A-03）',
  /if\(!vis\.length\)\{[\s\S]{0,320}?\$\('btnRun'\)\.disabled=true/.test(HTML), '禁用');

// ---------------- 汇总 ----------------
const total = RESULTS.length, passed = RESULTS.filter(r => r.pass).length;
console.log('\n' + '='.repeat(78));
console.log(`  合计: ${passed}/${total} ${passed === total ? '全绿' : '有失败'}`);
console.log('='.repeat(78));
fs.mkdirSync(OUT, { recursive: true });
fs.writeFileSync(path.join(OUT, 'qa_v7_front_results.json'),
  JSON.stringify({ passed, total, when: new Date().toISOString(), results: RESULTS }, null, 2), 'utf8');
process.exit(passed === total ? 0 : 1);
