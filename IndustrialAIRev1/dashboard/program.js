'use strict';
// File bytes remain in the tab until the operator confirms the validated digest.
const programs=(()=>{
 const title='PLC Program Management';
 let report,validation,file,busy='',problem='',message='',timer,serial=0,offset=0;
 let oldId='',newId='',diff=null,comparing=false;
 const id=r=>r.revision_id.slice(0,12);
 const time=v=>v?new Date(v).toLocaleString():'â€”';
 function draw(){
  if(page!==6)return;
  $('page').innerHTML='<div class="between"><div><h1>'+title+'</h1><p>Offline controller exports Â· No download to the PLC</p></div>'+badge('Local L5X')+'</div>'+
   (problem?'<div role="alert" class="note warn">'+esc(problem)+'</div>':'')+
   (message?'<div role="status" class="note">'+esc(message)+'</div>':'')+
   '<div class="grid"><div class="panel"><div class="between"><h2>Import a program</h2>'+badge('Full controller only')+'</div>'+
   '<div id="dropL5x" class="drop"><strong>Drop one .L5X file here</strong><p>TestBed Â· 5069-L330ERM Â· Up to 16 MiB</p>'+
   '<input hidden id="l5xFile" type="file" accept=".l5x"><button class="spaced" id="browseL5x" '+(busy?'disabled':'')+'>Browse files</button></div>'+
   (busy?'<p role="status">'+esc(busy)+'</p><progress></progress>':'')+preview()+'</div>'+
   '<div class="panel" id="buildStage">'+stage()+'</div></div>'+
   '<div class="panel spaced" id="revisions">'+history()+'</div><div class="panel spaced" id="comparison">'+comparison()+'</div>';
 }
 function preview(){
  if(!validation)return '<p>Validation runs automatically. The index changes only after confirmation.</p>';
  const r=validation.meta;
  const duplicate=validation.status==='already-active'?'Already active. No import needed.':validation.status==='archived-not-reactivated'?'Already archived. The current revision stays active.':'';
  return '<div class="between spaced"><h2 class="wrapName">'+esc(file.name)+'</h2>'+badge('Validated')+'</div>'+
   fact('Controller',r.controller)+fact('Processor',r.processor)+fact('Firmware',r.firmware==='.'?'Not supplied':r.firmware)+
   fact('Studio 5000',r.software||'Not supplied')+fact('Export date',r.export_date||'Not supplied')+
   fact('Indexed entries',fmt(validation.entries))+fact('Revision',id(r))+
   (duplicate?'<div class="note">'+duplicate+'</div>':'')+
   '<div class="row spaced"><button data-plc="clear" '+(busy?'disabled':'')+'>Clear file</button>'+
   (duplicate?'':'<button id="confirmL5x" data-plc="review" class="primary" '+(busy?'disabled':'')+'>Review import</button>')+'</div>';
 }
 function stage(){
  const r=report?.revisions[0];
  if(!report)return '<h2>Program status</h2><p>Checking revision historyâ€¦</p>';
  const labels={reading:'Reading revision',analyzing:'Analyzing dependencies',writing:'Saving graph',verifying:'Verifying counts',committed:'Checking committed graph',failed:'Build failed Â· worker will retry',delayed:'No recent progress Â· check graph worker'};
  const phase=report.progress?.stage;
  const wait=r&&Date.now()-new Date(r.activated_at).getTime()>120000?'Waiting for worker Â· longer than expected':'Queued Â· checks every 30 seconds';
  const ready=r?.graph_version!=null;
  const text=ready?'Graph ready':r?(labels[phase]||wait):'No imported revisions';
  const watch=report.watch?.status;
  const warn=watch==='failed'?'Watched file failed validation or import. Check the full export.':watch==='missing'?'No watched file. Browser import is available.':'';
  return '<div class="between"><h2>Active program</h2>'+badge('Graph v'+report.graph_version)+'</div>'+
   (r?fact('Controller',r.controller)+fact('Firmware',r.firmware==='.'?'Unknown':r.firmware)+fact('Revision',id(r))+fact('Imported',time(r.activated_at)):'')+
   '<div class="spaced" role="status">'+badge(text,!ready)+'</div>'+
   (ready?fact('Nodes',fmt(r.node_count))+fact('Edges',fmt(r.edge_count))+fact('Parser warnings',fmt(r.warnings))+'<p>Warnings describe analysis coverage, not PLC alarms.</p>':r?'<progress aria-label="Waiting for a committed graph"></progress>':'')+
   (!report.available?'<div class="note warn">Import service unavailable. Refresh and check the importer.</div>':'')+
   (warn?'<div class="note warn">'+warn+'</div>':'')+
   '<button class="spaced" data-plc="refresh">Refresh status</button>';
 }
 let rows=[];
 function history(){
  const body=rows.map(r=>'<tr><td>'+esc(id(r))+(r.revision_id===report.active?' '+badge('Active'):'')+'</td><td>'+esc(time(r.activated_at))+'</td><td>'+esc(r.controller)+'</td><td>'+esc(r.firmware==='.'?'Unknown':r.firmware)+'</td><td>'+fmt(r.entries)+'</td><td>'+esc(r.graph_version?'v'+r.graph_version:r.revision_id===report.active?'Pending':'Not built')+'</td><td><button data-plc="old" data-id="'+esc(r.revision_id)+'">From</button> <button data-plc="new" data-id="'+esc(r.revision_id)+'">To</button></td></tr>').join('');
  return '<div class="between"><h2>Revision history</h2><small>Newest first</small></div><div class="scroll"><table><thead><tr><th>Revision</th><th>Imported</th><th>Controller</th><th>Firmware</th><th>Entries</th><th>Graph</th><th>Compare</th></tr></thead><tbody>'+body+'</tbody></table></div>'+
   (!rows.length?'<p>No indexed revisions to show.</p>':'')+
   '<div class="row spaced"><button data-plc="prev" '+(offset?'':'disabled')+'>Newer</button><button data-plc="next" '+(next==null?'disabled':'')+'>Older</button></div>';
 }
 function comparison(){
  let out='<h2>Compare revisions</h2><p>Use From and To in the history table. Indexed logic only. Renumbering can appear as edits and source excerpts may be abbreviated.</p>'+
   '<div class="row spaced"><code>From '+esc(oldId.slice(0,12)||'â€”')+' â†’ To '+esc(newId.slice(0,12)||'â€”')+'</code>'+
   '<button data-plc="swap">Swap</button><button class="primary" data-plc="compare" '+(comparing||!oldId||!newId||oldId===newId?'disabled':'')+'>'+(comparing?'Comparingâ€¦':'Compare')+'</button></div>';
  if(!diff)return out;
  out+='<div class="cards">'+['added','removed','modified','unchanged'].map(k=>metric(k.toUpperCase(),fmt(diff.counts[k]),'indexed records')).join('')+'</div>';
  if(diff.ambiguous_locations)out+='<p>'+fmt(diff.ambiguous_locations)+' ambiguous locations counted as additions or removals.</p>';
  out+=diff.changes.map(c=>'<article class="change"><div class="row">'+badge(c.change,c.change==='removed')+'<b>'+esc(c.kind)+'</b><span class="wrapName">'+esc(c.location)+'</span></div>'+
    (c.before!=null?'<pre class="before">âˆ’ '+esc(c.before)+'</pre>':'')+
    (c.after!=null?'<pre class="after">+ '+esc(c.after)+'</pre>':'')+'</article>').join('');
  return out+'<div class="row spaced"><button data-plc="back" '+(diff.offset?'':'disabled')+'>Previous changes</button><button data-plc="more" '+(diff.next_offset==null?'disabled':'')+'>More changes</button></div>';
 }
 let next=null;
 async function refresh(target=offset,quiet=false){
  clearTimeout(timer);
  const request=++serial;
  try{
   const first=await api({action:'programs',offset:0});
   const selected=target?await api({action:'programs',offset:target}):first;
   if(request!==serial)return;
   if(first.problem||selected.problem)throw Error(first.problem||selected.problem);
   const changed=report&&report.active!==first.active;
   report=first;rows=selected.revisions;offset=target;next=selected.next_offset;
   if(!newId||changed){newId=first.active;oldId=first.revisions[1]?.revision_id||'';diff=null}
   if(!quiet||changed||!$('buildStage'))draw();
   else if(page===6){$('buildStage').innerHTML=stage();$('revisions').innerHTML=history()}
  }catch(e){if(request===serial){problem=e.message;report=null;rows=[];next=null;draw()}}
  finally{
   if(request===serial&&page===6)timer=setTimeout(()=>{if(page===6)refresh(offset,true)},report?.revisions[0]?.graph_version?15000:3000);
  }
 }
 function open(){draw();refresh(0)}
 async function upload(files,confirm=false){
  if(busy)return;
  message='';problem='';
  if(!confirm){validation=null;file=null}
  try{
   if(!confirm){
    if(files.length!==1||!/[.]l5x$/i.test(files[0].name))throw Error('Select exactly one .L5X file.');
    if(!files[0].size||files[0].size>16777216)throw Error('Select a nonempty export up to 16 MiB.');
    file=files[0];
   }
   const headers={'Content-Type':'application/octet-stream','X-IndustrialAI':'1','X-Session':session};
   if(confirm){headers['X-Validation']=validation.ticket;headers['X-Confirm']='import'}
   busy=confirm?'Importing the validated revisionâ€¦':'Checking controller, export structure and graph compatibilityâ€¦';draw();
   const res=await fetch(confirm?'/import':'/validate',{method:'POST',headers,body:file});
   if(!res.ok)throw Error(({403:'Unlock configuration under Review changes first.',413:'Export exceeds the upload limit.',429:'Importer busy. Try again.'})[res.status]||'Import service unavailable. Check revision history before retrying.');
   const result=await res.json();
   if(result.problem)throw Error(result.problem);
   if(!confirm){validation=result;return}
   message=result.status==='imported'?'Imported '+result.revision_id.slice(0,12)+'. Graph status updates automatically.':'Existing revision preserved. No new revision created.';
   validation=null;file=null;await refresh(0);
  }catch(e){problem=e.message;validation=null;file=null}
  finally{busy='';draw()}
 }
 async function compare(start){
  if(comparing)return;
  const old=oldId,newer=newId;
  comparing=true;problem='';draw();
  try{
   const result=await api({action:'compare',old,new:newer,offset:start});
   if(result.problem)throw Error(result.problem);
   if(oldId===old&&newId===newer)diff={...result,offset:start};
  }catch(e){problem=e.message;diff=null;window.scrollTo(0,0)}
  finally{comparing=false;draw()}
 }
 document.addEventListener('change',e=>{if(e.target.id==='l5xFile')upload(e.target.files)});
 for(const name of ['dragover','dragleave','drop'])document.addEventListener(name,e=>{
  if(page!==6)return;
  e.preventDefault();
  const drop=$('dropL5x');if(!drop)return;
  drop.classList.toggle('dragging',name==='dragover'&&drop.contains(e.target));
  if(name==='drop'&&drop.contains(e.target))upload(e.dataTransfer.files);
 });
 document.addEventListener('click',e=>{
  if(page!==6)return;
  const b=e.target.closest('button');if(!b)return;
  if(b.id==='browseL5x')$('l5xFile').click();
  switch(b.dataset.plc){
    case 'clear': validation=null;file=null;problem='';draw();break;
    case 'review':
      $('changes').innerHTML='<h2>Import this offline revision?</h2>'+fact('Controller',validation.meta.controller)+fact('Revision',id(validation.meta))+fact('Current revision',validation.base.slice(0,12)||'None')+'<p>The new index becomes active. Previous revisions stay available. This does not overwrite the watched file or change the PLC.</p>';
      $('save').dataset.mode='import';$('save').textContent='Confirm import';$('review').showModal();break;
    case 'refresh':problem='';refresh();break;
    case 'next':refresh(next);break;
    case 'prev':refresh(Math.max(0,offset-10));break;
    case 'old':oldId=b.dataset.id;diff=null;draw();break;
    case 'new':newId=b.dataset.id;diff=null;draw();break;
    case 'swap':[oldId,newId]=[newId,oldId];diff=null;draw();break;
    case 'compare':compare(0);break;
    case 'more':compare(diff.next_offset);break;
    case 'back':compare(Math.max(0,diff.offset-8));break;
  }
 });
 return {open,confirm:()=>upload(null,true)};
})();
