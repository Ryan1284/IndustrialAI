'use strict';
const $=id=>document.getElementById(id);
const esc=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=n=>n==null?'—':Number(n).toLocaleString('en-US',{maximumFractionDigits:2});
const fact=(label,value)=>'<div class="fact"><span>'+esc(label)+'</span><b>'+esc(value)+'</b></div>';
const badge=(v,w=false)=>'<span class="badge '+(w?'warn':'')+'">'+esc(v)+'</span>';
const metric=(l,v,n)=>'<div class="metric"><b>'+esc(l)+'</b><div class="big">'+esc(v)+'</div><small>'+esc(n)+'</small></div>';
const pages=[
 ['Overview','M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z'],
 ['Ask IndustrialAI','M4 4h16v13H9l-5 4z M8 9h8 M8 13h5'],
 ['PLC connection','M7 3v5 M17 3v5 M4 8h16v3a8 8 0 0 1-16 0z M12 19v3'],
 ['Collection','M2 12h5l3-9 4 18 3-9h5'],
 ['Historian','M4 6a8 3 0 1 0 16 0a8 3 0 1 0-16 0 M4 6v12a8 3 0 0 0 16 0V6 M4 12a8 3 0 0 0 16 0'],
 ['Review changes','M4 3h16v18H4z M8 8h8 M8 12h8 M8 16h4']];
pages.push(['PLC programs','M5 3h10l4 4v14H5z M14 3v6h5 M8 13h8 M8 17h6']);
const fields={
 controller:[2,'Controller name','Indexed controller identity','name'],
 host:[2,'OPC UA host','IP address or DNS hostname only','host'],
 port:[2,'Port','OPC TCP',1,65535],
 namespace:[2,'Namespace URI','Check against the target controller before migration.','uri'],
 poll:[3,'Polling interval (ms)','Target time between acquisition cycles',1,60000],
 batch:[3,'Read batch size','Tags per OPC UA request',1,100],
 discovery:[3,'Discovery interval (s)','Search for newly available tags',10,86400],
 catalog:[3,'Catalog refresh (s)','Reload enabled tags',2,3600],
 maxTags:[3,'Automatic tag limit','Current health report supports up to 100',1,100],
 queue:[3,'Queue capacity (cycles)','Volatile RAM buffer',10,20000],
 flush:[4,'Flush interval (s)','Time limit for a write batch',0.1,10,0.01],
 write:[4,'Maximum write cycles','Acquisition cycles per transaction',1,200],
 retry:[4,'Retry delay (s)','Delay after a failed write',0.5,60,0.01],
 retention:[4,'History retention (hours)','Tag history only. Shortening retention may permanently remove samples.',1,876000]};
let data,base,edit,key,page=0,minutes=5,question='',answers=[],asking=false,online=false;
const changes=()=>edit?Object.keys(fields).filter(k=>String(edit[k])!==String(base[k]??'')):[];
function valid(k,v){
 const [,,hint,min,max,step=1]=fields[k];
 if(data?.management&&k==='poll')return [250,500,1000,2000].includes(+v);
 if(k==='retention'&&base[k]==null&&v==='')return true;
 if(min==='host')return /^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$/i.test(v)&&(!/^[\d.]+$/.test(v)||v.split('.').length===4&&v.split('.').every(n=>Number(n)<=255));
 if(min==='name')return /^[A-Za-z_][\w]{0,39}$/.test(v);
 if(min==='uri')return /^(urn:|https?:\/\/)[^\s@?#]{1,250}$/i.test(v);
 return v!==''&&Number.isFinite(+v)&&+v>=min&&+v<=max&&Math.abs(Math.round(+v/step)-(+v/step))<1e-6;
}
async function api(payload){
 const res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-IndustrialAI':'1'},body:JSON.stringify(payload)});
 if(!res.ok)throw Error(res.status===429?'An investigation is already running.':'Read failed. Check the dashboard, historian and agent configuration.');
 return res.json();
}
async function refresh(){
 $('refresh').disabled=true;$('sync').textContent='Refreshing…';
 try{
 ticket='';const next=await api({action:'snapshot',minutes});
 const c=next.config;
 const id='industrialai:draft:1:'+JSON.stringify([c.controller,c.host,c.port,c.namespace]);
 const prev=edit&&key===id?Object.fromEntries(changes().map(k=>[k,edit[k]])):null;
 let draft=prev;
 if(!draft){try{draft=JSON.parse(localStorage.getItem(id))||{}}catch{draft={}}}
 data=next;key=id;base=c;edit={};
 for(const k in fields)edit[k]=typeof draft[k]==='string'&&valid(k,draft[k])?draft[k]:String(c[k]??'');
 if(next.management){
  for(const k of ['controller','namespace','retention'])edit[k]=String(c[k]??'');
 }
 online=true;$('site').textContent=c.controller;$('rev').textContent='Revision '+next.revision;
 $('sync').textContent='Read at '+new Date().toLocaleTimeString();$('notice').textContent='';render();
 }catch(e){online=false;$('notice').textContent=e.message;$('sync').textContent=data?'Showing previous snapshot':'Offline';if(!data){navigation();$('page').innerHTML='<h1>Dashboard unavailable</h1><p>Start the IndustrialAI stack and select Refresh.</p>'}}
 finally{$('refresh').disabled=false}
}
function navigation(){
 $('nav').innerHTML=[0,1,6,2,3,4,5].map(i=>(i===0?'<label>Workspace</label>':i===2?'<label>Configuration</label>':'')+'<button data-page="'+i+'" class="'+(page===i?'active':'')+'"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="'+pages[i][1]+'"/></svg>'+pages[i][0]+(i===5?' ('+changes().length+')':'')+'</button>').join('');
 $('crumb').textContent=(page>=2&&page!==6?'Configuration':'Workspace')+'  /  '+pages[page][0];
}
function overview(){
 const h=data.health,t=h.tags,sum=k=>t.reduce((s,r)=>s+Number(r[k]||0),0);
 const total=sum('samples'),expected=t.length*h.expected_samples_per_tag;
 const vals=t.filter(r=>r.average_ms!=null&&r.samples>1);
 const count=vals.reduce((n,r)=>n+r.samples-1,0);
 const avg=count?fmt(vals.reduce((n,r)=>n+r.average_ms*(r.samples-1),0)/count)+' ms':'—';
 return '<div class="between"><div><h1>Collection overview</h1><p>'+esc(base.controller)+' · Historian snapshot through '+esc(new Date(h.to_utc).toLocaleString())+'</p></div><label>Window <select id="minutes">'+[1,5,10,15,30].map(m=>'<option '+(minutes===m?'selected':'')+' value="'+m+'">'+m+' minutes</option>').join('')+'</select></label></div>'+
 '<div class="cards">'+metric('Enabled tags',t.length,'Automatic limit '+base.maxTags)+metric('Sample coverage',expected?fmt(total/expected*100)+'%':'—',expected?fmt(total)+' / '+fmt(expected)+' rows':'Mixed polling rates')+metric('Mean interval',avg,h.target_interval_ms?'Expected '+h.target_interval_ms+' ms':'Rate changed in window')+metric('Non-Good rows',fmt(sum('non_good_samples')),fmt(sum('gap_count')+sum('gaps_over_750ms'))+' gaps over '+(h.gap_ms??750)+' ms')+'</div>'+
 '<div class="grid"><div class="panel"><div class="between"><h2>Tag health</h2><input type="search" id="find" aria-label="Filter tags" placeholder="Filter tags…"></div><div class="scroll"><table><thead><tr><th>Tag</th><th>Samples</th><th>Mean ms</th><th>Gaps</th><th>Non-Good</th></tr></thead><tbody>'+
 t.map(r=>'<tr><td>'+esc(r.tag_name)+'</td><td>'+fmt(r.samples)+'</td><td>'+fmt(r.average_ms)+'</td><td>'+fmt(r.gap_count??r.gaps_over_750ms)+'</td><td>'+fmt(r.non_good_samples)+'</td></tr>').join('')+'</tbody></table></div><p>Counts include unchanged samples. The window ends 10 seconds before the request.</p></div>'+
 '<div><div class="panel"><div class="between"><h2>Installation</h2>'+badge('Read only')+'</div>'+fact('Controller',base.controller)+fact('Protocol','OPC UA')+fact('Model',data.model)+fact('Context',fmt(data.context))+fact('Graph version',data.graph.graph_version)+fact('Graph nodes',fmt(data.graph.node_count))+'<button class="spaced" data-page="2">Connection settings →</button></div>'+
 '<div class="panel"><h2>Investigate</h2><p>Use the current window to check math mismatches against the indexed logic.</p><button class="primary spaced" data-ask="Explain math mismatches over the last '+minutes+' minutes">Check math mismatches</button></div></div></div>';
}
function impact(){
 const rate=data.health.tags.length*1000/+edit.poll;
 const ok=Object.keys(fields).every(k=>valid(k,edit[k]));
 return '<h2>Draft estimates</h2><p>At the current enabled tag count</p>'+(ok?
 fact('Rows per second',fmt(rate))+fact('Rows per day',fmt(Math.round(rate*86400)))+fact('Queue duration',fmt(edit.queue*edit.poll/1000)+' s')+fact('Retained rows',edit.retention?fmt(Math.round(edit.retention*3600*rate)):'Unknown'):'<p>Correct invalid settings to see estimates.</p>')+
 '<p>Assumes steady polling with no missed cycles. Queue data is lost on restart.</p>'+
 (!data.management&&(edit.poll!=500||edit.maxTags>100)?'<div class="note">The agent assumes 500 ms and up to 100 tags. Reports would need adjustment.</div>':'')+
 '<div class="note">Browser drafts stay local. Review changes before applying.</div>';
}
function form(){
 let labels='';
 for(const [k,[section,label,hint,min,max,step]] of Object.entries(fields)){
 if(section!==page)continue;
 if(data.management&&k==='poll'){
  labels+='<label>Polling interval<select data-field="poll">'+[250,500,1000,2000].map(v=>'<option value="'+v+'" '+(v===+edit.poll?'selected':'')+'>'+v+' ms</option>').join('')+'</select><small>Active · '+base.poll+' ms</small></label>';continue;
 }
 labels+='<label class="'+(['namespace','controller'].includes(k)?'wide':'')+'">'+label+'<input '+(data.management&&['namespace','controller','retention'].includes(k)?'readonly ':'')+'data-field="'+k+'" class="'+(changes().includes(k)?'edited':'')+'" '+(typeof min==='number'?'type="number" min="'+min+'" max="'+max+'" step="'+(step||1)+'"':'type="text" maxlength="260"')+' value="'+esc(edit[k])+'" placeholder="Unknown" autocomplete="off"><small>'+esc(hint)+(typeof min==='number'&&k!=='retention'?' ? '+min+' to '+max:'')+'</small><small>Reference · '+esc(base[k]??'unavailable')+'</small></label>';
 }
 return '<div class="between"><div><h1>'+pages[page][0]+'</h1><p>Prepare settings for this installation.</p></div><button class="primary" data-page="5">Review changes →</button></div><div class="grid"><div class="panel"><div class="between"><h2>'+['','','OPC UA endpoint','Acquisition settings','Storage and writes'][page]+'</h2>'+(data.management?badge('Active revision '+data.management.version):badge('Draft only',true))+'</div><div class="fields">'+labels+'</div><div class="note">'+(data.management?'Active values come from the collector. Controller identity and retention are locked. Approved endpoints · '+esc(data.management.endpoints.join(', ')):'Reference values come from the packaged collector. Verify against the deployed collector.')+'</div></div><div class="panel" id="impact">'+impact()+'</div></div>';
}
function review(){
 const ks=changes(),bad=ks.filter(k=>!valid(k,edit[k]));
 return '<h1>Review changes</h1><p>Compare this browser’s draft with the installation reference.</p><div class="panel spaced">'+(ks.length?
 '<div class="scroll"><table><thead><tr><th>Setting</th><th>Reference</th><th>Proposed</th><th></th></tr></thead><tbody>'+ks.map(k=>'<tr><td>'+fields[k][1]+'</td><td>'+esc(base[k])+'</td><td>'+esc(edit[k])+'</td><td><button data-page="'+fields[k][0]+'">'+(bad.includes(k)?'Fix value':'Edit')+'</button></td></tr>').join('')+'</tbody></table></div>':'<h2>No pending changes</h2><p>Adjust a connection, collection or historian setting to start a draft.</p>')+
 '<div class="row spaced"><button data-page="2">PLC connection</button><button id="reset">Discard draft</button><button id="prepare" class="primary" '+(ks.length&&!bad.length?'':'disabled')+'>Save local draft</button></div><div class="note">'+(bad.length?'Correct invalid values before saving. ':'')+'Saving a browser draft does not apply it. Keep credentials out of settings.</div></div>'+controls();
}
function chat(){
 return '<div class="between"><h1>Ask IndustrialAI</h1><button id="clearChat" '+(asking?'disabled':'')+'>New conversation</button></div>'+
 '<p>Read-only historian and indexed program &middot; '+answers.length+' of 10 recent exchanges &middot; Context resets on reload, revision change or 30 minutes of inactivity</p>'+
 (chatNotice?'<p role="status">'+esc(chatNotice)+'</p>':'')+
 '<div class="panel spaced"><div class="row chips">'+['How well is the tank level PID tuned?','Show PLC execution order','Explain math mismatches over the last 5 minutes','Explain PIDE','Trace downstream from RandomValue depth 8'].map(q=>'<button data-ask="'+q+'">'+q+'</button>').join('')+'</div><textarea id="question" rows="3" maxlength="4000" placeholder="Ask about your PLC program or historian…" aria-label="Question">'+esc(question)+'</textarea><div class="between"><small>'+esc(data.model)+' · Local model</small><button class="primary" id="ask" '+(asking?'disabled':'')+'>'+(asking?'Investigating…':'Ask question →')+'</button></div></div>'+
 answers.map(a=>'<div class="panel"><div class="between"><div class="question">'+esc(a.q)+'</div>'+badge(a.state,a.state!=='complete')+'</div><pre>'+esc(a.answer)+'</pre><small>'+(a.revision?'Revision '+esc(a.revision)+' &middot; ':'')+esc(a.tools.join(' · '))+'</small></div>').join('');
}

// Configuration mode is enabled only by the managed Compose overlay.
let session='',ticket='',working=false;
const client=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
function setupPanel(){
 return '<section class="panel spaced"><h2>Set up configuration access</h2>'+
 '<p>Choose once for this installation. Your controller, data collection and historian settings will stay as they are.</p>'+
 '<div class="note"><strong>Trusted computer</strong><p>Anyone with access to this dashboard can save profiles, test connections and apply settings. Changes still require a successful test and confirmation.</p>'+
 '<button class="primary spaced" data-op="local">Use without sign-in</button></div>'+
 '<details class="spaced"><summary>Require a configuration passphrase instead</summary>'+
 '<div class="fields"><label>New passphrase<input type="password" id="firstPass" autocomplete="new-password" maxlength="256"><small>12 to 256 characters</small></label>'+
 '<label>Repeat passphrase<input type="password" id="repeatPass" autocomplete="new-password" maxlength="256"></label></div>'+
 '<button class="spaced" data-op="protect">Create passphrase</button></details></section>';
}

function configValues(){
 const result={};
 for(const k in fields)if(k!=='retention')result[k]=typeof fields[k][3]==='number'?Number(edit[k]):edit[k];
 return result;
}
function controls(){
 const m=data.management;if(!m)return '';
 const disabled=working?' disabled':'';
 const profiles=Object.keys(m.profiles).map(k=>'<option value="p:'+esc(k)+'">'+esc(k)+'</option>').join('');
 const history=m.history.map(r=>'<option value="v:'+r.version+'">Revision '+r.version+' · '+(r.at?esc(new Date(r.at*1000).toLocaleString()):'Original')+'</option>').join('');
 let tools='<div class="panel spaced"><div class="between"><h2>Configuration manager</h2>'+badge('Active revision '+m.version)+'</div>'+
 '<p>Settings persist in this installation’s Docker volume. Restoring a backup loads it for review before you apply.</p>'+
 '<label class="spaced">Load saved settings<select id="loadConfig"><option value="">Select a profile or backup…</option><optgroup label="Profiles">'+profiles+'</optgroup><optgroup label="Previous revisions">'+history+'</optgroup></select></label>';
 if(m.pending)return tools+'<p>Waiting for the collector. Refresh to check the active revision.</p></div>';
 if(!m.ready)return tools+'</div>'+setupPanel();
 const local=m.access==='local';
 if(!local&&!session)return tools+'<div class="fields"><label>Configuration passphrase<input type="password" autocomplete="current-password" id="auth" maxlength="256"></label><div><button class="primary spaced" data-op="unlock"'+disabled+'>Unlock for 15 minutes</button></div></div></div>';
 if(local)tools+='<div class="note">Local access without sign-in. Anyone using this dashboard can manage configuration.</div>';
 return tools+'<div class="fields"><label>New profile name<input id="label" maxlength="48" placeholder="e.g. Normal operation"></label><div><button data-op="profile" class="spaced"'+disabled+'>Save profile</button></div></div>'+
 '<div class="note">The test opens a read-only OPC UA session and verifies the namespace, controller root and historian access. It does not change settings.</div>'+
 '<div class="row spaced"><button data-op="test"'+disabled+'>Test connections</button><button class="primary" id="applySettings" '+(ticket&&changes().length&&!working?'':'disabled')+'>Apply changes</button>'+(local?'':'<button data-op="lock"'+disabled+'>Lock</button>')+'</div>'+
 (m.lab_retention?'<div class="note">Isolated lab only. Shortening retention can permanently remove history.<input type="number" id="labHours" min="1" max="8760" aria-label="Lab retention hours"><button id="labReview">Review lab retention</button></div>':'')+'</div>';
}
function fromProfile(values){
 ticket='';
 for(const k of Object.keys(fields))edit[k]=String(values[k]??base[k]??'');
 render();$('notice').textContent='Loaded for review. Nothing has been applied.';
}
async function operate(action){
 if(working)return;
 const m=data.management;
 const payload={action,token:session,version:m.version,client};
 if(action==='local'||action==='protect'){
   payload.action='setup';
   payload.mode=action==='local'?'local':'protected';
   if(action==='local')payload.confirm=true;
   else{
     payload.passphrase=$('firstPass').value;
     payload.repeat=$('repeatPass').value;
     if(payload.passphrase.length<12||!payload.passphrase.trim()||payload.passphrase!==payload.repeat){
       $('notice').textContent='Enter matching passphrases of at least 12 characters.';
       window.scrollTo(0,0);return;
     }
     $('firstPass').value='';$('repeatPass').value='';
   }
 }
 if(action==='unlock'){payload.passphrase=$('auth').value;$('auth').value=''}
 if(['test','apply','profile'].includes(action)){
   if(!Object.keys(fields).every(k=>valid(k,edit[k]))){$('notice').textContent='Correct invalid values before continuing.';return}
   payload.config=configValues();
 }
 if(action==='retention'){payload.hours=Number($('labHours').value);payload.confirm=true}
 if(action==='profile')payload.label=$('label').value.trim();
 if(action==='apply'){payload.ticket=ticket;payload.confirm=true}
 if(action!=='profile')ticket='';
 working=true;
 const status=$('notice');
 status.textContent=action==='apply'?'Waiting for the collector to confirm the change…':'Checking request…';
 window.scrollTo(0,0);
 document.querySelectorAll('nav button,main button,main select,main input').forEach(el=>el.disabled=true);
 try{
   const r=await api(payload);
   if(r.problem){if(r.problem.startsWith('Unlock'))session='';throw Error(r.problem)}
   if(payload.action==='setup'){
     m.ready=true;m.access=r.mode;
     status.textContent=r.mode==='local'?'Ready to use without sign-in. No collection settings changed.':'Passphrase created. Unlock below to manage settings.';
   }
   if(action==='unlock'){session=r.token;status.textContent='Configuration unlocked for 15 minutes.'}
   if(action==='lock'){session='';status.textContent='Configuration locked.'}
   if(action==='profile'){m.profiles=r.profiles;status.textContent='Saved a new profile on this installation.'}
   if(action==='test'){ticket=r.ticket;setTimeout(()=>{if(ticket===r.ticket){ticket='';if(page===5){render();status.textContent='Connection test expired. Test again before applying.'}}},120000);status.textContent='Historian and OPC UA checks passed · '+r.enabled+' enabled tags. Apply within two minutes.'}
   if(action==='apply'||action==='retention'){
     try{localStorage.removeItem(key)}catch{}
     edit=null;await refresh();
     if(online){fromProfile(base);status.textContent=action==='apply'?'Collector confirmed revision '+r.applied+'. A backup is available.':'Lab retention updated.'}
   }
 }catch(err){status.textContent=err.message}
 finally{working=false;$('refresh').disabled=false;render()}
}
document.addEventListener('change',e=>{
 if(e.target.id!=='loadConfig'||!e.target.value)return;
 const id=e.target.value.slice(2),m=data.management;
 fromProfile(e.target.value.startsWith('p:')?m.profiles[id]:m.history.find(v=>v.version===Number(id)).config);
});
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.dataset.op==='local'){
   $('changes').innerHTML='<h2>Allow configuration without sign-in?</h2><p>Use this only on a trusted machine. Anyone who can access the dashboard can change settings for this installation.</p>';
   $('save').dataset.mode='local';$('save').textContent='Enable local access';$('review').showModal();
 }else if(b.dataset.op)operate(b.dataset.op);
 if(['applySettings','labReview'].includes(b.id)){
  const lab=b.id==='labReview';
  $('changes').innerHTML=lab?'<h2>Change isolated retention to '+esc($('labHours').value)+' hours?</h2><p>Old data can be permanently lost.</p>':'<h2>Apply to the running collector?</h2>'+changes().map(k=>fact(fields[k][1],base[k]+' → '+edit[k])).join('')+'<p>Endpoint changes briefly reconnect acquisition. Polling changes affect comparisons across the change. Existing buffers drain normally.</p>';
  $('save').dataset.mode=lab?'retention':'apply';$('save').textContent=lab?'Apply in lab':'Confirm and apply';$('review').showModal();
 }
});

function render(){
 if(page===6){navigation();programs.open();return}
 navigation();$('page').innerHTML=page===0?overview():page===1?chat():page===5?review():form();
 if(data.management&&!data.management.ready&&page===0){
   $('page').insertAdjacentHTML('afterbegin','<div class="between panel"><div><h2>First-time setup</h2><p>Choose how to manage settings on this computer. No terminal needed.</p></div><button class="primary" data-page="5">Set up access</button></div>');
 }
 if(page===5&&data.management&&!data.management.ready){
   const panel=$('page').querySelector('section.panel');
   if(panel)$('page').querySelector('h1').after(panel);
 }
 for(const el of document.querySelectorAll('[data-field]'))el.setCustomValidity(valid(el.dataset.field,el.value)?'':'Invalid value');
}
let conversation='',chatNotice='';
async function clearChat(){
 if(asking)return;
 const previous=conversation;
 conversation='';question='';answers=[];chatNotice='';
 asking=true;render();
 try{if(previous)await api({action:'forget',conversation:previous})}
 catch(e){chatNotice='Tab cleared. Previous server context could not be cleared immediately.'}
 finally{asking=false;render()}
}
async function ask(){
 if(asking||!question.trim())return;
 const q=question.trim();asking=true;render();
 try{
  const payload={action:'ask',question:q};
  if(conversation)payload.conversation=conversation;
  const {conversation:token,notice,...a}=await api(payload);
  if(notice)answers=[];
  chatNotice=notice||'';
  conversation=token||'';
  answers.unshift({q,...a});if(question.trim()===q)question=''
 }
 catch(e){answers.unshift({q,answer:e.message,state:'error',tools:[]})}
 finally{asking=false;answers=answers.slice(0,10);if(page===1)render()}
}
document.addEventListener('input',e=>{
 const el=e.target,k=el.dataset.field;
 if(k){ticket='';edit[k]=el.value;el.setCustomValidity(valid(k,el.value)?'':'Invalid value');el.classList.toggle('edited',changes().includes(k));navigation();$('impact').innerHTML=impact()}
 if(el.id==='question')question=el.value;
 if(el.id==='find')for(const row of document.querySelectorAll('tbody tr'))row.hidden=!row.cells[0].textContent.toLowerCase().includes(el.value.toLowerCase());
});
document.addEventListener('change',e=>{if(e.target.id==='minutes'){minutes=Number(e.target.value);refresh()}});
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.id==='refresh'){refresh();return}
 if(b.dataset.page){if(!data&&b.dataset.page!=='6'){refresh();return}page=Number(b.dataset.page);render();window.scrollTo(0,0)}
 if(b.dataset.ask){page=1;question=b.dataset.ask;render();$('question').focus()}
 if(b.id==='ask')ask();
 if(b.id==='clearChat')clearChat();
 if(b.id==='prepare'||b.id==='reset'){
 const save=b.id==='prepare';$('changes').innerHTML=save?'<h2>Save '+changes().length+' changes locally?</h2><p>This replaces any saved draft for this installation in this browser. No live settings will change.</p>':'<h2>Discard all changes?</h2><p>This removes the saved draft and any unsaved edits for this installation.</p>';
 $('save').dataset.mode=b.id;$('save').textContent=save?'Save local draft':'Discard draft';$('review').showModal()}
 if(b.id==='cancel')$('review').close();
 if(b.id==='save'){
 if(b.dataset.mode==='import'){$('review').close();programs.confirm();return}
 if(['apply','retention','local'].includes(b.dataset.mode)){$('review').close();operate(b.dataset.mode);return}
 const reset=b.dataset.mode==='reset';$('review').close();
 try{if(reset){localStorage.removeItem(key);for(const k in fields)edit[k]=String(base[k]??'')}
 else localStorage.setItem(key,JSON.stringify(Object.fromEntries(changes().map(k=>[k,edit[k]]))));
 render();$('notice').textContent=reset?'Draft discarded.':'Draft saved in this browser. Live settings are unchanged.'}
 catch{$('notice').textContent='Browser storage is unavailable.'}
 }
});
refresh();
