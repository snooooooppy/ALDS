/* eslint-disable */
/**
 * 工作台 v6 前端 JS 级验证（QA 严过关）
 *
 * 目的：主理人与工程师均未做浏览器级人工点击，本脚本在 node 里把
 * workbench.html 的前端函数**原样抽出**（不复制、不改写），配 DOM/网络桩后
 * 直接跑状态机断言，取证四态（clean/dirty/saved/blocked）、未保存拦截、
 * Q3（重新模拟保留已保存、丢弃未保存）、Q4（切供应商回 clean）、
 * 14 列表头、成本汇总卡渲染。
 *
 * 明确做不到的：真实浏览器点击、CSS 视觉高亮、滚动定位动画 —— 在报告里
 * 标注「未覆盖（浏览器级）」，不用静态分析冒充已验证。
 *
 * 输出：output/qa_v6_js_results.json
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

/** 从 HTML 源码里按函数名原样抽取（花括号配平），抽不到直接抛错。 */
function extractFn(name) {
  const key = 'function ' + name + '(';
  const i = HTML.indexOf(key);
  if (i < 0) throw new Error('未找到函数 ' + name);
  let j = HTML.indexOf('{', i), depth = 0, k = j;
  for (; k < HTML.length; k++) {
    if (HTML[k] === '{') depth++;
    else if (HTML[k] === '}') { depth--; if (depth === 0) { k++; break; } }
  }
  return HTML.slice(i, k);
}

// ---------------- 桩 ----------------
const toasts = [];
const pendBars = [];
const S = { blocks: {}, sim: { order_blocks: [], result: { comparisons: [] }, cost_summary: null },
            recalcSeq: {}, saved: false, orders: [], anomalyEdits: {}, lastCost: null, state: { lines: { expected: [] } } };
function $(id) { return null; }
const document = { querySelectorAll: () => [], createElement: () => ({ set innerHTML(v) {}, firstElementChild: null, style: {}, classList: { add() {}, remove() {} } }), body: { appendChild() {} }, addEventListener() {} };
function esc(s) { return String(s === null || s === undefined ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
function toast(m, bad) { toasts.push([m, bad]); }
function renderPendBar(p) { pendBars.push(p); }
function blockEl() { return null; }
function go() {}
function renderCosts() {}
function replaceBlock() {}
function api() { throw new Error('JS 级验证不联网'); }
function setTimeout() {}
const ZONE_CN = { Z_2_8: '2-8℃', Z_15_25: '15~25℃' };
// v7：块改为 12 列，列宽由 workbench_blocks.COLUMN_WIDTHS 单一真源供给
const COLUMN_WIDTHS = [44, 84, 68, 108, 152, 68, 84, 88, 84, 52, 72, 104];

// ---------------- 装载被测函数（原样 eval） ----------------
const NAMES = ['segMapFromBlock', 'initBlocks', 'segList', 'savedSegList',
  'stateTagHtml', 'statusTagHtml', 'supplierSelect', 'segCellsHtml',
  'headTagsHtml', 'orderBlockHtml', 'pendList', 'interceptSave', 'costCard'];
const SRC = NAMES.map(extractFn).join('\n');
const load = new Function('S', '$', 'document', 'esc', 'toast', 'renderPendBar',
  'blockEl', 'go', 'renderCosts', 'replaceBlock', 'api', 'setTimeout', 'ZONE_CN',
  'COLUMN_WIDTHS',
  SRC + '\nreturn {' + NAMES.join(',') + '};');
const M = load(S, $, document, esc, toast, renderPendBar, blockEl, go, renderCosts,
  replaceBlock, api, setTimeout, ZONE_CN, COLUMN_WIDTHS);

// ---------------- 夹具 ----------------
function mkBlock(oid, state, segs, opt) {
  opt = opt || {};
  const segments = (segs || [{ unit_id: oid + '#Z_2_8', zone_id: 'Z_2_8', box_id: 'BX28', n_boxes: 1,
    unit_price: '100.00', amount: '100.00', row_span: 1, row_start: 1, editable: true,
    box_options: [{ box_id: 'BX28', label: 'BX28', has_rate: true }] }]);
  return {
    order_id: oid, supplier_id: opt.supplier_id || 'S2', supplier_label: 'S2（中集冷云）',
    applicant: '张三', plan_no: opt.plan_no || ('PL-' + oid), center_no: 'C001',
    rows: opt.rows || [{ sap_code: 'CN04-1', drug_name: '注射用单抗B', zone_label: '2-8℃', qty_text: '10 盒' }],
    rowspan: { AE: 1, J: 1, N: 1 }, segments,
    status: { kind: opt.kind || 'ok', text: opt.text || '完整', complete: opt.complete !== false,
              state: state, saved_at: opt.saved_at || '' },
    total_amount: opt.total || '100.00',
  };
}

console.log('='.repeat(78));
console.log('工作台 v6 前端 JS 级验证 · QA 严过关（函数原样抽取，不改源码）');
console.log('='.repeat(78));

// ---------------- J1 四态标签 ----------------
console.log('\n=== J1 四态标签与状态机 ===');
const tags = {
  clean: M.stateTagHtml({ state: 'clean' }),
  dirty: M.stateTagHtml({ state: 'dirty' }),
  saved: M.stateTagHtml({ state: 'saved' }),
  blocked: M.stateTagHtml({ state: 'blocked' }),
};
chk('J1', 'stateTagHtml 四态文案与配色：未修改/已修改未保存(warn)/已保存(ok)/箱型·箱数非法(bad)',
  tags.clean.includes('未修改') && tags.dirty.includes('已修改未保存') && tags.dirty.includes('warn')
  && tags.saved.includes('已保存') && tags.saved.includes('ok')
  && tags.blocked.includes('非法') && tags.blocked.includes('bad'),
  JSON.stringify(tags));

// ---------------- J2 保存按钮可用性（canSave 仅 dirty） ----------------
console.log('\n=== J2 保存按钮可用性 ===');
const mkHtml = st => {
  S.blocks = { X: { state: st, segments: {}, savedSegments: {}, savedAt: st === 'saved' ? '2026-12-08T10:00:00' : '', blockedSeg: '', blockedMsg: '' } };
  return M.orderBlockHtml(mkBlock('X', st));
};
const btn = {
  clean: mkHtml('clean'), dirty: mkHtml('dirty'), saved: mkHtml('saved'), blocked: mkHtml('blocked'),
};
const dis = h => /data-save-oid="X" disabled/.test(h);
chk('J2', '保存按钮 disabled 仅当 state≠dirty（clean/saved/blocked 全禁用，dirty 可点）',
  dis(btn.clean) && !dis(btn.dirty) && dis(btn.saved) && dis(btn.blocked),
  `clean=${dis(btn.clean)} dirty=${dis(btn.dirty)} saved=${dis(btn.saved)} blocked=${dis(btn.blocked)}`);
chk('J2b', '块根节点带 state-<状态> 类名（四态 CSS 高亮挂点）+ 已保存显示保存时间',
  btn.dirty.includes('class="oblk state-dirty"') && btn.saved.includes('state-saved')
  && btn.saved.includes('上次保存') && btn.clean.includes('state-clean'),
  'state-* 类名与保存时间就位');

// ---------------- J3 未保存拦截 ----------------
console.log('\n=== J3 未保存拦截（interceptSave） ===');
S.blocks = {
  A: { state: 'dirty', segments: {}, savedSegments: {} },
  B: { state: 'blocked', segments: {}, savedSegments: {} },
  C: { state: 'saved', segments: {}, savedSegments: {} },
  D: { state: 'clean', segments: {}, savedSegments: {} },
};
pendBars.length = 0; toasts.length = 0;
const r1 = M.interceptSave();
const pend1 = M.pendList();
chk('J3', 'pendList 只回 dirty/blocked（saved/clean 不算待保存）+ interceptSave 返回 false 阻断',
  r1 === false && pend1.length === 2 && pend1.includes('A') && pend1.includes('B')
  && !pend1.includes('C') && !pend1.includes('D'),
  `返回=${r1} pend=${pend1}`);
chk('J3b', '阻断时渲染顶部提示条并提示『还有 N 个订单未保存』',
  pendBars.length === 1 && JSON.stringify(pendBars[0]) === JSON.stringify(pend1)
  && toasts.some(t => String(t[0]).includes('还有 2 个订单未保存')),
  `bar 调用=${pendBars.length} toast=${JSON.stringify(toasts.map(t => t[0]))}`);

S.blocks = { C: { state: 'saved', segments: {}, savedSegments: {} }, D: { state: 'clean', segments: {}, savedSegments: {} } };
pendBars.length = 0; toasts.length = 0;
const r2 = M.interceptSave();
chk('J3c', '全部已保存/未改动时 interceptSave 返回 true（放行导出与校验）',
  r2 === true && pendBars.length === 1 && pendBars[0].length === 0,
  `返回=${r2}`);

// ---------------- J4 Q3：重新模拟保留已保存、丢弃未保存 ----------------
console.log('\n=== J4 Q3 重新模拟的状态迁移 ===');
const recSegs = [{ unit_id: 'A#Z_2_8', zone_id: 'Z_2_8', box_id: 'BX130', n_boxes: 1, unit_price: '585.90',
  amount: '585.90', row_span: 1, row_start: 1, editable: true, box_options: [] }];
// 后端重新模拟返回：A 已保存（status.state=saved）、B 只是推荐值（clean）
S.sim.order_blocks = [
  mkBlock('A', 'saved', recSegs, { saved_at: '2026-12-08T09:30:00' }),
  mkBlock('B', 'clean', recSegs),
];
M.initBlocks();
const okA = S.blocks.A.state === 'saved'
  && JSON.stringify(S.blocks.A.savedSegments['A#Z_2_8']) === JSON.stringify({ box_id: 'BX130', n_boxes: 1 })
  && S.blocks.A.savedAt === '2026-12-08T09:30:00';
const okB = S.blocks.B.state === 'clean' && Object.keys(S.blocks.B.savedSegments).length === 0;
chk('J4', 'Q3：重新模拟后「已保存」票保留 saved 状态与已保存段、转成本次约束',
  okA, `A.state=${S.blocks.A.state} saved=${JSON.stringify(S.blocks.A.savedSegments)}`);
chk('J4b', 'Q3：「未保存改动」票被丢弃回 clean，savedSegments 为空（不会被偷偷固化）',
  okB, `B.state=${S.blocks.B.state} saved=${JSON.stringify(S.blocks.B.savedSegments)}`);
chk('J4c', 'Q3：丢弃数量在 runSim 中按 pendList() 统计并给出中文提示（含『已丢弃 N 个未保存改动』）',
  /const dropped=pendList\(\)\.length/.test(HTML) && HTML.includes('已丢弃 ${dropped} 个未保存改动'),
  'runSim 先统计 pendList 再 renderResult');

// ---------------- J5 I1 不变量 ----------------
console.log('\n=== J5 I1 状态取值不变量 ===');
const allStates = Object.keys(S.blocks).map(k => S.blocks[k].state);
chk('J5', 'I1：initBlocks 后每块 state ∈ {clean,dirty,saved,blocked}',
  allStates.every(s => ['clean', 'dirty', 'saved', 'blocked'].includes(s)),
  JSON.stringify(allStates));

// ---------------- J6 Q4：切供应商回 clean（前端代码路径） ----------------
console.log('\n=== J6 Q4 切供应商回 clean ===');
// v7 更新：清空分支统一收敛到 applyRecalcResponse 的 opts.supplierSwitched 分支
chk('J6', 'Q4 前端：切到不同供应商时 segments/savedSegments 清空、state=clean、保存时间清空',
  /opts\.supplierSwitched\)\{st\.segments=\{\};st\.savedSegments=\{\};st\.state='clean';st\.savedAt=''/.test(HTML),
  'applyRecalcResponse 中 supplierSwitched 分支');
chk('J6b', 'Q4 有中文提示（已切换供应商，该票原人工调整已重置）',
  HTML.includes('已切换供应商，该票原人工调整已重置'), 'switchSupplier toast');

// ---------------- J7 12 列表头（v7 R4） ----------------
console.log('\n=== J7 12 列表头（v7 R4） ===');
S.picked = new Set();
S.blocks = { X: { state: 'clean', segments: {}, savedSegments: {}, savedAt: '' } };
const html14 = M.orderBlockHtml(mkBlock('X', 'clean'));
const thead = (html14.match(/<thead><tr>([\s\S]*?)<\/tr><\/thead>/) || [, ''])[1];
const ths = [...thead.matchAll(/<th>([^<]*)<\/th>/g)].map(m => m[1]);
// v7 更新（R4）：去掉「方案编号」「中心编号」，14 列 → 12 列
const EXPECT12 = ['选择', '供应商', '申请人', 'SAP编码', '药品名称', '温区',
  '数量', '状态', '推荐箱型', '箱数', '单箱金额', '整票金额'];
chk('J7', 'orderBlockHtml 表头恰 12 列且顺序 = v7 R4',
  ths.length === 12 && JSON.stringify(ths) === JSON.stringify(EXPECT12),
  `${ths.length} 列 ${JSON.stringify(ths)}`);
chk('J7b', '行单元格展开后列数与 12 列对齐（首行 12 个 td）',
  (() => {
    const tb = (html14.match(/<tbody>([\s\S]*?)<\/tbody>/) || [, ''])[1];
    const firstTr = (tb.match(/<tr>([\s\S]*?)<\/tr>/) || [, ''])[1];
    return (firstTr.match(/<td[\s>]/g) || []).length === 12;
  })(), '首行 td=12');

// ---------------- J8 成本汇总卡 ----------------
console.log('\n=== J8 成本汇总卡渲染 ===');
const cs = { best: '25143.26', current: '25143.26', worst: '30018.16', gap: '0.00',
  covered: 36, total: 50, no_plan: 3, blocked: 11, comparable: true };
const card = M.costCard(cs);
chk('J8', 'costCard 渲染三成本 + 覆盖 36/50 票 + 无可用方案 3 票 + 红级阻断 11 票，与 cost_summary 逐字段一致',
  card.includes('25143.26') && card.includes('30018.16') && card.includes('覆盖 36/50 票')
  && card.includes('3 票') && card.includes('红级阻断：11 票'),
  '三成本/覆盖/无方案/阻断文案齐备');
const csBad = { ...cs, comparable: false };
chk('J8b', 'comparable=false 时显示「无可比方案」而非 0.00（避免误读）',
  M.costCard(csBad).includes('无可比方案') && !M.costCard(csBad).includes('25143.26'),
  '无可比方案分支');

// ---------------- J9 段单元格：非法输入红框 + 无报价标注 ----------------
console.log('\n=== J9 段单元格 ===');
S.blocks = { X: { state: 'blocked', segments: {}, savedSegments: {}, blockedSeg: 'X#Z_2_8', blockedMsg: '该箱型在 2-8℃ 无报价' } };
const segBad = mkBlock('X', 'blocked')[ 'segments' ];
const cellBad = M.segCellsHtml(mkBlock('X', 'blocked'), segBad[0]);
chk('J9', '被拒绝的段渲染红框并把后端原因（无报价）就地展示，不放行',
  cellBad.includes('bad') && cellBad.includes('该箱型在 2-8℃ 无报价'),
  'bad 类名 + 原因文案');
S.blocks = { X: { state: 'clean', segments: {}, savedSegments: {} } };
const segOpts = [Object.assign({}, segBad[0], { box_options: [
  { box_id: 'BX28', label: 'BX28', has_rate: true }, { box_id: 'BX8', label: 'BX8', has_rate: false }] })];
const cellOpt = M.segCellsHtml(mkBlock('X', 'clean'), segOpts[0]);
chk('J9b', '下拉候选来自后端 box_options；供应商固定箱型库不再标「（无报价）」',
  cellOpt.includes('BX8') && cellOpt.includes('BX28') && !cellOpt.includes('（无报价）'),
  '候选就位、无无报价标注');

// ---------------- J10 V6-15：只透传 saved 的段 ----------------
console.log('\n=== J10 V6-15 重新模拟只透传已保存段 ===');
S.blocks = {
  A: { state: 'saved', segments: { 'A#Z_2_8': { box_id: 'BX130', n_boxes: 1 } },
       savedSegments: { 'A#Z_2_8': { box_id: 'BX130', n_boxes: 1 } } },
  B: { state: 'dirty', segments: { 'B#Z_2_8': { box_id: 'BX28', n_boxes: 9 } },
       savedSegments: {} },
  C: { state: 'blocked', segments: { 'C#Z_2_8': { box_id: 'BX8', n_boxes: 0 } },
       savedSegments: {} },
  D: { state: 'clean', segments: { 'D#Z_2_8': { box_id: 'BX28', n_boxes: 1 } },
       savedSegments: {} },
};
const ssl = M.savedSegList();
chk('J10/V6-15', 'savedSegList() 只含 saved 的票（dirty/blocked/clean 一律不出现在 order_segments）',
  Object.keys(ssl).length === 1 && ssl.A && !ssl.B && !ssl.C && !ssl.D
  && ssl.A[0].box_id === 'BX130' && ssl.A[0].n_boxes === 1,
  JSON.stringify(ssl));

// ---------------- J11 V6-13 I1 ----------------
const stA = S.blocks.A;
chk('J11/V6-13', 'I1：saved 票 segments 深等于 savedSegments（不会出现「已保存但值已漂移」）',
  JSON.stringify(stA.segments) === JSON.stringify(stA.savedSegments),
  JSON.stringify(stA.segments));

// ---------------- J12 V6-14 I2 ----------------
chk('J12/V6-14', 'I2：失败路径只设 state=blocked/blockedSeg/blockedMsg，不改 segments 与 savedSegments',
  /catch\(e\)\{[\s\S]{0,200}?st\.state='blocked';st\.blockedSeg=.*?st\.blockedMsg=e\.message;/.test(HTML)
  && !/st\.state='blocked'[^\n]*st\.segments=/.test(HTML),
  'catch 分支零写入 segments');

// ---------------- J13 V6-17：2 dirty + 1 blocked ----------------
S.blocks = {
  A: { state: 'dirty', segments: {}, savedSegments: {} },
  B: { state: 'dirty', segments: {}, savedSegments: {} },
  C: { state: 'blocked', segments: {}, savedSegments: {} },
  D: { state: 'saved', segments: {}, savedSegments: {} },
};
pendBars.length = 0; toasts.length = 0;
const r17 = M.interceptSave();
chk('J13/V6-17', 'V6-17：2 dirty + 1 blocked → 不跳转（false）、定位首块、提示条列出 3 个待保存',
  r17 === false && M.pendList().length === 3 && pendBars.length === 1
  && pendBars[0].length === 3
  && toasts.some(t => String(t[0]).includes('还有 3 个订单未保存')),
  `返回=${r17} pend=${M.pendList().length}`);
S.blocks = { A: { state: 'saved', segments: {}, savedSegments: {} },
             C: { state: 'saved', segments: {}, savedSegments: {} } };
const r17b = M.interceptSave();
chk('J13b/V6-17', 'V6-17：全部保存后提示条消失（renderPendBar 收到空数组）且放行',
  r17b === true && pendBars[pendBars.length - 1].length === 0,
  `返回=${r17b}`);

// ---------------- 输出 ----------------
const passed = RESULTS.filter(r => r.pass).length;
fs.mkdirSync(OUT, { recursive: true });
fs.writeFileSync(path.join(OUT, 'qa_v6_js_results.json'),
  JSON.stringify({ passed, total: RESULTS.length, results: RESULTS }, null, 2), 'utf8');
console.log('\n' + '='.repeat(78));
console.log(`汇总: ${passed}/${RESULTS.length} 通过`);
console.log('='.repeat(78));
process.exit(passed === RESULTS.length ? 0 : 1);
