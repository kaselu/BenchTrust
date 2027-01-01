"use strict";
const $=id=>document.getElementById(id),nonce=document.querySelector('meta[name=desk]').content;
const labels={history:'联网实测回放',local:'离线核对',live:'联网查证'};
const hints={history:'选择一个模拟案例，看助手如何查证。回放已保存的真实模型记录，不会再次扣费。',local:'电脑按已有规则查找确认文件、核对两张表。数据留在本机，不产生模型费用。',live:'授权后，DeepSeek Flash 会收到用途、文件清单、选中的文件正文和工具结果。每次核对最多请求 7 次，估算达到 0.007 美元后停止续发。已发出的请求仍可能计费。'};
const acts={clarify:'请用户补充确认',read:'读取文书',compute:'复算与比较',submit:'提交判断',ask:'请求澄清',stop:'停止调查',catalog:'查看公开目录',identify:'识别用途'};
const reasons={authority:'核实签批',follow_reference:'追查引用',check_scope:'核对范围',test_condition:'检验生效条件',counterevidence:'寻找反证',resolve_conflict:'核实冲突',verify_identity:'核对身份'};

let supplement=null, supplementSeq=0;
let view={},version=0,serialized='',mode='history',raw='',report=null,idx=0,job='',parent=null,old='',name='',previewed='',list=[],busy=false;
function node(parent,tag,txt,cls){const t=document.createElement(tag);t.textContent=txt;if(cls)t.className=cls;parent.appendChild(t);return t;}
function warn(txt){$('warn').textContent=txt;}
function bind(id,fun){$(id).onclick=async()=>{warn('');try{await fun();}catch(e){warn(e.message);}}}
const json=x=>JSON.stringify(x,null,2);
const scopes={acceptance:'客户验收',release:'对外发布',regression:'版本比较',unknown:'用途待确认'};
const recordNames={X01:'设备验收原例',P01:'更换安装地点',P04:'缺少验收文件',X02:'版本改判',X08:'增幅门槛',P02:'提交被拒',X03:'阶段边界',X05:'撤销后重签',X06:'撤销无接替',X13:'同级签批冲突',P03:'更换日期',P05:'更换无关材料'};
const errors={quote_not_observed:'请核对所引用的决定原文',claim_not_supported:'选中的测试与批准依据不符',question_sources_not_supported:'所引文书不足以支持这次追问',authorization_not_established:'尚无有效的授权依据',incomplete_support:'签批证据链不完整',invalid_effect:'申报的生效条件与核验结果不符'};
let activeCase='';
const sdkReady=document.body.dataset.sdk==='yes';
if(!sdkReady)hints.live='这台电脑尚未配置联网服务，目前只能预览。请参照部署说明启用。'+hints.live;
function readableGoal(r){return r.share_goal?r.result.goal:preset[r.result.scope]||'请明确报告用途。';}
async function api(path,q){const r=await fetch('/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Desk':nonce},body:JSON.stringify(q)});const x=await r.json();if(!r.ok)throw Error(x.error||'请求失败');return x;}
async function encode(file){if(!file||file.size>20*1024*1024)throw Error('请选择不超过 20 MiB 的文件。');return await new Promise((ok,fail)=>{const r=new FileReader();r.onload=()=>ok(r.result.split(',')[1]);r.onerror=()=>fail(Error('文件读取失败'));r.readAsDataURL(file);});}
function download(content,filename){const u=URL.createObjectURL(new Blob([content]));const a=document.createElement('a');a.href=u;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(u),3000);}
function clearPreview(){previewed='';$('preview').textContent='';$('shareSummary').hidden=true;$('shareSummary').textContent='';$('exactScope').hidden=true;$('exactScope').open=false;}
function resetAuth(){clearPreview();previewed='';$('preview').textContent='';$('share').checked=$('notes').checked=false;}
function clearResult(){
 version++;supplement=null;supplementSeq++;report=null;view={};serialized='';idx=0;list=[];$('diff').textContent='';$('contrast').hidden=true;$('original').open=$('technical').open=false;
}
function setMode(m,keep=false){if(busy)return;if(m==='history'&&!keep)forgetCopy();mode=m;if(m==='history')activeCase='';resetAuth();warn('');clearResult();if(!keep){parent=null;old='';}
 document.querySelectorAll('[data-mode]').forEach(b=>b.classList.toggle('selected',b.dataset.mode===mode));
 $('goalrow').hidden=m==='history';$('more').open=false;
 $('mode').textContent=labels[mode];$('hint').textContent=hints[mode];$('bar').hidden=m!=='history';$('privacy').hidden=m!=='live';$('go').hidden=m==='history';$('goal').readOnly=m==='history';$('go').textContent=m==='live'?'确认并付费查证':'开始核对';$('pick').textContent=m==='history'?'选择原资料包':'选择原资料包';render();}
function display(packet){if(Object.hasOwn(packet,'edited'))editTag=packet.edited;if(packet.roles)docRoles=packet.roles;const r=packet.report;serialized=packet.serialized;report=r;view=packet.view||r.result.assessment||{};list=r.result.events;idx=list.length;render();}
function questionText(r){
 const a=r.answer||{};
 if(!r.question||!['B40','B41'].includes(r.revision))return r.question;
 if(a.issue==='missing'&&a.refs?.length){
   const ids=new Set(a.refs);
   const hit=r.events.find(e=>e.action==='read'&&e.args.docs?.some(v=>ids.has(v)));
   const clause=hit?.args.clause||'';
   const selected=clause.split(/[，。；、,;\n]/).filter(line=>a.refs.some(id=>line.split(/[^A-Z0-9]+/).includes(id)));
   const txt=selected.length?selected.join('、'):a.refs.join('、');
   const fact=(hit?.args.fact||'').trim().replace(/[，。；]+$/,'');
   return (fact?fact+'。':'')+'请补交'+txt+'对应的确认文件，再用补齐后的资料包核验。';
 }
 return r.question.replace(/([。！？])”。/g,'$1”');
}
function render(){
 const a=$('events'),b=$('out'),c=$('source');a.replaceChildren();b.replaceChildren();c.replaceChildren();
 const seen=list.slice(0,idx),last=seen.at(-1),left=last?.observation.remaining||{documents:3,runs:3},complete=report&&idx===list.length;
 $('file').textContent=(name||'打开资料包，或点击“用自己的表格”')+(mode==='history'&&report?'　·　'+readableGoal(report):'');$('archive').hidden=!raw;$('archive').textContent='下载资料包';$('budget').textContent='已读文书 '+(3-left.documents)+'/3　测试已复算 '+(3-left.runs)+'/3';
 $('step').textContent=list.length&&!busy?idx+' / '+list.length+' 步':'';
 $('restart').hidden=busy;$('restart').disabled=!idx;$('selectZip').disabled=busy;
 $('records').value='';$('records').disabled=busy;
 document.querySelectorAll('[data-record]').forEach(el=>{el.disabled=busy;el.setAttribute('aria-pressed',String(activeCase===el.dataset.record));});
 $('paid').textContent=mode==='history'?'本次 $0 · 历史计费另列':mode==='local'?'本机核验 · $0':'实时调查 · 按用量计费';
 $('copyEdit').hidden=!complete||!!supplement;$('copyEdit').disabled=busy;
 $('openReview').disabled=busy;$('undoCopy').hidden=!originalPacket;$('undoCopy').disabled=busy;
 $('readable').disabled=!complete;$('export').disabled=!complete;$('prev').disabled=!idx;$('next').disabled=idx>=list.length;$('all').disabled=idx>=list.length;
 for(const k of ['prev','next','all'])$(k).hidden=busy;
 for(const k of ['pause','continue','cancel'])$(k).hidden=!busy||mode!=='live';
 for(const k of ['demo','upload','build','go','pick','fill','replace','retarget','decline','restore','load'])$(k).disabled=busy;
 for(const button of document.querySelectorAll('[data-mode]')){button.disabled=busy;button.setAttribute('aria-pressed',String(button.dataset.mode===mode));}
 for(const k of ['goal','share','notes','view','examples','cycle'])$(k).disabled=busy;
 if(mode==='live')$('go').disabled=!sdkReady||busy||!previewed||!$('notes').checked||!raw;
 if(mode==='local')$('go').disabled=busy||!raw;
 $('follow').hidden=!complete;
 const waiting=complete&&report.result.answer?.issue==='files';
 $('fill').hidden=!waiting;
 $('export').textContent=supplement?'保存补表前记录':'保存复查记录';
 $('followTitle').textContent=$('diff').textContent?'这次改动影响了什么？':waiting?'补交表格与复查':'有了新资料？';
 $('followText').textContent=$('diff').textContent?'对比上一份记录和当前重新核对的结果。':waiting?'请选择缺少的原表。复查同事的结果时，请同时选中原表和补表回执（JSON）。确认文件或用途有变时，请换资料重新核对。':'可换一份资料重新核对，再比较两份结果。建议先保存当前报告。';
 $('decline').hidden=!!supplement;
 if(!seen.length)node(a,'p',list.length?'点击「下一步」，查看第一项取证操作。':'加载工程后，这里将逐步显示实际取证和核验结果。');
 let prior='',sources=0;
 for(const t of seen){
 const x=t.args,o=t.observation,div=node(a,'div','','event');
 node(div,'span',String(t.number).padStart(2,'0'),'num');
 const actor={model:'模型',local:'本机规则',fixed:'固定取证'}[t.actor]||'未知';
 node(div,'strong',actor+' · '+(acts[t.action]||t.action)+'　'+(x.docs||x.runs||x.refs||[x.run]).filter(Boolean).join(' / '));
 if(x.prior&&x.prior!=='unknown'){if(prior&&prior!==x.prior)node(div,'p','根据新证据改判　'+prior+' → '+x.prior,'tag');prior=x.prior;}
 if(x.reason)node(div,'p',(reasons[x.reason]||(x.reason==='uncertain'?'无法确认，停止提交':x.reason))+(x.prior&&x.prior!=='unknown'?'　·　暂定 '+x.prior:''));
 if(x.excerpt)node(div,'blockquote',x.source+'　'+x.excerpt,'evidenceQuote');
 if(x.clause)node(div,'p','选择依据　'+x.clause);
 if(x.decision)node(div,'blockquote','决定原文　'+x.decision,'evidenceQuote');
 if(x.fact)node(div,'p','对应事实　'+x.fact);
 for(const [id,note] of Object.entries(o.notes||{})){
  const loc=t.sources[id];sources++;node(div,'blockquote',id+'　'+note);
  const d=node(c,'details','');d.id='src-'+id;node(d,'summary',id+' · '+loc.path);node(d,'p',(loc.sheet?'工作表 '+loc.sheet+'　':'')+'第 '+loc.lines.join('–')+' 行');node(d,'blockquote',note);node(d,'small','SHA-256　'+loc.sha256);
 }
 if(o.comparisons)node(div,'pre',json(o.comparisons));if(o.observed)node(div,'p',Object.entries(o.observed).map(([id,m])=>id+'　'+(m.issue||m.correct+'/'+m.n)).join('　'));
 if(o.issues)for(const [id,issue] of Object.entries(o.issues))node(div,'p',id+(issue==='missing'?' 缺件':' 无法读取'),'warn');
 if(o.error)node(div,'p','本机核验驳回 · '+(errors[o.error]||o.error),'warn');
 if(o.accepted)node(div,'p',t.action==='ask'?'追问已记录':view.legacy?'历史提交已记录，适用性见右侧复核':'提交已记录，详见本次结论');
 if(x.run&&prior&&prior!==x.run&&o.accepted)node(div,'p','暂定 '+prior+' → 提交 '+x.run,'tag');
 node(div,'small','正文余量 '+o.remaining.documents+(t.request?'　·　第 '+t.request+' 次模型请求　$'+Number(t.request_usd||0).toFixed(6):''));
 }
 if(!sources)node(c,'p','实际打开文书后，可查看文件位置和校验值。');
 renderStory(seen,complete);
 renderSummary(b,complete);
 if(!complete)return;
 const summary=node(a,'div','','event compact');
 const r=report.result,ans=r.answer,m=ans?.counts;
 const history=mode==='history',showScore=view.deliverable||view.historical_match;
 const role=({model:'模型',local:'本机规则',fixed:'固定取证'}[r.actor]||'无');
 const title=history?(report.cycle?'历史回放 · 第 '+report.cycle+' 轮':'已存报告 · 离线复验'):labels[mode];
 node(summary,'div',title+'　/　'+(r.revision||'B38'),'eyebrow');
 if(view.status==='legacy_rejected')node(summary,'h3','旧版误判 · 请勿采用','alert');
 else if(supplement)node(summary,'h3','补表前的调查记录');
 else if(r.question)node(summary,'h3','请补充确认材料','alert');
 else if(showScore&&m?.n){
  node(summary,'h3',view.historical_match?'历史结果 · 仅供回放':history?'数值与依据复核一致':'可交付结果','ok');
  node(summary,'div',m.percent+'%','value');node(summary,'p','采用测试 '+ans.run+'　'+(scopes[r.scope]||''),'runline');
  node(summary,'p',m.n+' 条样本中，'+m.correct+' 条分类正确。');
 }else node(summary,'h3','未完成 · 暂无可交付结论','alert');
 if(r.question)node(summary,'p',questionText(r),'warn');
 const accepted=list.find(t=>t.action==='submit'&&t.observation.accepted&&t.args.decision);
 if(accepted&&showScore){node(summary,'div','模型引用的决定原文','eyebrow');node(summary,'blockquote',accepted.args.decision,'evidenceQuote');}
 const rejected=list.filter(e=>e.observation.error);
 if(!ans&&rejected.length)for(const t of rejected)node(summary,'p','第 '+t.number+' 步 · '+(errors[t.observation.error]||t.observation.error),'warn');
 else if(view.reason&&!r.question)node(summary,'p',view.reason);
 const marks=node(summary,'div','','checks');
 for(const [label,good] of [[view.located?'引用可定位':'引用待核对',view.located],[view.recomputed?'数字已复算':r.question?'未出具数值':'数字待复算',view.recomputed],[view.applicability==='confirmed'?'适用性已确认':view.applicability==='withheld'?'未获授权':'适用性待确认',view.applicability==='confirmed']])node(marks,'span',(good?'✓ ':'• ')+label,good?'yes':'hold');
 const cmp=view.comparison;
 if(cmp&&showScore)node(summary,'p',cmp.base+' '+cmp.base_percent+'% → '+cmp.candidate+' '+cmp.candidate_percent+'%，相差 '+cmp.pp+' 个百分点，相对增幅 '+(cmp.relative_percent===null?'无定义':cmp.relative_percent+'%')+'。按'+cmp.unit+' '+cmp.operator+' '+cmp.threshold+' 判断，'+(cmp.met?'满足':'未满足')+'换版条件。','metric');
 const refs=list.flatMap(t=>Object.keys(t.observation.notes||{}).concat(Object.keys(t.observation.issues||{})));
 if(refs.length)node(summary,'p','取证顺序　'+refs.join(' → ')+(ans?.run&&showScore?' → '+ans.run:''),'route');
 node(summary,'p',(history?'原提交方':'最终提交方')+'　'+role+(history?'　·　本次 0 次调用，$0':''));
 for(const k of ans?.cite||[]){const btn=node(summary,'button',k+' ↘');btn.onclick=()=>{const d=$('src-'+k);if(d){openSource(k);}};}
 node(summary,'p',(mode==='history'?'原调查':'本次')+'请求 '+report.usage.requests+' 次，估算 $'+Number(report.usage.known_usd||0).toFixed(6));
 if(ans?.run&&r.bindings[ans.run]){const d=node(c,'details','');node(d,'summary','底表来源及指纹 · '+ans.run);node(d,'pre',json(r.bindings[ans.run]));}
}
const names={order:'报告说明',review:'评审意见',receipt:'客户确认文件',seal:'签字盖章文件',memo:'备忘记录',annex:'附件',change:'更正记录',log:'过程记录',check:'比较要求',record:'相关记录'};
const newCases={N08:'原稿和盖章件不一致',N03:'客户还没签字',N02:'评审没同意',N05:'两份决定不一致',N07:'能换新版吗',N04:'撤销后再次签字',N06:'缺少负责人的确认文件',N01:'不同部门各有一份说明'};
const preset={acceptance:'请核对客户验收该采用哪次测试，并计算分类准确率。',release:'请核对对外发布该用哪次测试，算出分类准确率并给出依据。',regression:'请核对内部回归应采用哪次测试，并检查换版条件。'};
let docRoles={},inspected=0,wrong=true,builderNum=0,readerTarget='',editing=false;
const docLabel=(id,map=docRoles)=>names[map[id]]||'相关文件';
const runLabel=id=>/^R[1-9]\d?$/.test(id||'')?id.slice(1)+' 号测试':(id||'这次测试');
const clean=t=>String(t||'').replace(/([。！？])”。/g,'$1”').replace(/^\s+|\s+$/g,'');
function plain(text,map=docRoles){
 return clean(text).replace(/(?<![A-Za-z0-9])([A-Z]{1,3}\d{1,4})(?![A-Za-z0-9])/g,(k,matched,i,src)=>{
 if(/^R[1-9]\d?$/.test(k))return runLabel(k);
 if(!map[k])return k;
 const prev=src.slice(0,i).trim();
 return /(文件|凭据|记录|签字单|附件|回执|备案|规定)$/.test(prev)?'':docLabel(k,map);
 }).replace(/\s+([，。；、])/g,'$1').replace(/测试\s+([的为])/g,'测试$1').replace(/([为见])\s+([\u4e00-\u9fa5])/g,'$1$2');
}
function copyLine(target,label,txt){
 const btn=node(target,'button',label,'green');
 btn.onclick=async()=>{
 try{await navigator.clipboard.writeText(txt);btn.textContent='已复制';}
 catch{const a=node(target,'textarea',txt,'copyfield');a.readOnly=true;a.focus();a.select();btn.textContent='已选中，请复制';}
 };
 return btn;
}
function openSource(key){
 const el=$('src-'+key);if(!el)return;
 $('original').open=true;el.open=true;el.scrollIntoView({block:'center',behavior:'smooth'});
}
function responseFor(r){
 const a=r.answer||{}, t=r.events.find(e=>e.action==='clarify'&&e.observation.accepted);
 if(!r.question)return '';
 if(t&&t.args.excerpt){
  const end=({approval:'麻烦发一份已签字或盖章的确认文件，写明最终用哪次测试。',effective_date:'请确认报告的适用日期，并发一份当时有效的确认件。',prerequisite:'请提供上述条件已满足的记录，并确认是否允许采用。',applicable_object:'请确认这份文件适用于哪个对象和哪次测试。'})[a.gap]||'请帮忙确认适用范围。';
  return '您好，'+docLabel(t.args.source)+'里提到，'+plain(t.args.excerpt).replace(/[。；，]+$/,'')+'。'+end+'谢谢！';
 }
 if(a.issue==='conflict')return '您好，两份确认文件写的测试编号不一致。请确认最终采用哪份文件、哪次测试，并提供有效版本。谢谢！';
 if(a.issue==='files'){
  const missing=(r.bindings?.[a.run]?.paths||[]).flatMap((path,i)=>path?[]:[i?'预测表':'标准答案表']);
  return '请补交'+runLabel(a.run)+'对应的'+(missing.join('和')||'原表')+'，再核对分数。';
 }
 if(a.issue==='rows')return '请检查两张表中的编号是否重复或缺失，修正后重新核对。';
 return questionText(r);
}
function resultInfo(r,v){
 const a=r.answer||{},m=a.counts||{},ask=r.events.find(e=>e.action==='clarify'&&e.observation.accepted);
 if(v.status==='legacy_rejected')return ['这份旧结果未通过复查','请换用原始资料重新核对。'];
 if(v.deliverable&&m.n)return ['采用 '+runLabel(a.run),m.n+' 条中分对 '+m.correct+' 条，分错 '+(m.n-m.correct)+' 条。'];
 if(v.historical_match)return ['早期记录，仅供回看','请用原始资料重新核对。'];
 if(r.question){
  if(ask)return [a.gap==='approval'?'先补确认文件，再写分数':'请先确认适用范围',plain(ask.args.excerpt)];
  if(a.issue==='conflict')return ['两份决定不一致','请签发人确认哪一份有效，再填写分数。'];
  if(a.issue==='missing')return ['还少一份确认文件',questionText(r)];
  if(a.issue==='rows')return ['表格中的编号对不上',responseFor(r)];
  if(a.issue==='files')return ['缺少用于核对的表格',responseFor(r)];
  return ['还需要你确认',questionText(r)];
 }
 return ['还不能确定采用哪次测试',v.reason||'请查看文件，确认最终采用的测试。'];
}
function renderSummary(parent,done){
 $('compare').hidden=!newCases[activeCase]||mode!=='history'||!done;if(!done)$('contrast').hidden=true;
 $('demo').hidden=mode!=='history'||!report||!idx;
 $('follow').hidden=!done||(!report?.result?.question&&!$('diff').textContent);
 if(!done){
  node(parent,'h3',busy?'正在核对资料…':list.length?'还在核对中':'准备好资料就能开始');
  node(parent,'p',busy?'可以在右侧查看每一步。':list.length?'点“下一步”查看助手如何找依据，或直接看完整结果。':'先打开一份资料包，或用自己的表格开始。');
  return;
 }
 if(supplement){
  const a=supplement.report,m=a.counts;
  node(parent,'div',supplement.rechecked?'原回执与补交的表一致':'补表复算完成　·　本次未调用模型','eyebrow');
  node(parent,'h3',runLabel(a.run)+'的复算结果','ok');
  const top=node(parent,'div','','metricline');
  node(top,'div',m.percent+'%','score');node(top,'p','分类准确率');
  node(parent,'p',m.n+' 条中分对 '+m.correct+' 条，分错 '+(m.n-m.correct)+' 条。','bodycopy');
  node(parent,'p','只核对了补交的原表和分数。原确认文件、报告用途与调查记录均保留。','bodycopy');
  const btn=node(parent,'button','保存补表回执','green');
  btn.onclick=()=>downloadReceipt(supplement);
  node(parent,'p','交接时请保留原资料包、补表前记录、补交的表和这份回执。','bodycopy');
  return;
 }
 const r=report.result,a=r.answer||{},m=a.counts||{},ask=r.events.find(e=>e.action==='clarify'&&e.observation.accepted),approved=view.deliverable&&m.n;
 const [h,detail]=resultInfo(r,view);
 const badge=mode==='history'?(report.arm==='C'?'联网实测回放':report.arm==='A'?'离线结果回放':'已保存的结果'):mode==='local'?'本机核对完成':'联网核对完成';
 node(parent,'div',(editTag?'编辑副本 · ':'')+badge+'　·　'+(scopes[r.scope]||'用途待确认'),'eyebrow');
 node(parent,'h3',h,approved?'ok':'alert');
 if(approved){
  const top=node(parent,'div','','metricline');node(top,'div',m.percent+'%','score');node(top,'p','分类准确率');
  node(parent,'p',detail,'bodycopy');
  if(!newCases[activeCase]&&m.n!==m.correct){const l=node(parent,'label','','includerows');const box=node(l,'input','');box.type='checkbox';box.id='includeRows';node(l,'span','下载报告时附上前 10 条分错记录');}
  const cause=r.events.find(e=>e.action==='submit'&&e.observation.accepted&&e.args.decision);
  if(!cause&&a.cite?.length){
   const key=a.cite.at(-1),value=r.events.find(e=>e.observation.notes?.[key])?.observation.notes?.[key];
   if(value){node(parent,'h4','本次依据 · '+docLabel(key));node(parent,'blockquote',plain(value),'reason');}
  }
  if(cause){node(parent,'h4','采用这次测试的依据');node(parent,'blockquote',plain(cause.args.decision),'reason');}
  if(view.comparison){
   const o=view.comparison;
   node(parent,'p','准确率从 '+o.base_percent+'% 变为 '+o.candidate_percent+'%，相差 '+o.pp+' 个百分点。相对增幅'+(o.relative_percent==null?'无法计算':'为 '+o.relative_percent+'%')+'，'+(o.met?'达到':'未达到')+'更换要求。');
  }
  const row=node(parent,'div','','row actionline');
  const bt=node(row,'button',m.n===m.correct?'逐条看核对结果':'查看分错的 '+(m.n-m.correct)+' 条','green');
  const guardBtn=node(row,'button','用原表复查指标','light');guardBtn.id='guardOpen';guardBtn.onclick=()=>inspectMetric();
  bt.id='showWrong';bt.onclick=()=>inspectRows(0,m.n!==m.correct);
  copyLine(row,'复制报告结论',(scopes[r.scope]||'报告')+'采用 '+runLabel(a.run)+'（'+a.run+'）。'+m.n+' 条中分对 '+m.correct+' 条，准确率 '+m.percent+'%。'+(cause?'依据原文：“'+cause.args.decision+'”':''));
 }else{
  if(ask)node(parent,'h4','文件里的原因');
  if(!r.question||detail!==responseFor(r))node(parent,ask?'blockquote':'p',detail,ask?'reason amber':'bodycopy');
  if(r.question){
   node(parent,'h4','可以这样向对方确认');
   const text=responseFor(r);node(parent,'p',text,'request');
   const a=node(parent,'div','','row actionline');copyLine(a,'复制这段话',text);
   node(a,'small','由你检查后发送');
  }
 }
 if(idx&&report){const hint=node(parent,'button',approved?'有新文件？更新资料':'有新材料？继续核对','link morelink');hint.onclick=()=>{$('follow').hidden=false;$('follow').scrollIntoView({block:'nearest'});};if(r.question)hint.hidden=true;}
}
function renderStory(seen,complete){
 const e=$('story');e.replaceChildren();
 if(!seen.length){node(e,'p',list.length?'点“下一步”，先查看第一份文件。':'开始后，这里会显示助手看过的文件和核对过程。');return;}
 let n=0,prev='';
 for(const t of seen){
  const x=t.args,o=t.observation;
  const add=(head,body,key,em='')=>{
    n++;const d=node(e,'div','','act '+em);
    node(d,'span',String(n),'stepno');node(d,'strong',head);
    if(body)node(d,'p',body);
    if(key){const btn=node(d,'button','看原文','link');btn.onclick=()=>openSource(key);}
    return d;
  };
  if(o.error){add('这一步需要重新核对',errors[o.error]||'提交内容还不完整，请看详细记录。',null,'retry');continue;}
  if(t.action==='read'){
   for(const [id,note] of Object.entries(o.notes||{}))add((n?'再查':'先看')+docLabel(id),plain(note),id);
   for(const [id,i] of Object.entries(o.issues||{}))add(i==='missing'?'没有找到所需文件':'文件没能打开',docLabel(id)+'（'+id+'）');
   if(o.repeated?.length&&!Object.keys(o.notes||{}).length)add('回看已读的材料','再次核对引用的内容。');
  }else if(t.action==='compute')add('比较测试结果',Object.entries(o.observed||{}).map(([k,v])=>runLabel(k)+'　'+(v.n?v.correct+' / '+v.n+' 条正确':'请检查表格')).join('　'));
  else if(t.action==='submit'&&o.accepted){
    const m=o.verified||report?.result.answer?.counts;
    if(m?.n&&complete&&view.deliverable)add('按编号逐条对表','用'+runLabel(x.run)+'的预测表核对标准答案，'+m.n+' 条里有 '+m.correct+' 条相同。');
    else add('核对选中的测试','在完整结果中查看确认情况。');
  }else if(t.action==='clarify'&&o.accepted)add('请你补充确认','指出文件中的原话，写好一段可以转给负责人的询问。');
  else if(t.action==='ask')add('需要补充材料或澄清','请查看结果中的具体问题。');
  else if(t.action==='stop')add('停止核对','没有找到足够的依据。');
  else if(t.action==='identify')add('确认报告用途','核对本次是用于验收、对外发布还是版本比较。');
  if(x.prior&&x.prior!=='unknown'){if(prev&&prev!==x.prior)node(e,'p','原先考虑'+runLabel(prev)+'，查到新材料后改选'+runLabel(x.prior)+'。','tag');prev=x.prior;}
 }
}
async function inspectRows(page=0,only=true){
 if(!report||!view.deliverable||idx!==list.length)return;
 const stamp=version;
 try{
  const z=await api('inspect',{raw,report:serialized,page,errors:only});
  if(stamp!==version||idx!==list.length)return;
  if(!$('rowsDialog').open)$('rowsDialog').showModal();
  inspected=z.page;wrong=z.errors;
  $('rowsTitle').textContent='逐条核对 · '+runLabel(report.result.answer.run);
  $('rowsCount').textContent=only?'全部 '+z.count+' 条，分错 '+z.total+' 条':'全部 '+z.count+' 条　·　第 '+(inspected+1)+' 页';
  $('wrongOnly').setAttribute('aria-pressed',String(only));$('allRows').setAttribute('aria-pressed',String(!only));
  $('backPage').hidden=z.total<=z.pageSize;$('nextPage').hidden=z.total<=z.pageSize;
  $('backPage').disabled=!inspected;$('nextPage').disabled=(inspected+1)*z.pageSize>=z.total;
  const parent=$('rowsBody');parent.replaceChildren();
  const glossary=Object.keys(z.names).length>0;
  if(z.total){
   const t=node(parent,'table',''),h=node(t,'thead',''),tr=node(h,'tr',''),body=node(t,'tbody','');
   const labels=glossary?['编号','顾客留言示例','应该转给','实际转给','结果']:['编号','标准答案','模型预测','结果'];
   for(const label of [...labels,'答案表行号','预测表行号'])node(tr,'th',label);
   for(const [index,u] of z.rows.entries()){
    const line=node(body,'tr','');node(line,'td',u.id);if(glossary)node(line,'td',u.example);
    node(line,'td',Object.hasOwn(z.names,u.truth)?z.names[u.truth]:u.truth);node(line,'td',Object.hasOwn(z.names,u.prediction)?z.names[u.prediction]:u.prediction);
    node(line,'td',u.correct?'正确':'分错了',u.correct?'ok':'bad');
    for(const pos of z.locations[index])node(line,'td',String(pos));
    Array.from(line.cells).forEach((cell,i)=>cell.dataset.field=tr.cells[i].textContent);
   }
  }else node(parent,'p','这次测试的预测与标准答案全部一致。');
  $('rowsNote').textContent=(glossary?'顾客留言是为便于理解两类模拟数据而补充的示例。':'')+locationNote(z);
 }catch(e){warn(e.message);}
}
bind('wrongOnly',()=>inspectRows(0,true));bind('allRows',()=>inspectRows(0,false));bind('backPage',()=>inspectRows(inspected-1,wrong));bind('nextPage',()=>inspectRows(inspected+1,wrong));
bind('compare',async()=>{
 if(!newCases[activeCase]||busy||!report||idx!==list.length)return;const stamp=version;
 const q=await api('compare',{case:activeCase});if(stamp!==version||!report||idx!==list.length)return;
 const container=$('twoways');container.replaceChildren();
 const a=q.rows[0],c=q.rows[2],same=a.view.status===c.view.status;
 const pair=node(container,'div','','pair');
 for(const row of [a,c]){
   const r=row.report.result,v=row.view,z=node(pair,'div','','way '+(row.arm==='A'?'local':'remote'));
   node(z,'strong',row.arm==='A'?'离线核对':'联网查证');
   const [title,txt]=resultInfo(r,v);node(z,'h3',title);node(z,'p',txt+(v.deliverable&&r.answer?.counts?'准确率 '+r.answer.counts.percent+'%。':''));
   if(r.question)node(z,'blockquote',responseFor(r));
   node(z,'small','查阅 '+new Set(r.events.flatMap(u=>Object.keys(u.observation.notes||{}))).size+' 份文件　·　'+(row.arm==='A'?'不调用模型':'原调查调用模型 '+row.report.usage.requests+' 次'));
 }
 const message=(!a.report.result.question&&c.report.result.question&&c.view.status==='question')?'两种方式都没有填分数。联网助手还指出了具体原因，工作台据此整理出可以转发的询问。':(same&&a.view.deliverable)?'两种方式选中的测试和分数一致。这份材料离线就能核对。':'两种方式都指出需要补充或澄清的内容。';
 node(container,'p',message,'compareNote');
 const more=node(container,'details','');node(more,'summary','第三种方式：只让模型读一次要求，之后由本机核对');
 const p=q.rows[1];const [head,text]=resultInfo(p.report.result,p.view);node(more,'p',head+'。'+text+'（原调查请求模型 '+p.report.usage.requests+' 次）');
 $('contrast').hidden=false;$('contrast').scrollIntoView({block:'center',behavior:'smooth'});
});
bind('hideCompare',()=>{$('contrast').hidden=true;});

async function example(){if(busy)return;setMode('history');const stamp=version;const key=$('examples').value,cycle=Number($('cycle').value);raw='';name='';render();const x=await api('example',{case:key,round:cycle});if(stamp!==version)return;raw=x.raw;name='B38 · '+$('examples').selectedOptions[0].textContent+' · 第 '+cycle+' 轮';$('goal').value=readableGoal(x.report);$('mode').textContent='早期实测回放';display(x);}
async function record(key,start=false){
 if(busy)return;setMode('history');const stamp=version;raw='';docRoles={};name='正在核对已保存的记录…';render();
 try{
 const fresh=Object.hasOwn(newCases,key);
 const x=await api(fresh?'sample':'record',{case:key});if(stamp!==version)return;
 raw=x.raw;activeCase=key;name=fresh?newCases[key]:recordNames[key];$('goal').value=readableGoal(x.report);
 $('hint').textContent=fresh?'模拟资料 · 真实联网结果回放。本次查看不扣费。':'早期案例 · 回放当时的文件与答复。';
 $('mode').textContent='联网实测回放';display(x);
 if(start){idx=0;render();}
 }catch(e){if(stamp===version){clearResult();raw='';activeCase='';name='未能打开这份记录';render();warn(e.message);}}
}
for(const [k,v] of Object.entries(newCases))if(!document.querySelector('[data-record="'+k+'"]'))$('records').add(new Option(v,k));
const group=document.createElement('optgroup');group.label='早期实测记录';$('records').append(group);
for(const [k,v] of Object.entries(recordNames))group.append(new Option(v,k));
$('records').onchange=()=>{if($('records').value)record($('records').value);};
document.querySelectorAll('[data-record]').forEach(b=>b.onclick=()=>record(b.dataset.record));
const titles=['地点归属','版本适用','阶段边界','两次转引','撤销后重签','没有接替','严格门槛','相对增幅','零增益','用途隔离','未来生效','指标范围','同顺位相斥','单份充分','删除依据','干扰文字','两个签署条件','旧稿与终稿','签署对象变更','临界百分点'];
titles.forEach((s,i)=>{const k='X'+String(i+1).padStart(2,'0');$('examples').add(new Option(k+'　'+s,k));});
['X01 · 更换地点','X02 · 更换版本','X03 · 更换日期','X01 · 删证','X01 · 改无关材料','X02 · 删证','X02 · 改无关材料','X03 · 删证','X03 · 改无关材料'].forEach((s,i)=>$('examples').add(new Option('P0'+(i+1)+'　'+s,'P0'+(i+1))));
document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{
 if(b.dataset.mode!=='history')return setMode(b.dataset.mode);
 return record(activeCase||'N08');
});
bind('demo',()=>{idx=0;render();$('findings').scrollIntoView({block:'start'});});bind('load',example);bind('restart',()=>{idx=0;render();});bind('prev',()=>{idx--;render();});bind('next',()=>{idx++;render();});bind('all',()=>{idx=list.length;render();});
function locationNote(data){
 const [a,b]=data.line_units;
 const unit=s=>s.startsWith('CSV')?'从表头算起，跨行记录以首行为准':'从第一条数据算起';
 return a===b?'两张表的行号都'+unit(a)+'。':'答案表行号'+unit(a)+'。预测表行号'+unit(b)+'。';
}
function readingCopy(current,visible,wrongRows=null,extra=null,guard=null){
 const r=current.result, a=r.answer||{}, m=a.counts||{}, st=visible.deliverable&&m.n;
 const escapeText=t=>String(t??'').replace(/[&<>"']/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
 const pieces=[];
 const push=(tag,t)=>pieces.push('<'+tag+'>'+escapeText(t)+'</'+tag+'>');
 push('small','BenchTrust　/　分类模型测试核验');
 if(editTag)push('p','编辑副本 · 本报告根据修改后的资料重新核对。签批请以签发方原件为准。');
 push('h1',(scopes[r.scope]||'测试')+' · 分类测试核对报告');
 push('p','核对方式　'+(current.arm==='C'?'联网查证':current.arm==='A'?'离线核对':current.arm==='B'?'模型读一次要求后离线核对':'早期记录'));
 if(extra){
  const f=extra.report,c=f.counts;
  push('h2',runLabel(f.run)+'补表复算，准确率 '+c.percent+'%');
  push('p','补齐后共 '+c.n+' 条，分对 '+c.correct+' 条，分错 '+(c.n-c.correct)+' 条。');
  push('p',extra.rechecked?'补表回执与本次复算一致。':'补交表格与原记录要求的内容一致。');
  push('p','本次未调用模型，只核对补交表格和分数，保留原确认文件与用途。');
  push('small','补表回执编号　'+f.digest);
 }
 else if(st){push('h2','采用'+runLabel(a.run)+'，准确率 '+m.percent+'%');push('p','一共 '+m.n+' 条，分对 '+m.correct+' 条，分错 '+(m.n-m.correct)+' 条。文件上的 '+a.run+' 指'+runLabel(a.run)+'。');}
 else if(r.question){push('h2',resultInfo(r,visible)[0]);push('p',resultInfo(r,visible)[1]);push('h3','可转给负责人的询问');push('p',responseFor(r));}
 else {push('h2','本次未完成核验');push('p',visible.reason||'没有可交付的结论。');}
 const accepted=r.events.find(e=>e.action==='submit'&&e.observation.accepted&&e.args.decision);
 if(st&&accepted){push('h3','采用这次测试的依据');push('blockquote',plain(accepted.args.decision));}
 if(st&&wrongRows?.rows?.length){
   push('h3','分错的记录'+(wrongRows.total>wrongRows.rows.length?'（前 '+wrongRows.rows.length+' 条）':''));
   const names=wrongRows.names||{};
   push('p',locationNote(wrongRows));
   for(const [index,item] of wrongRows.rows.entries()){
    const desc=(item.example?'“'+item.example+'”　':'')+'应为“'+(Object.hasOwn(names,item.truth)?names[item.truth]:item.truth)+'”，实际分到了“'+(Object.hasOwn(names,item.prediction)?names[item.prediction]:item.prediction)+'”。';
    const [left,right]=wrongRows.locations[index];
    push('p',item.id+'　'+desc+'答案表第 '+left+' 行，预测表第 '+right+' 行。');
   }
   if(Object.keys(names).length)push('small','原始数据是模拟分类记录。示例留言用于解释类别，不参与计算。');
 }
 if(visible.comparison&&st){
  const o=visible.comparison;push('h3','新旧版本比较');push('p','准确率从 '+o.base_percent+'% 到 '+o.candidate_percent+'%，相差 '+o.pp+' 个百分点，相对增幅'+(o.relative_percent==null?'无法计算':'为 '+o.relative_percent+'%')+'。');
 }
 if(guard){push('h3','交付前数值复查 · Evidence Guard');push('p',metricSummary(guard));push('small','检查准确率和适用的增幅。本项只核对数值。');}
 push('h3',extra?'补表前的文件与原调查过程':'文件原文与核对过程');
 for(const e of r.events){
   const ob=e.observation;
   push('p',e.number+'　'+(e.action==='read'?(e.args.docs||[]).map(k=>'查看'+docLabel(k)).join('、')||'核对材料':acts[e.action]||e.action)+(ob.error?'　'+(errors[ob.error]||'本步未通过，需重新核对'):''));
   for(const [key,text] of Object.entries(ob.notes||{})){
    push('small','文件编号 '+key+((a.cite||[]).includes(key)?'　已引用':'　已查阅'));
    push('blockquote',text);
   }
 }
 push('h3','如何复查');push('p','原调查模型请求 '+current.usage.requests+' 次，按记录估算 '+Number(current.usage.known_usd||0).toFixed(6)+' 美元。');
 push('p',extra?'先导入原始资料包和补表前的记录，再点“补表或复查回执”，一起选择补交的表和原回执。下方是原资料包的文件指纹。':'请同时保留原始资料包和导出的核验记录，以便工作台重新核对。以下为该工程的文件指纹。');
 push('small',r.archive);
 const pre='<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src &apos;none&apos;; style-src &apos;unsafe-inline&apos;; base-uri &apos;none&apos;"><title>BenchTrust 核验报告</title><style>body{margin:5% auto;max-width:760px;padding:0 5%;font:17px/1.75 Microsoft YaHei, sans-serif;color:#17332e;overflow-wrap:anywhere}h1,h2,h3{line-height:1.45}h2{font-size:28px;color:#00634e}h3{margin-top:30px;border-top:1px solid #c9dcd1;padding-top:18px}small{color:#42695f}blockquote{margin:8px 0;padding:14px 18px;border-left:4px solid #06715a;background:#eff7f1;white-space:pre-wrap}p{margin:10px 0}@media print{body{max-width:none}blockquote{break-inside:avoid}}</style></head><body>';
 return pre+pieces.join('')+'</body></html>';
}
bind('readable',async()=>{
 if(!report||busy||idx!==list.length)return;
 const stamp=version;let data=null;
 if(view.deliverable&&report.result.answer?.counts?.n&&($('includeRows')?.checked||newCases[activeCase])){
  data=await api('inspect',{raw,report:serialized,page:0,errors:true});
 }
 if(stamp!==version||!report||idx!==list.length)return;
 let guard=null;
 if(view.deliverable&&!supplement){
  guard=await api('guard',{raw,report:serialized});
  if(stamp!==version||!report||idx!==list.length)return;
  if(guard.available&&!guard.ok)throw Error('独立复算与当前结果不符，已停止下载。请核对原始表格。');
 }
 if(stamp===version&&report&&idx===list.length)download(readingCopy(report,view,data,supplement,guard),(supplement?'补表报告-':'测试报告-')+(supplement?.report.digest||report.digest).slice(0,12)+'.html');
});
bind('export',()=>download(serialized,'BenchTrust-'+report.digest.slice(0,12)+'.json'));
bind('archive',()=>download(Uint8Array.from(atob(raw),s=>s.charCodeAt(0)),'BenchTrust-'+(report?.result.archive.slice(0,12)||'project')+'.zip'));
function pick(retain){if(retain&&report){parent=serialized;old=raw;}else{parent=null;old='';}$('zip').value='';$('zip').click();}
bind('pick',()=>{setMode('history');activeCase='';$('more').open=true;pick(false);});bind('selectZip',()=>pick(false));bind('upload',()=>{setMode(mode==='live'?'live':'local');pick(false);});bind('replace',()=>{pick(true);});
$('zip').onchange=async()=>{try{const f=$('zip').files[0];if(!f)return;forgetCopy();activeCase='';if(parent)setMode(mode==='live'||report?.arm==='C'&&['B40','B41'].includes(report?.result?.revision)?'live':'local',true);clearResult();resetAuth();warn('');raw='';name='';render();const stamp=version;const data=await encode(f);const v=await api('preview',{raw:data,goal:$('goal').value||'待确认'});if(stamp!==version)return;raw=data;editTag=v.edited||null;docRoles=Object.fromEntries(Object.entries(v.visible.directory).map(([k,z])=>[k,z[1]]));name=f.name+' · '+Object.keys(v.visible.directory).length+' 份文件';if(mode==='history'){$('hint').textContent=hints.history;$('mode').textContent='导入工程 · 等待对应报告';}render();}catch(e){raw='';name='';clearResult();render();warn(e.message);}};
bind('restore',()=>{$('report').value='';$('report').click();});
$('report').onchange=async()=>{try{const f=$('report').files[0];if(!f)return;const retainedRoles=docRoles;setMode('history');docRoles=retainedRoles;const stamp=version;if(f.size>2097152||!raw)throw Error('请先选择对应的原工程 ZIP，再选择小于 2 MiB 的报告。');const r=await api('verify',{raw,report:await f.text()});if(stamp!==version)return;$('goal').value=readableGoal(r.report);$('mode').textContent=r.report.arm==='A'?'离线结果回放':r.report.arm==='C'?'联网实测回放':'已存结果回放';display(r);}catch(e){warn(e.message);}};
bind('retarget',()=>{parent=serialized;old=raw;setMode(mode==='live'||report?.arm==='C'?'live':'local',true);report=null;idx=0;list=[];render();$('goal').focus();$('goal').select();});
bind('decline',()=>{supplementSeq++;$('diff').textContent='已停止追问。已确认范围以原报告为准，不会假设缺失材料的内容。';$('fill').hidden=true;});
bind('fill',()=>{$('tables').value='';$('tables').click();});
function downloadReceipt(packet){
 if(packet&&packet.report.parent===report?.digest)
  download(packet.serialized,'BenchTrust-supplement-'+packet.report.parent.slice(0,12)+'.json');
}
$('tables').onchange=async()=>{
 const selected=[...$('tables').files];
 if(!selected.length||busy||!report||report.result.answer?.issue!=='files')return;
 const seq=++supplementSeq,stamp=version,origin=report.digest,archive=raw,original=serialized;
 if(supplement){supplement=null;render();}
 const current=()=>!busy&&version===stamp&&supplementSeq===seq&&report?.digest===origin&&raw===archive&&idx===list.length;
 try{
  const source=selected.filter(f=>/\.json$/i.test(f.name));
  const tables=selected.filter(f=>!source.includes(f));
  if(tables.length<1||tables.length>2||source.length>1||source[0]?.size>524288)
   throw Error('请选择所缺的原表。要复查旧回执，请同时选中一份补表回执。');
  const files=await Promise.all(tables.map(async f=>({name:f.name,data:await encode(f)})));
  const receipt=source.length?await source[0].text():undefined;
  if(!current())return;
  const answer=await api('supplement',{raw:archive,report:original,files,receipt});
  if(!current())return;
  if(answer.report?.parent!==origin||answer.report?.archive!==report.result.archive||answer.report?.run!==report.result.answer.run)
   throw Error('回执未能匹配当前任务，请重新核对。');
  supplement={...answer,rechecked:!!source.length};
  warn('');$('diff').textContent='';render();
  if(!source.length)downloadReceipt(supplement);
  $('out').scrollIntoView({block:'nearest'});
 }catch(e){if(current())warn(e.message);}
};
function summarizeChanges(diff){
 const messages=['上次　'+diff.results[0],'这次　'+diff.results[1]];
 const docs=diff.changed_sources;
 messages.push(docs.length?'查阅的文件有变化　'+docs.map(k=>(docRoles[k]?docLabel(k)+'（'+k+'）':k)).join('、'):'两次查阅的文件未变。');
 const t=diff.tables;
 if(t?.status==='predictions'){
  if(!t.count)messages.push('表格文件有改动，按编号核对后，预测内容没有变化。');
  else{
   messages.push('预测变动 '+t.count+' 条'+(t.count>t.ids.length?'（列出前 10 条）':'')+'　'+t.ids.join('、'));
   messages.push('分对条数从 '+t.before+' 变为 '+t.after+'，共 '+t.n+' 条。');
  }
 }else if(t?.status==='population')messages.push('样本范围改变，新增 '+t.added+' 条，移除 '+t.removed+' 条，不能按原批次逐条比较。');
 else if(t?.status==='labels')messages.push('标准答案有改动，请先核对标注依据。');
 else if(t?.status==='run')messages.push('采用的测试从'+runLabel(t.old)+'改为'+runLabel(t.new)+'。');
 else if(t?.status==='scope')messages.push('报告用途已变更。');
 else if(t?.status==='unchanged')messages.push('两张表的内容都没有变化。');
 return messages.join('\n');
}
const payload=()=>({raw,goal:$('goal').value,share:$('share').checked,notes:$('notes').checked});
for(const k of ['goal','share','notes'])$(k).oninput=()=>{clearPreview();warn('');clearResult();render();};
for(const k of ['examples','cycle'])$(k).onchange=()=>{if(mode==='history'){clearResult();activeCase='';raw='';name='';render();warn('选择已变更，点击「查看历史回放」加载对应记录。');}};
bind('view',async()=>{if(!raw)throw Error('请先选择工程。');const stamp=version;const v=await api('preview',payload());if(stamp!==version)return;previewed=v.ticket||'';render();$('exactScope').hidden=false;
 $('shareSummary').hidden=false;
 $('shareSummary').textContent=(v.visible.scope==='unknown'?'请明确核验用途':(scopes[v.visible.scope]||'已选择用途'))+'　/　'+Object.keys(v.visible.directory).length+' 份文件中最多读取 3 份。'+($('share').checked?'将同时分享提问原句。':'只分享用途，不发送提问原句。')+'标准答案表和预测表留在本机。';
 if(!previewed)warn('如需联网，请勾选正文授权后重新预览。');$('preview').textContent=v.endpoint+' · '+v.model+'\n'+v.warning+'\n本次目标　'+v.visible.goal+'\n可能被读取的文书（路径只在本机显示）\n'+json(v.local_names)+'\n初始模型可见数据\n'+json(v.visible);});
bind('go',async()=>{if(!raw)throw Error('请先选择工程。');if(mode==='live'&&(!previewed||!$('notes').checked))throw Error('请核对正文授权，再预览实际发送范围。');
 if(mode==='live'&&!confirm('本次会联网并付费，请确认工程已脱敏且有权发送所选材料。继续调用 DeepSeek？'))return;
 busy=true;clearResult();render();$('diff').textContent='';$('status').textContent=mode==='live'?'● 正在联网调查':'● 正在本机核验';
 try{const x=await api('begin',{...payload(),mode,accept:previewed,parent,old});job=x.job;
 while(true){const q=await api('state',{job});list=q.events;idx=list.length;render();
 if(q.state==='done'){display(q);if(q.changes){$('follow').hidden=false;$('diff').textContent=summarizeChanges(q.changes);}break;}
 if(q.state==='failed')throw Error(q.error);if(q.state==='cancelled'){warn('调查已取消。已经发出的请求仍可能计费。');break;}
 await new Promise(ok=>setTimeout(ok,350));}
 }finally{busy=false;job='';parent=null;old='';resetAuth();$('status').textContent='● 只在本机运行';render();}});
for(const k of ['pause','continue','cancel'])bind(k,async()=>{if(job)await api(k,{job});if(k==='cancel')warn('取消已请求，在途请求仍可能计费。');if(k==='pause')warn('在当前调用结束后暂停。请在 15 秒内继续，超时自动取消。');});
function addPrediction(n,txt=''){
 const box=$('predictionSlots');if(box.children.length>=3)return;
 const row=node(box,'div','','pasted');const head=node(row,'div','','cap mini');
 const lab=node(head,'label','预测结果　');const inp=node(lab,'input','');inp.type='number';inp.min=1;inp.max=99;inp.value=n;inp.setAttribute('aria-label','原文件中的测试编号');
 node(lab,'span',' 号测试');
 const group=node(head,'div','','row');
 const choose=node(group,'button','打开 CSV','link');const ident='pred'+(++builderNum);choose.dataset.text=ident;
 const remove=node(group,'button','移除','link');remove.onclick=()=>{if(box.children.length>1)row.remove();$('addPrediction').disabled=false;};
 const edit=node(row,'textarea','');edit.id=ident;edit.spellcheck=false;edit.setAttribute('aria-label','预测表');edit.placeholder='编号,预测结果\n02,查快递\n01,查快递';edit.value=txt;
 $('addPrediction').disabled=box.children.length>=3;
}
function blankBuilder(){
 $('truth').value='';$('decision').value='';$('builderWarn').textContent='';$('predictionSlots').replaceChildren();addPrediction(1);
}
bind('build',()=>{if(!busy){$('builderWarn').textContent='';$('builder').showModal();}});
bind('resetForm',blankBuilder);bind('addPrediction',()=>{const used=new Set([...document.querySelectorAll('.pasted input')].map(el=>+el.value));let k=1;while(used.has(k))k++;addPrediction(k);});
bind('fillExample',()=>{
 $('builderWarn').textContent='';$('truth').value='编号,标准答案\n01,办退货\n02,查快递\n03,办退货\n04,查快递\n05,查快递';
 $('predictionSlots').replaceChildren();addPrediction(2,'编号,预测结果\n05,查快递\n01,查快递\n02,查快递\n04,查快递\n03,办退货');
 $('decision').value='本次客户验收正式采用 R2，双方已签字确认。';$('intent').value='acceptance';
});
for(const el of document.querySelectorAll('[data-close]'))el.onclick=()=>el.closest('dialog').close();
for(const k of ['help','how'])bind(k,()=>$('guide').showModal());
$('builder').addEventListener('click',e=>{
 const id=e.target.closest('[data-text]')?.dataset.text;if(!id)return;
 readerTarget=id;$('pasteFile').accept=id==='decision'?'.txt,.md':'.csv';$('pasteFile').value='';$('pasteFile').click();
});
$('pasteFile').onchange=async()=>{
 try{
 const file=$('pasteFile').files[0],target=$(readerTarget);if(!file||!target)return;
 if(file.size>4*1024*1024)throw Error('单张表最多 4 MiB。');
 const data=await file.arrayBuffer();let t;
 try{t=new TextDecoder('utf-8',{fatal:true}).decode(data);}catch{t=new TextDecoder('gb18030',{fatal:true}).decode(data);}
 if(t.length>(target.id==='decision'?500:1100000))throw Error('字数超过上限，请精简后重试。');
 target.value=t;invalidateFields();
 }catch(e){$('builderWarn').textContent=e.message;}
};
function describeInputs(z){
 const box=$('mapping');box.replaceChildren();box.hidden=false;
 node(box,'p','标准答案表　“'+z.truth[0]+'”是编号，“'+z.truth[1]+'”是标准答案。编号示例 '+z.example+'。');
 for(const item of z.rows){
  node(box,'p',runLabel(item.run)+'　“'+item.fields[0]+'”对应编号，“'+item.fields[1]+'”对应预测结果，已配对 '+item.n+' 条。');
  if(item.unseen.length)node(box,'p',(item.disjoint?'两张表的类别名称完全不同。':'预测表中有标准答案未出现的类别。')+'例如“'+item.unseen.join('”“')+'”。请核对写法，系统会按原文比较。','bad');
 }
}
function currentFields(){
 return {scope:$('intent').value,note:$('decision').value,truth:$('truth').value,predictions:[...document.querySelectorAll('.pasted')].map(el=>({number:Number(el.querySelector('input').value),text:el.querySelector('textarea').value}))};
}
function invalidateFields(){inputCheck='';$('mapping').hidden=true;$('mapping').replaceChildren();$('builderWarn').textContent='';}
$('builder').addEventListener('input',invalidateFields);
$('builder').addEventListener('click',e=>{if(e.target.closest('#resetForm,#addPrediction,#fillExample,.pasted button'))invalidateFields();});
bind('mapPreview',()=>buildPacket(null));
async function buildPacket(orLive){
 if(busy||editing)return;
 editing=true;$('makeLive').disabled=$('makeLocal').disabled=true;
 const stamp=version;
 try{
 const data=currentFields(),{scope,predictions}=data,token=JSON.stringify(data);
 $('builderWarn').textContent='';
 const q=await api('prepare',data);
 if(JSON.stringify(currentFields())!==token)return;
 if(stamp!==version||!$('builder').open)return;
 describeInputs(q.summary);
 if(orLive===null||q.summary.rows.some(row=>row.unseen.length)&&inputCheck!==token){
  inputCheck=token;
  if(q.summary.rows.some(r=>r.unseen.length))$('builderWarn').textContent='请核对类别名称。如果拼写正确，可再次选择核对方式，按当前文字继续。';
  $('mapping').scrollIntoView({block:'nearest'});return;
 }
 inputCheck='';$('mapping').hidden=true;
 forgetCopy();raw=q.raw;activeCase='';docRoles=q.roles||{};name='我的资料 · '+q.count+' 条记录，'+predictions.length+' 份预测表';
 $('goal').value=preset[scope];setMode(orLive?'live':'local');$('builder').close();
 if(!orLive)$('go').click();else $('privacy').scrollIntoView({block:'center'});
 }catch(e){$('builderWarn').textContent=e.message;}finally{editing=false;$('makeLive').disabled=$('makeLocal').disabled=false;}
}
bind('makeLive',()=>buildPacket(true));bind('makeLocal',()=>buildPacket(false));blankBuilder();

// Explicit human edits. The original stays in this tab, never in local storage.
let originalPacket=null, editTag=null, editSet=null, editPage=null, editTick=0, inputCheck='';
function forgetCopy(){originalPacket=null;editTag=null;editSet=editPage=null;editTick++;}
function copySnapshot(){
 return {raw,name,activeCase,docRoles,report,view,serialized,goal:$('goal').value,mode:$('mode').textContent,edited:editTag};
}
bind('openReview',()=>{if(busy)return;$('more').open=true;$('more').scrollIntoView({block:'center'});$('pick').focus({preventScroll:true});});
bind('undoCopy',()=>{
 if(busy||!originalPacket)return;
 const saved=originalPacket;forgetCopy();setMode('history');
 raw=saved.raw;name=saved.name;activeCase=saved.activeCase;docRoles=saved.docRoles;$('goal').value=saved.goal;
 $('mode').textContent=saved.report.arm==='C'?'联网实测回放':'原记录回放';
 $('hint').textContent='已恢复原资料和上次保存的结果。本次查看没有调用模型。';
 display(saved);$('findings').scrollIntoView({block:'start'});
});
function editKind(){
 const selected=$('editWhich').selectedOptions[0];
 return {key:selected?.value||'',kind:selected?.dataset.kind||'document'};
}
function toggleEditor(pending){
 for(const k of ['editRevert','editLocal','editLive'])$(k).disabled=pending;
}
function displayCategory(page,value){return page?.labels&&Object.hasOwn(page.labels,value)?page.labels[value]+'（'+value+'）':value;}
function showSelected(){
 const row=editPage?.rows?.[$('editRow').selectedIndex];
 $('editValue').value=row?.prediction??'';
 const box=$('editLabels');box.replaceChildren();
 if(row){
  for(const [value,label] of Object.entries(editPage.labels||{})){
   const b=node(box,'button',label+'（'+value+'）','light');b.onclick=()=>{$('editValue').value=value;};
  }
 }
 $('editActual').textContent=row?(row.example?'留言示例　“'+row.example+'”　':'')+'编号 '+row.id+'　标准答案为“'+displayCategory(editPage,row.truth)+'”，当前预测为“'+displayCategory(editPage,row.prediction)+'”。':'没有符合的记录。可取消“只看分错的”或清空搜索。';
 $('editValue').disabled=!row;
}
async function editSelect(page=0,clear=false){
 const ticket=++editTick,stamp=version;
 const choice=editKind(),doc=choice.kind==='document';
 if(clear){$('editReverse').checked=false;$('editFind').value='';$('editWrong').checked=true;}
 $('editWarn').textContent='';$('editPath').textContent='正在读取所选材料…';toggleEditor(true);
 $('editDocument').hidden=!doc;$('editTable').hidden=doc;
 $('editNumbers').hidden=$('editReverse').checked;
 $('editText').value='';$('editRow').replaceChildren();$('editValue').value='';$('editActual').textContent='';
 try{
   const z=await api('selection',{raw,...choice,page,wrong:$('editWrong').checked,query:$('editFind').value});
   if(ticket!==editTick||stamp!==version||!$('editBox').open)return;
   editPage=z;
   if(doc){
    $('editText').value=z.text;$('editText').disabled=false;
    $('editRemove').checked=false;$('editRemove').disabled=!z.present;
    $('editPath').textContent=(z.present?'原文件　':'目录已登记，此文件缺失，可在上面补入原文。　')+z.path;
   }else{
    $('editPath').textContent='共 '+z.total+' 行数据　·　'+z.path;
    $('editBack').disabled=!z.page;$('editNext').disabled=(z.page+1)*25>=z.count;
    z.rows.forEach((r,i)=>$('editRow').add(new Option(r.id+'　预测 '+displayCategory(z,r.prediction)+'　/　答案 '+displayCategory(z,r.truth),i)));
    showSelected();
   }
   toggleEditor(false);
 }catch(e){if(ticket===editTick&&stamp===version){$('editWarn').textContent=e.message;$('editPath').textContent='';}}
}
bind('copyEdit',async()=>{
 if(!raw||busy||!report||idx!==list.length)return;
 const stamp=version,z=await api('choices',{raw});
 if(stamp!==version||!report||idx!==list.length||busy)return;
 editSet=z;
 const s=$('editWhich');s.replaceChildren();
 const d=report.result,preferred=[...(d.answer?.refs||[]),...(d.answer?.cite||[]).slice().reverse(),...d.events.flatMap(e=>e.args.docs||[]).reverse()];
 const weight=x=>{const q=preferred.indexOf(x.id);return q<0?999:q;};
 const append=(id,kind,title)=>{const opt=new Option(title,id);opt.dataset.kind=kind;s.add(opt);};
 for(const x of z.docs.sort((a,b)=>weight(a)-weight(b)))append(x.id,'document',(names[x.role]||'材料')+'　'+x.id+(x.present?'':'（待补）'));
 for(const key of z.runs)append(key,'prediction',runLabel(key)+'的预测表');
 if(!s.options.length)throw Error('未找到可修改的文本或预测表。');
 $('editBox').showModal();await editSelect(0,true);
});
$('editWhich').onchange=()=>editSelect(0,true);
$('editRemove').onchange=()=>{$('editText').disabled=$('editRemove').checked;};
$('editReverse').onchange=()=>{$('editNumbers').hidden=$('editReverse').checked;};
$('editWrong').onchange=()=>editSelect();
$('editRow').onchange=showSelected;
$('editFind').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();editSelect();}};
bind('editSearch',()=>editSelect());bind('editBack',()=>editSelect(editPage.page-1));bind('editNext',()=>editSelect(editPage.page+1));
bind('editRevert',()=>editSelect(0,true));
$('editBox').addEventListener('close',()=>{editTick++;editPage=editSet=null;$('editText').value='';$('editValue').value='';$('editRow').replaceChildren();});
async function useCopy(live){
 if(busy||!editSet||!report||!raw||!editPage)return;
 const stamp=version,ticket=++editTick,{key,kind}=editKind(),doc=kind==='document';
 const action=doc?($('editRemove').checked?'remove':'document'):($('editReverse').checked?'reverse':'prediction');
 const req={raw,archive:editSet.archive,key,action};
 let title=doc?docLabel(key)+'（'+key+'）':runLabel(key)+'的预测表';
 if(action==='document')req.text=$('editText').value;
 if(action==='prediction'){req.id=editPage.rows[$('editRow').selectedIndex]?.id;req.value=$('editValue').value;title+=' · '+(req.id||'');}
 const note=({document:'更新',remove:'移除',prediction:'修改',reverse:'调换行序 · '})[action]+title;
 $('editWarn').textContent='';toggleEditor(true);
 try{
  const z=await api('duplicate',req);
  if(ticket!==editTick||stamp!==version||!$('editBox').open)return;
  originalPacket=originalPacket||copySnapshot();parent=serialized;old=raw;
  raw=z.raw;docRoles=z.roles;activeCase='';editTag=z.edited;name='编辑副本 · '+note;
  $('editBox').close();setMode(live?'live':'local',true);
  $('hint').textContent=live?'材料已改变，需重新预览并授权。'+hints.live:'按副本中的最新材料重新核对，原件保留在当前页面。';
  if(live)$('privacy').scrollIntoView({block:'center'});else $('go').click();
 }catch(e){if(ticket===editTick)$('editWarn').textContent=e.message;}
 finally{if(ticket===editTick)toggleEditor(false);}
}
bind('editLocal',()=>useCopy(false));bind('editLive',()=>useCopy(true));
function metricSummary(z){
 if(!z?.available)return z?.message||'插件未返回结果。';
 const rows=z.scores.map(s=>runLabel(s.run)+'分对 '+s.correct+' / '+s.n+' 条，准确率 '+s.percent+'%。');
 for(const c of z.claims)rows.push(c.metric==='percentage_points'?'相差 '+c.actual+' 个百分点。':'相对变化 '+c.actual+'%。');
 return (z.ok?'复算一致。':'与记录不一致，请先核对。')+rows.join('');
}
let guardSeq=0,guardCorrect=null;
async function inspectMetric(claim=null){
 if(!report||!view.deliverable||busy||idx!==list.length)return;
 const stamp=version,token=++guardSeq;
 if(!claim){
  $('guardBox').showModal();$('guardChecks').textContent='正在用原始表格复算…';$('changeClaim').hidden=true;
  $('guardFix').hidden=true;$('claimResult').textContent='';guardCorrect=null;
 }
 try{
  const z=await api('guard',{raw,report:serialized,claim});
  if(stamp!==version||token!==guardSeq||!$('guardBox').open)return;
  if(!claim){
    $('guardChecks').textContent=metricSummary(z);
    if(z.available&&z.ok&&z.claims.length){
     $('changeClaim').hidden=false;$('claimMetric').value='percentage_points';$('claimValue').value=z.claims[0].actual;
     $('claimResult').textContent='试着换一个数值或单位，检查表述是否准确。';$('claimResult').className='';
    }
    return;
  }
  const c=z.claims?.[0],res=$('claimResult');guardCorrect=c?.actual??null;$('guardFix').hidden=!!c?.matches||guardCorrect===null;
  const unit=claim.metric==='percentage_points'?' 个百分点':'%（相对增幅）';
  res.className=c?.matches?'ok':'bad';
  res.textContent=!c?z.message:c.matches?'与原表一致，可以写成提高 '+claim.value+unit+'。':
   c.actual===null?'原准确率为零，不能计算相对增幅。':'“提高 '+claim.value+unit+'”与原表不符。复算结果是 '+c.actual+unit+'。';
 }catch(e){if(stamp===version&&token===guardSeq)$('guardChecks').textContent=e.message;}
}
$('guardBox').addEventListener('close',()=>{guardSeq++;});
for(const id of ['claimMetric','claimValue'])$(id).oninput=()=>{guardSeq++;$('guardFix').hidden=true;$('claimResult').textContent='';guardCorrect=null;};
bind('guardTry',()=>{const n=$('claimValue');if(n.reportValidity())return inspectMetric({metric:$('claimMetric').value,value:n.valueAsNumber});});
bind('guardFix',()=>{if(guardCorrect!==null){$('claimValue').value=guardCorrect;$('guardTry').click();}});

record('N08');

