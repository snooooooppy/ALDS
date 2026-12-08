/* QA v7 独立前端函数级复核（自写，不复用 qa_v7_front.js 的断言）
 *
 * 只验两条被需求原文写死的交互，且都用**页面自己的函数**跑真实接口数据：
 *   D-02（R5）：异常票「保存成功且计费成立」后，【异常说明】【修改意见】必须从 DOM 消失；
 *              B 档（缺报价）需保留一个「修改人工单价」入口，A 档不留多余按钮。
 *   D-01 连带（R8）：只勾 S2 时，「当前与最优差额」必须显示「不可比」而不是负数差额。
 *
 * 数据来源：/api/save_order 的真实响应块 + /api/simulate 的真实 cost_summary
 * （由 qa_v7_indep_http.py 落盘到 output/*.json），不改源码。
 *
 * 用法：node qa_v7_indep_front.js
 */
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = __dirname;
const html = fs.readFileSync(path.join(ROOT, 'workbench.html'), 'utf8');
const OUT = path.join(ROOT, 'output');

/** 从源码里按大括号配对截取一个具名函数（原样、不加工）。 */
function extractFn(src, name) {
  const start = src.indexOf(`function ${name}(`);
  if (start < 0) throw new Error(`找不到函数 ${name}`);
  const i = src.indexOf('{', start);
  let depth = 0;
  for (let j = i; j < src.length; j++) {
    const c = src[j];
    if (c === '{') depth++;
    else if (c === '}') {
      depth--;
      if (depth === 0) return src.slice(start, j + 1);
    }
  }
  throw new Error(`函数 ${name} 花括号不配对`);
}

const esc = (s) => String(s == null ? '' : s)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

const headTagsHtml = new Function('esc', `${extractFn(html, 'headTagsHtml')}; return headTagsHtml;`)(esc);
const costCard = new Function('esc', `${extractFn(html, 'costCard')}; return costCard;`)(esc);

const results = [];
function chk(id, name, cond, detail) {
  results.push({ id, name, pass: !!cond, detail: String(detail) });
  console.log(`  [${cond ? 'PASS' : 'FAIL'}] ${id} ${name} :: ${detail}`);
}

const readJson = (f) => JSON.parse(fs.readFileSync(path.join(OUT, f), 'utf8'));
const relA = readJson('qa_v7_indep_released_block.json');
const relB = readJson('qa_v7_indep_released_block_b.json');
const costs = readJson('qa_v7_indep_costs.json');

console.log('='.repeat(72));
console.log(' 前端函数级独立复核（v7 R1 复测）：D-02 标签消失 / D-01 差额可比性');
console.log('='.repeat(72));
console.log(`  A 档真实响应：${relA.order_id} amount=${relA.total_amount} `
  + `status=${JSON.stringify(relA.status)}`);
console.log(`  B 档真实响应：${relB.order_id} amount=${relB.total_amount} `
  + `status=${JSON.stringify(relB.status)}`);

/* ---------------- D-02：处理后标签消失 ---------------- */
const pending = {
  order_id: 'Y|0|0',
  status: { text: '异常·未计入成本', kind: 'warn', complete: false, manual_released: false, state: 'clean' },
  assign: { mode: 'missing_data' },
};
const hPending = headTagsHtml(pending);
chk('IF-1', '未处理异常票仍显示两标签 + 人工入口',
  hPending.includes('异常说明') && hPending.includes('修改意见') && hPending.includes('data-manual-oid'),
  hPending.replace(/\s+/g, ' ').slice(0, 110));

const completeBlock = {
  order_id: 'X|0|0',
  status: { text: '完整', kind: 'ok', complete: true, manual_released: false, state: 'saved' },
  assign: { mode: 'box' },
};
chk('IF-2', '「完整」票标题区无异常标签', headTagsHtml(completeBlock) === '',
  JSON.stringify(headTagsHtml(completeBlock)));

const hA = headTagsHtml(relA);
chk('IF-3', '【D-02】A 档人工已计费（保存成功）后两标签消失、且不留多余按钮',
  !hA.includes('异常说明') && !hA.includes('修改意见') && !hA.includes('data-manual-oid'),
  hA === '' ? '整段为空' : hA.replace(/\s+/g, ' ').slice(0, 140));

const hB = headTagsHtml(relB);
chk('IF-4', '【D-02】B 档人工已计费后两标签消失，但保留「修改人工单价」入口',
  !hB.includes('异常说明') && !hB.includes('修改意见')
  && hB.includes('data-manual-oid') && hB.includes('修改人工单价'),
  hB.replace(/\s+/g, ' ').slice(0, 140));

/* ---------------- D-01 连带：差额可比性 ---------------- */
const s2 = costs['S2'];
const all = costs['S1+S2+S3'];
const cardS2 = costCard(s2);
const scopeS2 = (s2.orders || []).filter((o) => o.best != null && o.best !== '').length;
chk('IF-5', '【D-01】只勾 S2：成本卡显示「不可比（当前覆盖 33 票，最优基准 36 票）」',
  cardS2.includes('不可比')
  && cardS2.includes(`当前覆盖 ${s2.covered} 票`)
  && cardS2.includes(`最优基准 ${scopeS2} 票`),
  `covered=${s2.covered} best_scope=${scopeS2} gap=${s2.gap}`);
chk('IF-6', '【D-01】只勾 S2：页面不出现原始负差额、也不误标「人工指定更省」',
  !cardS2.includes(String(s2.gap)) && !cardS2.includes('人工指定更省'),
  `gap 字段=${s2.gap}（被文案屏蔽）`);
chk('IF-7', '全勾三家的成本卡仍正常展示 0.00 差额（不可比逻辑不误伤正常态）',
  costCard(all).includes('0.00') && !costCard(all).includes('不可比'),
  `all gap=${all.gap}`);

const out = path.join(OUT, 'qa_v7_indep_front.json');
fs.writeFileSync(out, JSON.stringify({ results }, null, 2), 'utf8');
const failed = results.filter((r) => !r.pass).length;
console.log('-'.repeat(72));
console.log(` 合计 ${results.length - failed}/${results.length} 通过`);
console.log('='.repeat(72));
process.exit(failed ? 1 : 0);
