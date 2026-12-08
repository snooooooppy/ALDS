'use strict';
const HIDDEN_KEY='boxrec_v5_hidden_cols';
const ZONE_CN={Z_2_8:'2-8℃',Z_15_25:'15~25℃',Z_20_25:'20~25℃',Z_20_30:'20~30℃',Z_NEG25_15:'-25~-15℃',Z_DRYICE:'干冰温区'};
function loadHidden(){try{const v=JSON.parse(localStorage.getItem(HIDDEN_KEY)||'[]');return new Set(Array.isArray(v)?v:[])}catch(e){return new Set()}}
const S={state:null,sim:null,self:null,step:1,selected:[],orders:[],dirty:false,pickKind:null,
         anomalyEdits:{},alpha:'0.80',hiddenCols:loadHidden(),
         blocks:{},recalcSeq:{},sampleTags:[],lastCost:null,
         stale:false,picked:new Set(),releases:{},
         batch:{running:false,done:0,total:0,ok:0,skip:0,fail:0,cancel:false},
         manual:null};
const $=id=>document.getElementById(id), esc=v=>String(v==null?'':v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])), f=v=>v==null||v===''?'—':String(v);
function saveHidden(){localStorage.setItem(HIDDEN_KEY,JSON.stringify([...S.hiddenCols]))}
function toast(msg,bad){const t=$('toast');t.textContent=msg;t.className='toast'+(bad?' bad':'');t.style.display='block';clearTimeout(t._t);t._t=setTimeout(()=>t.style.display='none',4800)}
async function api(path,body){const r=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const j=await r.json();if(!j.ok){const e=new Error(j.error||('请求失败 '+r.status));e.code=j.code||'';e.data=j.data||{};throw e}return j.data}
const PAGES={1:['数据准备','当次订单置顶，配套数据上传后自动记忆。'],2:['参数设置','勾选供应商组合、设置默认起始城市与箱型容积折减系数 α。'],3:['模拟结果','12 列订单明细逐段改箱型/箱数即时出价，异常票可人工指定；成本汇总由服务端统一计算。'],4:['校验与导出','只保留方案校验与两类导出。']};
function go(n){S.step=n;document.querySelectorAll('.navitem').forEach(e=>e.classList.toggle('on',+e.dataset.step===n));for(let i=1;i<=4;i++)$('step'+i).style.display=i===n?'':'none';$('pageTitle').textContent=PAGES[n][0];$('pageDesc').textContent=PAGES[n][1];window.scrollTo(0,0);if(n===4)renderValidation()}
function readB64(file){return new Promise((res,rej)=>{const r=new FileReader();r.onload=()=>res(String(r.result).split(',')[1]);r.onerror=()=>rej(new Error('读取失败'));r.readAsDataURL(file)})}

/* ================= 数据准备 ================= */
async function loadState(){S.state=await api('/api/state');$('engVer').textContent=S.state.engine.engine_version;S.alpha=S.state.defaults.alpha||'0.80';$('fAlpha').value=S.alpha;$('pillAlpha').textContent='α：'+S.alpha;
  const vis=S.state.suppliers||[];S.selected=S.selected.filter(s=>vis.includes(s));renderCards();renderChips();renderOrderStatus()}
function fileRows(ds){return ds.files.length?ds.files.map(x=>`<div class="file"><span class="fn" title="${esc(x.name)}">${esc(x.name)}</span><span class="badge ${x.header_ok?'ok':'bad'}">${x.header_ok?'OK':'表头不符'}</span><span class="muted">${x.rows}行/${x.columns}列</span><button class="btn sm" data-view="${esc(ds.kind||'')}" data-file="${esc(x.name)}">查看</button></div>`).join(''):'<div class="muted">暂无文件</div>'}
function cardHtml(k,ds){const hidden=(k==='quotes'&&!(ds.files||[]).length);return `<div class="dcard"><h3>${esc(ds.label)} <span class="badge ${ds.source==='uploaded'?'ok':''}">${ds.source==='uploaded'?'已记忆':(hidden?'未载入':'示例数据')}</span></h3><p>${esc(ds.desc)}</p><div class="files">${hidden?'<div class="muted">示例报价默认隐藏，点「载入示例」载入</div>':fileRows({...ds,kind:k})}</div><div class="drop" data-drop="${k}">拖入文件或点击选择（可多选）</div><div class="acts" style="margin-top:10px"><button class="btn sm" data-pick="${k}">选择文件</button><button class="btn sm" data-tpl="${k}">下载模板</button><button class="btn sm" data-view="${k}">在线查看</button><button class="btn sm" data-clear="${k}">清空本模块</button></div></div>`}
function renderCards(){const d=S.state.datasets;$('subCards').innerHTML=Object.keys(d).filter(k=>k!=='lines').map(k=>cardHtml(k,d[k])).join('');
  document.querySelectorAll('[data-pick]').forEach(b=>b.onclick=()=>{S.pickKind=b.dataset.pick;$('multiPicker').click()});
  document.querySelectorAll('[data-tpl]').forEach(b=>b.onclick=()=>template(b.dataset.tpl));
  document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>viewData(b.dataset.view,b.dataset.file));
  document.querySelectorAll('[data-clear]').forEach(b=>b.onclick=()=>clearModule(b.dataset.clear));
  document.querySelectorAll('[data-drop]').forEach(z=>{z.onclick=()=>{S.pickKind=z.dataset.drop;$('multiPicker').click()};z.ondragover=e=>{e.preventDefault();z.classList.add('over')};z.ondragleave=()=>z.classList.remove('over');z.ondrop=e=>{e.preventDefault();uploadFiles(z.dataset.drop,e.dataTransfer.files)}})}
async function uploadFiles(kind,files){if(!files.length)return;toast('正在校验 '+files.length+' 个文件…');try{const items=[];for(const file of files)items.push({filename:file.name,content_b64:await readB64(file)});const d=await api('/api/upload_batch',{kind,files:items});S.state=d.state;renderCards();renderChips();markStale('已上传配套数据');toast('已保存并记忆本模块数据。')}catch(e){toast(e.message,true)}}
async function clearModule(kind){try{const d=await api('/api/reset',{kind});S.state=d.state;renderCards();renderChips();markStale('已清空本模块上传数据');toast('已清空本模块上传数据，恢复内置示例。')}catch(e){toast(e.message,true)}}
async function template(kind){try{const r=await fetch('/api/template?kind='+encodeURIComponent(kind));if(!r.ok){toast('下载失败',true);return}const blob=await r.blob(),a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=kind==='lines'?'待分析订单信息模板.xlsx':(kind==='lines_sample50'?'示例订单50条.xlsx':S.state.datasets[kind].template);a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}catch(e){toast(e.message,true)}}
async function viewData(kind,file){try{const d=await api('/api/preview?kind='+encodeURIComponent(kind)+(file?'&file='+encodeURIComponent(file):'')+'&alpha='+encodeURIComponent(S.alpha));$('modalTitle').textContent=(S.state.datasets[kind]?.label||kind)+' · '+(d.source==='uploaded'?'上传数据':'示例数据');let extra='';if(d.effective_volume_note)extra+=`<p class="hint">${esc(d.effective_volume_note)}（当前 α=${esc(d.alpha||S.alpha)}）</p>`;if(d.capacity_note)extra+=`<p class="hint">${esc(d.capacity_note)}　文件内命中 ${d.hit_count||0} 行 / 未命中 ${d.miss_count||0} 行；模拟投影后矩阵参考 ${d.projection_hit_count||0} 项 / 体积推算 ${d.projection_miss_count||0} 项。</p>`;$('modalBody').innerHTML=`<p class="hint">${esc(d.file||'')} 共 ${d.total} 行，显示前 2000 行。</p>${extra}<div class="tblwrap" style="max-height:65vh"><table><thead><tr>${d.columns.map(c=>'<th>'+esc(c)+'</th>').join('')}</tr></thead><tbody>${d.rows.map(r=>'<tr>'+d.columns.map(c=>'<td>'+esc(r[c])+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;$('modal').classList.add('show')}catch(e){toast(e.message,true)}}
function closeModal(){$('modal').classList.remove('show')}
function orderKey(r){return [r['方案编号'],r['中心编号（如：01， 02）'],r['收货中心SAP编号']].map(x=>String(x||'').trim()).join('|')}
function renderOrderStatus(){const groups=new Set(S.orders.map(orderKey)).size;$('orderStatus').textContent=S.orders.length?`已载入 ${S.orders.length} 行 / ${groups} 票订单${S.dirty?' · 有未保存修改':''}`:'尚未载入订单'}
async function loadOrderFile(file){toast('正在解析订单…');try{const d=await api('/api/parse_order',{filename:file.name,content_b64:await readB64(file)});S.orders=d.rows;S.dirty=false;resetResult();renderOrderStatus();markStale('订单已更换');let msg=`订单已载入：${d.rows.length} 行 / 35 列。`;if(d.need_review_rows&&d.need_review_rows.length)msg+=` 第 ${d.need_review_rows.join('、')} 行 Backup 无法自动判定，原值已保留并标「待人工复核」。`;toast(msg)}catch(e){toast(e.message,true)}}
function visibleCols(){const cols=(S.state&&S.state.lines&&S.state.lines.expected)||[];return cols.filter(c=>!S.hiddenCols.has(c))}
function orderEditor(){const cols=visibleCols();$('modalTitle').textContent='待分析订单信息 · 在线编辑（35 列全可编辑）';$('modalBody').innerHTML=`<p class="hint">全部 ${((S.state.lines.expected)||[]).length} 列均可输入并保存；当前显示 ${cols.length} 列（可在「列设置」调整）。表头与首列冻结，可横向滚动。</p><div class="row" style="margin-bottom:10px"><button class="btn sm" onclick="colVisibility()">列设置</button></div><div class="tblwrap" style="max-height:58vh"><table><thead><tr><th>行</th>${cols.map(c=>'<th>'+esc(c)+'</th>').join('')}</tr></thead><tbody>${S.orders.map((r,i)=>'<tr><td>'+(i+1)+'</td>'+cols.map(c=>`<td><input style="min-width:130px" data-oi="${i}" data-oc="${esc(c)}" value="${esc(r[c])}"></td>`).join('')+'</tr>').join('')}</tbody></table></div><div class="row" style="margin-top:14px"><button class="btn primary" onclick="saveOrderEdit()">保存订单</button><button class="btn" onclick="closeModal()">取消</button></div>`;$('modal').classList.add('show')}
function saveOrderEdit(){document.querySelectorAll('[data-oi]').forEach(el=>S.orders[+el.dataset.oi][el.dataset.oc]=el.value);S.dirty=true;closeModal();renderOrderStatus();markStale('订单数据已修改');toast('订单已保存；结果已过期，请点「运行分配模拟」。')}
function colVisibility(){const cols=(S.state.lines.expected)||[];$('modalTitle').textContent='列显隐设置（默认全显）';$('modalBody').innerHTML=`<p class="hint">勾选即时生效并记住在本机浏览器；关闭页面、重新载入、重新上传订单后仍保留。隐藏只影响网页展示，导出恒为 35 列全量。</p><div class="row"><button class="btn sm" onclick="colsAll(true)">全显</button><button class="btn sm" onclick="colsAll(false)">全隐</button><button class="btn sm" onclick="colsReset()">恢复默认（全显）</button><span class="muted">共 ${cols.length} 列</span></div><div class="colvis">${cols.map(c=>`<label><input type="checkbox" data-col="${esc(c)}" ${S.hiddenCols.has(c)?'':'checked'}>${esc(c)}</label>`).join('')}</div><div class="row" style="margin-top:14px"><button class="btn primary" onclick="applyCols()">应用并记住</button><button class="btn" onclick="closeModal()">取消</button></div>`;$('modal').classList.add('show')}
function colsAll(show){S.hiddenCols=show?new Set():new Set(S.state.lines.expected);saveHidden();colVisibility();toast(show?'已全部显示。':'已全部隐藏（导出仍为全量 35 列）。')}
function colsReset(){S.hiddenCols=new Set();saveHidden();colVisibility();toast('已恢复默认：全部显示。')}
function applyCols(){document.querySelectorAll('[data-col]').forEach(el=>{if(el.checked)S.hiddenCols.delete(el.dataset.col);else S.hiddenCols.add(el.dataset.col)});saveHidden();closeModal();toast('列显示设置已保存并记住。');if(S.step===1&&S.orders.length)orderEditor()}
$('picker').onchange=e=>{if(e.target.files[0]&&S.pickKind==='orders')loadOrderFile(e.target.files[0]);e.target.value=''};$('multiPicker').onchange=e=>{if(S.pickKind&&S.pickKind!=='orders')uploadFiles(S.pickKind,e.target.files);e.target.value=''};
document.querySelectorAll('[data-order-pick]').forEach(b=>b.onclick=()=>{S.pickKind='orders';$('picker').click()});
document.querySelectorAll('[data-order-drop]').forEach(z=>{z.onclick=()=>{S.pickKind='orders';$('picker').click()};z.ondragover=e=>e.preventDefault();z.ondrop=e=>{e.preventDefault();if(e.dataTransfer.files[0])loadOrderFile(e.dataTransfer.files[0])}});
document.querySelectorAll('[data-order-tpl]').forEach(b=>b.onclick=()=>template('lines'));
document.querySelectorAll('[data-order-cols]').forEach(b=>b.onclick=()=>colVisibility());
document.querySelectorAll('[data-order-edit]').forEach(b=>b.onclick=()=>{if(!S.orders.length){toast('请先上传订单或载入示例。',true);return}orderEditor()});

/* ---- R1/R2：唯一「载入示例」= 50 票订单 + 三家示例报价（不自动跑模拟） ---- */
document.querySelectorAll('[data-load-example]').forEach(b=>b.onclick=loadExample);
async function loadExample(){
  try{
    toast('正在载入 50 票示例订单与三家示例报价…');
    const d=await api('/api/load_example',{});
    S.orders=d.rows;S.sampleTags=d.tags||[];S.dirty=false;resetResult();
    S.state=d.state;S.selected=[];   /* PRD §5.2 L89：三家默认全部未勾选，勾选后才参与当前方案成本 */
    renderCards();renderChips();renderOrderStatus();markStale('已载入示例');
    const cov=d.coverage||{actual:{}};
    toast(`已载入 50 票示例订单（${d.rows.length} 行 / 64 行明细）与 ${S.selected.length} 家示例报价，覆盖 ${Object.keys(cov.actual||{}).length}/11 类场景；请点「运行分配模拟」。`);
    go(2);
  }catch(e){toast(e.message,true)}
}
function resetResult(){S.sim=null;S.blocks={};S.recalcSeq={};S.releases={};S.picked=new Set();S.stale=false;S.lastCost=null;$('resultBody').innerHTML='';renderStale();setExportEnabled(false)}

/* ================= 参数页 + 取消自动重算 ================= */
function markStale(reason){if(!S.sim)return;S.stale=true;S.staleReason=reason||'参数或数据已变更';renderStale();renderResult()}
function renderStale(){const bar=$('staleBar');if(!bar)return;if(S.stale&&S.sim){bar.style.display='block';bar.textContent=`参数或数据已变更（${S.staleReason||'未保存的改动'}），当前结果已过期：请点「运行分配模拟」重新生成方案（导出已暂停）。`}else bar.style.display='none';setExportEnabled(!!S.sim&&!S.stale)}
function setExportEnabled(on){['btnResult','btnAppointment'].forEach(id=>{const b=$(id);if(b)b.disabled=!on});const h=$('exportHint');if(h)h.textContent=on?'':'结果已过期：请点「运行分配模拟」后再导出。'}
function renderChips(){
  const names=S.state.supplier_names||{},vis=S.state.suppliers||[];
  if(!vis.length){$('chips').innerHTML='<span class="muted">当前没有可见报价：点「载入示例」载入三家示例报价，或上传自有报价。</span>';$('scopeHint').textContent='';$('pillScope').textContent='范围：未选';$('btnRun').disabled=true;return}
  $('btnRun').disabled=false;
  $('chips').innerHTML=vis.map(s=>`<div class="chip ${S.selected.includes(s)?'on':''}" data-sid="${esc(s)}">${S.selected.includes(s)?'✓ ':''}${esc(s)} ${esc(names[s]||'')}<button class="x" data-clear-sid="${esc(s)}" title="清除该家">×</button></div>`).join('');
  document.querySelectorAll('.chip').forEach(c=>c.onclick=e=>{if(e.target.dataset.clearSid)return;const s=c.dataset.sid;S.selected=S.selected.includes(s)?S.selected.filter(x=>x!==s):[...S.selected,s];renderChips();markStale('供应商勾选已变更')});
  document.querySelectorAll('[data-clear-sid]').forEach(b=>b.onclick=async e=>{e.stopPropagation();await clearOneSupplier(b.dataset.clearSid)});
  $('scopeHint').textContent=`已选 ${S.selected.length}/${vis.length} 家`;
  $('pillScope').textContent='范围：'+(S.selected.join('/')||'未选');
}
async function clearOneSupplier(sid){
  try{
    const d=await api('/api/clear_supplier',{supplier_id:sid});
    S.state=d.state;S.selected=S.selected.filter(s=>s!==sid);
    renderCards();renderChips();markStale(`已清除供应商 ${sid}`);
    toast(`已清除供应商 ${sid} 的示例报价（仅本次隐藏，可再点「载入示例」恢复）。`);
  }catch(e){toast(e.message,true)}
}
function selectAll(){S.selected=[...(S.state.suppliers||[])];renderChips();markStale('供应商勾选已变更')}
function clearAll(){S.selected=[];renderChips();markStale('供应商勾选已变更')}
function alphaValid(v){const n=Number(v);return v!==''&&isFinite(n)&&n>0&&n<=1}
$('fOrigin').onchange=()=>markStale('默认起始城市已变更');
$('fAlpha').addEventListener('input',()=>{const v=$('fAlpha').value.trim(),ok=alphaValid(v);$('alphaHint').textContent=ok?'取值 0<α≤1，默认 0.80；修改后需点「运行分配模拟」生效':'α 必须是 0<α≤1 的数字；请修正后再运行';$('alphaHint').style.color=ok?'':'var(--bad)';if(ok){S.alpha=v;$('pillAlpha').textContent='α：'+v;markStale('α 已变更')}});

function savedSegList(){const out={};Object.keys(S.blocks).forEach(oid=>{if(S.releases&&S.releases[oid])return;const m=(S.blocks[oid]||{}).savedSegments||{};const keys=Object.keys(m);if(keys.length)out[oid]=keys.map(u=>({unit_id:u,box_id:m[u].box_id,n_boxes:m[u].n_boxes}))});return out}
function savedReleaseList(){const out={};const rel=S.releases||{};Object.keys(rel).forEach(oid=>{const r=rel[oid];if(r&&r.segments&&r.segments.length)out[oid]=r});return out}
function simParams(){const p={suppliers:S.selected,default_origin_city:$('fOrigin').value.trim()||'苏州',alpha:$('fAlpha').value.trim()||'0.80',order_rows:S.orders.length?S.orders:undefined,selections:Object.fromEntries(((S.sim&&S.sim.result.comparisons)||[]).map(c=>[c.order_id,c.selected_supplier]))};const segs=savedSegList();if(Object.keys(segs).length)p.order_segments=segs;const rel=savedReleaseList();if(Object.keys(rel).length)p.order_releases=rel;return p}
async function runSim(silent){if(!(S.state.suppliers||[]).length){toast('当前没有可见报价：请点「载入示例」或上传自有报价。',true);return}if(!S.selected.length){if(!silent)toast('请至少选择一家供应商。',true);return}if(!alphaValid($('fAlpha').value.trim())){toast('箱型容积折减系数 α 必须是 0<α≤1 的数字。',true);return}
  const b=$('btnRun');b.disabled=true;b.innerHTML='<span class="spin"></span> 计算中';const dropped=pendList().length;
  try{
    S.sim=await api('/api/simulate',simParams());
    S.recalcSeq={};S.releases={};S.picked=new Set();S.stale=false;
    $('runHint').textContent='已完成 · '+S.sim.scope+' · α='+S.sim.params.alpha;$('pillAlpha').textContent='α：'+S.sim.params.alpha;
    renderResult();$('pillData').textContent='计算完成';dot(2,true);dot(3,true);renderStale();
    if(dropped)toast(`已丢弃 ${dropped} 个未保存改动（已保存的人工指定已保留）。`);
    else if(!silent)toast('模拟完成。');
  }catch(e){toast(e.message,true)}finally{b.disabled=false;b.textContent='运行分配模拟'}}
function dot(n,on){$('dot'+n).className='dot'+(on?' g':'')}

/* ================= R4：12 列订单块 ================= */
const BLOCK_COLUMNS=['选择','供应商','申请人','SAP编码','药品名称','温区','数量','状态','推荐箱型','箱数','单箱金额','整票金额'];
const COLUMN_WIDTHS=[44,84,68,108,152,68,84,88,84,52,72,104];
function blockOf(oid){return (S.sim&&(S.sim.order_blocks||[]).find(x=>x.order_id===oid))||null}
function segMapFromBlock(b){const m={};(b.segments||[]).forEach(s=>{if(s.box_id&&s.box_id.indexOf(',')<0&&s.unit_id)m[s.unit_id]={box_id:s.box_id,n_boxes:s.n_boxes}});return m}
function initBlocks(){S.blocks={};S.recalcSeq={};(S.sim.order_blocks||[]).forEach(b=>{const seg=segMapFromBlock(b);const saved=b.status.state==='saved';S.blocks[b.order_id]={state:saved?'saved':'clean',segments:saved?JSON.parse(JSON.stringify(seg)):{},savedSegments:saved?JSON.parse(JSON.stringify(seg)):{},savedAt:b.status.saved_at||'',blockedSeg:'',blockedMsg:'',seq:0,lastSid:b.supplier_id||''}}) }
function segList(oid){const m=(S.blocks[oid]||{}).segments||{};return Object.keys(m).map(u=>({unit_id:u,box_id:m[u].box_id,n_boxes:m[u].n_boxes}))}
function blockEl(oid){return [...document.querySelectorAll('.oblk')].find(e=>e.dataset.oid===oid)||null}
function stateTagHtml(st){if(st.state==='dirty')return '<span class="tag warn">已修改未保存</span>';if(st.state==='saved')return '<span class="tag ok">已保存</span>';if(st.state==='blocked')return '<span class="tag bad">箱型/箱数非法</span>';return '<span class="tag">未修改</span>'}
function statusTagHtml(b){const k=b.status.kind||'';return `<span class="tag ${k}">${esc(b.status.text)}</span>`}
function supplierSelect(b){const sid=b.supplier_id||'';const opts=(b.supplier_options||[]).map(p=>`<option value="${esc(p.supplier_id)}" ${p.supplier_id===sid?'selected':''}>${esc(p.supplier_id)}</option>`).join('')||`<option value="">—</option>`;return `<select data-sup="1" data-oid="${esc(b.order_id)}">${opts}</select>`}
function segCellsHtml(b,seg){
  const st=S.blocks[b.order_id]||{state:'clean'};
  const bad=(st.state==='blocked'&&st.blockedSeg===seg.unit_id)?' bad':'';
  const span=`rowspan="${seg.row_span||1}"`;
  const inline=b.status.complete||b.status.manual_released;
  if(!seg.zone_id){return `<td ${span} class="muted${bad}">—</td><td ${span} class="num muted${bad}">—</td><td ${span} class="amt muted${bad}">—</td>`}
  if(!inline){
    const txt=seg.box_id?esc(seg.box_id):'待指定';
    return `<td ${span} class="muted${bad}">${txt}</td><td ${span} class="num muted${bad}">${seg.n_boxes||'—'}</td><td ${span} class="amt muted${bad}">${esc(seg.unit_price||'—')}</td>`;
  }
  if((seg.box_id||'').indexOf(',')>=0){
    return `<td ${span}${bad?' class="bad"':''} title="组合箱型（多箱型拼装）">${esc(seg.box_id)}</td>`+
           `<td ${span} class="num${bad}">${seg.n_boxes}</td><td ${span} class="amt${bad}">${esc(seg.unit_price||'')}</td>`;
  }
  /* 供应商箱型按固定库确认：选项只列该供应商在该温区提供的箱型，不再标「无报价」。
     若数据缺该线路报价，保存时会由服务端给出明确错误/人工单价入口。 */
  const opts=(seg.box_options||[]).map(o=>`<option value="${esc(o.box_id)}" ${o.box_id===seg.box_id?'selected':''}>${esc(o.label)}</option>`).join('');
  const hint=bad&&st.blockedMsg?`<div class="muted" style="color:var(--bad);font-size:11px">${esc(st.blockedMsg)}</div>`:'';
  return `<td ${span} class="${bad?'bad':''}"><select data-seg-box="1" data-oid="${esc(b.order_id)}" data-unit="${esc(seg.unit_id)}">${opts}</select>${hint}</td>`+
         `<td ${span} class="${bad?'bad':''}"><input type="number" min="1" step="1" data-seg-n="1" data-oid="${esc(b.order_id)}" data-unit="${esc(seg.unit_id)}" value="${seg.n_boxes}"></td>`+
         `<td ${span} class="amt">${esc(seg.unit_price||'')}</td>`;
}
function headTagsHtml(b){
  /* R5：处理完成后（完整 or 人工已计费）「异常说明 / 修改意见」两个标签消失。
     A 档放行后块内段控件仍可改箱型箱数；B 档没有段控件可改（缺温区/缺报价），
     故保留一个「修改人工单价」入口，否则单价填错就再也改不回来。 */
  const done=b.status.complete||b.status.manual_released;
  if(done){
    if(b.status.manual_released){
      const a=b.assign||{};
      const extra=(a.mode==='missing_data'||((b.manual||{}).source==='人工填写单价'))?'/单价':'';
      return `<button class="btn sm" data-manual-oid="${esc(b.order_id)}">修改人工指定${extra}</button>`;
    }
    return '';
  }
  const a=b.assign||{};
  const t1=`<span class="tipTag" data-tip="anomaly" data-oid="${esc(b.order_id)}" tabindex="0">异常说明</span>`;
  const t2=`<span class="tipTag advice" data-tip="advice" data-oid="${esc(b.order_id)}" tabindex="0">修改意见</span>`;
  const btn=`<button class="btn primary sm" data-manual-oid="${esc(b.order_id)}">${a.mode==='missing_data'?'补齐数据并计费':'人工指定箱型箱数'}</button>`;
  return t1+t2+btn;
}
function orderBlockHtml(b){
  const st=S.blocks[b.order_id]||{state:'clean'};
  const rows=b.rows||[], segs=b.segments||[];
  const n=rows.length, rs=b.rowspan||{AC:n,H:n,L:n};
  let segIdx=0,body='';
  rows.forEach((r,i)=>{
    const t=[];
    if(i===0){
      t.push(`<td rowspan="${rs.AC}">${supplierSelect(b)}</td>`);
      t.push(`<td rowspan="${rs.AC}">${esc(b.supplier_label||'—')}</td>`);
      t.push(`<td rowspan="${rs.AC}">${esc(b.applicant||'—')}</td>`);
    }
    t.push(`<td>${esc(r.sap_code)}</td><td>${esc(r.drug_name)}</td><td${r.row_title?` title="${esc(r.row_title)}"`:''}>${esc(r.zone_label)}${r.split&&r.split_index>0?'<span class="muted" title="同一订单行拆分的温区行"> ↳</span>':''}</td><td>${esc(r.qty_text)}</td>`);
    if(i===0)t.push(`<td rowspan="${rs.H}">${statusTagHtml(b)}</td>`);
    while(segIdx<segs.length&&segs[segIdx].row_start===i+1){t.push(segCellsHtml(b,segs[segIdx]));segIdx++;}
    if(i===0)t.push(`<td rowspan="${rs.L}" class="amt">${esc(b.total_amount||'—')}</td>`);
    body+=`<tr>${t.join('')}</tr>`;
  });
  const savedTxt=st.savedAt?`<span class="muted">上次保存 ${esc(String(st.savedAt).replace('T',' ').slice(11))}</span>`:'';
  const canSave=(st.state==='dirty');
  const cols=COLUMN_WIDTHS.map(w=>`<col style="width:${w}px">`).join('');
  // 12 列表头写成字面量（唯一真源在 workbench_blocks.BLOCK_COLUMNS，此顺序与之逐项一致）
  const thead='<th>选择</th><th>供应商</th><th>申请人</th><th>SAP编码</th><th>药品名称</th><th>温区</th><th>数量</th><th>状态</th><th>推荐箱型</th><th>箱数</th><th>单箱金额</th><th>整票金额</th>';
  return `<div class="oblk state-${st.state}${(S.picked&&S.picked.has(b.order_id))?' picked':''}" data-oid="${esc(b.order_id)}"><div class="obhead"><label class="pickbox" title="选中该票用于批量操作"><input type="checkbox" data-pick-oid="${esc(b.order_id)}" ${(S.picked&&S.picked.has(b.order_id))?'checked':''} aria-label="选中本单">选</label><b>订单 ${esc(b.plan_no||b.order_id)}</b>${statusTagHtml(b)}${stateTagHtml(st)}${savedTxt}<span class="sp"></span>${headTagsHtml(b)}<button class="btn primary sm" data-save-oid="${esc(b.order_id)}" ${canSave?'':'disabled'}>保存订单</button></div><div class="tblwrap"><table class="oblk-tbl"><colgroup>${cols}</colgroup><thead><tr>${thead}</tr></thead><tbody>${body}</tbody></table></div></div>`;
}
function replaceBlock(oid){const el=blockEl(oid);const b=blockOf(oid);if(!el||!b)return;const tmp=document.createElement('div');tmp.innerHTML=orderBlockHtml(b);el.replaceWith(tmp.firstElementChild)}

/* ================= R5：hover 0.5s 提示 ================= */
let tipTimer=null,tipHide=null;
function tipText(oid,kind){const b=blockOf(oid);if(!b)return '';const a=b.anomaly||{};return kind==='advice'?(a.suggestion||'暂无修改意见'):(a.text||'暂无异常说明')}
function showTip(anchor){
  const kind=anchor.dataset.tip,oid=anchor.dataset.oid;const pop=$('tipPop');
  pop.textContent=tipText(oid,kind);pop.style.display='block';
  const r=anchor.getBoundingClientRect(),pr=pop.getBoundingClientRect();
  let top=r.bottom+6;
  if(top+pr.height>window.innerHeight-8)top=Math.max(8,r.top-pr.height-6);
  let left=r.left;if(left+pr.width>window.innerWidth-8)left=Math.max(8,window.innerWidth-pr.width-8);
  pop.style.top=top+'px';pop.style.left=left+'px';
}
function hideTip(){const pop=$('tipPop');if(pop)pop.style.display='none'}
document.addEventListener('mouseover',e=>{const a=e.target.closest&&e.target.closest('[data-tip]');if(!a)return;clearTimeout(tipHide);clearTimeout(tipTimer);tipTimer=setTimeout(()=>showTip(a),500)});
document.addEventListener('mouseout',e=>{const a=e.target.closest&&e.target.closest('[data-tip]');if(!a)return;clearTimeout(tipTimer);clearTimeout(tipHide);tipHide=setTimeout(hideTip,150)});
document.addEventListener('click',e=>{const a=e.target.closest&&e.target.closest('[data-tip]');if(a){clearTimeout(tipTimer);showTip(a);return}if(!(e.target.closest&&e.target.closest('#tipPop')))hideTip()});
document.addEventListener('keydown',e=>{if(e.key!=='Enter')return;const a=document.activeElement;if(a&&a.dataset&&a.dataset.tip){e.preventDefault();showTip(a)}});

/* ================= 结果页渲染 ================= */
function kpiHtml(blocks){
  const units=blocks.reduce((n,b)=>n+(b.segments||[]).length,0);
  const complete=blocks.filter(b=>b.status.complete).length;
  const manual=blocks.filter(b=>b.status.manual_released).length;
  const blocked=blocks.filter(b=>b.status.kind==='bad').length;
  const other=blocks.length-complete-manual-blocked;
  return `<div class="kpis"><div class="kpi"><div class="lb">订单</div><div class="vl">${blocks.length}</div></div>
  <div class="kpi"><div class="lb">发运单元</div><div class="vl">${units}</div></div>
  <div class="kpi"><div class="lb">完整方案</div><div class="vl">${complete}</div></div>
  <div class="kpi"><div class="lb">人工指定·已计入</div><div class="vl">${manual}</div></div>
  <div class="kpi"><div class="lb">红级阻断 / 其他异常</div><div class="vl">${blocked} / ${other}</div></div></div>`;
}
function costCard(cs){
  if(!cs)return '<h2><span class="bar"></span>成本汇总</h2><div class="empty">暂无汇总</div>';
  const cmp=cs.comparable!==false;
  const neg=cmp&&String(cs.gap||'').charAt(0)==='-';
  /* D-01 连带修正：差额只在「当前覆盖票数 == 最优基准票数」时可比。
     只勾部分供应商时（如只勾 S2，有 3 票只在别家有价），current-best 会是负数，
     但那是覆盖不同造成的，不是人工指定造成的，不能标「人工指定更省」。 */
  const bestScope=(cs.orders||[]).filter(o=>o.best!=null&&o.best!=='').length;
  const scopeOk=cs.covered>=bestScope;
  const gapTxt=!cmp?'无可比方案':(scopeOk?`${esc(cs.gap)}${neg?'<span class="tag bad">人工指定更省</span>':''}`:`不可比（当前覆盖 ${cs.covered} 票，最优基准 ${bestScope} 票）`);
  const v=t=>cmp?esc(t):'无可比方案';
  return `<h2><span class="bar"></span>成本汇总</h2><p class="hint">最优/最差按全部可见供应商整票取最低/最高（不随页面勾选变化）；当前方案成本按页面实际选择与人工指定计算。三成本由服务端统一计算，页面与导出同源。</p>`+
    `<div class="costgrid"><div class="c"><div class="lb">最优选择成本</div><div class="vl">${v(cs.best)}</div></div>`+
    `<div class="c hi"><div class="lb">当前方案成本</div><div class="vl">${v(cs.current)}</div></div>`+
    `<div class="c"><div class="lb">最差选择成本</div><div class="vl">${v(cs.worst)}</div></div></div>`+
    `<div class="row"><span class="badge blue">当前与最优差额：${gapTxt}</span><span class="badge">覆盖票数：覆盖 ${cs.covered}/${cs.total} 票（含人工指定）</span><span class="badge">人工指定：${cs.manual_released||0} 票</span><span class="badge">无可用方案：${cs.no_plan} 票</span>${cs.blocked?`<span class="badge bad">红级阻断：${cs.blocked} 票</span>`:''}</div>`;
}
function renderCosts(){const box=$('costCard');if(box)box.innerHTML=costCard(S.sim.cost_summary);setExportEnabled(!!S.sim&&!S.stale)}
function batchZoneList(){
  const seen=new Map();
  (S.sim.order_blocks||[]).forEach(b=>(b.segments||[]).forEach(s=>{
    if(s.zone_id&&!seen.has(s.zone_id))seen.set(s.zone_id,s.zone_label||s.zone_id);
  }));
  return [...seen].map(([zone_id,label])=>({zone_id,label}));
}
function batchBoxOptionsForZone(zone){
  const seen=new Set();
  (S.sim.order_blocks||[]).forEach(b=>(b.segments||[]).forEach(s=>{
    if(!s.zone_id)return;
    if(zone&&s.zone_id!==zone)return;
    (s.box_options||[]).forEach(o=>seen.add(o.box_id));
    if(s.box_id&&s.box_id.indexOf(',')<0)seen.add(s.box_id);
  }));
  return [...seen].sort();
}
function batchBoxOptions(){return batchBoxOptionsForZone('')}
function fillBatchBox(zone){
  const el=$('bBox');if(!el)return;
  const opts=batchBoxOptionsForZone(zone);
  el.innerHTML=opts.length?opts.map(b=>`<option value="${esc(b)}">${esc(b)}</option>`).join(''):'<option value="">（无候选箱型）</option>';
}
function batchBarHtml(){
  if(!S.sim)return '';
  const total=(S.sim.order_blocks||[]).length;
  const zones=batchZoneList();
  const zoneOpts=zones.map(z=>`<option value="${esc(z.zone_id)}">${esc(z.label)}</option>`).join('');
  return `<div id="batchBar">
  <div class="bbrow"><b>已选 <span id="bbCount">${S.picked.size}</span> / 共 <span id="bbTotal">${total}</span> 单</b>
    <button class="btn sm" onclick="pickAllOrders()">全选</button>
    <button class="btn sm" onclick="pickInvertOrders()">反选</button>
    <button class="btn sm" onclick="pickAbnormalOrders()">仅选异常票</button>
    <button class="btn sm" onclick="pickClearOrders()">清空选择</button>
    <button class="btn sm" onclick="openBatchEdit()">批量编辑…</button>
    <button class="btn primary sm" onclick="batchSave()">批量保存</button>
    <button class="btn sm" onclick="cancelBatch()">中止</button>
    <span id="batchHint" class="muted">勾选订单后可批量修改；「应用」只计算，点「批量保存」才写入。</span></div>
  <div class="bbrow"><span>批量供应商</span>
    <select id="bSup"><option value="">请选择…</option>${(S.sim.all_suppliers||[]).map(s=>`<option value="${esc(s)}">${esc(s)}</option>`).join('')}</select>
    <button class="btn sm" onclick="batchApply('sup')">应用</button>
    <span class="bbsep"></span>
    <span>批量箱型</span><select id="bZone" onchange="fillBatchBox(this.value)"><option value="">全部温区</option>${zoneOpts}</select>
    <select id="bBox">${batchBoxOptionsForZone('').map(b=>`<option value="${esc(b)}">${esc(b)}</option>`).join('')||'<option value="">（无候选箱型）</option>'}</select>
    <button class="btn sm" onclick="batchApply('box')">应用</button>
    <span class="bbsep"></span>
    <span>批量箱数</span><select id="bQtyZone"><option value="">全部温区</option>${zoneOpts}</select>
    <input id="bQty" type="number" min="1" step="1" placeholder="箱数" style="width:86px">
    <button class="btn sm" onclick="batchApply('qty')">应用</button>
    <span id="batchReport" class="muted"></span></div></div>`;
}
function pickAllOrders(){if(!S.sim)return;S.picked=new Set((S.sim.order_blocks||[]).map(b=>b.order_id));updatePickedUI()}
function pickInvertOrders(){
  if(!S.sim)return;
  const all=(S.sim.order_blocks||[]).map(b=>b.order_id);
  S.picked=new Set(all.filter(id=>!S.picked.has(id)));
  updatePickedUI();
}
function pickAbnormalOrders(){
  if(!S.sim)return;
  S.picked=new Set((S.sim.order_blocks||[]).filter(b=>(b.anomaly||{}).show).map(b=>b.order_id));
  updatePickedUI();
}
function pickClearOrders(){S.picked=new Set();updatePickedUI()}
function updatePickedUI(){
  document.querySelectorAll('[data-pick-oid]').forEach(cb=>{
    const on=S.picked.has(cb.dataset.pickOid);
    cb.checked=on;
    const blk=cb.closest('.oblk');if(blk)blk.classList.toggle('picked',on);
  });
  const c=$('bbCount'),t=$('bbTotal');
  if(c)c.textContent=S.picked.size;
  if(t)t.textContent=((S.sim&&S.sim.order_blocks)||[]).length;
}
function refreshSummaryUI(){
  if(!S.sim)return;
  const k=$('resultBody').querySelector('.kpis');
  if(k)k.outerHTML=kpiHtml(S.sim.order_blocks||[]);
  renderCosts();
}
function renderResult(){
  initBlocks();
  const blocks=S.sim.order_blocks||[];
  let h=kpiHtml(blocks);
  h+=`<div class="card" id="blockCard"><h2><span class="bar"></span>订单明细</h2><p class="hint">每个订单一个块，共 12 列；改「推荐箱型」或「箱数」后金额立即重算，再点「保存订单」逐单保存。异常票点「异常说明 / 修改意见」悬浮 0.5 秒看原因；已处理票点「修改人工指定」可预填后回改。批量操作：先勾选，再在工具条或「批量编辑…」里改，最后「批量保存」。</p>${batchBarHtml()}${blocks.length?blocks.map(b=>orderBlockHtml(b)).join(''):'<div class="empty">没有可分配订单</div>'}</div>`;
  h+=`<div class="card" id="costCard">${costCard(S.sim.cost_summary)}</div>`;
  h+=`<div class="card"><div class="row"><button class="btn primary" onclick="savePlan()">保存方案并进入校验与导出</button><span id="saveHint" class="muted"></span></div></div>`;
  $('resultBody').innerHTML=h;S.lastCost=S.sim.cost_summary||null;bindResultEvents();updatePickedUI();setExportEnabled(!!S.sim&&!S.stale);
}
function bindResultEvents(){
  const host=$('resultBody');if(!host)return;
  host.onchange=e=>{const t=e.target;
    if(t.dataset.sup){switchSupplier(t.dataset.oid,t.value);return}
    if(t.dataset.segBox){onSegBoxChange(t);return}
    if(t.dataset.segN){onSegNChange(t);return}
    if(t.dataset.pickOid){if(t.checked)S.picked.add(t.dataset.pickOid);else S.picked.delete(t.dataset.pickOid);updatePickedUI();return}
    if(t.id==='bZone'){fillBatchBox(t.value);return}};
  host.onclick=e=>{
    const b=e.target.closest('[data-save-oid]');if(b){saveOneOrder(b.dataset.saveOid);return}
    const m=e.target.closest('[data-manual-oid]');if(m){openManual(m.dataset.manualOid);return}
    const j=e.target.closest('[data-jump]');if(j){const el=blockEl(j.dataset.jump);if(el){el.scrollIntoView({block:'center',behavior:'smooth'});el.classList.add('intercept');setTimeout(()=>el.classList.remove('intercept'),1600)}}
  };
}
function blockSeg(oid,unit){const b=blockOf(oid);return b?((b.segments||[]).find(s=>s.unit_id===unit)||null):null}
function onSegBoxChange(el){
  const oid=el.dataset.oid,unit=el.dataset.unit,seg=blockSeg(oid,unit);
  const n=(seg&&seg.n_boxes)||1;
  const segs=segList(oid).filter(s=>s.unit_id!==unit).concat([{unit_id:unit,box_id:el.value,n_boxes:n}]);
  recalcOrder(oid,segs,null);
}
function onSegNChange(el){
  const oid=el.dataset.oid,unit=el.dataset.unit,seg=blockSeg(oid,unit);
  const raw=String(el.value||'').trim(),n=/^\d+$/.test(raw)?parseInt(raw,10):NaN;
  if(!(n>0)){const st=S.blocks[oid];st.state='blocked';st.blockedSeg=unit;st.blockedMsg='箱数必须是正整数';replaceBlock(oid);toast('箱数必须是正整数（已回滚到上次有效值）。',true);return}
  if(!(seg&&seg.box_id)){toast('请先选择箱型，再填写箱数。',true);replaceBlock(oid);return}
  const segs=segList(oid).filter(s=>s.unit_id!==unit).concat([{unit_id:unit,box_id:seg.box_id,n_boxes:n}]);
  recalcOrder(oid,segs,null);
}
function applyRecalcResponse(oid,d,st,opts){
  opts=opts||{};
  const cs=((S.sim.result.comparisons)||[]).find(x=>x.order_id===oid);
  if(cs){cs.selected_supplier=d.supplier_id;cs.selected_complete=!!(d.block&&d.block.status.complete);(cs.proposals||[]).forEach(p=>p.is_selected=p.supplier_id===d.supplier_id)}
  else if(d.result_comparisons){S.sim.result.comparisons=d.result_comparisons}
  const i=(S.sim.order_blocks||[]).findIndex(x=>x.order_id===oid);
  if(i>=0)S.sim.order_blocks[i]=d.block;
  if(d.released&&d.manual_quote){
    /* A 档的 unit_price 是真实报价，不是人工单价：存进 S.releases 会被下次保存
       当成「人工填写单价」；只有 B 档（人工填写单价）才保留单价。 */
    const q=d.manual_quote, keepPrice=(q.source==='人工填写单价');
    S.releases[oid]={segments:(q.segments||[]).map(s=>({zone_id:s.zone_id,box_id:s.box_id,n_boxes:s.n_boxes,unit_price:keepPrice?(s.unit_price||''):''})),supplier_id:d.supplier_id,missing_fields:q.missing_fields||[],order_fields:q.order_fields||opts.order_fields||{}};
  }else if(opts.supplierSwitched){delete S.releases[oid]}
  if(st){
    if(opts.supplierSwitched){st.segments={};st.savedSegments={};st.state='clean';st.savedAt=''}
    else if(opts.manualApply){st.segments=segMapFromBlock(d.block);st.savedSegments=JSON.parse(JSON.stringify(st.segments));st.state='saved';st.savedAt=d.saved_at||''}
    else{st.segments=segMapFromBlock(d.block);st.state=Object.keys(st.segments).length?'dirty':'clean'}
    st.blockedSeg='';st.blockedMsg='';
  }
  S.sim.cost_summary=d.cost_summary;S.lastCost=d.cost_summary;
  if(!opts.batch)renderCosts();
  replaceBlock(oid);
  const k=$('resultBody').querySelector('.kpis');if(k&&!opts.batch)k.outerHTML=kpiHtml(S.sim.order_blocks||[]);
}
async function recalcOrder(oid,segs,sid,opts){
  opts=opts||{};
  const st=S.blocks[oid];if(!st&&!opts.batch)return false;
  const seq=(S.recalcSeq[oid]=(S.recalcSeq[oid]||0)+1);if(st)st.seq=seq;
  const body={order_id:oid,params:simParams(),base_result:S.sim.result};
  if(sid)body.supplier_id=sid;
  if(segs)body.segments=segs;
  if(opts.manual)body.manual=opts.manual;
  try{
    const d=await api('/api/recalc_order',body);
    if(S.recalcSeq[oid]!==seq)return false;
    applyRecalcResponse(oid,d,st,opts);
    return true;
  }catch(e){
    if(S.recalcSeq[oid]!==seq)return false;
    if(st&&!opts.manual){st.state='blocked';st.blockedSeg=(e.data&&(e.data.unit_id||''))||'';st.blockedMsg=e.message;replaceBlock(oid)}
    if(!opts.batch)toast(e.message,true);
    return false;
  }
}
async function switchSupplier(oid,sid){
  const st=S.blocks[oid];const old=st&&st.lastSid;
  const ok=await recalcOrder(oid,[],sid,{supplierSwitched:true});
  if(ok){if(st)st.lastSid=sid;toast('已切换供应商，该票原人工调整已重置。')}
}
async function saveOneOrder(oid,opts){
  opts=opts||{};
  const st=S.blocks[oid];if(!st)return {ok:false,error:'未找到该订单'};
  if(st.state==='blocked'){if(!opts.batch)toast('请先把箱型/箱数改回合法值。',true);return {ok:false,error:'请先把箱型/箱数改回合法值'}}
  const body={order_id:oid,params:simParams(),base_result:S.sim.result};
  const rel=S.releases[oid];
  if(rel)body.manual=rel;else body.segments=segList(oid);
  try{
    const d=await api('/api/save_order',body);
    const mapped=segMapFromBlock(d.block||{});
    if(Object.keys(mapped).length){st.segments=mapped;st.savedSegments=JSON.parse(JSON.stringify(mapped))}
    else{st.savedSegments=JSON.parse(JSON.stringify(st.segments||{}))}
    st.state=Object.keys(st.savedSegments).length?'saved':'clean';
    st.savedAt=d.saved_at||'';st.blockedSeg='';st.blockedMsg='';
    const i=(S.sim.order_blocks||[]).findIndex(x=>x.order_id===oid);
    if(i>=0&&d.block)S.sim.order_blocks[i]=d.block;
    if(d.released&&d.manual_quote){
      const q=d.manual_quote,keep=(q.source==='人工填写单价');
      S.releases[oid]={segments:(q.segments||[]).map(s=>({zone_id:s.zone_id,box_id:s.box_id,n_boxes:s.n_boxes,unit_price:keep?(s.unit_price||''):''})),supplier_id:d.supplier_id,missing_fields:q.missing_fields||[],order_fields:q.order_fields||{}};
    }
    S.sim.cost_summary=d.cost_summary;S.lastCost=d.cost_summary;
    if(!opts.batch){renderCosts();replaceBlock(oid);toast(d.other_orders_unchanged?`订单 ${oid} 已保存（${d.saved_at}）。`:'订单已保存，但检测到其他结果变化，请复核。',!d.other_orders_unchanged)}
    else replaceBlock(oid);
    return {ok:true,amount:d.amount,block:d.block};
  }catch(e){if(!opts.batch)toast(e.message,true);return {ok:false,error:e.message,code:e.code||''}}
}

/* ================= R5：人工指定 / 缺失数据需求 弹窗（v8 逐温区 + 供应商联动 + 预填） ================= */
function optionsForSeg(a,sid,zid,seg){
  const by=(a&&a.box_by_supplier||{})[sid];
  if(by&&by[zid])return by[zid];
  if(seg&&(seg.box_options||[]).length)return seg.box_options;
  return (a&&a.box_by_zone||{})[zid]||[];
}
function manualNeedsPrice(){
  const m=S.manual;if(!m)return false;
  const a=m.assign||{};
  if(m.needCity||m.needZone)return true;
  /* 已按人工单价计费的票：即使修正城市/温区后该线路已有真实报价，也必须保留
     单价输入，否则再次修改会把人工单价丢掉、退回真实报价。 */
  if((m.manual||{}).source==='人工填写单价')return true;
  const by=a.requires_price_by_supplier||{};
  if(by[m.supplier])return true;
  return (m.rows||[]).some(r=>{
    const opts=(a.box_by_supplier||{})[m.supplier]?.[r.zone_id]||[];
    const hit=opts.find(o=>o.box_id===r.box_id);
    return hit&&hit.has_rate===false;
  });
}
function updateManualPrice(){
  const m=S.manual;if(!m)return;
  const wrap=$('mPriceWrap');if(!wrap)return;
  const need=manualNeedsPrice();
  wrap.style.display=need?'block':'none';
  m.showPrice=need;
}
function renderManualModal(){
  const m=S.manual;if(!m)return;
  const b=blockOf(m.oid);if(!b)return;
  const a=m.assign||{};
  const needZone=!!m.needZone,needCity=!!m.needCity;
  const zoneOptions=a.zone_options||[];
  const zoneCell=(row,i)=>{
    if(!needZone)return `<span>${esc(row.zone_label||row.zone_id||'—')}</span>`;
    return `<select data-mzone="${i}" style="width:100%;padding:5px">${zoneOptions.map(z=>`<option value="${esc(z.zone_id)}" ${z.zone_id===row.zone_id?'selected':''}>${esc(z.label)}</option>`).join('')}</select>`;
  };
  const rowsHtml=(m.rows||[]).map((row,i)=>{
    const opts=((a.box_by_supplier||{})[m.supplier]?.[row.zone_id]||row.options||[]).slice();
    if(row.box_id&&!opts.some(o=>o.box_id===row.box_id))opts.unshift({box_id:row.box_id,label:row.box_id,has_rate:true});
    return `<tr data-row="${i}"><td>${zoneCell(row,i)}</td>
      <td><select data-mbox="${i}" style="width:100%;padding:5px">${opts.map(o=>`<option value="${esc(o.box_id)}" ${o.box_id===row.box_id?'selected':''}>${esc(o.label||o.box_id)}</option>`).join('')}</select></td>
      <td><input data-mqty="${i}" type="number" min="1" step="1" value="${row.n_boxes||''}" placeholder="箱数" style="width:90px;padding:5px"></td></tr>`;
  }).join('');
  const splitNote=(a.split_rows||[]).length?`<p class="hint" style="color:var(--brand)">该订单有 ${a.split_rows.length} 行写了多个温区（${a.split_rows.map(x=>esc(x.raw)).join('；')}），已拆成多个温区行；请分别选择箱型与箱数。</p>`:'';
  const cityInp=needCity?`<div class="field" style="margin-bottom:12px"><label>医院所在城市（必填）</label><input id="mCity" placeholder="如：苏州市" value="${esc(m.city||'')}"><span class="muted" style="font-size:11.5px">${esc((a.missing_fields||[]).find(f=>f.field==='医院所在城市')?.hint||'')}</span></div>`
    :(m.city?`<p class="hint">已补齐城市：${esc(m.city)}（本次会话有效）</p>`:'');
  const priceBlock=`<div id="mPriceWrap" class="field" style="margin-top:12px;display:none"><label>人工填写单价（元/箱，必填）</label><input id="mPrice" inputmode="decimal" value="${esc(m.price||'')}" placeholder="请填写单价，无默认值"><span class="muted" style="font-size:11.5px">系统不推断单价、不填 0、不拿别家或别线路报价顶替；留空无法保存。</span></div>`;
  $('manualTitle').textContent=`订单 ${b.plan_no||m.oid} · ${a.mode==='missing_data'?'缺失数据需求':'人工指定箱型箱数'}`;
  $('manualBody').innerHTML=`${splitNote}<p class="hint">${esc(a.reason_cn||'该票当前没有可执行方案，可人工指定箱型与箱数。')}</p>
    <div class="field" style="margin-bottom:12px"><label>供应商</label><select id="mSup" style="width:100%;padding:8px">${(a.suppliers||[]).map(s=>`<option value="${esc(s)}" ${s===m.supplier?'selected':''}>${esc(s)}</option>`).join('')}</select><span class="muted" style="font-size:11.5px">箱型候选来自该供应商的固定箱型库；切换供应商时同步刷新。</span></div>
    ${cityInp}
    <div class="tblwrap"><table><thead><tr><th>温区</th><th>箱型</th><th>箱数</th></tr></thead><tbody>${rowsHtml||'<tr><td colspan="3" class="muted">该订单没有可指定温区</td></tr>'}</tbody></table></div>
    ${priceBlock}
    ${m.needZone?'<p class="hint">原订单温区无法识别，请先在每行选择正确温区。</p>':''}
    <p class="hint" style="margin-top:12px">保存后立即逐票重算并计费（不是全批重跑）；补齐的数据仅本票本次会话生效，不写回订单文件、不进报价文件。</p>`;
  const sup=$('mSup');if(sup)sup.onchange=()=>{m.supplier=sup.value;m.rows.forEach(r=>{r.options=optionsForSeg(a,sup.value,r.zone_id,r.seg);if(r.box_id&&!r.options.some(o=>o.box_id===r.box_id))r.box_id=(r.options[0]||{}).box_id||''});renderManualModal()};
  if($('mCity'))$('mCity').oninput=()=>{m.city=$('mCity').value};
  if($('mPrice'))$('mPrice').oninput=()=>{m.price=$('mPrice').value};
  document.querySelectorAll('[data-mzone]').forEach(el=>el.onchange=()=>{const i=+el.dataset.mzone,row=m.rows[i];row.zone_id=el.value;row.zone_label=(zoneOptions.find(z=>z.zone_id===el.value)||{}).label||el.value;row.options=optionsForSeg(a,m.supplier,row.zone_id,row.seg);if(row.box_id&&!row.options.some(o=>o.box_id===row.box_id))row.box_id=(row.options[0]||{}).box_id||'';renderManualModal()});
  document.querySelectorAll('[data-mbox]').forEach(el=>el.onchange=()=>{m.rows[+el.dataset.mbox].box_id=el.value;updateManualPrice()});
  document.querySelectorAll('[data-mqty]').forEach(el=>el.oninput=()=>{m.rows[+el.dataset.mqty].n_boxes=parseInt(el.value,10)||0});
  updateManualPrice();
}
function openManual(oid){
  const b=blockOf(oid);if(!b)return;
  const a=b.assign||{};
  const sid=b.supplier_id||a.default_supplier||(a.suppliers||[])[0]||'';
  const needZone=(a.missing_fields||[]).some(f=>f.field==='运输温区');
  const needCity=(a.missing_fields||[]).some(f=>f.field==='医院所在城市');
  const zoneOptions=a.zone_options||[];
  const rows=[];
  (b.segments||[]).filter(s=>s.zone_id).forEach(s=>{
    let zid=s.zone_id;
    let box=(s.box_id||'').indexOf(',')<0?s.box_id:'';
    const opts=optionsForSeg(a,sid,zid,s);
    if(!opts.some(o=>o.box_id===box))box=(opts[0]||{}).box_id||'';
    rows.push({zone_id:zid,zone_label:s.zone_label||zid,box_id:box,n_boxes:s.n_boxes||0,options:opts,seg:s});
  });
  if(!rows.length){
    const z=zoneOptions[0]||{zone_id:'',label:''};
    rows.push({zone_id:z.zone_id||'',zone_label:z.label||'',box_id:'',n_boxes:0,options:optionsForSeg(a,sid,z.zone_id||'',null)});
  }
  if(needZone)rows.forEach(r=>{if(!r.zone_id){r.zone_id=(zoneOptions[0]||{}).zone_id||'';r.zone_label=(zoneOptions[0]||{}).label||'';r.options=optionsForSeg(a,sid,r.zone_id,null);if(!r.box_id)r.box_id=(r.options[0]||{}).box_id||''}});
  const man=b.manual||{};
  S.manual={oid,assign:a,supplier:sid,rows,needCity,needZone,
            city:((man.order_fields||{})['医院所在城市']||''),
            price:(man.unit_price||''),showPrice:false,manual:man};
  $('manualSave').disabled=false;
  $('manualHint').textContent='';
  $('manualModal').classList.add('show');
  renderManualModal();
}
function closeManual(){$('manualModal').classList.remove('show');S.manual=null}
async function saveManual(){
  const m=S.manual;if(!m)return;
  const b=blockOf(m.oid);if(!b)return;
  const a=m.assign||{};
  const hint=t=>{$('manualHint').textContent=t};
  const city=$('mCity')?$('mCity').value.trim():(m.city||'');
  const price=$('mPrice')?$('mPrice').value.trim():(m.price||'');
  if(m.needCity&&!city){hint('请填写医院所在城市');return}
  const needPrice=manualNeedsPrice();
  if(needPrice&&!price){hint('请填写人工单价（元/箱）后再保存');return}
  if(needPrice&&!(Number(price)>0)){hint('人工单价必须是大于 0 的数字');return}
  const segs=[];
  for(const r of m.rows){
    if(!r.zone_id){hint('请选择运输温区');return}
    if(!r.box_id){hint('请为每个温区选择箱型');return}
    if(!(r.n_boxes>0)){hint('箱数必须是正整数');return}
    segs.push({zone_id:r.zone_id,box_id:r.box_id,n_boxes:r.n_boxes,unit_price:needPrice?price:''});
  }
  if(!segs.length){hint('请至少指定一个温区段');return}
  const need=(a.missing_fields||[]).map(f=>f.field);
  $('manualSave').disabled=true;$('manualHint').textContent='正在逐票重算并计费…';
  const ok=await recalcOrder(m.oid,null,null,{manual:{segments:segs,supplier_id:m.supplier,order_fields:city?{'医院所在城市':city}:{},missing_fields:need},manualApply:true});
  $('manualSave').disabled=false;
  if(ok){$('manualHint').textContent='';closeManual();toast(`订单 ${m.oid} 已按人工指定计费（${needPrice?('单价 '+price):'供应商报价'}）。`)}
  else $('manualHint').textContent='保存未通过，请按提示修正后重试';
}

/* ================= R7：多选与批量（v8：应用/保存分离、按温区、真实成败） ================= */
function cancelBatch(){S.batch.cancel=true;toast('已请求中止，当前票完成后停止。')}
function batchHint(){
  const b=S.batch;const h=$('batchHint');if(!h)return;
  h.textContent=b.running?`进行中 ${b.done}/${b.total}（成功 ${b.ok} / 跳过 ${b.skip} / 失败 ${b.fail}）`:(
    b.total?`完成 ${b.done}/${b.total}（成功 ${b.ok} / 跳过 ${b.skip} / 失败 ${b.fail}）`:'勾选订单后可批量修改；「应用」只计算，点「批量保存」才写入。');
}
function renderBatchReport(text,failed){
  const h=$('batchReport');if(!h)return;
  const list=(failed||[]).slice(0,6);
  h.innerHTML=esc(text)+(list.length?`　失败/跳过：${list.map(x=>`<a data-jump="${esc(x.oid)}">${esc(x.plan)}</a>`).join('、')}${(failed||[]).length>6?' 等':''}`:'');
}
async function batchApply(kind){
  if(S.batch.running){toast('批量操作正在进行中。',true);return}
  const oids=[...S.picked];
  if(!oids.length){toast('请先勾选要批量处理的订单。',true);return}
  const sup=($('bSup')||{}).value||'';
  const box=($('bBox')||{}).value||'';
  /* v8：箱型用 bZone、箱数用 bQtyZone（两个独立的温区选择器） */
  const zone=(kind==='qty'?($('bQtyZone')||{}).value:($('bZone')||{}).value)||'';
  const qtyRaw=(($('bQty')||{}).value||'').trim();
  const qty=/^\d+$/.test(qtyRaw)?parseInt(qtyRaw,10):NaN;
  if(kind==='sup'&&!sup){toast('请选择要批量切换的供应商。',true);return}
  if(kind==='box'&&!box){toast('请选择要批量应用的箱型。',true);return}
  if(kind==='qty'&&!(qty>0)){toast('批量箱数必须是正整数。',true);return}
  S.batch={running:true,done:0,total:oids.length,ok:0,skip:0,fail:0,cancel:false};
  const reasons={},failed=[];
  batchHint();
  for(const oid of oids){
    if(S.batch.cancel)break;
    const b=blockOf(oid);let ok=false,reason='';
    if(kind==='sup'){
      if(!b||!(b.supplier_options||[]).some(p=>p.supplier_id===sup))reason='该供应商在本票无方案';
      else{ok=await recalcOrder(oid,[],sup,{supplierSwitched:true,batch:true});if(!ok)reason=((S.blocks[oid]||{}).blockedMsg||'应用后仍不可计价')}
    }else if(!b||!(b.status.complete||b.status.manual_released)){
      reason='异常票请用「人工指定」逐票处理';
    }else{
      const segs=((b&&b.segments)||[]).filter(s=>s.zone_id&&s.editable&&(s.box_id||'').indexOf(',')<0);
      const targets=zone?segs.filter(s=>s.zone_id===zone):segs;
      if(!segs.length)reason='无可用箱型段';
      else if(!targets.length)reason='本票无该温区';
      else if(kind==='box'){
        /* 供应商箱型固定：只要该供应商在本温区提供该箱型即可应用；
           是否缺报价交给服务端按真实报价判断，不在前端提前跳过。 */
        const bad=targets.find(s=>!(s.box_options||[]).some(o=>o.box_id===box));
        if(bad)reason=`${bad.zone_label||bad.zone_id} 该供应商无此箱型`;
      }
      if(!reason){
        const list=segs.map(s=>{
          const hit=targets.indexOf(s)>=0;
          return {unit_id:s.unit_id,zone_id:s.zone_id,
                  box_id:(hit&&kind==='box')?box:s.box_id,
                  n_boxes:(hit&&kind==='qty')?qty:(s.n_boxes||1)};
        });
        ok=await recalcOrder(oid,list,null,{batch:true});
        if(!ok)reason=((S.blocks[oid]||{}).blockedMsg||'计算失败');
      }
    }
    S.batch.done++;
    if(ok)S.batch.ok++;
    else{S.batch.skip++;reasons[reason||'未说明原因']=(reasons[reason||'未说明原因']||0)+1;failed.push({oid,plan:(b&&b.plan_no)||oid})}
    batchHint();
  }
  const b=S.batch;b.running=false;
  const label=kind==='sup'?'供应商':kind==='box'?'箱型':'箱数';
  const text=`批量${label}完成：成功 ${b.ok} 单，跳过 ${b.skip} 单${b.cancel?'（已中止）':''}`;
  const detail=Object.keys(reasons).length?'（'+Object.keys(reasons).map(k=>k+' '+reasons[k]).join('；')+'）':'';
  renderBatchReport(text+detail,failed);
  refreshSummaryUI();
  toast(text+detail,b.skip>0);
}
async function batchSave(){
  if(S.batch.running){toast('批量操作正在进行中。',true);return}
  const oids=[...S.picked].filter(oid=>{const st=S.blocks[oid];return st&&['dirty','blocked'].includes(st.state)});
  if(!oids.length){toast('所选订单没有需要保存的改动（完整且未修改的票会跳过）。',true);return}
  S.batch={running:true,done:0,total:oids.length,ok:0,skip:0,fail:0,cancel:false};
  const failed=[];
  batchHint();
  for(const oid of oids){
    if(S.batch.cancel)break;
    const r=await saveOneOrder(oid,{batch:true});
    S.batch.done++;
    if(r.ok)S.batch.ok++;else{S.batch.fail++;failed.push({oid,plan:(blockOf(oid)||{}).plan_no||oid})}
    batchHint();
  }
  const b=S.batch;b.running=false;
  const text=`批量保存完成：成功 ${b.ok} 单，失败 ${b.fail} 单${b.cancel?'（已中止）':''}`;
  renderBatchReport(text,failed);
  refreshSummaryUI();
  toast(text+(failed.length?`；失败：${failed.slice(0,5).map(x=>x.plan).join('、')}`:''),failed.length>0);
}
async function runBatch(kind){return kind==='save'?batchSave():batchApply(kind)}

/* ---- 批量编辑弹窗：所选订单 × 温区，逐行改箱型/箱数 ---- */
function openBatchEdit(){
  if(!S.picked.size){toast('请先勾选要批量修改的订单。',true);return}
  const rows=[];
  (S.sim.order_blocks||[]).filter(b=>S.picked.has(b.order_id)
    && (b.status.complete||b.status.manual_released)).forEach(b=>{
    const sid=b.supplier_id||(b.assign||{}).default_supplier||'';
    (b.segments||[]).filter(s=>s.zone_id&&s.editable&&(s.box_id||'').indexOf(',')<0).forEach(s=>{
      const opts=optionsForSeg(b.assign||{},sid,s.zone_id,s);
      let box=s.box_id||'';
      if(!opts.some(o=>o.box_id===box))box=(opts[0]||{}).box_id||'';
      rows.push({oid:b.order_id,plan:b.plan_no||b.order_id,supplier:sid,zone_id:s.zone_id,
                 zone_label:s.zone_label||s.zone_id,box_id:box,n_boxes:s.n_boxes||1,options:opts});
    });
  });
  if(!rows.length){toast('所选订单没有可批量编辑的段；异常票请用「人工指定」逐票处理。',true);return}
  S.batchEdit={rows};
  $('batchTitle').textContent=`批量修改 ${S.picked.size} 个订单`;
  $('batchBody').innerHTML='';
  $('batchModal').classList.add('show');
  renderBatchEdit();
}
function closeBatchEdit(){$('batchModal').classList.remove('show');S.batchEdit=null}
function batchEditZones(){
  const seen=new Map();
  (S.batchEdit?S.batchEdit.rows:[]).forEach(r=>{if(!seen.has(r.zone_id))seen.set(r.zone_id,r.zone_label)});
  return [...seen].map(([zone_id,label])=>({zone_id,label}));
}
function batchEditBoxOptions(zone){
  const seen=new Set();
  (S.batchEdit?S.batchEdit.rows:[]).forEach(r=>{if(zone&&r.zone_id!==zone)return;(r.options||[]).forEach(o=>seen.add(o.box_id))});
  return [...seen].sort();
}
function renderBatchEdit(){
  const rows=S.batchEdit.rows;
  const zones=batchEditZones();
  const qzone=zones.map(z=>`<option value="${esc(z.zone_id)}">${esc(z.label)}</option>`).join('');
  const qbox=batchEditBoxOptions('').map(b=>`<option value="${esc(b)}">${esc(b)}</option>`).join('');
  let body='',lastOid=null,idx=0;
  rows.forEach((r,i)=>{
    const start=r.oid!==lastOid;lastOid=r.oid;
    const height=start?rows.filter(x=>x.oid===r.oid).length:0;
    const opts=(r.options||[]).slice();
    if(r.box_id&&!opts.some(o=>o.box_id===r.box_id))opts.unshift({box_id:r.box_id,label:r.box_id,has_rate:true});
    const oidCell=start?`<td class="oid" rowspan="${height}">${esc(r.plan)}<div class="muted" style="font-weight:400">${esc(r.supplier)}</div></td>`:'';
    body+=`<tr>${oidCell}<td>${esc(r.zone_label||r.zone_id)}</td>
      <td><select data-bebox="${i}" onchange="batchEditBox(${i},this.value)">${opts.map(o=>`<option value="${esc(o.box_id)}" ${o.box_id===r.box_id?'selected':''}>${esc(o.label||o.box_id)}</option>`).join('')}</select></td>
      <td><input data-beqty="${i}" type="number" min="1" step="1" value="${r.n_boxes}" oninput="batchEditQty(${i},this.value)"></td></tr>`;
    idx++;
  });
  $('batchBody').innerHTML=`<div class="quickbar"><span>统一设置</span>
    <select id="beZone"><option value="">全部温区</option>${qzone}</select>
    <select id="beBox"><option value="">选择箱型…</option>${qbox}</select>
    <button class="btn sm" onclick="batchQuickBox()">填入箱型</button>
    <input id="beQty" type="number" min="1" step="1" placeholder="箱数" style="width:84px">
    <button class="btn sm" onclick="batchQuickQty()">填入箱数</button>
    <span class="muted">只改表格值；点右下角「应用并计算」才提交。</span></div>
    <div class="tblwrap" style="max-height:55vh"><table class="batchgrid"><thead><tr><th>订单 / 供应商</th><th>温区</th><th>箱型</th><th>箱数</th></tr></thead><tbody>${body}</tbody></table></div>`;
  $('beZone').onchange=()=>{const z=$('beZone').value;const el=$('beBox');el.innerHTML=batchEditBoxOptions(z).map(b=>`<option value="${esc(b)}">${esc(b)}</option>`).join('')||'<option value="">（无候选）</option>'};
}
function batchEditBox(i,v){S.batchEdit.rows[i].box_id=v}
function batchEditQty(i,v){S.batchEdit.rows[i].n_boxes=parseInt(v,10)||0}
function batchQuickBox(){
  const zone=$('beZone').value,box=$('beBox').value;
  if(!box){toast('请选择箱型。',true);return}
  S.batchEdit.rows.forEach(r=>{if(!zone||r.zone_id===zone)r.box_id=box});
  renderBatchEdit();
}
function batchQuickQty(){
  const zone=$('beZone').value,q=parseInt($('beQty').value,10);
  if(!(q>0)){toast('箱数必须是正整数。',true);return}
  S.batchEdit.rows.forEach(r=>{if(!zone||r.zone_id===zone)r.n_boxes=q});
  renderBatchEdit();
}
async function applyBatchEdit(){
  if(S.batch.running){toast('批量操作正在进行中。',true);return}
  const rows=S.batchEdit?S.batchEdit.rows:[];
  if(!rows.length)return;
  const bad=rows.find(r=>!r.box_id||!(r.n_boxes>0));
  if(bad){$('batchEditHint').textContent='每行都要选择箱型并填写正整数箱数';return}
  const by=new Map();
  rows.forEach(r=>{if(!by.has(r.oid))by.set(r.oid,[]);by.get(r.oid).push(r)});
  S.batch={running:true,done:0,total:by.size,ok:0,skip:0,fail:0,cancel:false};
  $('batchEditApply').disabled=true;$('batchEditHint').textContent='正在逐票计算…';
  const failed=[];
  for(const [oid,rs] of by){
    if(S.batch.cancel)break;
    const segs=rs.map(r=>({zone_id:r.zone_id,box_id:r.box_id,n_boxes:r.n_boxes}));
    const ok=await recalcOrder(oid,segs,null,{batch:true});
    S.batch.done++;
    if(ok)S.batch.ok++;else{S.batch.fail++;failed.push({oid,plan:(blockOf(oid)||{}).plan_no||oid})}
    $('batchEditHint').textContent=`正在逐票计算… ${S.batch.done}/${S.batch.total}`;
  }
  $('batchEditApply').disabled=false;
  const b=S.batch;b.running=false;
  const text=`批量编辑完成：成功 ${b.ok} 单，失败 ${b.fail} 单${b.cancel?'（已中止）':''}`;
  closeBatchEdit();
  renderBatchReport(text,failed);
  refreshSummaryUI();
  toast(text+(failed.length?`；失败：${failed.slice(0,5).map(x=>x.plan).join('、')}`:''),failed.length>0);
}

/* ================= 保存与校验 ================= */
function pendList(){return Object.keys(S.blocks).filter(oid=>['dirty','blocked'].includes((S.blocks[oid]||{}).state))}
function renderPendBar(pend){
  let bar=$('pendBar');
  if(!pend||!pend.length){if(bar)bar.style.display='none';return}
  if(!bar){bar=document.createElement('div');bar.id='pendBar';document.body.appendChild(bar)}
  const names=pend.map(oid=>{const b=blockOf(oid);return {oid,plan:(b&&b.plan_no)||oid}});
  bar.innerHTML=`<b>还有 ${pend.length} 个订单未保存</b>（${names.slice(0,6).map(n=>esc(n.plan)).join('、')}${names.length>6?'…':''}）`+
    names.map(n=>`<a data-jump="${esc(n.oid)}">跳转 ${esc(n.plan)}</a>`).join('');
  bar.style.display='block';
  bar.querySelectorAll('[data-jump]').forEach(a=>a.onclick=()=>{const el=blockEl(a.dataset.jump);if(el){el.scrollIntoView({block:'center',behavior:'smooth'});el.classList.add('intercept');setTimeout(()=>el.classList.remove('intercept'),1600)}});
}
function interceptSave(){
  const pend=pendList();
  if(!pend.length){renderPendBar([]);return true}
  renderPendBar(pend);
  const el=blockEl(pend[0]);
  if(el){el.scrollIntoView({block:'center',behavior:'smooth'});el.classList.add('intercept');const f=el.querySelector('select,input');if(f)f.focus()}
  toast(`还有 ${pend.length} 个订单未保存，请先逐单保存后再进入校验与导出。`,true);
  return false;
}
function savePlan(){if(!interceptSave())return;S.saved=true;const pend=pendList().length;$('saveHint').textContent=pend?`已保存，仍有 ${pend} 票未保存。`:'方案与人工指定记录已保存。';toast(pend?`方案已保存，但还有 ${pend} 票未保存。`:'方案已保存。',pend>0);go(4)}
function splitCounts(blocks){
  const complete=blocks.filter(b=>b.status.complete).length;
  const manual=blocks.filter(b=>b.status.manual_released).length;
  const blocked=blocks.filter(b=>b.status.kind==='bad').length;
  const noplan=blocks.filter(b=>b.status.text==='无可用方案').length;
  const other=blocks.length-complete-manual-blocked-noplan;
  return {complete,manual,blocked,noplan,other};
}
function renderValidation(){
  if(!S.sim){$('selfBody').innerHTML='<div class="empty">请先完成模拟并保存方案。</div>';return}
  const blocks=S.sim.order_blocks||[],c=splitCounts(blocks),self=S.self;
  let extra='';
  if(self){
    const row=(lb,p,t)=>`<span class="badge ${p===t?'ok':'bad'}">${lb} ${p}/${t}</span>`;
    extra=`<div class="row" style="margin:12px 0">${row('内置回归',self.passed,self.total)}${row('Backup 拆列',self.backup_passed,self.backup_total)}${row('演示自检',self.demo.passed,self.demo.total)}${row('扩展自检',self.extensibility.passed,self.extensibility.total)}</div>`;
    if(self.v7){const a=self.v7.checks||[];extra+=`<div class="row" style="margin:8px 0"><span class="badge ${a.filter(x=>x.pass).length===a.length&&a.length?'ok':'bad'}">v7 自检 ${a.filter(x=>x.pass).length}/${a.length}</span></div>`}
    const disp=self.checks_display||self.checks||[];
    extra+=`<div class="tblwrap" style="max-height:30vh"><table><thead><tr><th>回归项</th><th>结果</th></tr></thead><tbody>${disp.map(x=>`<tr><td>${esc(x.name)}</td><td><span class="tag ${x.pass?'ok':'bad'}">${x.pass?'PASS':'FAIL'}</span></td></tr>`).join('')}</tbody></table></div>`;
  }
  $('selfBody').innerHTML=`<div class="tblwrap" style="margin-top:14px"><table><thead><tr><th>校验项</th><th>结果</th><th>说明</th></tr></thead><tbody>
  <tr><td>订单方案完整性</td><td><span class="tag ${c.other?'warn':'ok'}">${c.other?'待补齐':'通过'}</span></td><td>完整 ${c.complete} 票 · 人工指定已计入 ${c.manual} 票 · 其他异常 ${c.other} 票</td></tr>
  <tr><td>异常票分解</td><td><span class="tag ${(c.blocked+c.noplan)===0?'ok':'warn'}">${c.blocked+c.noplan} 票</span></td><td>红级阻断 ${c.blocked} 票 · 无可用方案 ${c.noplan} 票（均可人工指定或补齐数据）</td></tr>
  <tr><td>人工指定计费</td><td><span class="tag ok">已计入</span></td><td>覆盖 ${S.sim.cost_summary.covered}/${S.sim.cost_summary.total} 票（含人工指定 ${S.sim.cost_summary.manual_released||0} 票）</td></tr>
  <tr><td>结果时效</td><td><span class="tag ${S.stale?'warn':'ok'}">${S.stale?'已过期':'最新'}</span></td><td>${S.stale?'参数或数据已变更，导出已暂停':'导出可用'}</td></tr>
  </tbody></table></div>`+extra;
}
async function runSelf(){const b=$('btnSelf');b.disabled=true;b.innerHTML='<span class="spin"></span> 校验中';try{S.self=await api('/api/selftest',{});$('selfHint').textContent=`内置回归 ${S.self.passed}/${S.self.total} · 拆列 ${S.self.backup_passed}/${S.self.backup_total} · 演示 ${S.self.demo.passed}/${S.self.demo.total} · 扩展 ${S.self.extensibility.passed}/${S.self.extensibility.total}`;renderValidation();toast('校验完成。')}catch(e){toast(e.message,true)}finally{b.disabled=false;b.textContent='运行校验'}}
async function exportFile(kind){
  if(!S.sim){toast('请先运行模拟。',true);return}
  if(S.stale){toast('结果已过期：请点「运行分配模拟」后再导出。',true);return}
  try{
    toast('正在生成导出文件…');
    const params=simParams();params.selections=Object.fromEntries(S.sim.result.comparisons.map(c=>[c.order_id,c.selected_supplier]));
    const body={kind,params,order_rows:S.orders,anomaly_edits:{},order_segments:savedSegList(),order_releases:savedReleaseList()};
    const cs=S.lastCost||S.sim.cost_summary;if(cs)body.cost_summary=cs;
    const r=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(!r.ok){const j=await r.json();throw new Error(j.error||'导出失败')}
    const blob=await r.blob(),a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=kind==='appointment'?'预约单.xlsx':'模拟结果.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
    toast('导出文件已生成。');
  }catch(e){toast(e.message,true)}
}
(async()=>{try{await loadState();go(1);renderStale()}catch(e){toast('初始化失败：'+e.message,true)}})();
