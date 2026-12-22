'use strict';
// Closed presentation vocabulary. Values come from native observations or a
// separately supplied fixture/artifact map, never from prose or executable specs.
globalThis.Scorebook=(()=>{
  const el=(tag,css='',text='')=>{
    const e=document.createElement(tag);if(css)e.className=css;
    if(text!=='')e.textContent=text;return e;
  };
  function requireValue(ok){if(!ok)throw new TypeError('Unsupported or incomplete visual');}
  const link=(name,url)=>{
    const a=el('a','',name);
    if(typeof url==='string' && /^https:\/\//.test(url)){
      a.href=url;a.target='_blank';a.rel='noopener noreferrer';
    }
    return a;
  };
  const catalog={};
  async function read(name){
    const res=await fetch('/assets/'+name+'.json',{redirect:'error',credentials:'same-origin'});
    if(!res.ok)throw Error('Asset unavailable: '+name);
    return res.json();
  }
  let pending;
  function load(){
    return pending??=Promise.all(['players','identities','affiliations','season-clubs','parks','templates'].map(async key=>{
      try{catalog[key]=await read(key);}catch{catalog[key]={};}
    })).then(()=>catalog);
  }
  const pitchNames={FF:'Four-seam',SL:'Slider',ST:'Sweeper',SI:'Sinker',FC:'Cutter',CU:'Curveball',FS:'Splitter',CH:'Changeup',KC:'Knuckle curve',SV:'Slurve',CS:'Slow curve',FT:'Two-seam',KN:'Knuckleball',FO:'Forkball',FA:'Fastball',SC:'Screwball',EP:'Eephus'};
  const metrics={pitch_speed:['Mean speed','mph'],pitch_spin:['Mean spin','rpm'],exit_velocity:['Exit speed','mph'],pitch_rows:['Pitch rows',''],usage_pct:['Usage','%'],
    singles:['Singles',''],doubles:['Doubles',''],triples:['Triples',''],home_runs:['Home runs',''],walks:['Walks',''],strikeouts:['Strikeouts',''],hits:['Hits','']};
  const number=(v,places=0)=>v==null?'—':v.toLocaleString('en-US',{maximumFractionDigits:places,minimumFractionDigits:places});
  const positive=v=>Number.isSafeInteger(v) && v>0;
  const color=c=>/^#[0-9a-f]{6}$/i.test(c)?c:'#162e48';
  const short=(a,n=240)=>typeof a==='string' && a.length<=n;
  const club=code=>catalog.parks.teams?.find(t=>t.code===code);
  const venue=id=>catalog.parks.parks?.find(p=>p.id===id);
  const observation=row=>{
    const s=row.scope;
    const filters=[s.pitch?(pitchNames[s.pitch] || s.pitch):'All pitches',s.batter_side && `vs ${s.batter_side} batters`,s.pitcher_hand && `${s.pitcher_hand} throw`,
      (s.start||s.end) && `${s.start || s.year+'-01-01'} – ${s.end || s.year+'-12-31'}`].filter(Boolean).join(' · ');
    return {player:row.player_id,name:s.player,role:s.role,year:s.year,period:s.competition==='regular'?'Regular season':'Postseason',filters,
      source:row.source,rank:row.ranking?.position,breakdown:row.breakdown,
      metrics:{[s.metric]:{value:row.value,n:row.samples}}};
  };
  function fallback(){
    // Intentionally anonymous, not a generated face or a team logo.
    const s=Boards.svg('svg',{viewBox:'0 0 100 110',role:'img','aria-label':'Generic player illustration · no portrait'});
    s.append(Boards.svg('rect',{width:100,height:110,fill:'#e1e2da'}),
      Boards.svg('path',{d:'M14 41Q11 10 43 8Q70 6 78 31L96 37Q96 42 66 39L14 42ZM17 46L74 43L75 55L81 66L74 67L70 80L57 81L58 87L94 105L96 110H2L4 97L32 83V72Q22 66 17 46Z',fill:'#40566b'}),
      Boards.svg('path',{d:'M31 83Q34 94 54 97L59 87M3 98L26 87L40 110M62 89L90 104M26 33Q26 17 38 11M57 32Q56 18 48 11',stroke:'#e1e2da','stroke-width':2,fill:'none'}));
    return s;
  }
  function portrait(player){
    const box=el('div','portrait');box.append(fallback());
    if(player && /^[0-9a-f]{64}\.webp$/.test(player.file)){
      const img=el('img');img.alt=player.name;img.loading='lazy';
      img.addEventListener('error',()=>img.remove());
      img.addEventListener('load',()=>box.querySelector('svg')?.remove());
      img.src='/assets/portraits/'+player.file;box.append(img);
    }
    return box;
  }
  function affiliation(data){
    const entry=catalog.affiliations[data.player] || catalog['season-clubs'].players?.[data.player];
    const codes=entry?.seasons.filter(([,a,b])=>a<=data.year && b>=data.year).map(x=>x[0]) || [];
    // A player's season can span clubs. Do not assign mixed samples to a club.
    if(codes.length===1)return {code:codes[0],url:entry.url};
    return null;
  }
  function metric(key,m){
    requireValue(Object.hasOwn(metrics,key) && (m.value===null || Number.isFinite(m.value)) && (m.n==null || Number.isSafeInteger(m.n) && m.n>=0));
    const [label,unit]=metrics[key], box=el('div','measure');
    const value=el('dd','value',number(m.value,unit?2:0));
    if(unit)value.append(el('span','unit',unit));
    box.append(el('dt','',label),value);
    if(m.n!=null && key!=='pitch_rows')box.append(el('dd','sample',`n = ${number(m.n)}`));
    return box;
  }
  function playerCard(data,spec){
    requireValue(positive(data.player) && positive(data.year) && short(data.name,90) && short(data.role) && short(data.period));
    const player=catalog.players.players?.[data.player], wiki=catalog.identities[data.player];
    const name=wiki?.[0] || player?.name || data.name;
    const card=el('section','player'), side=el('div','identity'), bio=el('div','bio');
    const clubYear=affiliation(data), team=clubYear && club(clubYear.code);
    if(team)card.style.setProperty('--club',color(team.color));
    side.append(portrait(player));
    const meta=el('div','kicker',data.role);
    if(team){
      const teamLink=link(team.code,clubYear.url);teamLink.title=`${data.year} affiliation · ${team.name}`;
      meta.append('  /  ',teamLink);
    }
    const title=el('h3','',name);
    if(positive(data.rank))title.prepend(el('span','rank',String(data.rank).padStart(2,'0')+' '));
    bio.append(meta,title,el('p','scope',[data.year,data.period,data.filters].filter(Boolean).join(' · ')));
    side.append(bio);card.append(side);
    const stats=el('dl','measures');
    const keys=spec.metrics || Object.keys(data.metrics);
    requireValue(Array.isArray(keys) && keys.length>0 && keys.length<=6);
    for(const key of keys)stats.append(metric(key,data.metrics[key]));
    card.append(stats);
    if(data.note)card.append(el('p','note',data.note));
    const source=el('div','attribution',data.source || 'Source unavailable');
    if(player?.file){
      const credit=el('span','photo-credit');
      credit.append(link('Photo: '+player.credit,player.source),' / ',link(player.license,player.licenseUrl),' (crop)');
      source.append('  ',credit);
      side.querySelector('img')?.addEventListener('error',()=>credit.remove());
    }
    card.append(source);return card;
  }
  function mix(data){
    const cells=data.breakdown;
    requireValue(Array.isArray(cells) && cells.length && cells.length<=18 && cells.every(c=>Object.hasOwn(c,'pitch') && !('month' in c || 'batter_side' in c || 'pitcher_hand' in c)));
    const chart=el('figure','mix');
    chart.append(el('figcaption','kicker',`${data.name}  /  ${data.year}  ·  Pitch usage`));
    for(const cell of cells){
      requireValue(Number.isFinite(cell.usage_pct) && cell.usage_pct>=0 && cell.usage_pct<=100 && positive(cell.rows));
      const row=el('div','pitch'), bar=el('div','bar'), fill=el('div');
      fill.style.width=cell.usage_pct+'%';bar.append(fill);
      row.append(el('span','',pitchNames[cell.pitch] || cell.pitch || 'Other'),bar,el('b','',number(cell.usage_pct,2)+'%'),el('span','sample',number(cell.rows)));
      chart.append(row);
    }
    chart.append(el('div','attribution',`${data.period} · ${data.filters} · share & count of scoped rows · ${data.source}`));
    return chart;
  }
  function trend(data,key){
    const first=data[0];
    requireValue(data.length>=2 && data.length<=10 && Object.hasOwn(metrics,key) && data.every((d,i)=>
      d.player===first.player && d.filters===first.filters && d.period===first.period && positive(d.year) && (!i || d.year>data[i-1].year) && Number.isFinite(d.metrics[key].value)));
    const [label,unit]=metrics[key],vals=data.map(d=>d.metrics[key].value);
    const hi=Math.max(...vals),lo=Math.min(...vals),delta=hi-lo||1;
    const fig=el('figure','trend');
    const title=[first.name,first.filters,label,unit].filter(Boolean).join(' · ');
    fig.append(el('figcaption','kicker',title));
    const plot=Boards.svg('svg',{viewBox:'0 0 540 174',role:'img','aria-label':`${title}. `+data.map((d,i)=>`${d.year}: ${vals[i]}`).join(', ')});
    const pts=data.map((d,i)=>[42+(d.year-first.year)*456/(data.at(-1).year-first.year),118-(vals[i]-lo)/delta*85]);
    plot.append(Boards.svg('path',{d:'M10 33H530M10 75H530M10 118H530',stroke:'#d5d8d7','stroke-dasharray':'3 3'}),
      Boards.svg('polyline',{points:pts.join(' '),stroke:'#1c344e','stroke-width':3,fill:'none'}));
    pts.forEach(([x,y],i)=>plot.append(Boards.svg('circle',{cx:x,cy:y,r:5,fill:'#a93f32',stroke:'white'}),
      Boards.svg('text',{x,y:y-13,'text-anchor':'middle','font-weight':700},number(vals[i],2)),
      Boards.svg('text',{x,y:148,'text-anchor':'middle'},data[i].year),
      Boards.svg('text',{x,y:168,'text-anchor':'middle','font-size':13},`n=${number(data[i].metrics[key].n)}`)));
    fig.append(plot,el('div','attribution',`${first.period} · ${[...new Set(data.map(d=>d.source))].join(', ')}`));return fig;
  }
  function board(spec,artifacts){
    const park=spec.venue!=null?venue(spec.venue):null;
    requireValue(short(spec.title,120) && (spec.venue==null || park));
    const fig=el('figure','diagram');
    const source=spec.mode==='measured'?artifacts[spec.ref]:null;
    if(spec.mode==='measured')requireValue(short(source.source) && source.source && source.view===spec.view && (source.venue??null)===(spec.venue??null));
    const art=Boards.draw(spec,catalog.templates,park,source?.marks);
    const caption=el('figcaption');
    const status={illustrative:'Illustration · not tracking data',measured:'Measured locations · schematic base',schematic:'Schematic · not surveyed'};
    caption.append(el('div','kicker',status[spec.mode]),el('h3','',spec.title));
    if(spec.text)caption.append(el('p','',spec.text));
    if(spec.legend){
      requireValue(Array.isArray(spec.legend) && spec.legend.length<=10);
      const key=el('ul','legend');
      for(const item of spec.legend){
        requireValue(Object.hasOwn(catalog.templates.inks,item.ink) && short(item.label));
        const li=el('li','',item.label),dot=el('i');dot.style.backgroundColor=color(catalog.templates.inks[item.ink]);li.prepend(dot);key.append(li);
      }caption.append(key);
    }
    if(park)caption.append(el('small','',`${park.name} · ${park.period} · schematic field`));
    if(source)caption.append(el('small','',source.source));
    fig.append(art,caption);return fig;
  }
  function profile(spec){
    const p=venue(spec.venue),team=club(p.team);
    requireValue(team && spec.team===team.id);
    const box=el('section','park-profile'),panel=el('div','park-text');
    const clubLine=el('div','team'),code=el('strong','monogram',team.code);
    code.style.backgroundColor=color(team.color);code.style.borderBottomColor=color(team.accent);
    const bio=el('div');bio.append(el('div','kicker',p.period),el('h3','',team.name));clubLine.append(code,bio);
    panel.append(clubLine,el('h2','',p.name),el('div','city',p.city),el('p','',p.feature));
    const dims=el('dl','dimensions');
    p.dimensions.forEach((d,i)=>{const item=el('div');item.append(el('dt','',['LF','LC','CF','RC','RF'][i]),el('dd','',d??'—'));dims.append(item);});
    panel.append(dims,el('small','','Distance in feet · not wall height'));
    const note=el('p','attribution','Schematic wall, foul ground and seating. Not surveyed. ');
    note.append(link('Field reference ↗',p.source));panel.append(note);
    const art=Boards.draw({title:p.name,view:'field',mode:'schematic',marks:[],dimensions:true},catalog.templates,p);
    box.append(art,panel);return box;
  }
  function render(spec,artifacts={}){
    try{
      requireValue(spec?.v===1);
      if(spec.kind==='board')return board(spec,artifacts);
      if(spec.kind==='park')return profile(spec);
      requireValue(Array.isArray(spec.refs) && spec.refs.length>0 && spec.refs.length<=10);
      const data=spec.refs.map(ref=>{requireValue(typeof ref==='string' && Object.hasOwn(artifacts,ref));return artifacts[ref];});
      if(spec.kind==='mix')return mix(data[0]);
      if(spec.kind==='trend')return trend(data,spec.metric);
      requireValue(spec.kind==='players');
      const group=el('div',spec.compact?'lineup compact':'lineup');
      for(const row of data)group.append(playerCard(row,spec));return group;
    }catch{return el('small','unavailable','Visual unavailable · check the underlying data.');}
  }
  async function attach(card,observations){
    if(observations.length>6 || !observations.every(row=>row?.scope && Number.isFinite(row.value)))return; // Keep the evidence table for large or incomplete sets.
    const slot=el('div','native');card.answerBody.after(slot);
    await load();
    const data=observations.map(observation),refs=Object.keys(data);
    const players=render({v:1,kind:'players',refs,compact:refs.length>2},data);
    if(players.className!=='unavailable')slot.append(players);
    for(const ref of refs){
      if(data[ref].breakdown?.length>1){
        const chart=render({v:1,kind:'mix',refs:[ref]},data);
        if(chart.className!=='unavailable')slot.append(chart);
      }
    }
  }
  return {render,attach,load,el,read,observation};
})();
