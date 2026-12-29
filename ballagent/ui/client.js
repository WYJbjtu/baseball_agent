'use strict';
const node = id => document.getElementById(id);
let thread = null, controller = null;
const modelUnavailable = node('send').disabled;
let productUnavailable=false;
// A small, inert Markdown subset. Links and images come only from native handles.
function inline(el, text) {
  if(!/[*`]/.test(text)) {el.textContent=text;return;}
  for(const part of text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*|\*[^*\n]+\*)/g)) {
    const marker=part.startsWith('**')?'**':part[0];
    const tag=marker==='**'?'strong':marker==='*'?'em':marker==='`'?'code':null;
    if(tag && part.endsWith(marker) && part.length>2*marker.length){
      const span=document.createElement(tag);span.textContent=part.slice(marker.length,-marker.length);el.append(span);
    } else if(part) el.append(part);
  }
}
function richAnswer(text) {
  const body=document.createElement('div');body.className='analysis';
  const lines=text.split('\n');
  const cells=line=>line.trim().replace(/^\||\|$/g,'').split('|').map(x=>x.trim());
  const tableAt=i=>lines[i]?.includes('|') && lines[i+1]?.includes('|') && cells(lines[i+1]).every(x=>/^:?-{2,}:?$/.test(x));
  for(let i=0;i<lines.length;){
    if(!lines[i].trim()){i++;continue;}
    if(tableAt(i)){
      const box=document.createElement('div'),table=document.createElement('table');box.className='comparison';
      const row=(line,tag)=>{const tr=document.createElement('tr');for(const value of cells(line)){
        const td=document.createElement(tag);inline(td,value);tr.append(td);
      }table.append(tr);};
      row(lines[i],'th');i+=2;
      while(lines[i]?.includes('|'))row(lines[i++],'td');
      box.append(table);body.append(box);continue;
    }
    if(/^[-*] /.test(lines[i])){
      const list=document.createElement('ul');
      while(/^[-*] /.test(lines[i])){const item=document.createElement('li');inline(item,lines[i++].slice(2));list.append(item);}
      body.append(list);continue;
    }
    const heading=/^#{1,5} /.test(lines[i]);const block=document.createElement(heading?'h3':'p');
    let value=lines[i++].replace(/^#{1,5} /,'');
    while(!heading && lines[i]?.trim() && !tableAt(i) && !/^(?:#{1,5}|[-*]) /.test(lines[i]))value+='\n'+lines[i++];
    inline(block,value);body.append(block);
  }
  return body;
}
// The portable answer always carries full notices. Only move an exact
// server-attached block to the shared, expanded credit area. A stale desk
// or a future unknown source keeps the full text in the article.
function creditText(key){
  const item=node('credit-'+key);
  if(key==='retrosheet')return item?.textContent;
  if(key==='register' && item){
    const copy=item.cloneNode(true);
    for(const link of copy.querySelectorAll('a'))link.append(' '+link.href);
    return copy.textContent;
  }
}
function attachCredits(card,main,credits){
  const names={retrosheet:'Retrosheet',register:'Chadwick'};
  if(!credits || !node('data-credits'))return main;
  const keys=Object.keys(credits), suffix='\n\n'+Object.values(credits).join('\n');
  if(!keys.length || !main.endsWith(suffix) ||
     !keys.every(k=>Object.hasOwn(names,k) && creditText(k)===credits[k]))return main;
  card.dataCredits=credits;
  for(const key of keys)node('credit-'+key).hidden=false;
  node('data-credits').hidden=false;
  const link=document.createElement('a');link.className='credit-link';link.href='#data-credits';
  link.textContent='Data credits · '+keys.map(k=>names[k]).join(' · ');
  card.creditLink=link;
  return main.slice(0,-suffix.length);
}
// A selected answer can leave the desk without the footer. Copy credited
// selections as portable text, without embedding photographs or blob URLs.
document.addEventListener?.('copy',event=>{
  const selection=window.getSelection();
  if(!event.clipboardData || !selection || selection.isCollapsed ||
     event.target.closest?.('input,textarea,[contenteditable]'))return;
  const notices=new Set();
  let selected=selection.toString();
  const register=node('credit-register');
  if(!register.hidden && selection.containsNode(register,true) && selected.includes(register.textContent)){
    selected=selected.replace(register.textContent,creditText('register'));
  }
  for(const card of node('thread').querySelectorAll('.reply')){
    if(!card.dataCredits || !selection.containsNode(card,true))continue;
    for(const notice of Object.values(card.dataCredits))if(!selected.includes(notice))notices.add(notice);
  }
  const photo=[...node('thread').querySelectorAll('.portrait img')].some(img=>selection.containsNode(img,true));
  if(!notices.size && selected===selection.toString() && !photo)return;
  event.clipboardData.setData('text/plain',[selected,...notices].join('\n\n'));
  event.preventDefault();
});
function entry(label, text, credits, target=null) {
  const card = document.createElement('article');
  const heading = document.createElement('h2'); heading.textContent = label;
  card.className=label==='You'?'question':'reply';
  card.dir='auto';
  const split=label==='You' ? -1 : text.indexOf('\n\nEvidence:\n');
  const main=attachCredits(card,split<0 ? text : text.slice(0,split),credits);
  const formatted=split>=0 || (label!=='You' && /\n\n|\*\*|^(?:#{1,5}|[-*]) |\n\|/m.test(main));
  const body=formatted?richAnswer(main):document.createElement('p');
  if(!formatted)body.textContent=main;
  card.answerBody=body; card.append(heading, body);
  if(card.creditLink)card.append(card.creditLink);
  if(split>=0){const appendix=document.createElement('details'), title=document.createElement('summary'), facts=document.createElement('p');
    appendix.className='evidence';
    title.textContent='Evidence and citations'; facts.textContent=text.slice(split+12); appendix.append(title,facts); card.append(appendix);}
  (target || node('thread')).append(card);
  if(!target)globalThis.deskUI?.track(card,label,text);
  return card;
}
function evidence(card, rows) {
  if (!Array.isArray(rows) || !rows.length) return;
  const details = document.createElement('details'); const label = document.createElement('summary');
  label.textContent='Observations from this request and exact scopes'; details.append(label);
  const table=document.createElement('table');
  function row(cells,tag) { const tr=document.createElement('tr'); for(const value of cells) {const td=document.createElement(tag);td.textContent=value;tr.append(td);} table.append(tr); }
  row(['Scope','Value','Records','Source'], 'th');
  for (const r of rows) {
    const scope=Object.entries(r.scope).filter(([,v])=>v!=null).map(([k,v])=>k+': '+v).join(' · ');
    const rank=r.ranking ? `Rank ${r.ranking.position} of ${r.ranking.eligible}; ${r.ranking.direction} first; minimum ${r.ranking.minimum}. ` : '';
    row([rank+scope,r.value,r.samples,r.source+' · MLBAM '+r.player_id],'td');
    if(r.breakdown?.length){
      const keys=Object.keys(r.breakdown[0]);row(keys.map(k=>k==='usage_pct'?'% of scoped rows':Array.isArray(r.breakdown[0][k])?k+' (measured n)':k),'th');
      for(const cell of r.breakdown)row(keys.map(k=>Array.isArray(cell[k])?`${cell[k][0] ?? '—'} (${cell[k][1]})`:cell[k] ?? 'unclassified'),'td');
    }
  }
  details.append(table); card.append(details);
}
function sources(card, links) {
  const group=document.createElement('section');group.className='sources';
  for (const c of links || []) {
    if (!c.url.startsWith('https://')) continue;
    const line=document.createElement('small'), a=document.createElement('a');
    a.href=c.url; a.target='_blank'; a.rel='noopener noreferrer'; a.textContent=c.title+' ↗';
    line.append(c.local_record?'Local record · linked source: ':c.provider?`${c.provider} · original not opened: `:'Original source: ',a);group.append(line);
  }
  if(group.children.length)card.answerBody.after(group);
}
// Observations are the server's published projection, not values parsed from Markdown.
function present(card,data){
  sources(card,data.citations);
  evidence(card,data.observations);
  if(data.activity?.visuals)visualInspector(card,data.activity.visuals,data.disposition);
  let placing;
  const unavailable=()=>card.onVisual?.('plan',0,'renderer unavailable');
  if(data.presentation?.items?.length || !data.presentation && data.observations?.length){
    if(!globalThis.Scorebook)unavailable();
    else placing=(data.presentation?Scorebook.place(card,data):Scorebook.attach(card,data.observations)).catch(unavailable);
  }
  analysisTables(card,data);
  if(card.checkVisuals)Promise.resolve(placing).then(()=>card.checkVisuals());
  return showActivity(card,data.activity) || card;
}
// Preserve the original PNG and its verified digest for display. A detached
// download using licensed data gets a separate, visibly credited rendering.
async function downloadableFigure(blob,credits){
  if(!credits)return blob;
  const original=await createImageBitmap(blob);
  try{
    const canvas=document.createElement('canvas'), ctx=canvas.getContext('2d');
    canvas.width=Math.max(original.width,640);
    ctx.font='16px sans-serif';
    const lines=[];
    for(const text of Object.values(credits)){
      let line='';
      for(const word of text.split(' ')){
        if(line && ctx.measureText(line+' '+word).width>canvas.width-32){lines.push(line);line='';}
        line+=(line?' ':'')+word;
      }
      lines.push(line);
    }
    canvas.height=original.height+lines.length*23+24;
    ctx.drawImage(original,Math.floor((canvas.width-original.width)/2),0);
    ctx.fillStyle='white';ctx.fillRect(0,original.height,canvas.width,canvas.height-original.height);
    ctx.fillStyle='#142b44';ctx.font='16px sans-serif';
    lines.forEach((line,i)=>ctx.fillText(line,16,original.height+26+i*23));
    return await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(Error('Image export unavailable.'))));
  }finally{original.close();}
}
function analysisTables(card, data) {
  const figures=new Set();
  let destination=card;
  if(data.analysis_tables?.length>1){
    destination=document.createElement('details');
    const title=document.createElement('summary');
    title.textContent='Analysis tables and methods ('+data.analysis_tables.length+')';
    destination.append(title);card.append(destination);
  }
  for (const t of data.analysis_tables || []) {
    const box=document.createElement('details'), label=document.createElement('summary'), view=document.createElement('pre'), more=document.createElement('button');
    label.textContent=`${t.citation?'['+t.citation+'] ':''}${t.total_rows} ${t.total_rows===1?'row':'rows'} from ${t.source}`; more.textContent='Inspect method and next rows';
    let offset=0;
    const get=async extra=>{const params=new URLSearchParams({thread:data.thread, request:data.request, ref:t.ref, ...extra});
      const r=await fetch('/api/artifact?'+params,{credentials:'same-origin',redirect:'error',headers:{'X-Baseball-Desk':'1'}});
      if(!r.ok)throw Error('Artifact unavailable or expired in this conversation.'); return r;};
    more.addEventListener('click',async()=>{try{const v=await (await get({offset:String(offset)})).json();
      const context={ref:t.ref,source:v.source,years:v.years,inputs:v.inputs,version:v.version,digest:v.digest,figure:v.figure};
      const page=`Rows ${offset+1}–${offset+v.rows.length} of ${v.total_rows}`;
      view.textContent=[JSON.stringify(context),v.code,...(v.executed && v.executed!==v.code?['Executed:',v.executed]:[]),page,JSON.stringify(v.columns),...v.rows.map(r=>JSON.stringify(r))].join('\n');
      offset+=v.rows.length;more.disabled=offset>=v.total_rows;
    }catch(e){view.textContent=e.message;}});
    box.append(label,more,view);
    const identity=t.figure?.sha256 || t.ref;
    if(t.figure && !figures.has(identity)){
      figures.add(identity);
      card.pendingFigures=figures.size;
      const img=document.createElement('img'); img.alt=`Generated analytical figure · ${t.ref}`;
      const body=card.answerBody;
      const near=Array.from(body.children).find(el=>Array.from(el.textContent.matchAll(/\[([\d, ]+)\]/g)).some(m=>m[1].split(',').map(Number).includes(t.citation)));
      if(near)near.after(img);else if(body.className==='analysis')body.append(img);else body.after(img);
      get({format:'png'}).then(r=>r.blob()).then(blob=>{
        const url=URL.createObjectURL(blob);
        img.onload=()=>{URL.revokeObjectURL(url);card.onVisual?.('python',1,null,null,identity);};
        img.onerror=()=>{URL.revokeObjectURL(url);card.onVisual?.('python',0,'PNG decode failed');};img.src=url;
      }).catch(()=>{img.alt='Figure unavailable in this conversation.';card.onVisual?.('python',0,'PNG unavailable or expired');});
      const download=document.createElement('button'); download.textContent='Download PNG';download.addEventListener('click',async()=>{try{
      const blob=await downloadableFigure(await (await get({format:'png'})).blob(),t.data_credits);
      const url=URL.createObjectURL(blob), a=document.createElement('a');a.href=url;a.download=t.ref+(t.data_credits?'-credited':'')+'.png';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){view.textContent=e.message;}});box.append(download);}destination.append(box);
  }
}
// A local per-turn projection, not a server log or a second history API.
// Even discovery titles and URL strings are untrusted; never make them links.
function researchInspector(record,credits) {
  const box=document.createElement('details'),label=document.createElement('summary');
  box.className='research';label.textContent=`Research inspector · ${record.searches.length} search proposals · ${record.reads.length} read selections`;
  const button=document.createElement('button');button.type='button';button.textContent='Export research JSON';
  button.addEventListener('click',()=>{
    const output=credits?{...record,data_credits:credits}:record;
    const blob=new Blob([JSON.stringify(output)],{type:'application/json'});
    const a=document.createElement('a'),url=URL.createObjectURL(blob);
    a.href=url;a.download='baseball-research.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  box.append(label,button);
  function line(parent,text){const p=document.createElement('p');p.textContent=text;parent.append(p);}
  line(box,'Discovery leads are not evidence. Dates are index metadata. Export includes public search terms and titles; review before sharing. Unsafe URLs and unlicensed text are withheld.');
  if(record.counts)line(box,`Fetch: ${record.counts.fetch_selections} selected · ${record.counts.fetch_requests} sent · ${record.counts.fetch_bodies} bodies returned. Independent publisher reads: ${record.counts.publisher_retrievals}. Native calls: ${record.counts.native_calls}.`);
  if(record.clock)line(box,`Request clock: ${record.clock}`);
  for(const [key,p] of Object.entries(record.periods || {}))line(box,`${key}: ${p.period} · ${p.from} through ${p.through}`);
  if(record.focus)line(box,`Opening: ${record.focus.action} · prior topic: ${record.focus.reuse?'used':'not used'} · unresolved goals: ${record.focus.resumed?'resumed':'not resumed'}${record.focus.verify_prior?' · verify online':''}`);
  for(const plan of record.plans || [])line(box,`Plan${plan.model?' ('+plan.model+')':''}: ${[plan.research?'research':'',plan.analysis?'analysis':'',plan.research_first?'research first':'',plan.dependent?'external prerequisite':'',plan.strategy].filter(Boolean).join(' · ') || 'no external assignment'}`);
  for(const guide of record.guide || [])line(box,`Discovery suggestions: ${guide.families.join(' · ') || 'general source guide'}`);
  for(const s of record.searches){
    const group=document.createElement('details'),head=document.createElement('summary');
    head.textContent=`${s.index || s.channel} · ${s.hits ?? '—'} hits · ${s.eligible ?? '—'} eligible · ${s.request?.query || s.query}`;
    group.append(head);
    if(s.request)line(group,`Parameters: ${JSON.stringify(s.request)}`);
    if(s.native)line(group,`Native model search · ${s.native.searches} queries · ${s.native.annotations} annotations · ${s.native.citations_matching_source_url ?? '—'} match source URLs · no plaintext pages · model token billing`);
    if(s.attempts && !s.native)line(group,s.attempts.length?`HTTP attempts: ${s.attempts.map(a=>a.stage).join(', ')}`:'No HTTP send recorded');
    if(s.http)line(group,s.http.map(h=>`${h.provider} · ${h.stage} HTTP ${h.status}`).join(' / '));
    if(s.reason)line(group,s.reason);
    if(s.hits>s.candidates.length)line(group,`${s.candidates.length} of ${s.hits} candidate rows available in this receipt.`);
    for(const h of s.candidates){
      const info=[h.host,h.published,h.rerank_score!=null?`score ${h.rerank_score}`:null,h.authority!=null?`authority ${h.authority}`:null].filter(Boolean);
      const state=h.eligible?`eligible · document ${h.document} · ${h.access || 'link'}${h.unused?' · '+h.unused:''}`:`excluded · ${h.exclusion}`;
      if(h.supplied_characters)info.push(`Provider chars: summary ${h.supplied_characters.summary ?? '—'}, page ${h.supplied_characters.content ?? '—'}`);
      if(h.fetch_eligible!=null)info.push(h.fetch_offered?'Fetch offered':h.fetch_eligible?'Fetch eligible, not offered':'no Fetch grant or not needed');
      if(h.title_variants)info.push('Different titles for one URL — check text');
      if(h.origin)info.push(`Document from search ${h.origin[0]+1} rank ${h.origin[1]}`);
      const location=h.url || (h.display_path_only?`${h.display_path_only} (path only)`:'URL withheld');
      line(group,`#${h.rank ?? '—'} ${h.title || 'No retained title'}\n${location}\n${info.join(' · ')}${h.description?'\n'+h.description:''}\n${state} · ${h.metadata_shown?'metadata shown':'metadata not shown'} · ${h.offered?'offered':'not offered'} · ${h.selected?'selected':'not selected'}`);
    }
    box.append(group);
  }
  for(const d of record.documents || [])line(box,`#${d.document} ${d.representation} · ${d.returned_chars ?? '—'} chars returned · ${d.retained_bytes ?? '—'} bytes retained · ${d.blocks_shown.length}/${d.blocks ?? '—'} blocks shown · completeness: ${d.completeness ?? 'unknown'}${d.matches_abstract?' · matches abstract':''}`);
  for(const d of record.decisions)line(box,`${d.model} · ${d.action || d.invalid_shape?.join(', ') || 'no valid decision'}${d.document!=null?' #'+d.document:''}${d.literal_lookup?' · local phrase lookup':''}${d.matched_block!=null?' · match at '+d.matched_block:''}${d.compared?.length?' · compared '+d.compared.join(', '):''} · offered [${d.documents.join(', ')}]${d.fetch_ids?.length?' · Fetch IDs ['+d.fetch_ids.join(', ')+']':''}${d.window!=null?' · window #'+d.window+' '+(d.representation || '')+' ('+(d.window_chars ?? 0)+' chars)':''}${d.kept?.length?' · kept '+d.kept.map(i=>'p'+i).join(', '):''}`);
  for(const r of record.reads)line(box,`#${r.document} ${r.route} · ${r.url || 'URL withheld'}\n`+
    (r.rows!=null?`${r.season} · ${r.rows} structured rows · ZIP SHA256 ${r.zip_sha256}\n`:'')+
    (r.attempts?`HTTP attempts: ${r.attempts.map(a=>a.stage).join(', ') || 'none'}\n`:'')+
    [...(r.http || []).map(h=>`${h.stage} HTTP ${h.status}`),r.tool?.disposition,r.outcome,r.title_changed?'title differs from search':null,r.returned_bytes!=null?`${r.returned_bytes} bytes returned`:null,r.paragraphs!=null?`${r.paragraphs} paragraphs`:null,r.reason].filter(Boolean).join(' · '));
  if(record.composer_sources?.length)line(box,`Source citations sent to Composer: [${record.composer_sources.join(', ')}]${record.composition?' · composition '+record.composition:''}`);
  for(const p of record.evidence)line(box,`${p.ref} · ${p.representation} · document ${p.document ?? '—'} paragraph ${p.paragraph}${p.block_in_abstract==null?'':p.block_in_abstract?' · also in abstract':' · full block not in abstract'} · ${p.citation?'admitted ['+p.citation+']'+(p.inline?' cited in answer':''):p.disputed?'disputed':p.reviewed?(p.reason || 'not admitted'):'not reviewed'}`);
  for(const s of record.skipped)line(box,`Skipped: ${s.reason}${s.query?' · '+s.query:''}`);
  for(const req of record.requirements || [])line(box,`${req.id}${req.prior?' (prior)':''}: ${req.status}${req.refs?.length?' · '+req.refs.join(', '):''}`);
  for(const s of record.stops)line(box,`Research stop: ${s.reason} · ${s.new_passages} new passages`);
  if(record.terminal)line(box,`Turn: ${record.terminal.status} · ${record.terminal.reason}`);
  return box;
}
// Browser delivery is local and asynchronous. Never send DOM, answer or asset data back.
function visualInspector(card,receipt,disposition){
  const counts=values=>Object.entries(values).map(([k,n])=>n===1?k:`${k} × ${n}`).join(', ') || 'none';
  const box=document.createElement('details'),title=document.createElement('summary');
  title.textContent='Visual delivery';box.className='visual-receipt';box.append(title);card.visualReceipt=box;
  function line(key,value){
    const row=document.createElement('small');row.textContent=key+': '+(value || 'none');box.append(row);return row;
  }
  line('Requested',counts(receipt.requested));
  if(receipt.acquired.length)line('Acquired',receipt.acquired.join(' · '));
  if(receipt.judge.length || receipt.composer.length){
    line('Table handles',`Judge ${receipt.judge.join(', ') || '—'} · admitted ${receipt.admitted.join(', ') || '—'} · Composer ${receipt.composer.join(', ') || '—'}`);
  }
  line(receipt.catalog?'Available':'Available (catalog not sent)',receipt.available.join(' · '));
  if(receipt.selector_options?.length)line('Checked options sent to editor',receipt.selector_options.join(' · '));
  line('Composer',receipt.selected.join(' · '));line('Compiled',receipt.compiled.join(', '));
  if(receipt.normalized)line('Normalized selections',String(receipt.normalized));
  if(receipt.rejected.length)line('Rejected',receipt.rejected.join(' · '));
  if(receipt.repair_attempted)line('Repaired selections',`${receipt.repaired} of ${receipt.repair_attempted}`);
  line('Terminal',counts(receipt.delivered));
  const rendered=new Map(),issues=new Map(),browser=line('Browser','pending'),failure=document.createElement('small');
  box.append(failure);
  const notice=document.createElement('small');notice.hidden=true;card.answerBody.after(notice);
  function incomplete(reason){
    card.visualFailure=true;notice.hidden=false;notice.textContent=`Partial visual delivery · ${reason}.`;
    if(card.disposition && ['supported','explained','measured'].includes(disposition))card.disposition.textContent='partial · visual delivery incomplete';
  }
  const gaps=[];
  for(const [label,items] of [
    ['Scope or statistic unconfirmed',receipt.unconfirmed_scope],
    ['Figure type unconfirmed',receipt.unconfirmed_plot],
    ['No additional item delivered',receipt.absent],
  ]){
    if(items && Object.keys(items).length){
      line(label,counts(items));
      gaps.push(label+' · '+counts(items));
    }
  }
  if(gaps.length)incomplete(gaps.join('. '));
  else if(Object.keys(receipt.missing).length)incomplete('Request unconfirmed · '+counts(receipt.missing));
  // Settle against actual, distinct records. A failed optional sibling (or
  // a missing portrait) need not invalidate a complete comparison.
  const seen=new Set(),placedItems=new Set(),plots=new Map();let placed=false;
  card.checkVisuals=()=>{
    placed=true;
    if(card.pendingFigures)return;
    browser.textContent='Browser: '+counts(Object.fromEntries(rendered));
    if(card.visualFailure)return;
    if(receipt.matched_items?.some(i=>!placedItems.has(i))){
      incomplete('could not display a requested comparison member · see Visual delivery');return;
    }
    for(const [kind,n] of Object.entries(receipt.requested)){
      const got=receipt.accepts[kind].reduce((sum,k)=>sum+(rendered.get(k)||0),plots.get(kind)||0);
      if(got<n){incomplete(`could not display ${kind} · see Visual delivery`);break;}
    }
  };
  card.onVisual=(kind,n,reason,refs,index)=>{
    if(n && Number.isInteger(index))placedItems.add(index);
    if(refs)n=refs.filter(ref=>{const k=kind+':'+ref;if(seen.has(k))return false;seen.add(k);return true;}).length;
    if(n)rendered.set(kind,(rendered.get(kind)||0)+n);
    if(reason){
      const key=kind+': '+reason;issues.set(key,(issues.get(key)||0)+1);
      failure.textContent=counts(Object.fromEntries(issues));
    }
    if(kind==='python'){
      card.pendingFigures--;
      const plot=receipt.matched_figures?.[index];
      if(n && plot)plots.set(plot,(plots.get(plot)||0)+1);
    }
    if(placed)card.checkVisuals();
  };
}
function modelFailure(step) {
  const provider={deepseek:'DeepSeek',openai:'OpenAI'}[step.provider];
  const reason={provider:'Provider error',connection:'Connection failure',timeout:'Timeout',transport:'Transport failure'}[step.kind];
  const parts=['Model request failed',provider,step.role,step.model,reason];
  if(Number.isInteger(step.http_status))parts.push('HTTP '+step.http_status);
  else if(step.kind==='http')parts.push('HTTP error');
  if(step.kind==='http' || step.kind==='provider'){
    parts.push('provider code '+(step.provider_code || 'unavailable'));
    if(step.provider_type)parts.push('provider type '+step.provider_type);
  }
  parts.push(`at ${step.ms} ms`);
  return parts.filter(Boolean).join(' · ');
}
function showActivity(card, activity) {
  if (!activity) return;
  const line=document.createElement('small');
  const calls=Object.entries(activity.completed_model_calls).map(([role,n])=>`${role} × ${n}`).join(', ');
  const tables=activity.analytical_results || [];
  line.textContent=`Execution: ${calls || 'no model calls completed'}`;
  if(activity.observed_rows) line.textContent+=` · ${activity.observed_rows} scoped result(s)`;
  if(tables.length) line.textContent+=` · ${tables.length} analytical table(s) computed (${tables.reduce((n,t)=>n+t.rows,0)} result rows) · ${activity.tables_delivered} inspectable · ${activity.figures_generated} figure(s) generated`;
  line.textContent+=` · ${activity.acquired_passages} passage(s) · ${activity.assessments} assessment(s)`;
  if(activity.provider_excerpts) line.textContent+=` · ${activity.provider_excerpts} provider excerpt(s)`;
  if(activity.research_rounds) line.textContent+=` · ${activity.research_rounds} research round(s)`;
  if(activity.searches) line.textContent+=` · ${activity.searches} live search(es), ${activity.index_hits} index hits (${activity.eligible_hits} eligible), ${activity.provider_selected} provider Fetch selection(s), ${activity.originals_selected} original(s) selected`;
  const m=activity.metrics;
  if(m){
    line.textContent+=` · ${(m.latency_ms/1000).toFixed(1)} s · ${m.replans} replan(s) · ${m.sql_executions} SQL / ${m.python_executions} Python execution(s) · ${m.generation_recoveries} generation recovery attempt(s)`;
    line.textContent+=` · Model est. $${(m.estimated_model_nano_usd/1e9).toFixed(5)}${m.unpriced_sends?' + '+m.unpriced_sends+' unpriced send(s)':''} (web tools separate)`;
  }
  const box=document.createElement('details'),label=document.createElement('summary');
  label.textContent='Execution and resources';box.append(label,line);
  const trace=[];
  for(const step of activity.trace || []){
    if(step.event!=='model_failure'){trace.push(step);continue;}
    // Keep errors out of the generic key/value dump. Only display the safe fields above.
    const failure=document.createElement('small');failure.textContent=modelFailure(step);box.append(failure);
  }
  if(m?.artifacts){
    const refs=document.createElement('details'), head=document.createElement('summary'), log=document.createElement('pre');
    head.textContent='Evidence references';log.textContent=JSON.stringify(m.artifacts,null,2);
    refs.append(head,log);box.append(refs);
  }
  if(card.visualReceipt)box.append(card.visualReceipt);
  if(activity.research_inspector)box.append(researchInspector(activity.research_inspector,card.dataCredits));
  for(const item of activity.source_http || []){
    const http=document.createElement('small');http.textContent=`${item.host} · ${item.stage} · HTTP ${item.status}`;box.append(http);
  }
  if(trace.length){const log=document.createElement('pre');
    log.textContent=trace.map(step=>`${step.ms} ms · ${step.event} · `+Object.entries(step).filter(([k])=>k!=='ms' && k!=='event').map(([k,v])=>`${k}: ${v}`).join(' · ')).join('\n');box.append(log);}
  card.append(box);return box;
}
function roleSummary(roles){
  return Object.entries(roles).map(([role,opt])=>role+' · '+opt.model+' ('+
    (opt.adaptive?'adaptive, ':'')+(opt.effort || opt.thinking)+')').join(' · ');
}
function accounting(a) {
  if (!a?.today_utc) return; // Cloud demo: only this turn's usage is shared.
  const last=a.last_send, state=!last ? 'No product send yet; connectivity untested' :
    (last.state==='settled' ? 'Last provider response verified' : 'Last send: '+last.state)+' ('+last.utc+' UTC)';
  const pause=a.model_pause_until ? `Model cooldown until ${new Date(a.model_pause_until*1000).toISOString()}; refresh status then. ` : 'Access paused; operator/provider review required. ';
  node('connection').textContent=(node('status')?.dataset?.processor || 'Model')+' · '+(a.provider_pause?pause:'')+state;
  const u=a.today_utc, l=a.limits;
  productUnavailable=!globalThis.deskUI?.choices && a.provider_pause;
  if(a.interactive){
    globalThis.deskUI?.updateLimits?.(a);
    productUnavailable=false;
    const money=n=>n==null?'no cap':'$'+(n/1e9).toFixed(4);
    node('connection').textContent=state+' · Interactive estimates in USD. '+Object.entries(a.interactive).map(([p,b])=>
      (p==='deepseek'?'DeepSeek':'OpenAI')+((a[p+'_paused'] ?? (p==='deepseek' && a.provider_pause))?' (paused)':'')+
      ' · '+money(b.estimated_nano)+' priced · '+money(b.held_nano)+' held including earlier reservations · limit '+money(b.limit_nano)+
      (b.remaining_nano==null?'':' · available '+money(Math.max(0,b.remaining_nano)))+
      (b.legacy_unpriced?' · includes '+b.legacy_unpriced+' unpriced earlier sends at conservative rates':'')+
      (b.account_remaining_nano==null?'':' · cumulative account limit also applies')
    ).join('. ')+'. Configure locally with ./start-local --setup. Account credit is unknown.';
  }
  node('send').disabled=modelUnavailable || productUnavailable || !!controller;
  const bounds=a.model_bounds_today;
  const pending=u.unsettled && bounds ? ` Includes full bounds for ${bounds.reserved} pending and ${bounds.closed_unknown} closed with unknown usage.` : '';
  const tools=Object.entries(a.research_today || {}).map(([op,v])=>`DeepSeek ${op}: ${v.attempts} attempts, ${v.estimated_micro_usd==null?'no known cost':'est. $'+(v.estimated_micro_usd/1e6).toFixed(5)}${v.unknown?' + '+v.unknown+' unknown':''}.`).join(' ');
  node('resources').textContent=`Today (UTC): ${u.sends} sends · ${u.input_tokens} input / ${u.output_tokens} output tokens.${pending} ${tools} Per turn: up to ${l.research_rounds} research rounds and ${l.replan_rounds} replans.`;
}
async function checkStatus() {
  try {
    const r=await fetch('/api/status',{headers:{'X-Baseball-Desk':'1'},credentials:'same-origin',redirect:'error',signal:AbortSignal.timeout(5000)});
    const s=await r.json(); if(!r.ok) throw Error(s.error || 'Status unavailable');
    accounting(s.accounting);
    const c=s.capabilities, kb=c.shared_knowledge, w=c.web;
    const indexHost={exa:'mcp.exa.ai',mwmbl:'api.mwmbl.org',brave:'api.search.brave.com',deepseek:'api.deepseek.com'}[w?.index], http=w?.last_http?.[indexHost]?.last_http_status;
    node('capabilities').textContent=`Archive: ${c.archive.listed_partition_years?.join(', ') || c.archive.state}. PostgreSQL: ${c.postgres.state}${Array.isArray(c.postgres.date_coverage)?' (observed '+c.postgres.date_coverage.join(' to ')+')':''}. Knowledge: ${kb?.processor_records ?? 0} model-eligible of ${kb?.records ?? 0} stored records. Web: ${s.web_routes.join(', ') || 'no available route'}${s.web_routes.includes('web') ? ` (${w.index}, ${w.channels?.originals?'public articles checked per selection':w.publisher_origins.length+' configured HTML origins'}; ${http?'last HTTP '+http:'not verified'})`:''}. Analytics: scoped measurements, generated SQL and artifact analysis. Python: ${c.workbench?.python?.state || 'not checked'}.`;
    if(c.serving?.processing)node('capabilities').textContent+=' Processing · '+c.serving.processing+'. '+c.serving.transfer;
    if(!s.selectable && c.llm?.roles)node('capabilities').textContent+=' Server settings · '+roleSummary(c.llm.roles);
    if(w?.index==='deepseek')node('capabilities').textContent+=` General discovery, separately billed Search/Fetch; ${w.channels?.fetch || (Object.keys(w.channels?.provider_fetch_only || w.channels?.provider_content_only || {}).length+' configured Fetch hosts.')} ${w.channels?.interactive_search || ''}`;
    if(w?.channels?.retrosheet)node('capabilities').textContent+=` Packaged Retrosheet game records: ${w.channels.retrosheet.seasons.join(', ')} (not active rosters).`;
    const data=c.serving;
    if(data?.edition)node('capabilities').textContent+=` ${data.edition}: Statcast ${data.statcast_dates.join(' to ')} (${data.pitch_fields} pitch fields).${data.retrosheet_dates?' Linked Daily Logs edition: '+data.retrosheet_dates.join(' to ')+' (subject to source scope).':''} Observed dates, not complete seasons.`;
    for(const [op,v] of Object.entries(w?.tool_status || {})) {
      const last=[v.utc, v.last_http_status && `HTTP ${v.last_http_status}`, v.code].filter(Boolean).join(' · ');
      node('capabilities').textContent+=` ${op}: ${v.reason || (v.held ? 'allocation unavailable; review server state' : v.kind || 'not verified')}${last?' ('+last+')':''}.`;
    }
    if(w)node('capabilities').textContent+=` Crossref: ${w.crossref}. Wiki: ${w.wiki}.`;
    if(Object.keys(w?.origin_limitations || {}).length)node('capabilities').textContent+=' Source limits: '+Object.entries(w.origin_limitations).map(([h,why])=>`${h}: ${why}`).join('; ')+'.';

  } catch(e) {node('status').textContent='Status: '+e.message;}
}
node('connect').addEventListener('click',checkStatus);
if(document.body?.dataset.page!=='gallery')checkStatus();
else window.addEventListener('desk-open',checkStatus,{once:true});
node('cancel').addEventListener('click',()=>controller?.abort());
let active=null;
node('finish').addEventListener('click', async()=>{
  const turn=active;
  if(!turn || node('finish').disabled)return;
  node('finish').disabled=true;
  try {
    await post('/api/finish',turn);
    if(active===turn)node('status').textContent='Finish requested. Checking completed work and preparing the answer…';
  } catch(error) {
    if(active===turn){node('finish').disabled=false;node('status').textContent='Could not request an early finish: '+error.message;}
  }
});
function progress(update, find=node) {
  const stage=find('stage'), live=find('live');
  if(update.type==='start') {
    active={thread:update.thread,request:update.request};find('finish').disabled=false;
    find('status').textContent='Finish now uses completed work. Cancel stops without an answer.';
    live.hidden=false;
  } else if(update.type==='progress') {
    if(update.finalizing && find===node)node('finish').disabled=true;
    if(stage.textContent===update.message)return;
    if(stage.textContent){
      const trail=find('trail'),step=document.createElement('li');step.textContent=stage.textContent;trail.append(step);
      if(trail.children.length>3)trail.firstChild.remove();
    }
    stage.textContent=update.message;live.hidden=false;
  } else if(update.type==='sample') {
    const samples=find('samples'),sample=document.createElement('details'),label=document.createElement('summary');
    const count=update.rows.length && update.rows.length<update.total?`first ${update.rows.length} of ${update.total}`:update.total;
    label.textContent=`Provisional · ${update.source} ${update.years.join(', ')} · ${count} ${update.total===1?'row':'rows'}${update.figure?' · figure generated':''} · not a conclusion`;
    for(const other of samples.children)other.open=false;
    sample.open=true;sample.append(label);
    for(const row of update.rows){
      const line=document.createElement('p');line.textContent=Object.entries(row).map(([k,v])=>`${k}: ${Number.isInteger(v)?v:Number(v.toPrecision(7))}`).join(' · ');sample.append(line);
    }
    samples.append(sample);if(samples.children.length>3)samples.firstChild.remove();
    live.hidden=false;
  } else if(update.type==='draft') {
    const draft=find('draft'), following=draft.scrollHeight-draft.scrollTop<=draft.clientHeight+24;
    stage.textContent='Writing the answer · draft';draft.textContent=update.text;live.hidden=false;
    if(following)draft.scrollTop=draft.scrollHeight;
    if(find===node)node('finish').disabled=true;
  }
}
async function readTurn(body) {
  const reader=body.getReader(),decoder=new TextDecoder('utf-8',{fatal:true});let pending='';
  try {
    for(;;){
      const {done,value}=await reader.read();if(done)throw Error('The connection ended before the final answer.');
      const lines=(pending+decoder.decode(value,{stream:true})).split('\n');pending=lines.pop();
      for(const line of lines){
        if(!line)continue;
        const update=JSON.parse(line);
        if(update.type==='terminal'){
          if(update.result.error)throw Error(update.result.error);
          if(!active || active.thread!==update.result.thread || active.request!==update.result.request)throw Error('Unexpected turn.');
          return update.result;
        }
        progress(update);
      }
    }
  } catch(e){await reader.cancel().catch(()=>{});throw e;}
  finally {reader.releaseLock();}
}
async function post(path, body) {
  const headers={'Content-Type':'application/json','X-Baseball-Desk':'1'};
  if(path==='/api/ask')headers.Accept='application/x-ndjson';
  const resp=await fetch(path,{method:'POST',credentials:'same-origin',redirect:'error',headers,body:JSON.stringify(body),signal:controller.signal});
  if(resp.ok && resp.headers?.get('content-type')?.startsWith('application/x-ndjson'))return readTurn(resp.body);
  const data=await resp.json();
  if (!resp.ok) { if (path==='/api/ask' && resp.status===404) thread=null; throw new Error(data.error || 'Request failed.'); }
  return data;
}
function busy(on) { controller=on ? new AbortController() : null; node('cancel').disabled=!on;
  for(const k of ['measure','new','connect','question']) node(k).disabled=on;
  node('send').disabled=modelUnavailable || productUnavailable || on;
  globalThis.deskUI?.busy(on); }
function problem(e) { return e.name==='AbortError' ? 'Cancelled. Any send already started remains chargeable.' : 'No answer received: '+e.message; }
node('lookup').addEventListener('submit', async e=>{
  e.preventDefault(); if (node('measure').disabled) return;
  node('exact').close?.();
  busy(true); node('status').textContent='Reading the local archive…';
  try {
    const data=await post('/api/lookup',{player:node('player').value.trim(),year:Number(node('year').value),competition:'regular',role:'pitcher',pitch:node('pitch').value.trim().toUpperCase() || null,metric:node('metric').value});
    const card=entry('Archive measurement',data.answer,data.data_credits);present(card,data);
    node('status').textContent='Exact lookup finished. This does not change conversation memory.';
  } catch (error) { node('status').textContent=problem(error); }
  finally { busy(false); }
});
node('ask').addEventListener('submit', async event => {
  event.preventDefault();
  const question = node('question').value.trim().replace(/[\r\n\t]+/g,' ');
  if (!question || node('send').disabled) return;
  if(globalThis.deskUI && new TextEncoder().encode(question).length>2400){
    node('status').textContent='Shorten the question to 2,400 UTF-8 bytes or fewer.';return;
  }
  const choices=globalThis.deskUI?.choices?.();
  busy(true);node('editor').hidden=true;
  entry('You', question).scrollIntoView?.({block:'nearest'});node('status').textContent = 'Waiting for the research worker…';
  try {
    const data=await post('/api/ask',{question,thread,...choices});
    if (typeof data.answer!=='string' || typeof data.thread!=='string') throw new Error('Unexpected server response.');
    thread=data.thread;
    const card=entry('Baseball Agent',data.answer,data.data_credits);
    const resources=present(card,data);node('question').value='';
    accounting(data.usage);
    if(data.configuration){
      const opt=data.configuration, detail=document.createElement('small');
      detail.textContent=(opt.profile?opt.profile+' · '+opt.effort:'Server settings')+
        ' · '+opt.processing+' processing · '+roleSummary(opt.roles);
      resources.append(detail);
    }
    if(data.usage?.turn) {const u=data.usage.turn; const line=document.createElement('small');line.textContent=`Charged: ${u.sends} sends · ${u.input_tokens} input / ${u.output_tokens} output tokens · ${u.unsettled} unsettled · ${data.usage.tool_calls} acquisition(s) · ${data.stop_reason || 'finished'}`;resources.append(line);
      for(const tool of data.usage.research_tools || []){const info=document.createElement('small');
        info.textContent=`DeepSeek ${tool.operation}: ${tool.state} · ${tool.latency_ms ?? '?'} ms · ${tool.estimated_micro_usd==null?'cost unknown':'estimated $'+(tool.estimated_micro_usd/1e6).toFixed(5)}`;resources.append(info);}}
    node('status').textContent=data.budget_notice || (data.usage?.unavailable?
      'Usage summary unavailable. Check local accounting before continuing.':'') || (data.stop_reason==='finish_now'?'Finished early. ':'')+'Ask a follow-up or start a new conversation.';
    if(data.disposition || data.stop_reason){
      const note=document.createElement('small');card.disposition=note;
      note.textContent=card.visualFailure && ['supported','explained','measured'].includes(data.disposition)?
        'partial · visual delivery incomplete':[data.disposition,data.stop_reason].filter(Boolean).join(' · ');resources.append(note);
    }
  } catch (error) {
    node('status').textContent=problem(error);
  } finally {
    active=null;node('finish').disabled=true;node('live').hidden=true;node('editor').hidden=false;
    node('stage').textContent='';node('draft').textContent='';node('samples').replaceChildren();node('trail').replaceChildren();
    busy(false);node('question').focus({preventScroll:true});
  }
});
node('new').addEventListener('click', () => {
  for(const id of ['data-credits','credit-retrosheet','credit-register'])node(id).hidden=true;
  thread=null; node('thread').replaceChildren(); node('question').value='';globalThis.deskUI?.reset();node('question').focus();
  node('status').textContent='New conversation. Earlier context will not be used.';
});
