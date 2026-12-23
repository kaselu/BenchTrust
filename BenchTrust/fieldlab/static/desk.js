"use strict";
const $=id=>document.getElementById(id),nonce=document.querySelector('meta[name=desk]').content;
const labels={history:'离线历史回放',local:'本地规则核验',live:'实时模型调查'};
const hints={history:'查看已归档的调查或导入原始报告。本次只在本机复验，零调用、零费用。',local:'本机规则选择文书并复算，零模型调用。支持含 *.btindex.json 的 ZIP，最大 20 MiB。',live:'原表和本地路径留在本机，授权后选中的正文会发往 DeepSeek Flash。取消后，在途请求仍可能计费。最多 7 次请求、3 份正文、3 个运行。费用按用量估算，达到 0.007 美元后停止后续请求，末笔可能略超。'};
const acts={read:'读取文书',compute:'复算与比较',submit:'提交判断',ask:'请求澄清',stop:'停止调查',catalog:'查看公开目录',identify:'识别用途'};
const reasons={authority:'核实签批',follow_reference:'追查引用',check_scope:'核对范围',test_condition:'检验生效条件',counterevidence:'寻找反证',resolve_conflict:'核实冲突',verify_identity:'核对身份'};

let view={},version=0,serialized='',mode='history',raw='',report=null,idx=0,job='',parent=null,old='',name='',previewed='',list=[],busy=false;
function node(parent,tag,txt,cls){const t=document.createElement(tag);t.textContent=txt;if(cls)t.className=cls;parent.appendChild(t);return t;}
function warn(txt){$('warn').textContent=txt;}
function bind(id,fun){$(id).onclick=async()=>{warn('');try{await fun();}catch(e){warn(e.message);}}}
const json=x=>JSON.stringify(x,null,2);
const scopes={acceptance:'客户验收',release:'对外发布',regression:'内部回归',unknown:'用途待确认'};
const recordNames={X01:'西岸验收',P01:'改到东岸',P04:'缺少回执',X02:'版本改判',X08:'增幅门槛',P02:'提交被拒',X03:'阶段边界',X05:'撤销后重签',X06:'撤销无接替',X13:'同级签批冲突',P03:'更换日期',P05:'更换无关材料'};
const errors={claim_not_supported:'所选运行与适用凭据不符',question_sources_not_supported:'所引文书不足以支持这次追问',authorization_not_established:'尚无有效的授权依据',incomplete_support:'签批证据链不完整',invalid_effect:'申报的生效条件与核验结果不符'};
let activeCase='';
const sdkReady=document.body.dataset.sdk==='yes';
if(!sdkReady)hints.live='当前环境缺少 openJiuwen 或 Windows 凭据组件，仅支持本机预览。请按快速说明配置后重启。'+hints.live;
function readableGoal(r){return r.share_goal?r.result.goal:r.result.scope==='unknown'?'请明确本次核验用途。':'请核对本期'+(scopes[r.result.scope]||r.result.goal)+'的运行及准确率。';}
async function api(path,q){const r=await fetch('/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Desk':nonce},body:JSON.stringify(q)});const x=await r.json();if(!r.ok)throw Error(x.error||'请求失败');return x;}
async function encode(file){if(!file||file.size>20*1024*1024)throw Error('请选择不超过 20 MiB 的文件。');return await new Promise((ok,fail)=>{const r=new FileReader();r.onload=()=>ok(r.result.split(',')[1]);r.onerror=()=>fail(Error('文件读取失败'));r.readAsDataURL(file);});}
function download(content,filename){const u=URL.createObjectURL(new Blob([content]));const a=document.createElement('a');a.href=u;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(u),3000);}
function resetAuth(){previewed='';$('preview').textContent='';$('share').checked=$('notes').checked=false;}
function clearResult(){
 version++;report=null;view={};serialized='';idx=0;list=[];$('diff').textContent='';
}
function setMode(m,keep=false){if(busy)return;mode=m;if(m==='history')activeCase='';resetAuth();warn('');clearResult();if(!keep){parent=null;old='';}
 document.querySelectorAll('[data-mode]').forEach(b=>b.classList.toggle('selected',b.dataset.mode===mode));
 $('goalrow').hidden=m==='history';$('more').open=false;
 $('mode').textContent=labels[mode];$('hint').textContent=hints[mode];$('bar').hidden=m!=='history';$('privacy').hidden=m!=='live';$('go').hidden=m==='history';$('goal').readOnly=m==='history';$('go').textContent=m==='live'?'确认并付费调查':'开始核验';$('pick').textContent=m==='history'?'选原工程 ZIP':'选择 ZIP';render();}
function display(packet){const r=packet.report;serialized=packet.serialized;report=r;view=packet.view||r.result.assessment||{};list=r.result.events;idx=list.length;render();}
function render(){
 const a=$('events'),b=$('out'),c=$('source');a.replaceChildren();b.replaceChildren();c.replaceChildren();
 const seen=list.slice(0,idx),last=seen.at(-1),left=last?.observation.remaining||{documents:3,runs:3},complete=report&&idx===list.length;
 $('file').textContent=(name||'请选择带公开索引的工程 ZIP')+(mode==='history'&&report?'　·　'+readableGoal(report):'');$('archive').hidden=!raw;$('archive').textContent='下载当前工程 ↓';$('budget').textContent='正文已读 '+(3-left.documents)+'/3　运行已复算 '+(3-left.runs)+'/3';
 $('step').textContent=list.length&&!busy?idx+' / '+list.length+' 步':'';
 $('restart').hidden=busy;$('restart').disabled=!idx;$('selectZip').disabled=busy;
 $('records').value='';$('records').disabled=busy;
 document.querySelectorAll('[data-record]').forEach(el=>{el.disabled=busy;el.setAttribute('aria-pressed',String(activeCase===el.dataset.record));});
 $('paid').textContent=mode==='history'?'本次 $0 · 历史计费另列':mode==='local'?'本机核验 · $0':'实时调查 · 按用量计费';
 $('export').disabled=!complete;$('prev').disabled=!idx;$('next').disabled=idx>=list.length;$('all').disabled=idx>=list.length;
 for(const k of ['prev','next','all'])$(k).hidden=busy;
 for(const k of ['pause','continue','cancel'])$(k).hidden=!busy||mode!=='live';
 for(const k of ['demo','upload','go','pick','fill','replace','retarget','decline','restore','load'])$(k).disabled=busy;
 for(const button of document.querySelectorAll('[data-mode]')){button.disabled=busy;button.setAttribute('aria-pressed',String(button.dataset.mode===mode));}
 for(const k of ['goal','share','notes','view','examples','cycle'])$(k).disabled=busy;
 if(mode==='live')$('go').disabled=!sdkReady||busy||!previewed||!$('notes').checked||!raw;
 if(mode==='local')$('go').disabled=busy||!raw;
 $('follow').hidden=!complete;$('fill').hidden=report?.result.answer?.issue!=='files';
 if(!seen.length)node(a,'p',list.length?'点击「下一步」，查看第一项取证操作。':'加载工程后，这里将逐步显示实际取证和核验结果。');
 let prior='',sources=0;
 for(const t of seen){
 const x=t.args,o=t.observation,div=node(a,'div','','event');
 node(div,'span',String(t.number).padStart(2,'0'),'num');
 const actor={model:'模型',local:'本机规则',fixed:'固定取证'}[t.actor]||'未知';
 node(div,'strong',actor+' · '+(acts[t.action]||t.action)+'　'+(x.docs||x.runs||x.refs||[x.run]).filter(Boolean).join(' / '));
 if(x.prior&&x.prior!=='unknown'){if(prior&&prior!==x.prior)node(div,'p','暂定判断变化　'+prior+' → '+x.prior,'tag');prior=x.prior;}
 if(x.reason)node(div,'p',(reasons[x.reason]||(x.reason==='uncertain'?'无法确认，停止提交':x.reason))+(x.prior&&x.prior!=='unknown'?'　·　暂定 '+x.prior:''));
 if(x.clause)node(div,'p','引用条款　'+x.clause);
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
 if(!complete){node(b,'p',busy?'调查中，等待下一次工具观测。':list.length?'回放至 '+idx+' / '+list.length+' 步。':'等待调查。');return;}
 const r=report.result,ans=r.answer,m=ans?.counts;
 const history=mode==='history',showScore=view.deliverable||view.historical_match;
 const role=({model:'模型',local:'本机规则',fixed:'固定取证'}[r.actor]||'无');
 const title=history?(report.cycle?'历史回放 · 第 '+report.cycle+' 轮':'已存报告 · 离线复验'):labels[mode];
 node(b,'div',title+'　/　'+(r.revision||'B38'),'eyebrow');
 if(view.status==='legacy_rejected')node(b,'h3','旧版误判 · 请勿采用','alert');
 else if(r.question)node(b,'h3','需要补充依据','alert');
 else if(showScore&&m?.n){
  node(b,'h3',view.historical_match?'历史结果 · 仅供回放':history?'数值与依据复核一致':'可交付结果','ok');
  node(b,'div',ans.run+'　'+m.percent+'%','value');
  node(b,'p',m.correct+' 个正确 ÷ '+m.n+' 个配对样本');
 }else node(b,'h3','未完成 · 暂无可交付结论','alert');
 if(r.question)node(b,'p',r.question,'warn');
 const rejected=list.filter(e=>e.observation.error);
 if(!ans&&rejected.length)for(const t of rejected)node(b,'p','第 '+t.number+' 步 · '+(errors[t.observation.error]||t.observation.error),'warn');
 else if(view.reason&&!(r.question||'').includes(view.reason))node(b,'p',view.reason);
 const marks=node(b,'div','','checks');
 for(const [label,good] of [[view.located?'引用可定位':'引用待核对',view.located],[view.recomputed?'数字已复算':r.question?'未出具数值':'数字待复算',view.recomputed],[view.applicability==='confirmed'?'适用性已确认':view.applicability==='withheld'?'未获授权':'适用性待确认',view.applicability==='confirmed']])node(marks,'span',(good?'✓ ':'• ')+label,good?'yes':'hold');
 const cmp=view.comparison;
 if(cmp&&showScore)node(b,'p',cmp.base+' '+cmp.base_percent+'% → '+cmp.candidate+' '+cmp.candidate_percent+'%，相差 '+cmp.pp+' 个百分点，相对增幅 '+(cmp.relative_percent===null?'无定义':cmp.relative_percent+'%')+'。按'+cmp.unit+' '+cmp.operator+' '+cmp.threshold+' 判断，'+(cmp.met?'满足':'未满足')+'换版条件。','metric');
 const refs=list.flatMap(t=>Object.keys(t.observation.notes||{}).concat(Object.keys(t.observation.issues||{})));
 if(refs.length)node(b,'p','取证顺序　'+refs.join(' → ')+(ans?.run&&showScore?' → '+ans.run:''),'route');
 node(b,'p',(history?'原提交方':'最终提交方')+'　'+role+(history?'　·　本次 0 次调用，$0':''));
 for(const k of ans?.cite||[]){const btn=node(b,'button',k+' ↘');btn.onclick=()=>{const d=$('src-'+k);if(d){d.open=true;d.scrollIntoView({block:'center'});}};}
 node(b,'p',(mode==='history'?'原调查':'本次')+'请求 '+report.usage.requests+' 次，估算 $'+Number(report.usage.known_usd||0).toFixed(6));
 if(ans?.run&&r.bindings[ans.run]){const d=node(c,'details','');node(d,'summary','底表来源及指纹 · '+ans.run);node(d,'pre',json(r.bindings[ans.run]));}
}
async function example(){if(busy)return;setMode('history');const stamp=version;const key=$('examples').value,cycle=Number($('cycle').value);raw='';name='';render();const x=await api('example',{case:key,round:cycle});if(stamp!==version)return;raw=x.raw;name='B38 · '+$('examples').selectedOptions[0].textContent+' · 第 '+cycle+' 轮';$('goal').value=readableGoal(x.report);$('mode').textContent='B38 历史回放';display(x);}
async function record(key,start=false){
 if(busy)return;setMode('history');const stamp=version;raw='';name='正在复核记录…';render();
 try{const x=await api('record',{case:key});if(stamp!==version)return;
 raw=x.raw;activeCase=key;name=key+'　'+recordNames[key];$('goal').value=readableGoal(x.report);
 $('hint').textContent='B39 模型实测 · 12 个合成案例　｜　8 次正确数值、3 次正确追问、1 次未完成。本次在本机重放。';
 $('mode').textContent='B39 模型实测 · 离线回放';display(x);if(start){idx=0;render();}
 }catch(e){if(stamp===version){name='记录未通过核验';render();warn(e.message);}}
}
for(const [key,label] of Object.entries(recordNames))$('records').add(new Option(key+'　'+label,key));
$('records').onchange=()=>{if($('records').value)record($('records').value);};
document.querySelectorAll('[data-record]').forEach(b=>b.onclick=()=>record(b.dataset.record));
const titles=['地点归属','版本适用','阶段边界','两次转引','撤销后重签','没有接替','严格门槛','相对增幅','零增益','用途隔离','未来生效','指标范围','同顺位相斥','单份充分','删除依据','干扰文字','两个签署条件','旧稿与终稿','签署对象变更','临界百分点'];
titles.forEach((s,i)=>{const k='X'+String(i+1).padStart(2,'0');$('examples').add(new Option(k+'　'+s,k));});
['X01 · 更换地点','X02 · 更换版本','X03 · 更换日期','X01 · 删证','X01 · 改无关材料','X02 · 删证','X02 · 改无关材料','X03 · 删证','X03 · 改无关材料'].forEach((s,i)=>$('examples').add(new Option('P0'+(i+1)+'　'+s,'P0'+(i+1))));
document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{
 if(b.dataset.mode!=='history')return setMode(b.dataset.mode);
 if(activeCase||!raw)return record(activeCase||'X01');
 setMode('history');$('more').open=true;
});
bind('demo',()=>record('X01',true));bind('load',example);bind('restart',()=>{idx=0;render();});bind('prev',()=>{idx--;render();});bind('next',()=>{idx++;render();});bind('all',()=>{idx=list.length;render();});
bind('export',()=>download(serialized,'BenchTrust-'+report.digest.slice(0,12)+'.json'));
bind('archive',()=>download(Uint8Array.from(atob(raw),s=>s.charCodeAt(0)),'BenchTrust-'+(report?.result.archive.slice(0,12)||'project')+'.zip'));
function pick(retain){if(retain&&report){parent=serialized;old=raw;}else{parent=null;old='';}$('zip').value='';$('zip').click();}
bind('pick',()=>{activeCase='';pick(false);});bind('selectZip',()=>pick(false));bind('upload',()=>{setMode('local');pick(false);});bind('replace',()=>{pick(true);});
$('zip').onchange=async()=>{try{const f=$('zip').files[0];if(!f)return;activeCase='';if(parent)setMode('local',true);clearResult();resetAuth();warn('');raw='';name='';render();const stamp=version;const data=await encode(f);const v=await api('preview',{raw:data,goal:$('goal').value||'待确认'});if(stamp!==version)return;raw=data;name=f.name+' · '+Object.keys(v.visible.directory).length+' 份文书';if(mode==='history'){$('hint').textContent=hints.history;$('mode').textContent='导入工程 · 等待对应报告';}render();}catch(e){raw='';name='';clearResult();render();warn(e.message);}};
bind('restore',()=>{$('report').value='';$('report').click();});
$('report').onchange=async()=>{try{const f=$('report').files[0];if(!f)return;setMode('history');const stamp=version;if(f.size>2097152||!raw)throw Error('请先选择对应的原工程 ZIP，再选择小于 2 MiB 的报告。');const r=await api('verify',{raw,report:await f.text()});if(stamp!==version)return;$('goal').value=readableGoal(r.report);$('mode').textContent='离线回放 · '+(r.report.arm==='A'?'本机规则':'已存报告');display(r);}catch(e){warn(e.message);}};
bind('retarget',()=>{parent=serialized;old=raw;setMode('local',true);report=null;idx=0;list=[];render();$('goal').focus();$('goal').select();});
bind('decline',()=>{$('diff').textContent='已停止追问。已确认范围以原报告为准，不会假设缺失材料的内容。';$('fill').hidden=true;});
bind('fill',()=>{$('tables').value='';$('tables').click();});
$('tables').onchange=async()=>{try{const files=await Promise.all([...$('tables').files].map(async f=>({name:f.name,data:await encode(f)})));const r=await api('supplement',{raw,report:serialized,files});$('diff').textContent='本机补表完成 · 零请求\n'+r.serialized;download(r.serialized,'BenchTrust-supplement.json');}catch(e){warn(e.message);}};
const payload=()=>({raw,goal:$('goal').value,share:$('share').checked,notes:$('notes').checked});
for(const k of ['goal','share','notes'])$(k).oninput=()=>{previewed='';$('preview').textContent='';warn('');clearResult();render();};
for(const k of ['examples','cycle'])$(k).onchange=()=>{if(mode==='history'){clearResult();activeCase='';raw='';name='';render();warn('选择已变更，点击「查看历史回放」加载对应记录。');}};
bind('view',async()=>{if(!raw)throw Error('请先选择工程。');const stamp=version;const v=await api('preview',payload());if(stamp!==version)return;previewed=v.ticket||'';render();if(!previewed)warn('如需联网，请勾选正文授权后重新预览。');$('preview').textContent=v.endpoint+' · '+v.model+'\n'+v.warning+'\n本次目标　'+v.visible.goal+'\n可能被读取的文书（路径只在本机显示）\n'+json(v.local_names)+'\n初始模型可见数据\n'+json(v.visible);});
bind('go',async()=>{if(!raw)throw Error('请先选择工程。');if(mode==='live'&&(!previewed||!$('notes').checked))throw Error('请核对正文授权，再预览实际发送范围。');
 if(mode==='live'&&!confirm('本次会联网并付费，请确认工程已脱敏且有权发送所选材料。继续调用 DeepSeek？'))return;
 busy=true;clearResult();render();$('diff').textContent='';$('status').textContent=mode==='live'?'● 正在联网调查':'● 正在本机核验';
 try{const x=await api('begin',{...payload(),mode,accept:previewed,parent,old});job=x.job;
 while(true){const q=await api('state',{job});list=q.events;idx=list.length;render();
 if(q.state==='done'){display(q);if(q.changes)$('diff').textContent='新旧报告对照\n'+json(q.changes);break;}
 if(q.state==='failed')throw Error(q.error);if(q.state==='cancelled'){warn('调查已取消。已经发出的请求仍可能计费。');break;}
 await new Promise(ok=>setTimeout(ok,350));}
 }finally{busy=false;job='';parent=null;old='';resetAuth();$('status').textContent='● 只在本机运行';render();}});
for(const k of ['pause','continue','cancel'])bind(k,async()=>{if(job)await api(k,{job});if(k==='cancel')warn('取消已请求，在途请求仍可能计费。');if(k==='pause')warn('在当前调用结束后暂停。请在 15 秒内继续，超时自动取消。');});
record('X01');

