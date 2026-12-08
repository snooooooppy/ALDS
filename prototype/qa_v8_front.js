/* eslint-disable */
/**
 * 工作台 v8 前端 JS 级验证（不依赖浏览器）。
 *
 * 从 workbench.html 原样抽出函数跑断言，覆盖：
 *   - 多温区逐温区行渲染 / 已放行票「修改人工指定」入口
 *   - 按供应商的箱型候选、是否需人工单价的判定
 *   - 批量工具条：全选/反选/仅选异常/清空/按温区/批量编辑
 *   - 已放行票再修改、批量真实成败、不再整页重渲染
 *
 * 明确做不到：真实浏览器点击、hover 视觉、真实滚动 —— 报告里标「未覆盖（浏览器级）」。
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
  blocks: {}, sim: { order_blocks: [], all_suppliers: ['S1', 'S2', 'S3'] },
  picked: new Set(), manual: null, batch: { running: false },
};
function esc(s) {
  return String(s === null || s === undefined ? '' : s)
    .replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}
const document = { querySelectorAll: () => [], querySelector: () => null };
function $(id) { return { innerHTML: '', textContent: '', style: {}, value: '', disabled: false }; }

const NAMES = ['stateTagHtml', 'statusTagHtml', 'supplierSelect', 'segCellsHtml',
  'headTagsHtml', 'orderBlockHtml', 'batchBarHtml', 'batchZoneList',
  'batchBoxOptionsForZone', 'optionsForSeg', 'manualNeedsPrice'];
const SRC = NAMES.map(extractFn).join('\n');
const load = new Function('S', '$', 'document', 'esc', 'COLUMN_WIDTHS',
  SRC + '\nreturn {' + NAMES.join(',') + '};');
const COLUMN_WIDTHS = [44, 84, 68, 108, 152, 68, 84, 88, 84, 52, 72, 104];
const M = load(S, $, document, esc, COLUMN_WIDTHS);

function seg(zone, box, n, price, start, opts) {
  return {
    unit_id: 'O#' + zone, zone_id: zone, zone_label: zone === 'Z_2_8' ? '2-8℃' : '15~25℃',
    group_id: 'G1', box_id: box, n_boxes: n, unit_price: price, amount: price,
    row_start: start, row_span: 1, editable: true,
    box_options: opts || [
      { box_id: 'BX28', label: 'BX28', has_rate: true },
      { box_id: 'BX70', label: 'BX70', has_rate: false }],
  };
}

function mkMulti(oid, released) {
  const b = {
    order_id: oid, plan_no: oid.split('|')[0], supplier_id: 'S2',
    supplier_label: '中集冷云（S2）', applicant: '张三',
    rows: [
      { sap_code: 'SAP1', drug_name: '药A', zone_label: '2-8℃', qty_text: '10 盒',
        split: true, split_index: 0, row_title: '该订单行原始运输温区为「2-8℃|15~25℃」，已拆成 2 个温区行' },
      { sap_code: 'SAP1', drug_name: '药A', zone_label: '15~25℃', qty_text: '',
        split: true, split_index: 1, row_title: '该订单行原始运输温区为「2-8℃|15~25℃」，已拆成 2 个温区行' },
    ],
    rowspan: { AC: 2, H: 2, L: 2 },
    segments: [seg('Z_2_8', 'BX28', 1, '300.00', 1), seg('Z_15_25', 'BX28', 2, '300.00', 2)],
    status: { kind: 'blue', text: '人工指定·已计入', complete: false, state: 'saved',
      saved_at: '', manual_adjusted: true, manual_released: true },
    anomaly: { show: false, text: '', suggestion: '' },
    manual: released === 'B'
      ? { released: true, source: '人工填写单价', unit_price: '500.00' }
      : { released: true, source: '人工指定', unit_price: '' },
    assign: {
      mode: released === 'B' ? 'missing_data' : 'box',
      requires_price: false,
      requires_price_by_supplier: { S1: false, S2: false, S3: false },
      missing_fields: [], zone_options: [{ zone_id: 'Z_2_8', label: '2-8℃' }],
      box_by_supplier: {
        S2: { Z_2_8: [{ box_id: 'BX28', label: 'BX28', has_rate: true },
                      { box_id: 'BX130', label: 'BX130', has_rate: true }],
              Z_15_25: [{ box_id: 'BX28', label: 'BX28', has_rate: true }] },
        S3: { Z_2_8: [{ box_id: 'BX130', label: 'BX130', has_rate: true }] },
      },
      box_by_zone: {}, current: [], split_rows: [],
    },
    supplier_options: [{ supplier_id: 'S2', label: 'S2' }],
    total_amount: '900.00',
  };
  b.assign.split_rows = [{ raw: '2-8℃|15~25℃', zones: ['2-8℃', '15~25℃'] }];
  return b;
}

console.log('\n=== F8-1 多温区块与已放行入口 ===');
S.blocks = {};
S.sim.order_blocks = [mkMulti('P143|1032|0010000043', 'A')];
S.blocks['P143|1032|0010000043'] = { state: 'saved', savedAt: '', segments: {}, savedSegments: {} };
S.picked = new Set(['P143|1032|0010000043']);
const h143 = M.orderBlockHtml(mkMulti('P143|1032|0010000043', 'A'));
chk('F8-1', '多温区块渲染 2 个温区行 + 2 个可编辑段',
  (h143.match(/data-seg-box="1"/g) || []).length === 2
  && h143.includes('2-8℃') && h143.includes('15~25℃'), '2 段');
chk('F8-2', '已放行票标题区保留「修改人工指定」入口、异常标签消失',
  h143.includes('data-manual-oid') && h143.includes('修改人工指定')
  && !h143.includes('异常说明') && !h143.includes('修改意见'), '已放行入口');
chk('F8-3', '勾选框移到块标题左侧，表内第一列只剩供应商下拉',
  /class="pickbox"[\s\S]{0,120}data-pick-oid/.test(h143)
  && !/<td[^>]*>[\s\S]{0,80}<input type="checkbox" data-pick-oid/.test(h143), '标题勾选');
chk('F8-4', '拆分行展示原始行说明（title），第二行数量留空',
  h143.includes('该订单行原始运输温区为') && (h143.match(/>10 盒</g) || []).length === 1
  && h143.includes('15~25℃'), '拆分说明');
const hB = M.orderBlockHtml(mkMulti('P143|1032|0010000043', 'B'));
chk('F8-5', 'B 档已放行票入口带「/单价」', hB.includes('修改人工指定/单价'), 'B 档');
chk('F8-6', '12 列表头 / 12 个 col / 宽度合计 1008px',
  (h143.match(/<th>/g) || []).length === 12
  && (h143.match(/<col style="width:/g) || []).length === 12
  && COLUMN_WIDTHS.reduce((a, b) => a + b, 0) === 1008, '12 列');
chk('F8-6b', '箱型下拉不再标「（无报价）」（供应商固定箱型库）',
  !h143.includes('（无报价）'), '无标记');

console.log('\n=== F8-2 按供应商候选 / 是否需人工单价 ===');
const a = mkMulti('X', 'A').assign;
chk('F8-7', 'optionsForSeg 按供应商返回候选（S2 有 BX28、S3 没有）',
  M.optionsForSeg(a, 'S2', 'Z_2_8', null).some(o => o.box_id === 'BX28')
  && !M.optionsForSeg(a, 'S3', 'Z_2_8', null).some(o => o.box_id === 'BX28'), 'S2/S3');
S.manual = {
  assign: { requires_price_by_supplier: { S1: false },
    box_by_supplier: { S1: { Z_2_8: [{ box_id: 'BX28', has_rate: true }] } } },
  supplier: 'S1', needCity: false, needZone: false,
  rows: [{ zone_id: 'Z_2_8', box_id: 'BX28' }], manual: { source: '人工指定' },
};
chk('F8-8', 'A 档有真实报价 → 不需要人工单价', M.manualNeedsPrice() === false, 'false');
S.manual.manual = { source: '人工填写单价' };
chk('F8-9', 'B 档（人工填写单价）→ 必须保留单价输入', M.manualNeedsPrice() === true, 'true');
S.manual.manual = { source: '人工指定' }; S.manual.needCity = true;
chk('F8-10', '缺城市/温区 → 必须填单价', M.manualNeedsPrice() === true, 'true');

console.log('\n=== F8-3 批量工具条 ===');
S.sim.order_blocks = [mkMulti('P143|1032|0010000043', 'A')];
S.picked = new Set(['P143|1032|0010000043']);
const bar = M.batchBarHtml();
chk('F8-11', '工具条含全选/反选/仅选异常/清空/批量编辑/批量保存',
  ['pickAllOrders()', 'pickInvertOrders()', 'pickAbnormalOrders()', 'pickClearOrders()',
   'openBatchEdit()', 'batchSave()'].every(x => bar.includes(x)), '入口');
chk('F8-12', '工具条含按温区的箱型/箱数选择器',
  bar.includes('id="bZone"') && bar.includes('id="bQtyZone"')
  && bar.includes('id="bBox"') && bar.includes('id="bQty"'), '按温区');
chk('F8-13', '工具条常驻（未选票也不 display:none）',
  (() => { S.picked = new Set(); const b2 = M.batchBarHtml(); S.picked = new Set(['P143|1032|0010000043']);
    return b2.includes('id="batchBar"') && b2.includes('bbCount">0<'); })(), '常驻');

console.log('\n=== F8-4 源码级红线 ===');
const saveManual = extractFn('saveManual');
const batchApply = extractFn('batchApply');
const batchSave = extractFn('batchSave');
const applyBatchEdit = extractFn('applyBatchEdit');
const applyRecalc = extractFn('applyRecalcResponse');
const onSegN = extractFn('onSegNChange');
chk('F8-14', 'saveManual 逐行使用自己的 zone_id（不再强制第一个温区）',
  /zone_id:r\.zone_id/.test(saveManual) && !/zone\|\|seg\.zone_id/.test(saveManual), '逐行温区');
chk('F8-15', 'saveManual 不再传 supplierSwitched、改为 manualApply 保存态',
  /manualApply:true/.test(saveManual) && !/supplierSwitched:true/.test(saveManual), '状态');
chk('F8-16', '批量箱型按温区作用；以「供应商是否提供该箱型」为准（不按 has_rate 提前跳过）',
  /targets\s*=\s*zone\s*\?\s*segs\.filter\(s=>s\.zone_id===zone\)\s*:\s*segs/.test(batchApply)
  && /该供应商无此箱型/.test(batchApply) && !/has_rate/.test(batchApply), '按温区');
chk('F8-17', '批量保存按接口真实结果计数',
  /saveOneOrder\(oid,\{batch:true\}\)/.test(batchSave) && /if\(r\.ok\)S\.batch\.ok\+\+/.test(batchSave), '真实计数');
chk('F8-18', '批量操作结束不再整页 renderResult()（保留滚动/勾选）',
  !/renderResult\(/.test(batchApply) && !/renderResult\(/.test(batchSave), '局部刷新');
chk('F8-19', '批量编辑弹窗按「订单×温区」提交段（zone_id/box_id/n_boxes）',
  /const segs=rs\.map\(r=>\(\{zone_id:r\.zone_id,box_id:r\.box_id,n_boxes:r\.n_boxes\}\)\)/.test(applyBatchEdit), '逐温区');
chk('F8-20', '已放行票的段编辑走 merge，且 A 档不把真实报价当人工单价',
  /keepPrice/.test(applyRecalc) && /manualApply/.test(applyRecalc), 'keepPrice');
chk('F8-21', '箱数为空时先要求选箱型（不再把箱数当箱型）',
  /请先选择箱型/.test(onSegN), '校验');
chk('F8-22', '批量箱型不再用旧「仅单温区」限制（segs.length!==1）',
  !/segs\.length\s*!==\s*1/.test(HTML), '已移除');

const passed = RESULTS.filter(r => r.pass).length;
const total = RESULTS.length;
console.log('\n' + '='.repeat(70));
console.log(`  v8 前端专项: ${passed}/${total} ${passed === total ? '全绿' : '有失败'}`);
console.log('='.repeat(70));
fs.mkdirSync(OUT, { recursive: true });
fs.writeFileSync(path.join(OUT, 'qa_v8_front_results.json'),
  JSON.stringify({ passed, total, results: RESULTS }, null, 1));
process.exit(passed === total ? 0 : 1);
