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
    const files=['players','identities','affiliations','season-clubs','parks','templates','marks'];
    if(globalThis.ScorecardViews)files.push('club-eras');
    return pending??=Promise.all(files.map(async key=>{
      try{catalog[key]=await read(key);}catch{catalog[key]={};}
    })).then(()=>catalog);
  }
  const pitchNames={FF:'Four-seam',SL:'Slider',ST:'Sweeper',SI:'Sinker',FC:'Cutter',CU:'Curveball',FS:'Splitter',CH:'Changeup',KC:'Knuckle curve',SV:'Slurve',CS:'Slow curve',FT:'Two-seam',KN:'Knuckleball',FO:'Forkball',FA:'Fastball',SC:'Screwball',EP:'Eephus'};
  const metrics={pitch_speed:['Mean speed','mph'],pitch_spin:['Mean spin','rpm'],exit_velocity:['Exit speed','mph'],pitch_rows:['Pitch rows',''],usage_pct:['Usage','%'],
    singles:['Singles',''],doubles:['Doubles',''],triples:['Triples',''],home_runs:['Home runs',''],walks:['Walks',''],strikeouts:['Strikeouts',''],hits:['Hits','']};
  const number=(v,places=0)=>v==null?'—':v!==0 && Math.abs(v)<.5*10**-places?v.toExponential(2):
    v.toLocaleString('en-US',{maximumFractionDigits:places,minimumFractionDigits:places});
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
  // One keyboard- and touch-operable credit panel per component. Bind the
  // text and links to the exact derivative displayed, even in the gallery.
  function photoCredits(){
    const details=el('details','photo-credit'),summary=el('summary','','Photo credits');
    details.append(summary);
    const entries=new Map();
    function portrait(player,name){
      const box=el('div','portrait');
      box.append(fallback());
      if(!player || !/^[0-9a-f]{64}\.webp$/.test(player.file) ||
          ![player.credit,player.title,player.changes,player.license,player.version,player.source,player.licenseUrl]
            .every(v=>typeof v==='string' && v.trim()) ||
          !player.source.startsWith('https://commons.wikimedia.org/wiki/File:') ||
          !player.licenseUrl.startsWith('https://creativecommons.org/'))return box;
      if(!entries.has(player.file)){
        const entry=el('div','photo-entry');
        const context=[player.team || (player.neutral?'neutral':''),player.capture || 'date unknown',player.context];
        entry.append(el('strong','',name),' · ',player.credit,el('div','','Archive photo · '+context.filter(Boolean).join(' · ')),
          link(player.title,player.source),' · Wikimedia Commons revision '+player.version,
          el('div','',player.changes),link(player.license,player.licenseUrl));
        if(player.license.startsWith('CC BY-SA'))entry.append(' · ShareAlike');
        details.append(entry);
        entries.set(player.file,{entry,images:0});
      }
      const state=entries.get(player.file);
      state.images++;
      const img=el('img');img.alt='Archive photo of '+name;img.loading='lazy';
      img.addEventListener('error',()=>{
        img.remove();
        if(--state.images===0){
          state.entry.remove();entries.delete(player.file);
          if(!entries.size)details.remove();
        }
      });
      img.addEventListener('load',()=>box.querySelector('svg')?.remove());
      img.src='/assets/portraits/'+player.file;box.append(img);
      return box;
    }
    function appendTo(group){
      if(!entries.size)return;
      details.append(el('div','photo-terms','Clubs and dates describe the photographs only. See each source for notices and prior edits. Keep the attribution, source, license and changes with redistributed copies.'));
      group.append(details);
    }
    return {portrait,appendTo};
  }
  function affiliation(data){
    // Losing the color atlas cannot change a measured team selection.
    if(data.team)return {codes:[data.team],scoped:true};
    const entry=catalog.affiliations[data.player] || catalog['season-clubs'].players?.[data.player];
    const codes=entry?.seasons.filter(([,a,b])=>a<=data.year && b>=data.year).map(x=>x[0]) || [];
    return {codes:[...new Set(codes)],url:entry?.url};
  }
  function resolvePortrait(data,context=affiliation(data)){
    // A photograph never determines the card's club, population, or period.
    const who=catalog.players.players?.[data.player], codes=context.codes;
    const options=(who?.assets || []).map(id=>catalog.players.assets?.[id]).filter(p=>p && String(data.player)===p.mlbam);
    if(context.neutral)return options.find(p=>p.neutral && !p.team) || null;
    if(data.pooledYears){
      // Different clubs or incomplete histories cannot justify selecting
      // one uniform for the whole period. Keep even a single-club picture
      // within the actual sample years, without adding a club to the card.
      const years=data.pooledYears;
      const clubs=years.map(year=>affiliation({...data,year}).codes);
      const team=clubs[0]?.[0];
      if(team && clubs.every(c=>c.length===1 && c[0]===team)){
        const dated=options.filter(p=>p.team===team && years.includes(Number(p.capture?.slice(0,4))));
        if(dated.length)return dated.sort((a,b)=>b.capture.localeCompare(a.capture))[0];
      }
      return options.find(p=>p.neutral && !p.team) || null;
    }
    if(context.identity){
      // An undated nameplate has no statistical or club scope. Prefer a
      // neutral portrait, otherwise a dated archive photo with its own credit.
      return options.find(p=>p.neutral && !p.team) || options.filter(p=>p.capture)
        .sort((a,b)=>b.capture.localeCompare(a.capture))[0] || null;
    }
    const distance=p=>p.capture?Math.abs(Number(p.capture.slice(0,4))-data.year):Infinity;
    const nearest=list=>list.sort((a,b)=>distance(a)-distance(b))[0];
    if(codes.length===1){
      const same=nearest(options.filter(p=>p.team===codes[0]));
      if(same)return same;
    }
    // No uniform choice for a mixed year. With no club information at all,
    // a dated, labelled picture can identify the person, never the sample.
    const dated=options.filter(p=>p.team && distance(p)===0);
    return nearest(options.filter(p=>p.neutral && !p.team)) ||
      (!codes.length && new Set(dated.map(p=>p.team)).size===1 && dated[0]) || null;
  }
  function identityPhoto(d){
    if(positive(d.year) || d.pooledYears)return resolvePortrait(d);
    if(d.portraitYears?.length){
      return resolvePortrait({...d,...(d.portraitYears.length===1?{year:d.portraitYears[0]}:{pooledYears:d.portraitYears})});
    }
    return resolvePortrait(d,{identity:true});
  }
  function cardPhoto(data,series){
    if(!series)return resolvePortrait(data);
    const years=[...new Set(series.map(d=>d.year))];
    const team=series.every(d=>d.team===data.team)?data.team:null;
    // An explicit club conflict also overrides a single affiliation span.
    if(new Set(series.flatMap(d=>affiliation(d).codes)).size>1)
      return resolvePortrait({...data,team:null},{codes:[],neutral:true});
    if(years.length===1)return resolvePortrait({...data,team});
    return resolvePortrait({...data,team,pooledYears:years});
  }
  function rememberPhoto(selected,id,photo){
    // An ancillary nameplate in a multi-season comparison stays neutral
    // if any two independently selected photos disagree.
    selected.set(id,selected.has(id) && selected.get(id)!==photo?null:photo);
  }
  // Keep accent colors off text. Contrast against the actual primary fill.
  function monogram(t,abbr=t.code){
    const mark=el('strong','monogram',abbr),fill=color(t.color);
    const linear=fill.slice(1).match(/../g).map(hex=>{
      const s=parseInt(hex,16)/255;
      return s<=.04045?s/12.92:((s+.055)/1.055)**2.4;
    });
    const luminance=linear[0]*.2126+linear[1]*.7152+linear[2]*.0722;
    mark.style.backgroundColor=fill;
    mark.style.color=luminance>.179?'#000':'#fff';
    mark.style.borderBottomColor=color(t.accent);
    mark.title='Editorial monogram · club ID '+t.id;
    return mark;
  }
  // A dated record can only use a mark licensed for that same club and era.
  // Undated nameplates have their own explicitly supplied asset.
  function clubMark(t,abbr=t.code,year=null,surface='light'){
    const marks=Array.isArray(catalog.marks)?catalog.marks:[];
    const candidates=marks.filter(m=>m?.club_id===t.id && /^[a-f0-9]{64}$/.test(m.sha256) &&
      (year===null?m.first===null && m.last===null:positive(year) && m.first<=year && year<=m.last));
    for(const variant of ['cap','uniform','primary']){
      for(const background of [surface,'either',surface==='light'?'dark':'light']){
        const asset=candidates.find(m=>m.variant===variant && m.surface===background);
        if(!asset)continue;
        const image=el('img','club-mark '+(background==='either'?surface:background));
        image.alt=abbr;
        image.title=[abbr,year,variant,asset.credit].filter(Boolean).join(' · ');
        image.addEventListener('error',()=>image.replaceWith(monogram(t,abbr)),{once:true});
        image.src='/assets/marks/'+asset.sha256+'.png';
        return image;
      }
    }
    return monogram(t,abbr);
  }
  function seasonMark(team,year){
    const span=catalog['club-eras']?.[team.code]?.find(([start,end])=>start<=year && year<=end);
    return span?clubMark(team,span[2],year):null;
  }
  function identities(data,refs,selectedPhotos){
    const group=el('div','identities'),credits=photoCredits();
    for(const [i,d] of data.entries()){
      const card=el('section','identity-tag'),bio=el('div','bio');
      requireValue(short(d.name,90) && d.name);
      if(d.team){
        const t=club(d.team);
        requireValue(t && refs[i]==='team:'+t.code && !d.player && t.name===d.name);
        const code=clubMark(t);
        card.style.setProperty('--club',color(t.color));card.append(code);
        bio.append(el('div','kicker','Club'),el('h3','',d.name));
      }else{
        requireValue(positive(d.player) && refs[i]==='player:'+d.player);
        const player=selectedPhotos.has(d.player)?selectedPhotos.get(d.player):identityPhoto(d);
        card.append(credits.portrait(player,d.name));
        bio.append(el('div','kicker','Player'),el('h3','',d.name));
      }
      card.append(bio);group.append(card);
    }
    credits.appendTo(group);
    return group;
  }
  const scopeLabel=filters=>(filters || '').split(' · ').map(k=>
    k==='hit_into_play'?'Balls in play (incl. HR)':Object.hasOwn(pitchNames,k)?pitchNames[k]:k).join(' · ');
  // These are display names for complete server labels. Never infer a
  // statistic from an alias or omit a split from a compound label.
  const creditLabels={'total batting PA':'PA','total at bats':'At-bats','total batting hits':'Hits',
    'total home runs':'Home runs','total RBI':'RBI','total batting strikeouts':'Batting K',
    'total pitching strikeouts':'Pitching K','total pitching outs':'Pitching outs',
    'total earned runs':'Earned runs','total batters faced':'Batters faced'};
  function measureLabel(m){
    if(Object.hasOwn(creditLabels,m.label))return creditLabels[m.label];
    const event=m.label.match(/^row count · events=([a-z_]+)$/)?.[1];
    if(event)return event.replaceAll('_',' ')+' count';
    if(m.label===m.column && /^[a-zA-Z0-9_]+$/.test(m.label))return m.label.replaceAll('_',' ');
    return m.label;
  }
  function metricInfo(key,m){
    if(Object.hasOwn(metrics,key))return [...metrics[key],metrics[key][1]?2:0];
    requireValue(/^m[0-5]$/.test(key) && short(m.label,64) && short(m.unit,12) && Number.isInteger(m.places) && m.places>=0 && m.places<=5);
    return [measureLabel(m),m.unit,m.places];
  }
  function sample(m){
    if(!m.counts)return m.n==null?'':`n = ${number(m.n)}`;
    const {numerator,denominator,columns,multiplier=1}=m.counts;
    requireValue([numerator,denominator].every(n=>Number.isSafeInteger(n)&&n>=0) &&
      [1,27,100].includes(multiplier) && Array.isArray(columns) && columns.length===2 && columns.every(c=>short(c,80)));
    const scale=multiplier===1?'':multiplier+' × ';
    return `${scale}${number(numerator)} / ${number(denominator)}`;
  }
  function metric(key,m){
    requireValue((m.value===null || Number.isFinite(m.value)) && (m.n==null || Number.isSafeInteger(m.n) && m.n>=0));
    const [label,unit,places]=metricInfo(key,m), box=el('div','measure');
    const value=el('dd','value',number(m.value,places));
    if(m.value==null)value.title='Not measured';
    if(m.column)box.title=m.column+(m.sampleColumn?' · n: '+m.sampleColumn:'');
    if(unit)value.append(el('span','unit',unit));
    box.append(el('dt','',label),value);
    if((m.n!=null || m.counts) && key!=='pitch_rows')box.append(el('dd','sample',sample(m)));
    if(m.counts)box.title+=` · ${m.counts.columns.join(' / ')}`;
    return box;
  }
  function measures(data,spec){
    const stats=el('dl','measures');
    const keys=spec.metrics || Object.keys(data.metrics);
    requireValue(Array.isArray(keys) && keys.length>0 && keys.length<=6);
    for(const key of keys)stats.append(metric(key,data.metrics[key]));
    return stats;
  }
  function playerCard(data,spec,series,credits,photos){
    const pooled=data.year===null && !series && Array.isArray(data.pooledYears) && data.pooledYears.length>0 &&
      data.pooledYears.every((year,i,years)=>positive(year) && (!i || year>years[i-1]));
    requireValue(positive(data.player) && (positive(data.year) || pooled) && short(data.name,90) && short(data.role) && short(data.period));
    const who=catalog.players.players?.[data.player], wiki=catalog.identities[data.player];
    const name=wiki?.[0] || who?.name || data.name;
    const card=el('section','player'), side=el('div','identity'), bio=el('div','bio');
    const clubYear=affiliation(data), {codes}=clubYear, team=codes.length===1 && club(codes[0]);
    const player=cardPhoto(data,series);
    rememberPhoto(photos,data.player,player);
    if(team && !series)card.style.setProperty('--club',color(team.color));
    side.append(credits.portrait(player,name));
    const meta=el('div','kicker',series?'Player profile':data.role);
    if(codes.length===1 && !series){
      const mark=team && !pooled && seasonMark(team,data.year);
      const teamLink=link(mark?'':codes[0],clubYear.url);
      if(mark)teamLink.append(mark);
      meta.append(clubYear.scoped?'  /  Sample club · ':'  /  Season affiliation · ',teamLink);
    }
    const title=el('h3','',name);
    if(positive(data.rank) && !series)title.prepend(el('span','rank',String(data.rank).padStart(2,'0')+' '));
    bio.append(meta,title);
    const years=pooled?`Pooled · ${data.pooledYears.join(', ')}`:data.year;
    if(!series)bio.append(el('p','scope',[years,data.period,scopeLabel(data.filters)].filter(Boolean).join(' · ')));
    side.append(bio);card.append(side);
    if(series){
      // Only the portrait is shared. Every period retains its own role,
      // denominator, units and citation, even for two tables from one year.
      card.classList.add('player-profile');
      for(const row of series){
        requireValue(row.player===data.player && positive(row.year) && ['pitcher','batter'].includes(row.role));
        const line=el('div','profile-line'), heading=el('div');
        const team=club(row.team), mark=team && seasonMark(team,row.year);
        heading.append(el('div','kicker',[row.year,row.role,!mark && row.team,positive(row.rank) && `#${row.rank}`].filter(Boolean).join(' · ')),
          el('div','scope',[row.period,scopeLabel(row.filters)].filter(Boolean).join(' · ')),
          row.measurement?method({...row.measurement,metrics:row.metrics}):el('div','attribution',row.source));
        if(mark)heading.firstChild.prepend(mark);
        line.append(heading,measures(row,spec));card.append(line);
      }
    }else card.append(measures(data,spec));
    if(data.note)card.append(el('p','note',data.note));
    if(!series)card.append(data.measurement?method({...data.measurement,metrics:data.metrics}):el('div','attribution',data.source || 'Source unavailable'));
    return card;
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
    chart.append(el('div','attribution',[data.period,data.filters,`share & count of ${data.listed?'listed groups':'scoped rows'}`,data.source].filter(Boolean).join(' · ')));
    return chart;
  }
  function trend(data,key){
    const first=data[0];
    requireValue(data.length>=2 && data.length<=10 && data.every((d,i)=>
      d.player===first.player && d.role===first.role && d.filters===first.filters && d.period===first.period && positive(d.year) && (!i || d.year>data[i-1].year) && Number.isFinite(d.metrics[key].value)));
    const [label,unit,places]=metricInfo(key,first.metrics[key]),vals=data.map(d=>d.metrics[key].value);
    const hi=Math.max(...vals),lo=Math.min(...vals),delta=hi-lo||1;
    const fig=el('figure','trend');
    const subject=first.player===null ? first.name : catalog.identities[first.player]?.[0] || catalog.players.players?.[first.player]?.name || first.name;
    const title=[subject,first.role,first.team,scopeLabel(first.filters),label,unit].filter(Boolean).join(' · ');
    fig.append(el('figcaption','kicker',title));
    const samples=data.map(d=>sample(d.metrics[key]).replace('n = ','n='));
    const span=data.at(-1).year-first.year,step=Math.max(85,...samples.map(s=>s.length*8+8));
    const margin=Math.max(50,step/2),width=Math.max(390,Math.min(2400,span*step+2*margin));
    const plot=Boards.svg('svg',{viewBox:`0 0 ${width} 174`,role:'img','aria-label':`${title}. `+data.map((d,i)=>`${d.year}: ${vals[i]} ${samples[i]}`).join(', ')});
    plot.style.minWidth=width*.82+'px';
    plot.style.maxWidth=Math.min(660,width*1.25)+'px';
    const pts=data.map((d,i)=>[margin+(d.year-first.year)*(width-2*margin)/span,118-(vals[i]-lo)/delta*85]);
    plot.append(Boards.svg('path',{d:`M10 33H${width-10}M10 75H${width-10}M10 118H${width-10}`,stroke:'#d5d8d7','stroke-dasharray':'3 3'}));
    for(let i=1;i<pts.length;i++){
      const gap=data[i].year-data[i-1].year>1;
      plot.append(Boards.svg('polyline',{points:pts.slice(i-1,i+1).join(' '),stroke:'#1c344e','stroke-width':3,fill:'none',...(gap?{'stroke-dasharray':'5 6'}:{})}));
    }
    pts.forEach(([x,y],i)=>plot.append(Boards.svg('circle',{cx:x,cy:y,r:5,fill:'#a93f32',stroke:'white'}),
      Boards.svg('text',{x,y:y-13,'text-anchor':'middle','font-weight':700},number(vals[i],places)),
      Boards.svg('text',{x,y:148,'text-anchor':'middle'},data[i].year),
      Boards.svg('text',{x,y:168,'text-anchor':'middle','font-size':13},samples[i])));
    const viewport=el('div','trend-scroll');viewport.append(plot);
    const sources=new Map();
    for(const d of data){
      if(!sources.has(d.source))sources.set(d.source,[]);
      sources.get(d.source).push(d.year);
    }
    const basis=Array.from(sources,([source,years])=>sources.size===1?source:`${years.join(', ')}: ${source}`);
    if(span>data.length-1)basis.push('Dashed: intervening seasons not shown');
    fig.append(viewport,el('div','attribution',[first.period,...basis].join(' · ')));return fig;
  }
  function statistical(data,spec){
    const {metrics,display,periods,sources}=spec,lines=display==='lines',bars=display==='bars';
    requireValue((lines || bars || display==='scatter') && metrics.length>0 && metrics.length<=6 &&
      (lines || bars || metrics.length===2) && periods.length && periods.every(positive) && data.length<=120 &&
      metrics.every(m=>short(m.label,300) && short(m.definition,300) && short(m.unit||'',12)) &&
      data.every(d=>short(d.group,220) && (d.year==null?!lines:periods.includes(d.year)) && d.values.length===metrics.length &&
        d.values.every(v=>(v.value===null || Number.isFinite(v.value)) && (v.n==null || Number.isSafeInteger(v.n) && v.n>=0))));
    const fig=el('figure','statistical '+display),caption=el('figcaption');
    const describe=s=>s.split(' · ').map(tag=>{
      if(tag==='game type=R')return 'Regular season';
      if(tag==='stand=L' || tag==='stand=R')return `Bats ${tag.at(-1)}`;
      const pitch=tag.match(/^pitch type=([A-Z0-9]{1,4})$/)?.[1];
      return pitch && Object.hasOwn(pitchNames,pitch)?`${pitchNames[pitch]} (${pitch})`:tag;
    }).join(' · ');
    const tags=obj=>describe(Object.entries(obj||{}).map(([k,v])=>`${k.replaceAll('_',' ')}=${v}`).join(' · '));
    const title=m=>[m.label,m.unit].filter(Boolean).join(' · ');
    const group=d=>{
      const parts=d.group.split(' · '),code=parts.find(t=>t.startsWith('pitch type='));
      // The native pitch name and code often describe the same category.
      // Keep both when labels differ across records for the same code.
      if(code && parts.some(t=>t.startsWith('pitch name=')) &&
          new Set(data.filter(x=>x.group.split(' · ').includes(code)).map(x=>x.group.split(' · ').find(t=>t.startsWith('pitch name=')))).size===1)
        return describe(parts.filter(t=>!t.startsWith('pitch name=')).join(' · '));
      return describe(d.group);
    };
    const scope=d=>[d.rank && `#${d.rank}`,group(d),periods.length>1 && d.year].filter(Boolean).join(' · ') || (d.year?String(d.year):'Pooled');
    const label=m=>[title(m),tags(m.split)].filter(Boolean).join(' · ');
    const value=v=>number(v.value,Number.isInteger(v.value)?0:Math.abs(v.value)<1?4:2);
    const full=v=>[value(v),sample(v)].filter(Boolean).join(' · ');
    const years=periods.length>2 && periods.at(-1)-periods[0]===periods.length-1?`${periods[0]}–${periods.at(-1)}`:periods.join(', ');
    const selected=data.length<spec.total?`${data.length} of ${spec.total} returned groups`:`${data.length} returned groups`;
    const subtitle=(lines || bars)?(metrics.length===1?label(metrics[0]):title(metrics[0])):`y: ${label(metrics[1])}  /  x: ${label(metrics[0])}`;
    caption.append(el('div','kicker',lines?'Season comparison':bars?'Group comparison':'Group relationship'),
      el('strong','',subtitle),el('div','scope',[spec.grain.replaceAll('_',' '),`source years: ${years}`,tags(spec.scope),selected].filter(Boolean).join(' · ')));
    if(spec.subject?.name){
      const who=el('div','chart-subject',spec.subject.name);
      const team=spec.subject.year && club(spec.subject.team);
      const mark=team && seasonMark(team,spec.subject.year);
      if(mark)who.prepend(mark);
      caption.prepend(who);
    }
    fig.append(caption);
    const points=data.flatMap(d=>d.values.map((v,i)=>({d,v,i,name:[group(d),tags(metrics[i].split)].filter(Boolean).join(' · ')})));
    const interval=v=>lines && spec.interval && Number.isFinite(v.low) && Number.isFinite(v.high)
      && v.value!=null && v.low<=v.value && v.high>=v.value;
    const values=points.filter(p=>p.v.value!=null).flatMap(({v})=>interval(v)?[v.value,v.low,v.high]:[v.value]);
    requireValue(values.length>=2);
    const inks=['#172f50','#ad3729','#267361','#845387','#926116','#3972a3'];
    let gaps=false;
    if(bars){
      const list=el('div','bars-list'),lo=Math.min(0,...values),span=Math.max(0,...values)-lo || 1;
      for(const {d,v,i} of points){
        const row=el('div','group-bar'),track=el('div','bar'),mark=el('div');
        mark.style.backgroundColor=inks[i];mark.style.width=Math.abs(v.value??0)/span*100+'%';
        mark.style.marginLeft=(Math.min(v.value??0,0)-lo)/span*100+'%';track.append(mark);
        row.append(el('span','',[scope(d),tags(metrics[i].split)].filter(Boolean).join(' · ')),track,el('b','',value(v)),el('span','sample',sample(v)));
        list.append(row);
      }
      if(Array.isArray(spec.gameday_zones) && spec.gameday_zones.length===data.length){
        const cells=data.map((row,i)=>({zone:spec.gameday_zones[i],n:row.values[0].value}));
        const map=render({v:1,kind:'zones',refs:['map'],compact:true},{map:{
          cells,mode:'aggregate',scope:'Returned groups only',unclassified:cells.find(c=>c.zone==null)?.n}});
        if(!map.classList.contains('unavailable'))fig.append(map);
      }
      fig.append(list);
    }else{
      const xvals=data.map(d=>lines?d.year:d.values[0].value),yvals=lines?values:data.map(d=>d.values[1].value);
      requireValue(xvals.every(Number.isFinite) && yvals.every(Number.isFinite));
      const range=arr=>{const a=Math.min(...arr),b=Math.max(...arr);return a===b?[a-1,b+1]:[a,b];};
      const [left,right]=range(xvals),[bottom,top]=range(yvals);
      const axis=(x,span)=>String(Number(x.toFixed(Math.min(10,Math.max(0,2-Math.floor(Math.log10(span)))))));
      const X=v=>92+456*(v-left)/(right-left),Y=v=>205-180*(v-bottom)/(top-bottom);
      const plot=Boards.svg('svg',{viewBox:'0 0 600 248',role:'img','aria-label':subtitle+'. Values and samples in the table below.'});
      for(let i=0;i<5;i++){
        const y=25+45*i;
        plot.append(Boards.svg('path',{d:`M87 ${y}H558`,stroke:'#c9ccc6','stroke-dasharray':'3 3'}),
          Boards.svg('text',{x:79,y:y+5,'text-anchor':'end'},axis(top-(top-bottom)*i/4,top-bottom)));
      }
      const xticks=lines?[...new Set(xvals)]:Array.from({length:5},(_,i)=>left+(right-left)*i/4);
      let prior=-Infinity;
      for(const tick of xticks){
        const x=X(tick);
        if(lines && tick!==right && (x-prior<48 || X(right)-x<48))continue;
        plot.append(Boards.svg('text',{x,y:233,'text-anchor':'middle'},lines?String(tick):axis(tick,right-left)));prior=x;
      }
      const dot=(x,y,ink,tip)=>{
        const point=Boards.svg('circle',{cx:x,cy:y,r:5,fill:ink,stroke:'#fffefa',opacity:lines?1:.76});
        point.append(Boards.svg('title',{},tip));plot.append(point);
      };
      if(lines){
        const groups=new Map(),legend=el('div','series-key');
        for(const p of points){
          const key=JSON.stringify([p.d.group,p.i]);
          if(!groups.has(key))groups.set(key,[]);
          if(p.v.value!=null)groups.get(key).push(p);
        }
        requireValue(groups.size<=inks.length);
        for(const [j,series] of [...groups.values()].entries()){
          requireValue(series.length>=2);
          const ink=inks[j],last=series.at(-1),entry=el('span','',`${last.name || 'Observed'} · ${last.d.year}: ${value(last.v)}`);
          entry.style.borderColor=ink;legend.append(entry);
          let previous;
          for(const {d,v,name} of series){
            const x=X(d.year),y=Y(v.value);
            requireValue(!previous || d.year>previous.year);
            if(previous && d.year>previous.year+1)gaps=true;
            if(previous)plot.append(Boards.svg('line',{x1:previous.x,y1:previous.y,x2:x,y2:y,stroke:ink,'stroke-width':2.8,
              ...(d.year>previous.year+1?{'stroke-dasharray':'5 5'}:{})}));
            if(interval(v)){
              const a=Y(v.high),b=Y(v.low);
              plot.append(Boards.svg('path',{d:`M${x} ${a}V${b} M${x-6} ${a}h12 M${x-6} ${b}h12`,
                stroke:ink,'stroke-width':2}));
            }
            dot(x,y,ink,`${d.year} ${name}: ${full(v)}`);previous={x,y,year:d.year};
          }
        }
        fig.append(legend);
      }else for(const d of data)dot(X(d.values[0].value),Y(d.values[1].value),inks[1],`${scope(d)}: ${d.values.map(full).join(' / ')}`);
      const frame=el('div','trend-scroll');frame.append(plot);fig.append(frame);
    }
    const details=el('details'),table=el('table'),header=el('tr');
    header.append(el('th','','Group'),...metrics.map(m=>el('th','',label(m))),el('th','','Source'));table.append(header);
    for(const [i,d] of data.entries()){
      const row=el('tr'),src=sources[spec.refs[i].split(':')[0]];
      requireValue(short(src));
      row.append(el('td','',scope(d)),...d.values.map(v=>el('td','',[v.value??'—',sample(v),interval(v)?`[${v.low}, ${v.high}]`:''].filter(s=>s!=='').join(' · '))),el('td','',src));table.append(row);
    }
    details.append(el('summary','','Values, samples & definitions'),table);
    for(const m of metrics)details.append(el('small','',`${m.column}: ${m.definition}`));
    for(const clause of spec.clauses)details.append(el('small','',clause));
    const spans=Object.values(spec.coverage||{});
    if(spans.length)details.append(el('small','',`Observed regular-season source spans, not a census: ${spans.map(s=>s.join(' – ')).join(', ')}`));
    const note=[...Object.values(sources),points.some(p=>interval(p.v)) && spec.interval,gaps && 'Dashed: intervening seasons not shown',points.some(p=>p.v.value==null) && '—: missing measurement'].filter(Boolean).join(' · ');
    fig.append(el('div','attribution',note),details);return fig;
  }
  function axes(art,heat,personal){
    // Label the reference box, not the outer edges of the density window.
    const {left,bottom,width,height}=catalog.templates.zone;
    const x0=heat?left:left-width/2,y0=heat?bottom:bottom+height/3;
    art.setAttribute('viewBox',heat?'48 27 355 364':'-61 5 557 480');
    const ticks=Boards.svg('g',{'font-size':heat?15:19,'font-weight':650,fill:'#142d47'});
    const tick=(x,y,text,anchor)=>ticks.append(Boards.svg('text',{x,y,'text-anchor':anchor},text));
    for(let i=0;i<3;i++){
      const x=left+i*width/2,y=bottom-i*height/2;
      ticks.append(Boards.svg('path',{d:`M${x} ${y0}v6M${x0} ${y}h-6`,stroke:'#142d47','stroke-width':2}));
      tick(x,y0+25,['−8.5','0','+8.5'][i],'middle');
      tick(x0-10,y+6,personal?`${50*i}%`:String(1.5+i),'end');
    }
    tick(left+width/2,y0+49,'plate_x (in) →','middle');
    tick(x0-10,bottom-height-18,personal?'↑ z (%)':'↑ z (ft)','end');
    art.append(ticks);
  }
  function locations(data,spec){
    const display=spec.display,heat=display==='heat',zone=data[0].zone;
    requireValue(data.length<=6 && ['heat','density','scatter'].includes(display) && ['fixed','personal'].includes(zone));
    const cells=d=>heat?d.cells:d.density, sum=a=>a.reduce((s,n)=>s+n,0);
    for(const d of data){
      requireValue(d.zone===zone && positive(d.located) && d.n>=d.located && d.located>=d.window && d.window>=d.inside &&
        d.inside===sum(d.cells) && d.window===sum(d.density) && short(d.label,640));
    }
    // Normalize to ALL located pitches per group, never to its nine cells.
    const peak=Math.max(...data.flatMap(d=>cells(d).map(n=>n/d.located)));
    const max=spec.sharedMax??peak;
    requireValue(Number.isFinite(max) && max>=peak && max<=1);
    const fig=el('figure','locations'),pair=el('div','pair');
    const name={heat:'Zone grid',density:'Location density',scatter:'Binned scatter'}[display];
    const frame=zone==='fixed'?'Fixed reference · 1.5–3.5 ft high':'Personalized · each pitch’s recorded bottom to top';
    const page=spec.pages?` · ${spec.page}/${spec.pages}`:'';
    fig.append(el('div','kicker',`${name}${page}  /  ${spec.synthetic?'Synthetic counts':'Measured centers'} · catcher’s view`),el('h3','',frame));
    for(const d of data){
      const panel=el('section'), title=el('h4','',d.label);
      const spec={v:1,view:'zone',mode:'measured',title:d.label};
      const art=Boards.draw(spec,catalog.templates,null,[{type:'heat',layout:display,ink:'brick',cells:cells(d),total:d.located,max}]);
      axes(art,heat,zone==='personal');
      const stats=el('div','zone-stats');
      stats.append(el('b','',number(100*d.inside/d.located,1)+'% in zone'),` · ${number(d.inside)} of ${number(d.located)} located`);
      const details=el('details'), summary=el('summary','',`${number(d.n)} pitches · ${d.source}`);
      const values=el('pre','');
      const cols=heat?3:12;
      values.textContent=Array.from({length:heat?3:9},(_,i)=>cells(d).slice(i*cols,i*cols+cols).map(n=>String(n).padStart(5)).join(' ')).join('\n');
      details.append(summary,'Counts · top row first, left to right',values);
      panel.append(title,art,stats,el('div','sample',`${number(d.located-d.inside)} outside · ${number(d.n-d.located)} unlocated`+
        (heat?'':` · ${number(d.located-d.window)} beyond plot`)),details);pair.append(panel);
    }
    const symbol=display==='scatter'?'Circle area':'Shading';
    const planes=new Set(data.map(d=>d.plane));
    const plane=planes.has('mixed') || planes.size>1?'Mixed crossing planes: front through 2025, middle since 2026. ':
      planes.has('middle')?'Middle of plate. ':planes.has('front')?'Front of plate. ':'';
    const caption=el('figcaption','attribution',`${symbol} · ${heat?'cell':'bin'} share of each group’s located pitches, common scale 0–${number(100*max,2)}%. `+
      (heat?'Counts and shares. ':'12 × 9 bins, one sixth of zone width and height. Not individual dots. ')+
      plane+'x increases right, z up · 17 in across, left and bottom edges included, right and top excluded. Not calls or flight paths.');
    fig.append(pair,caption);return fig;
  }
  function board(spec,artifacts){
    const park=spec.venue!=null?venue(spec.venue):null;
    requireValue(short(spec.title,120) && (spec.venue==null || park));
    if(spec.season!=null)requireValue(park?.season===spec.season && club(park.team)?.id===spec.team);
    const fig=el('figure','diagram');
    const source=spec.mode==='measured'?artifacts[spec.ref]:null;
    if(spec.mode==='measured')requireValue(short(source.source) && source.source && source.view===spec.view && (source.venue??null)===(spec.venue??null));
    const art=Boards.draw(spec,catalog.templates,park,source?.marks);
    const caption=el('figcaption');
    const status={illustrative:'Illustration · not tracking data',measured:'Measured locations · schematic base',schematic:'Schematic · not surveyed'};
    caption.append(el('div','kicker',status[spec.mode]),el('h3','',spec.title));
    if(spec.text)caption.append(el('p','',spec.text));
    if(spec.view==='field' && spec.mode==='illustrative' && spec.focus){
      const key=[];
      if(spec.phase==='alignment')key.push('Pre-pitch alignment');
      if(spec.phase==='play')key.push('Play in progress');
      if(Number.isInteger(spec.outs))key.push(spec.outs===1?'1 out at start':spec.outs+' outs at start');
      if(spec.marks.some(m=>m.type==='runner'))key.push('□ Runner');
      if(spec.marks.some(m=>m.type==='marker'))key.push('● Fielder start');
      if(spec.marks.some(m=>m.action==='run'))key.push('Dashed → run');
      if(spec.marks.some(m=>m.action==='move'))key.push('Dotted › move');
      if(spec.marks.some(m=>m.action==='throw'))key.push('Solid → throw');
      if(key.length)caption.append(el('small','',key.join(' · ')));
    }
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
    requireValue(team && spec.team===team.id && team.venue===p.id && (spec.season==null || spec.season===p.season));
    const box=el('section','park-profile'),panel=el('div','park-text');
    const clubLine=el('div','team'),code=clubMark(team,team.code,p.season);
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
  // The team number is stable. A dated display name need not be the
  // 2025 name in the park atlas. All artwork here is ordinary typography.
  function clubHeader(d,badge=false){
    const t=club(d.team);
    requireValue(t && d.teamId===t.id && short(d.name,90) && /^[A-Z]{2,3}$/.test(d.abbreviation) &&
      (d.year==null?t.name===d.name:positive(d.year)));
    const header=el('div',badge?'club-heading badge':'club-heading');
    header.append(clubMark(t,d.abbreviation,d.year));
    const who=el('div','bio');
    if(!badge)who.append(el('div','kicker',[d.year,'Club '+d.teamId].filter(Boolean).join(' · ')));
    who.append(el(badge?'strong':'h3','',[d.name,badge && d.year].filter(Boolean).join(' · ')));
    header.append(who);return header;
  }
  function seasonLabel(row){
    if(row.year)return String(row.year);
    return row.years?.length?'Pooled · '+row.years.join(', '):'';
  }
  function method(row,members=[]){
    const info=el('details','binding');
    const citation=row.source?.match(/^\[\d+\]/)?.[0];
    const heading=[seasonLabel(row),citation].filter(Boolean).join(' · ');
    info.append(el('summary','',['Source & method',heading].filter(Boolean).join(' · ')));
    info.append(el('div','',[row.source,row.grain,!members.length && row.group,...row.clauses].filter(Boolean).join(' · ')));
    for(const stat of Object.values(row.metrics)){
      if(stat.definition)info.append(el('div','',stat.column+' = '+stat.definition));
    }
    for(const d of members)info.append(el('div','',d.slot+' · '+d.measurement.group));
    return info;
  }
  function boundMeasures(row,shared=false){
    const group=el('div','bound-measures');
    if(Object.keys(row.metrics).length)group.append(measures(row,{}));
    if(!shared)group.append(method(row));
    return group;
  }
  function sameMethod(data){
    // Sharing a source alone does not imply equal scopes or expressions.
    const signature=m=>JSON.stringify([m.source,m.grain,m.year,m.years,m.scope,m.clauses,
      Object.values(m.metrics).map(stat=>[stat.column,stat.definition,stat.unit,stat.label])]);
    return data.every(d=>d.measurement && signature(d.measurement)===signature(data[0].measurement));
  }
  function teamCard(data,spec){
    const d=data[0], badge=spec.display==='badge';
    requireValue(data.length===1 && spec.refs[0]==='team:'+d.team && (badge || spec.display==='card'));
    const card=el('section',badge?'club-card compact-club':'club-card');
    card.append(clubHeader(d,badge));
    if(d.note){requireValue(short(d.note,96));card.append(el('p','note',d.note));}
    if(d.measurement)card.append(boundMeasures(d.measurement));
    return card;
  }
  function batterPortrait(d,spec){
    if(d.nameOnly)return null;
    const year=d.measurement?.year ?? spec.year,team=spec.team?.team || d.measurement?.team;
    if(positive(year))return resolvePortrait({...d,year,team});
    if(d.measurement?.years?.length)return resolvePortrait({...d,team,pooledYears:d.measurement.years});
    return identityPhoto(d);
  }
  function battingOrder(data,spec,selectedPhotos){
    const labels={recorded:'Recorded starting order',hypothetical:'Hypothetical batting order',proposed:'Proposed batting order'};
    requireValue(Object.hasOwn(labels,spec.mode) && data.length===9 && new Set(spec.refs).size===9);
    const recorded=spec.mode==='recorded',shared=sameMethod(data),credits=photoCredits();
    const box=el('section','batting-order'),head=el('div','order-heading');
    requireValue(!recorded || spec.team && spec.game && !spec.vs);
    const title=labels[spec.mode]+(spec.vs?' · vs '+spec.vs+'HP':'');
    head.append(el('h3','',title));
    if(spec.team)head.append(clubHeader(spec.team,true));
    else if(spec.year)head.append(el('strong','',spec.year));
    box.append(head);
    if(recorded){
      const g=spec.game;
      box.append(el('div','order-status',['Retrosheet',g.gid,g.game_date,
        g.game_number?'Game '+g.game_number:null,g.game_pk?'Game ID '+g.game_pk:null,
        g.completeStart?'Full start · one participant per slot':null].filter(Boolean).join(' · ')));
    }else{
      const status=[];
      if(data.some(d=>d.position))status.push('Proposed positions');
      if(shared){
        const m=data[0].measurement;
        const gameType={R:'Regular season',S:'Spring training',F:'Wild Card',D:'Division Series',L:'League Championship Series',W:'World Series'};
        const hand=m.scope?.p_throws;
        status.push([!spec.year && seasonLabel(m),gameType[m.scope?.game_type],hand && 'Stats vs '+hand+'HP'].filter(Boolean).join(' · '));
      }
      if(spec.vs && data.some(d=>d.measurement && Object.keys(d.measurement.metrics).length && !d.measurement.scope?.p_throws))
        status.push('Statistics may include both pitching hands');
      if(data.some(d=>d.observedSide))status.push('Batting side in sample');
      box.append(el('div','order-status',status.filter(Boolean).join(' · ')));
    }
    const list=el('ol','batting-slots'),positions=new Set(),photos=new Map();
    list.setAttribute('aria-label',title);list.setAttribute('role','list');
    for(const [i,d] of data.entries()){
      requireValue(d.slot===i+1 && short(d.name,90) && d.name && (!recorded || d.measurement?.grain==='logs'));
      if(d.nameOnly)requireValue(!recorded && !spec.team && !spec.year && !d.measurement && !d.role &&
        d.player==null && /^supplied:\d+$/.test(spec.refs[i]));
      else requireValue(positive(d.player) && spec.refs[i]==='player:'+d.player);
      const slot=el('li','batter'),num=el('span','slot',String(d.slot).padStart(2,'0'));
      num.setAttribute('aria-hidden','true');
      // A later photograph in another uniform can mislead on a dated
      // lineup. Prefer that club, a neutral photo, or the silhouette.
      const player=batterPortrait(d,spec);
      if(d.measurement)photos.set(d.player,player);
      slot.append(num,credits.portrait(player,d.name));
      const bio=el('div','bio');
      const name=el('strong','batter-name',d.name);
      if(!d.nameOnly)name.title='MLBAM '+d.player;
      bio.append(name);
      if(d.nameOnly)bio.append(el('small','attribution','Supplied name · exact identity unresolved'));
      if(d.position){
        requireValue(['C','1B','2B','3B','SS','LF','CF','RF','P','DH'].includes(d.position) &&
          !positions.has(d.position) && (!recorded || d.position==='DH'));
        positions.add(d.position);
        requireValue(!(positions.has('P') && positions.has('DH')));
        bio.append(el('span','batter-position',d.position));
      }
      if(d.observedSide){
        requireValue(d.measurement && ['L','R'].includes(d.observedSide));
        bio.append(el('span','batter-side','Batted '+d.observedSide));
      }
      if(d.role){requireValue(!recorded && short(d.role,96));bio.append(el('p','note',d.role));}
      slot.append(bio);
      if(d.measurement && (!shared || Object.keys(d.measurement.metrics).length))
        slot.append(boundMeasures(d.measurement,shared));
      list.append(slot);
    }
    box.append(list);
    if(shared)box.append(method(data[0].measurement,data));
    credits.appendTo(box);
    for(const [id,photo] of photos)rememberPhoto(selectedPhotos,id,photo);
    return box;
  }
  // Optional browser implementations. The desk and examples share these modules.
  // Server selectors, reviewed records and request-bound placement stay independent.
  let extensions;
  function library(){
    const helpers={el,catalog,number,color,pitchNames,render,club,clubHeader,clubMark,affiliation,
      photoCredits,identityPhoto,resolvePortrait,measures,requireValue};
    return extensions??=Object.assign(Object.create(null),...[globalThis.ScorecardViews,
      globalThis.FieldViews,globalThis.PitchViews].filter(Boolean).map(create=>create(helpers)));
  }
  function render(spec,artifacts={},selectedPhotos=new Map()){
    try{
      requireValue(spec?.v===1);
      if(spec.kind==='board')return board(spec,artifacts);
      if(spec.kind==='park')return profile(spec);
      requireValue(Array.isArray(spec.refs) && spec.refs.length>0 && spec.refs.length<=(spec.kind==='chart'?120:10));
      const data=spec.refs.map(ref=>{requireValue(typeof ref==='string' && Object.hasOwn(artifacts,ref));return artifacts[ref];});
      if(spec.kind==='lineup'){
        // Validate the entire order before deriving any shorter view. Preserve
        // individual method details and qualifications when they differ.
        const order=battingOrder(data,spec,selectedPhotos);
        try{
          if(spec.display==='compact' && data.every(d=>!d.role && !d.observedSide) &&
              (sameMethod(data) || data.every(d=>!d.measurement))){
            const rows=data.map(d=>({...d,unresolved:d.nameOnly,metrics:d.measurement?.metrics}));
            const card=library().orders({compact:true},[{
              mode:spec.mode,title:spec.mode==='recorded'?'Starting order':'Batting order',
              side:spec.vs && 'vs '+spec.vs+'HP',team:spec.team?.team,year:spec.year,
              order:rows,scope:order.querySelector('.order-status')?.textContent
            }]);
            if(sameMethod(data))card.firstChild.append(method(data[0].measurement,data));
            return card;
          }
          if(spec.display==='alignment' && spec.mode!=='recorded' &&
              data.every(d=>d.position && !d.nameOnly)){
            const assignments=data.filter(d=>d.position!=='DH').map(({position,player,name})=>({position,player,name}));
            const scope=assignments.length===8?'DH bats only · pitcher outside the batting nine':'';
            order.append(library().alignment({},[{mode:'proposed',scope,assignments}]));
          }
        }catch{ /* An optional layout failure leaves the checked order intact. */ }
        return order;
      }
      if(spec.kind==='team')return teamCard(data,spec);
      if(spec.kind==='identity')return identities(data,spec.refs,selectedPhotos);
      if(spec.kind==='locations')return locations(data,spec);
      if(spec.kind==='chart')return statistical(data,spec);
      if(spec.kind==='mix')return mix(data[0]);
      if(spec.kind==='trend')return trend(data,spec.metric);
      if(spec.kind!=='players'){
        const view=library()[spec.kind];
        requireValue(typeof view==='function');
        return view(spec,data);
      }
      if(spec.display==='profile' && data.every(d=>positive(d.year) && positive(d.player))){
        try{
          const files=library().profile(spec,data);
          data.forEach((d,i)=>{
            const card=files.children[i];
            if(d.rank)card.querySelector('.bio').prepend(el('span','kicker','Rank '+d.rank));
            if(d.measurement)card.append(method({...d.measurement,metrics:d.metrics}));
            rememberPhoto(selectedPhotos,d.player,cardPhoto(d));
          });
          return files;
        }catch{ /* Fall through to the ordinary statistical card. */ }
      }
      const group=el('div',spec.compact && !spec.profile?'lineup compact':'lineup');
      const credits=photoCredits(),photos=new Map();
      if(spec.profile){
        const latest=data.reduce((a,b)=>a.year>b.year?a:b);
        group.append(playerCard(latest,spec,data,credits,photos));
      }else for(const row of data)group.append(playerCard(row,spec,null,credits,photos));
      credits.appendTo(group);
      for(const [id,photo] of photos)rememberPhoto(selectedPhotos,id,photo);
      return group;
    }catch{return el('small','unavailable','Visual unavailable · check the underlying data.');}
  }
  async function attach(card,observations){
    if(observations.length>6 || !observations.every(row=>row?.scope && Number.isFinite(row.value)))return; // Keep the evidence table for large or incomplete sets.
    const slot=el('div','native');card.answerBody.after(slot);
    await load();
    const data=observations.map(observation),refs=Object.keys(data);
    const players=render({v:1,kind:'players',refs,compact:refs.length>2},data);
    if(players.className!=='unavailable'){
      slot.append(players);card.onVisual?.('players',refs.length);portraits(card,players);
    }else card.onVisual?.('players',0,'renderer rejected observations');
    for(const ref of refs){
      if(data[ref].breakdown?.length>1){
        const chart=render({v:1,kind:'mix',refs:[ref]},data);
        if(chart.className!=='unavailable'){slot.append(chart);card.onVisual?.('mix',1);}
      }
    }
  }
  function portraits(card,view){
    if(!card.onVisual)return;
    for(const box of view.querySelectorAll('.portrait')){
      const img=box.querySelector('img');
      if(!img)card.onVisual('portrait',0,'no matched photo · silhouette');
      else img.addEventListener('error',()=>card.onVisual('portrait',0,'image failed · silhouette'));
    }
  }
  async function place(card,data){
    const plan=data.presentation;
    if(plan?.v!==1 || plan.request!==data.request || !Array.isArray(plan.items)){
      card.onVisual?.('plan',0,'stale or invalid presentation');return;
    }
    const body=card.answerBody,blocks=body.classList.contains('analysis')?[...body.children]:[body];
    if(!blocks.length || !plan.items.length)return;
    await load();
    const slots=new Map(),items=plan.items.slice(0,6),prepared=new Map(),selectedPhotos=new Map();
    // A nameplate may precede the measured component. Prepare both kinds
    // of scoped card first without changing the editor's anchors or order.
    for(const item of items){
      if(!['lineup','players'].includes(item?.spec?.kind))continue;
      try{
        const records=Object.fromEntries(Object.entries(item.records).map(([k,r])=>[k,r.observation?observation(r.observation):r]));
        prepared.set(item,render(item.spec,records,selectedPhotos));
      }catch{ /* The normal placement pass reports a malformed item. */ }
    }
    for(const [index,item] of items.entries()){
      let kind='component';
      try{
        const spec=item.spec;
        kind=spec.kind==='board'?spec.view:spec.kind==='locations'?spec.display:spec.kind==='chart'?
          {lines:'trend',bars:'bars',scatter:'relationship'}[spec.display]:spec.kind;
        if((spec.kind==='board' || spec.kind==='locations' || spec.kind==='park') && !catalog.templates?.zone ||
           (spec.kind==='park' || spec.venue!=null) && !catalog.parks?.parks){
          card.onVisual?.(kind,0,'drawing catalog unavailable');continue;
        }
        const records=Object.fromEntries(Object.entries(item.records).map(([k,r])=>[k,r.observation?observation(r.observation):r]));
        const view=prepared.get(item) ?? render(item.spec,records,selectedPhotos);
        if(view.className==='unavailable'){card.onVisual?.(kind,0,'renderer rejected component');continue;}
        const anchor=blocks[item.after-1] || blocks.at(-1);
        if(!slots.has(anchor)){
          const slot=el('div','native');anchor.after(slot);slots.set(anchor,slot);
        }
        slots.get(anchor).append(view);
        // Preserve the plain order if rendering failed. Only an exact
        // match to the canonical first paragraph can be redundant.
        if(spec.kind==='lineup' && anchor===blocks[0] && anchor.tagName==='P'){
          const order=spec.refs.map((key,i)=>{
            const d=records[key];
            return '①②③④⑤⑥⑦⑧⑨'[i]+' '+d.name+(d.position?' ('+d.position+')':'');
          }).join(' · ');
          if(anchor.textContent===order)anchor.hidden=true;
        }
        const refs=['identity','players','locations'].includes(spec.kind)?spec.refs:null;
        const count=spec.kind==='chart'?spec.units??1:refs?.length??1;
        card.onVisual?.(kind,count,null,refs,index);
        if(['identity','players','lineup','profile','scoreboard','orders','changes'].includes(spec.kind))portraits(card,view);
      }catch{card.onVisual?.(kind,0,'invalid binding or placement');}
    }
  }
  return {render,attach,place,load,el,read,observation,resolvePortrait,photoCredits};
})();
