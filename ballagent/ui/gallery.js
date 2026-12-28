'use strict';
// The gallery uses the desk's own answer, progress and illustration renderers.
// Data never go to /api; changes here need no provider, key or local DB.
(()=>{
  const preview=node('home').getAttribute('href')==='/gallery';
  node('home').hidden= preview;
  document.querySelector('.gallery-only').hidden=!preview;
  const previewStream=node('live').cloneNode(true);
  let library, current, deskY=0;
  function navigate(){
    const gallery=preview || location.pathname==='/gallery';
    const next=gallery ? location.hash || '#games' : '/';
    if(next===current)return;
    if(current==='/')deskY=scrollY;
    current=next;
    document.body.dataset.page=gallery?'gallery':'desk';
    node('gallery').hidden=!gallery;
    node('desk').hidden=gallery;
    const active=!gallery?'home':next==='#parks'?'atlas':'library';
    for(const id of ['home','atlas','library'])node(id).setAttribute('aria-current',active===id?'page':'false');
    document.title=gallery?node(active).textContent+' · Baseball Agent':'Baseball Agent · Research desk';
    if(gallery){
      (library??=openLibrary()).then(view=>{if(current===next)view.select();})
        .catch(()=>{library=null;node('exhibit').textContent='Check the local library files.';});
    }else if(library){
      library.then(view=>view.stop(),()=>{});
      window.dispatchEvent(new Event('desk-open'));
      window.scrollTo(0,deskY);
    }
  }
  for(const link of document.querySelectorAll('.mast a'))link.onclick=event=>{
    if(event.button || event.ctrlKey || event.shiftKey || event.altKey || event.metaKey)return;
    event.preventDefault();
    if(link.href===location.href)return window.scrollTo(0,0);
    history.pushState(null,'',link.href);navigate();
  };
  window.addEventListener('popstate',navigate);
  window.addEventListener('hashchange',navigate);
  navigate();

  async function openLibrary(){
  const {read,el,render,load}=Scorebook, exhibit=node('exhibit');
  // Fixtures must never reparent or mutate the active thread and stream.
  const report=el('section'),live=previewStream;
  live.id='example-live';
  live.querySelector('details').open=false;
  for(const part of live.querySelectorAll('[id]'))part.id='example-'+part.id;
  const sampleNode=id=>live.id==='example-'+id?live:live.querySelector('#example-'+id);
  const sampleEntry=(label,text)=>entry(label,text,null,report);
  const catalog=await load(), results=await read('fixtures');
  const widgets=(kind,refs,extra={})=>render({v:1,kind,refs,...extra},results);
  const intro=(title,caption)=>{node('section-title').textContent=title;node('section-caption').textContent=caption;};
  const subhead=t=>el('h2','subhead',t);
  const row=(...items)=>{const pair=el('div','pair');pair.append(...items);return pair;};
  const pair=['fried','snell'];
  const release='Small measured examples from the local Statcast archive, not official league totals. Portraits may show a different season.';
  let replay;
  function players(){
    intro('The pitching file',release);
    const a=results.fried,b=results.snell;
    a.note='Fried mixed four-seamers with sinkers. His four-seamer alone made up less than a third of the repertoire.';
    b.note='Snell led with his four-seamer. It was both his fastest and most frequent pitch in this sample.';
    exhibit.append(subhead('Four-seam fastballs · 2022'),widgets('players',pair),
      row(widgets('mix',['friedMix']),widgets('mix',['snellMix'])),
      subhead('Across seasons'),widgets('players',['cole2019','cole2023'],{metrics:['pitch_speed','pitch_spin']}),
      widgets('trend',[2019,2020,2021,2022,2023].map(y=>'cole'+y),{metric:'pitch_speed'}),
      subhead('Fastest four-seam averages'),el('p','caption','Top three · 2022 regular season · at least 1,000 measured four-seamers per pitcher.'),
      widgets('players',['rank0','rank1','rank2'],{compact:true,metrics:['pitch_speed']}));
    const search=el('input');search.type='search';search.placeholder='Name, MLBAM ID, club or photo date';search.setAttribute('aria-label','Find a portrait');
    const count=el('div','scope');
    count.setAttribute('role','status');
    const shelf=el('div','shelf'), photos=Object.entries(catalog.players.players||{}).flatMap(([id,who])=>
      who.assets.map(key=>[id,{...who,...catalog.players.assets[key]}]));
    const normalize=s=>s.normalize('NFKD').replace(/\p{Mark}/gu,'').toLowerCase();
    function find(){
      shelf.replaceChildren();const q=normalize(search.value.trim());
      for(const [id,p] of photos){
        if(!/^[0-9a-f]{64}\.webp$/.test(p.file) || !normalize([id,p.name,p.team,p.capture,...(p.aliases || [])].join(' ')).includes(q))continue;
        const box=el('figure'),credits=Scorebook.photoCredits();
        const caption=el('figcaption','',p.name);
        caption.append(el('small','','MLBAM '+id));
        box.append(credits.portrait(p,p.name),caption);
        credits.appendTo(box);
        shelf.append(box);
      }
      count.textContent=shelf.children.length?shelf.children.length+' matching photos':'No matching local portraits.';
    }
    exhibit.append(subhead('Portrait index'),el('p','caption',`${photos.length} photos · ${Object.keys(catalog.players.players || {}).length} players. Club and date describe the image, not a roster.`),search,count,shelf);find();search.oninput=find;
  }
  function parks(){
    const {teams,parks,asOf}=catalog.parks;
    intro('Ballpark atlas',`Home fields for all ${teams.length} clubs as of ${asOf}. Reported distances in feet; wall contours and foul territory are schematic.`);
    const chooser=el('div','chooser'),select=el('select');select.setAttribute('aria-label','Club and home field');select.id='stadium';
    const output=el('div');
    const back=el('button','subtle','← Previous'),next=el('button','subtle','Next →');
    const all=el('div','park-index');
    for(const t of teams){
      const p=parks.find(p=>p.id===t.venue);
      const opt=el('option','',`${t.name}  /  ${p.name}`);opt.value=t.code;select.append(opt);
      const b=el('button','subtle',t.code);b.title=p.name;b.setAttribute('aria-label',t.name);b.onclick=()=>choose(t.code);all.append(b);
    }
    function choose(code){
      select.value=code;
      const t=teams[select.selectedIndex];
      for(const button of all.children)button.setAttribute('aria-pressed',String(button.textContent===code));
      output.replaceChildren(widgets('park',[],{team:t.id,venue:t.venue}));
      if(t.priorHome)output.append(el('p','caption',`${t.priorHome.season} · ${t.priorHome.teamName} played at ${t.priorHome.name}. Do not apply this drawing to that season.`));
    }
    back.onclick=()=>choose(teams[(select.selectedIndex+teams.length-1)%teams.length].code);
    next.onclick=()=>choose(teams[(select.selectedIndex+1)%teams.length].code);
    select.onchange=()=>choose(select.value);
    chooser.append(select,back,next);exhibit.append(chooser,output,all);choose('BOS');
  }
  function boards(){
    intro('The tactical board','Coaching illustrations show possible decisions, not observed plays. The heatmap uses a separate, measured archive result.');
    const diagram=spec=>widgets('board',[],{mode:'illustrative',view:'field',...spec});
    const marker=(at,label,ink='navy')=>({type:'marker',at,label,ink});
    const arrow=(points,ink='brick',action='move')=>({type:'arrow',points,ink,action});
    const region=points=>({type:'area',points,ink:'gold'});
    const legend=(ink,label)=>({ink,label});
    const field=catalog.templates.field;
    const defense=diagram({title:'Cut off the gap',venue:3,
      text:'On a ball to left-center, the shortstop can line up as the relay while the second baseman covers the bag.',
      marks:[region([[-150,279],[-74,337],[-49,276],[-117,240]]),
        {type:'line',ink:'brick',dashed:true,points:[[-126,280],[0,0]]},
        arrow([[-145,244],[-124,272]],'navy'),arrow([[-55,161],[-58,190],[-95,211]],'navy'),arrow([[38,137],[7,130]],'navy'),
        ...['LF','CF','RF','SS','2B','3B','1B','P','C'].map(k=>marker(field.positions[k],k))],
      legend:[legend('navy','Fielders & coverage'),legend('brick','Relay alignment'),legend('gold','Gap')]});
    const running=diagram({title:'First to third',text:'Read the right fielder. Round second only if the third-base coach sends the runner; otherwise hold the bag.',
      marks:[{type:'cloud',ink:'brick',points:[[169,242],[158,237],[136,228],[165,256],[171,239],[152,248],[134,235]]},
        {type:'label',at:[110,290],ink:'navy',label:'Possible hits'},
        arrow(['1B','2B','3B'].map(k=>field.bases[k]),'brick','run'),
        {type:'runner',at:field.bases['1B'],ink:'brick',label:'R1'},marker([149,207],'RF'),marker([-95,94],'3B'),
        {type:'label',at:[-124,31],ink:'navy',label:'3B coach'}],
      legend:[legend('brick','Runner & route'),legend('navy','Defense')]});
    const sequence=diagram({title:'Change the eye level',view:'zone',
      text:'Show a high fastball, then try a changeup below it. The hitter can look up and let the third target go. Numbers show order, not flight paths.',
      marks:[region([[0,.66],[1,.66],[1,1],[0,1]]),marker([.28,.91],'1'),marker([.63,.26],'2','blue'),marker([.72,-.05],'3','blue')],
      legend:[legend('navy','Four-seam'),legend('blue','Changeup'),legend('gold','Hitter’s focus')]});
    const heat=diagram({title:'Snell’s four-seam locations',mode:'measured',ref:'snellZone',view:'zone',
      text:'Counts of pitch centers inside a fixed 17-inch window, 1.5 to 3.5 feet high. Darker cells saw more pitches. Not an umpire zone or a measure of intent.'});
    exhibit.append(row(defense,running),subhead('At the plate'),row(sequence,heat));
  }
  function answer(){
    intro('Inside an answer','Authored examples · measured 2022 archive summaries and a 2025 game. No live research or provider response.');
    exhibit.append(report);report.className='sample-report';report.replaceChildren();
    sampleEntry('You','2022 赛季，弗里德和斯内尔是如何使用四缝线快速球的？');
    const card=sampleEntry('Baseball Agent','## One leaned on the fastball. The other mixed it in.\n**Blake Snell** threw a four-seamer on more than half his pitches. **Max Fried** used it less than a third of the time, but he also had a sinker. Counting only four-seamers misses part of Fried’s approach.\n\n## How much of the gap is the sinker?\nAdd Fried’s sinkers to his four-seamers and the pair accounts for **45.85%** of his pitches. That’s still below Snell’s four-seam share, but the contrast is much smaller.\n\n| Pitch | Fried | Snell |\n| --- | ---: | ---: |\n| Four-seam | 31.44% | 55.53% |\n| Slider | 18.42% | 24.31% |\n| Curveball | 21.50% | 15.12% |\n\n**解读**　弗里德更频繁地搭配使用伸卡球和曲球。球种占比反映的是投球选择，不能单凭这些数据判断哪位投手更强。\n\nEvidence:\nRegular season, 2022 · MLBAM 608331 and 605483. Usage divides pitch-type rows by all scoped rows. Speed and spin each use their own non-null count. Rounded to two decimals; archive counts are not official totals.');
    const clean={...results};for(const key of pair)clean[key]={...results[key],note:null};
    card.answerBody.children[1].after(render({v:1,kind:'players',refs:pair,metrics:['pitch_speed','usage_pct']},clean));
    card.answerBody.children[4].after(widgets('mix',['friedMix']));
    sources(card,[{title:'Statcast CSV field definitions',url:'https://baseballsavant.mlb.com/csv-docs',local_record:true}]);
    showActivity(card,{completed_model_calls:{},observed_rows:2,acquired_passages:0,assessments:0});
    if(examples.games && examples.events){
      sampleEntry('You','Who won at Fenway on June 13, 2025? Show me a double play from that game.');
      const recap=sampleEntry('Baseball Agent','Boston won 2–1 in ten innings. Carlos Narváez drove in the winning run.\n\nOn a ground ball by Jasson Domínguez, Boston turned a 4–6–3 double play. The scoring sequence identifies the fielders. Their routes are unknown.');
      const request='gallery-game';
      const items=[examples.games[1],examples.events[0]].map(({spec,records},i)=>({after:i+1,spec,records}));
      Scorebook.place(recap,{request,presentation:{v:1,request,items}});
    }
  }
  function states(){
    intro('While the desk works','Simulated stream and missing-data fixtures. No model calls, measurements or fees.');
    const button=el('button','subtle','↻ Replay progress');
    const missing={player:457456,name:'Jo-Jo Reyes',year:2015,period:'Regular season',role:'Pitcher',filters:'Fixture',metrics:{pitch_spin:{value:null,n:0}},note:'No measurement supplied. The illustration is a generic fallback.',source:'Missing-data example only'};
    exhibit.append(button,live,subhead('Without a portrait or a value'),render({v:1,kind:'players',refs:['missing']},{missing}));
    function play(){
      clearInterval(replay);live.hidden=false;
      for(const k of ['stage','draft','samples','trail'])sampleNode(k).replaceChildren();
      const frames=[{type:'progress',message:'Checking the season archive…'},
        {type:'progress',message:'Comparing pitch types…'},
        {type:'sample',source:'Synthetic example',years:[2022],total:2,rows:[{n:12},{n:26}]}];
      const text='Here is the first read. 在这个示例中，两位投手选择快速球的频率并不相同。 The final answer will include the source and sample sizes.';
      for(let i=0;i<text.length+6;i+=6)frames.push({type:'draft',text:text.slice(0,i)});
      progress(frames.shift(),sampleNode);replay=setInterval(()=>{progress(frames.shift(),sampleNode);if(!frames.length)clearInterval(replay);},240);
    }
    button.onclick=play;play();
  }
  const sections={players,parks,boards,report:answer,states};
  const pages={
    games:['Scoreboards','A game at Fenway Park, a compact result and a hypothetical matchup. No live score feed.'],
    clubs:['Club directory','All 30 clubs · installed marks where available, otherwise editorial monograms. Colors are approximations. Historical labels follow the season shown.'],
    profiles:['Player cards','Archive portraits carry their own credits. Club labels describe the stated season or scenario.'],
    orders:['Batting orders','Compare recorded starters with proposals. A batting slot alone says nothing about defensive experience.'],
    changes:['Selection changes','Synthetic examples · compare players, assignments and batting slots independently.'],
    defense:['Defensive alignments','Position assignments on a schematic diamond. Workload measures exposure, not defensive quality.'],
    events:['Plays at the park','Recorded participants, measured points and illustrative actions carry separate labels.'],
    spray:['Batted-ball distributions','Read the coordinate frame and population on each panel. Chart coordinates do not establish landing distances.'],
    pitch:['Pitch locations','Synthetic examples · individual plate crossings and categorical Gameday regions.'],
    sequences:['Pitch sequences & movement','Synthetic examples · follow one plate appearance or compare movement in a common reference frame.'],
    charts:['Statistical comparisons','Synthetic groups and samples · expand the tables for values, definitions and scope.']
  };
  const examples={...globalThis.scorecardExamples?.(catalog,results),...globalThis.fieldExamples?.(),...globalThis.pitchExamples?.()};
  for(const [id,heading] of Object.entries(pages))sections[id]=()=>{
    intro(...heading);
    if(!examples[id])exhibit.append(el('p','caption','Examples unavailable. Check the local gallery files.'));
    for(const {title,caption,spec,records} of examples[id] || []){
      if(title)exhibit.append(subhead(title));
      if(caption)exhibit.append(el('p','caption',caption));
      const slot=el('div','native library-example');
      slot.dataset.kind=spec.kind;
      slot.append(render(spec,records));exhibit.append(slot);
    }
  };
  // The fragment identifies a section. Derive both category controls from
  // the same links so bookmarks and history never require a second state.
  const groups=[...node('sections').children], category=node('category');
  const links=groups.map(group=>{
    const link=el('a','',group.dataset.category);
    link.href=group.firstElementChild.hash;
    node('categories').append(link);
    category.add(new Option(link.textContent,link.hash));
    return link;
  });
  category.onchange=()=>{location.hash=category.value;};
  function select(){
    clearInterval(replay);exhibit.replaceChildren();
    const id=location.hash.slice(1),current=Object.hasOwn(sections,id)?id:'games';
    const atlas=current==='parks';
    node('library-nav').hidden=atlas;
    node('library-heading').textContent=atlas?'Home fields':'Visual Library · No model calls';
    node('to-sections').textContent=atlas?'↑ Choose a park':'↑ Back to sections';
    groups.forEach((group,i)=>{
      group.hidden=true;
      for(const a of group.children){
        const selected=a.hash==='#'+current;
        a.setAttribute('aria-current',selected?'page':'false');
        if(selected){group.hidden=false;category.selectedIndex=i;}
      }
      links[i].setAttribute('aria-current',group.hidden?'false':'true');
    });
    sections[current]();window.scrollTo(0,0);
  }
  node('to-sections').onclick=()=>{
    (node('stadium') || node('sections').querySelector('[aria-current=page]')).focus({preventScroll:true});
    window.scrollTo(0,0);
  };
  return {select,stop(){clearInterval(replay);exhibit.replaceChildren();}};
  }
})();
