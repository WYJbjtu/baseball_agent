// Exercise the shipped event handlers with a tiny DOM; not a browser/network evaluation.
const {test} = require('node:test'); const assert = require('node:assert/strict');
const fs = require('node:fs'); const vm = require('node:vm'); const path = require('node:path');
test('keeps earlier answers, uses the returned thread, renders untrusted text inertly, resets',async()=>{
  class Element {
    children=[]; callbacks={}; textContent=''; value=''; disabled=false;
    addEventListener(k,v){this.callbacks[k]=v} append(...v){this.children.push(...v)}
    replaceChildren(){this.children=[]} focus(){} set innerHTML(_){throw Error('unsafe HTML')}
  }
  const nodes=new Map(); const get=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id)};
  const calls=[]; const untrusted='<b>source text</b>';
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../ballagent/ui/client.js'),'utf8'),{
    document:{getElementById:get,createElement:()=>new Element()},AbortSignal,AbortController,
    fetch:async(url,opts)=>{if(url==='/api/status')return {ok:true,json:async()=>({capabilities:{archive:{},postgres:{}},web_routes:[]})};assert.equal(url,'/api/ask');assert.equal(opts.headers['X-Baseball-Desk'],'1');calls.push(JSON.parse(opts.body));if(calls.length===3)return new Promise((_,reject)=>opts.signal.addEventListener('abort',()=>reject(opts.signal.reason)));
      return {ok:calls.length===1,
      status:calls.length===1?200:503,json:async()=>({answer:untrusted,thread:'opaque',observations:[],error:'worker unavailable'})}}});
  get('question').value='A?';await get('ask').callbacks.submit({preventDefault(){}});
  assert.equal(get('thread').children[1].children[1].textContent,untrusted);assert.equal(calls[0].thread,null);
  get('question').value='Follow up?';await get('ask').callbacks.submit({preventDefault(){}});
  assert.equal(calls[1].thread,'opaque');assert.equal(get('thread').children.length,3);assert.match(get('status').textContent,/No answer received/);
  const pending=get('ask').callbacks.submit({preventDefault(){}});assert.equal(get('cancel').disabled,false);
  get('cancel').callbacks.click();await pending;assert.match(get('status').textContent,/Cancelled/);assert.equal(get('cancel').disabled,true);
  get('new').callbacks.click();assert.equal(get('thread').children.length,0);
});

test('stream frames are incremental, inert and replaced only by a matching terminal response',async()=>{
  class Element {
    children=[]; callbacks={}; textContent=''; value=''; disabled=false;
    addEventListener(k,v){this.callbacks[k]=v;} append(...v){this.children.push(...v);}
    replaceChildren(...v){this.children=v;} focus(){} set innerHTML(_){throw Error('unsafe HTML');}
  }
  const nodes=new Map(),get=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
  const turn={thread:'thread',request:'request'};let stream,finish;
  const body=new ReadableStream({start(c){stream=c;}});
  const ctx=vm.createContext({document:{getElementById:get,createElement:()=>new Element()},AbortSignal,AbortController,TextDecoder,
    fetch:async(url,opts)=>{
      if(url==='/api/status')return {ok:true,json:async()=>({capabilities:{archive:{},postgres:{}},web_routes:[]})};
      if(url==='/api/finish'){finish=JSON.parse(opts.body);return {ok:true,json:async()=>({finishing:true})};}
      assert.equal(opts.headers.Accept,'application/x-ndjson');return {ok:true,headers:new Headers({'content-type':opts.headers.Accept}),body};
    }});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../ballagent/ui/client.js'),'utf8'),ctx);
  get('question').value='Compare';const answer=get('ask').callbacks.submit({preventDefault(){}});
  const send=async packet=>{
    const bytes=new TextEncoder().encode(JSON.stringify(packet)+'\n\n');
    for(const b of bytes)stream.enqueue(Uint8Array.of(b));
    await new Promise(resolve=>setImmediate(resolve));
  };
  await send({type:'start',...turn});await send({type:'progress',message:'查找记录'});
  assert.equal(get('stage').textContent,'查找记录');assert.equal(get('finish').disabled,false);
  await send({type:'sample',source:'postgres',years:[2025],rows:[{n:88}],total:1});
  assert.match(get('samples').children[0].children[0].textContent,/Provisional/);
  await get('finish').callbacks.click();assert.deepEqual(finish,turn);assert.equal(get('finish').disabled,true);
  await send({type:'draft',text:'测量 <script> partial'});
  assert.equal(get('draft').textContent,'测量 <script> partial');assert.equal(get('thread').children.length,1);
  await send({type:'terminal',result:{...turn,answer:'Verified.',stop_reason:'finish_now'}});stream.close();await answer;
  assert.equal(get('live').hidden,true);assert.equal(get('draft').textContent,'');
  assert.equal(get('thread').children[1].children[1].textContent,'Verified.');
  const broken=new ReadableStream({start(c){c.close();}});
  await assert.rejects(ctx.readTurn(broken),/before the final answer/);
});

test('inert analysis, compact comparison and one session image beside its citation', async()=>{
  class Element {
    children=[]; value=''; disabled=false; text='';
    constructor(name){this.name=name;}
    get textContent(){return this.text+this.children.map(c=>c.textContent??c).join('');}
    set textContent(s){this.text=s;}
    set innerHTML(_){throw Error('unsafe HTML');}
    addEventListener(){}
    append(...children){for(const c of children){if(typeof c!=='string')c.parent=this;this.children.push(c);}}
    after(el){this.parent.children.splice(this.parent.children.indexOf(this)+1,0,el);}
  }
  const hits=[]; const root=new Element('thread');
  const ctx=vm.createContext({document:{getElementById:id=>id==='thread'?root:new Element(id),createElement:name=>new Element(name)},
    URLSearchParams,URL:{createObjectURL:()=> 'blob:test'},AbortSignal,AbortController,
    fetch:async(url,opts)=>{
      if(url==='/api/status')return {ok:true,json:async()=>({capabilities:{archive:{},postgres:{}},web_routes:[]})};
      hits.push([url,opts]);return {ok:true,blob:async()=>({})};
    }});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../ballagent/ui/client.js'),'utf8'),ctx);
  const body='**Measured** <img src=x> [1, 2]\n\n| Team | *n* |\n|---|---:|\n| <script> | 4 |\n\n- `method`\n- next\n\nEvidence:\n[2] real row';
  const card=ctx.entry('Analysis',body);
  ctx.analysisTables(card,{thread:'session',request:'turn',analysis_tables:['t2','t3'].map(ref=>({ref,citation:2,figure:{sha256:'same'}}))});
  assert.deepEqual(card.answerBody.children.map(x=>x.name),['p','img','div','ul']);
  assert.match(card.answerBody.textContent,/Measured <img src=x>/);
  assert.equal(card.answerBody.children[2].children[0].name,'table');
  assert.match(card.answerBody.textContent,/<script>/);
  assert.equal(card.children[2].name,'details');assert.match(card.children[2].textContent,/real row/);
  assert.equal(hits.length,1); assert.equal(hits[0][0],'/api/artifact?thread=session&request=turn&ref=t2&format=png');
  assert.equal(hits[0][1].credentials,'same-origin');assert.equal(hits[0][1].redirect,'error');
  const summary=ctx.showActivity(card,{completed_model_calls:{analytics:3},acquired_passages:0,assessments:1,
    searches:1,index_hits:6,eligible_hits:0,provider_selected:0,originals_selected:0,
    metrics:{latency_ms:241234,replans:1,sql_executions:1,python_executions:1,generation_recoveries:1,estimated_model_nano_usd:3500000,unpriced_sends:1}});
  assert.match(summary.textContent,/6 index hits \(0 eligible\).*241.2 s.*1 generation recovery attempt.*\$0.00350 \+ 1 unpriced/);
});

test('Execution and resources separates model failures from source HTTP and hides raw errors',()=>{
  class Element {
    children=[]; textContent='';
    addEventListener(){}
    append(...items){this.children.push(...items);}
    set innerHTML(_){throw Error('unsafe HTML');}
  }
  const ctx=vm.createContext({document:{getElementById:()=>new Element(),createElement:()=>new Element()},
    AbortSignal,AbortController,fetch:async()=>({ok:true,json:async()=>({capabilities:{archive:{},postgres:{}},web_routes:[]})})});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../ballagent/ui/client.js'),'utf8'),ctx);
  const failure={event:'model_failure',ms:40,provider:'deepseek',model:'deepseek-pro',role:'judge',
    message:'private message',body:'private evidence',headers:'private credential',exception:'private URL'};
  const box=ctx.showActivity(new Element(),{completed_model_calls:{},acquired_passages:0,assessments:0,
    source_http:[{host:'source.example',stage:'fetch',status:403}],trace:[
      {event:'model_send',ms:10,role:'judge'},
      {...failure,kind:'http',http_status:400,provider_code:'invalid_request_error',provider_type:'invalid_request'},
      {...failure,kind:'http',http_status:502},
      {...failure,kind:'provider',http_status:200,provider:'openai',model:'gpt-6.2-sol',provider_code:'server_error'},
      {...failure,kind:'connection'},{...failure,kind:'timeout'},{...failure,kind:'transport'}]});
  const lines=box.children.map(el=>el.textContent);
  assert.equal(lines[0],'Execution and resources');
  assert.match(lines[2],/DeepSeek · judge · deepseek-pro · HTTP 400 · provider code invalid_request_error · provider type invalid_request · at 40 ms/);
  assert.match(lines[3],/HTTP 502 · provider code unavailable/);
  assert.match(lines[4],/OpenAI · judge · gpt-6.2-sol · Provider error · HTTP 200 · provider code server_error/);
  assert.match(lines[5],/Connection failure/);
  assert.match(lines[6],/Timeout/);
  assert.match(lines[7],/Transport failure/);
  assert.doesNotMatch(lines.slice(5,8).join(' '),/HTTP|provider code/);
  assert.equal(lines[8],'source.example · fetch · HTTP 403');
  assert.equal(lines[9],'10 ms · model_send · role: judge');
  assert.doesNotMatch(lines.join(' '),/private|model_failure/);
});

test('local research inspector is collapsed, text only, and exports just this receipt',async()=>{
  let blob,filename;
  class Element {
    children=[]; callbacks={}; text='';
    constructor(name){this.name=name;}
    append(...items){this.children.push(...items);}
    set innerHTML(_){throw Error('unsafe HTML');}
    set textContent(s){this.text=s;}
    get textContent(){return this.text+this.children.map(x=>x.textContent).join('');}
    addEventListener(k,v){this.callbacks[k]=v;}
    click(){if(this.name==='a')filename=this.download;else this.callbacks.click();}
  }
  const ctx=vm.createContext({document:{getElementById:id=>new Element(id),createElement:name=>new Element(name)},
    Blob,URL:{createObjectURL:b=>{blob=b;return 'blob:demo';},revokeObjectURL:()=>{}},setTimeout:f=>f(),AbortSignal,AbortController,
    fetch:async url=>{assert.equal(url,'/api/status');return {ok:true,json:async()=>({capabilities:{archive:{},postgres:{}},web_routes:[]})};}});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../ballagent/ui/client.js'),'utf8'),ctx);
  const receipt={searches:[{query:'baseball',hits:1,eligible:0,index:'deepseek',candidates:[{rank:1,title:'<script>untrusted</script>',host:'site.example',exclusion:'no grant'}]}],
    version:2,clock:'2026-12-14T00:00:00+00:00',periods:{o0:{period:'offseason',from:'2026-10-01',through:'2026-12-14'}},
    counts:{fetch_selections:1,fetch_requests:0,fetch_bodies:0,publisher_retrievals:0,native_calls:0},
    documents:[{document:2,representation:'Search page',returned_chars:780,retained_bytes:720,blocks:8,blocks_shown:[3,4]}],
    decisions:[{model:'research',action:'inspect',documents:[2],window:2,matched_block:4,kept:[0]}],
    reads:[],skipped:[],evidence:[{ref:'p0',document:2,paragraph:4,block_in_abstract:false,reviewed:true,reason:'document body required'}],
    stops:[],terminal:{status:'unanswered',reason:'no_progress'}};
  const card=new Element('article');const box=ctx.showActivity(card,{completed_model_calls:{},research_inspector:receipt,other:'private'});
  const inspector=box.children.find(el=>el.name==='details');
  assert.ok(!box.open && !inspector.open);assert.match(inspector.textContent,/Research inspector/);
  assert.match(inspector.textContent,/<script>untrusted<\/script>/);assert.match(inspector.textContent,/excluded · no grant/);
  assert.match(inspector.textContent,/1 selected · 0 sent · 0 bodies returned/);
  assert.match(inspector.textContent,/offseason · 2026-10-01 through 2026-12-14/);
  assert.match(inspector.textContent,/2\/8 blocks shown/);assert.match(inspector.textContent,/match at 4/);
  assert.match(inspector.textContent,/full block not in abstract · document body required/);
  inspector.children.find(el=>el.name==='button').click();
  assert.equal(filename,'baseball-research.json');assert.deepEqual(JSON.parse(await blob.text()),receipt);
  const credits={retrosheet:'Portable notice'};
  ctx.researchInspector(receipt,credits).children.find(el=>el.name==='button').click();
  assert.deepEqual(JSON.parse(await blob.text()),{...receipt,data_credits:credits});
});

test('statistical renderer keeps exact groups, units, source and missingness without player assets',()=>{
  class Element {
    children=[];style={};text='';
    constructor(tag){this.tag=tag;}
    setAttribute(){}
    append(...children){this.children.push(...children);}
    set innerHTML(_){throw Error('unsafe HTML');}
    set textContent(s){this.text=s;}
    get textContent(){return this.text+this.children.map(x=>x.textContent).join(' ');}
  }
  const ctx=vm.createContext({document:{createElement:k=>new Element(k),createElementNS:(_,k)=>new Element(k)}});
  for(const source of ['boards','visuals'])vm.runInContext(fs.readFileSync(path.join(__dirname,`../ballagent/ui/${source}.js`),'utf8'),ctx);
  const records=Object.fromEntries(Array.from({length:12},(_,i)=>['t0:'+i,{
    year:2018+Math.floor(i/2),group:i%2?'SI':'FF',values:[{value:93.125+i/4,n:12345+i}]}]));
  const spec={v:1,kind:'chart',grain:'pitches',periods:[2018,2019,2020,2021,2022,2023],total:12,sources:{t0:'[1] t0 · parquet'},
    refs:Object.keys(records),metrics:[{label:'mean pitch speed',column:'v',definition:'AVG(release_speed)',unit:'mph'}],clauses:["WHERE game_type = 'R'"]};
  for(const display of ['lines','bars','scatter']){
    if(display==='scatter'){
      spec.metrics.push({label:'mean spin',column:'s',definition:'AVG(release_spin_rate)',unit:'rpm'});
      Object.values(records).forEach((row,i)=>row.values.push({value:2100+i,n:456}));
    }
    const view=ctx.Scorebook.render({...spec,display},records);
    assert.equal(view.className,'statistical '+display);
    for(const text of ['FF','SI','mph','93.125','12,345','[1] t0 · parquet','AVG(release_speed)'])assert.ok(view.textContent.includes(text),text);
  }
  records['t0:0'].values[0]={value:null,n:0};
  assert.equal(ctx.Scorebook.render({...spec,display:'scatter'},records).className,'unavailable');
  spec.metrics.pop();Object.values(records).forEach(row=>row.values.pop());
  assert.match(ctx.Scorebook.render({...spec,display:'bars'},records).textContent,/missing measurement/);
});

test('measured orders and their identity tags share a local season-aware portrait',async()=>{
  class Element {
    children=[];text='';classList={contains:()=>false,add(){}};
    setAttribute(){}
    addEventListener(){}
    querySelector(){return null;}
    append(...children){this.children.push(...children);}
    after(slot){this.slot=slot;}
    set textContent(s){this.text=s;}
    get textContent(){return this.text+this.children.map(x=>x.textContent??x).join(' ');}
  }
  const photo=(team,capture,digit)=>({team,capture,file:digit.repeat(64)+'.webp',mlbam:'101',credit:'Example',license:'CC BY 4.0',
    source:'https://commons.wikimedia.org/wiki/File:Example',licenseUrl:'https://creativecommons.org/licenses/by/4.0/',
    title:'File:Example',changes:'Square crop',version:'2021-09-01',context:'Verified uniform'});
  const fixtures={
    players:{players:{101:{assets:['early','late']}},assets:{
      early:photo('SEA','2021-07-03','a'),late:photo('NYY','2023-05-01','b')}},
    affiliations:{101:{seasons:[['SEA',2021,2021],['NYY',2023,2023]]}}
  };
  const ctx=vm.createContext({document:{createElement:()=>new Element(),createElementNS:()=>new Element()},
    fetch:async url=>({ok:true,json:async()=>fixtures[path.basename(url,'.json')]||{}})});
  for(const source of ['boards','visuals'])vm.runInContext(fs.readFileSync(path.join(__dirname,`../ballagent/ui/${source}.js`),'utf8'),ctx);
  const identity={spec:{v:1,kind:'identity',refs:['player:101']},records:{'player:101':{name:'Example',player:101}}};
  function order(year){
    const records=Object.fromEntries(Array.from({length:9},(_,i)=>['player:'+(101+i),{
      slot:i+1,player:101+i,name:'Example '+i,measurement:{year,years:[year],source:'t0',grain:'logs',metrics:{},clauses:[],group:'player'}}]));
    return {spec:{v:1,kind:'lineup',mode:'proposed',refs:Object.keys(records)},records};
  }
  async function placed(...items){
    const answerBody=new Element();
    await ctx.Scorebook.place({answerBody},{request:'r',presentation:{v:1,request:'r',items}});
    return answerBody.slot.children;
  }
  const [tag,card]=await placed(identity,order(2021));
  assert.match(tag.textContent,/SEA · 2021/);
  assert.match(card.textContent,/SEA · 2021/);
  const [solo]=await placed(identity);
  assert.match(solo.textContent,/NYY · 2023/);
  const [both]=await placed(identity,order(2021),order(2023));
  assert.doesNotMatch(both.textContent,/Photo/);
  const historical=structuredClone(identity);
  historical.records['player:101'].portraitYears=[2021];
  const [old]=await placed(historical);
  assert.match(old.textContent,/SEA · 2021/);
  assert.match(old.textContent,/Verified uniform/);
  const row={player:101,name:'Example',year:2021,role:'batter',period:'Regular season',source:'test',
    metrics:{hits:{value:3}},measurement:{year:2021,source:'test',grain:'logs',group:'batter',clauses:['Verified sample']}};
  const players={spec:{v:1,kind:'players',refs:['a']},records:{a:row}};
  const [tagged,measured]=await placed(identity,players);
  assert.match(tagged.textContent,/SEA · 2021/);
  assert.match(measured.textContent,/Verified sample/);
  const rate={...row,role:'pitcher',metrics:{m0:{value:9,unit:'',label:'K/9',places:2,
    counts:{numerator:27,denominator:81,multiplier:27,columns:['strikeouts','outs']}}}};
  const [pitcher]=await placed({spec:players.spec,records:{a:rate}});
  assert.match(pitcher.textContent,/27 × 27 \/ 81/);
  rate.metrics.m0={value:25,unit:'%',label:'Share',places:1,
    counts:{numerator:7,denominator:28,multiplier:100,columns:['hits','ab']}};
  const [percent]=await placed({spec:players.spec,records:{a:rate}});
  assert.match(percent.textContent,/100 × 7 \/ 28/);
  assert.equal(ctx.Scorebook.resolvePortrait({player:101,year:null,pooledYears:[2021,2023]}),null);
  const [multi,profile]=await placed(identity,{spec:{...players.spec,refs:['a','b'],profile:true},
    records:{a:row,b:{...row,year:2023,measurement:null}}});
  assert.doesNotMatch(multi.textContent,/Photo/);
  assert.doesNotMatch(profile.textContent,/Photo/);
  const bad=order(2021);
  bad.records['player:109'].slot=1;
  const [after]=await placed(identity,bad);
  assert.match(after.textContent,/NYY · 2023/);
  const canonical=Array.from('①②③④⑤⑥⑦⑧⑨',(n,i)=>n+' Example '+i).join(' · ');
  const fallback=async (item,text)=>{
    const answerBody=Object.assign(new Element(),{tagName:'P',textContent:text});
    await ctx.Scorebook.place({answerBody},{request:'x',presentation:{v:1,request:'x',items:[item]}});
    return Boolean(answerBody.hidden);
  };
  assert.ok(await fallback(order(2021),canonical));
  assert.ok(!await fallback(bad,canonical));
  assert.ok(!await fallback(order(2021),canonical+' · caveat'));
  fixtures.players.assets.late.credit='';
  const [invalid]=await placed(identity);
  assert.doesNotMatch(invalid.textContent,/Photo/);
});

test('visual feedback distinguishes incomplete scope, unknown plot and missing items',()=>{
  class Element {
    children=[]; textContent='';
    addEventListener(){}
    append(...items){this.children.push(...items);}
    after(el){this.notice=el;}
  }
  const ctx=vm.createContext({document:{getElementById:()=>new Element(),createElement:()=>new Element()},
    fetch:async()=>({ok:true,json:async()=>({capabilities:{archive:{},postgres:{}},web_routes:[]})})});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../ballagent/ui/client.js'),'utf8'),ctx);
  const inspect=(detail,digest)=>{
    const card={answerBody:new Element(),pendingFigures:1};
    ctx.visualInspector(card,{requested:{bars:1},delivered:{python:1},accepts:{bars:['bars']},
      missing:{},acquired:[],judge:[],composer:[],available:[],selected:[],compiled:[],rejected:[],...detail},'supported');
    card.checkVisuals();
    card.onVisual('python',1,null,null,digest);
    return card.answerBody.notice.textContent;
  };
  const matched={matched_figures:{first:'bars'}};
  assert.equal(inspect(matched,'first'),'');
  assert.match(inspect(matched,'other'),/could not display bars/);
  const gap={missing:{bars:1}};
  assert.match(inspect({...gap,unconfirmed_scope:gap.missing}),/Scope or statistic unconfirmed/);
  assert.match(inspect({...gap,unconfirmed_plot:gap.missing}),/Figure type unconfirmed/);
  assert.match(inspect({...gap,absent:gap.missing}),/No additional item delivered/);
});
