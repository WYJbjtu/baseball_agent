'use strict';
// View records are already resolved by their caller. No source reads, joins by
// name, or guesses about clubs, game state, slot order or statistical scope.
globalThis.ScorecardViews=({el,catalog,club,clubHeader,clubMark,affiliation,photoCredits,
  identityPhoto,resolvePortrait,measures,requireValue,render})=>{
  const join=(...fields)=>fields.filter(x=>x!=null && x!=='').join(' · ');
  function dated(code,year){
    const t=club(code);
    const span=catalog['club-eras']?.[code]?.find(([a,b])=>a<=year && year<=b);
    return t && span?{team:code,teamId:t.id,year,name:span[3],abbreviation:span[2]}:null;
  }
  function teamLabel(code,year){
    const team=dated(code,year);
    return team?clubHeader(team,true):el('strong','',join(code,year));
  }
  function directory(spec,[{year}]){
    const list=el('div','club-grid');
    for(const t of catalog.parks.teams){
      const d=dated(t.code,year);
      if(!d)continue;
      const ref='team:'+t.code;
      const card=render({v:1,kind:'team',display:'card',refs:[ref]},{[ref]:d});
      for(const [start,end,abbr,name] of catalog['club-eras'][t.code]){
        if(end<year)card.append(el('div','scope',join(start+'–'+end,abbr,name)));
      }
      list.append(card);
    }
    requireValue(list.children.length);
    return list;
  }
  function profile(spec,rows){
    const group=el('div','player-files '+(spec.compact?'brief':'full')),credits=photoCredits();
    for(const d of rows){
      requireValue(d.name);
      const card=el('section','player'),side=el('div','identity'),bio=el('div','bio');
      const clubs=d.year?(d.clubs??(d.proposed?[]:affiliation(d).codes)):[];
      const photo=d.proposed?resolvePortrait(d,{neutral:true}):clubs.length?
        resolvePortrait(d,{codes:clubs}):identityPhoto(d);
      side.append(credits.portrait(photo,d.name));
      if(d.candidate)bio.append(el('div','kicker',d.candidate));
      bio.append(el('h3','',d.name));
      const context=join(d.year,d.period,d.filters,d.role);
      if(context)bio.append(el('div','scope',context));
      side.append(bio);card.append(side);
      if(clubs.length){
        const strip=el('div','file-clubs');
        strip.append(el('span','kicker',d.proposed?'Proposed club':d.team?'Sample club':'Season affiliation'));
        for(const code of clubs){
          const team=dated(code,d.year);
          if(!team){strip.append(el('strong','',code));continue;}
          const t=club(code);
          if(clubs.length===1)card.style.setProperty('--club',t.color);
          const tag=el('span','file-team');
          tag.append(clubMark(t,team.abbreviation,d.year),el('strong','',team.name));
          strip.append(tag);
        }
        card.append(strip);
      }
      const facts=join(d.position,d.experience && 'Also played '+d.experience,d.bats && 'Bats '+d.bats,d.throws && 'Throws '+d.throws);
      if(facts)card.append(el('div','file-facts',facts));
      if(d.metrics && Object.keys(d.metrics).length)card.append(measures(d,{}));
      if(d.source)card.append(el('div','attribution',d.source));
      group.append(card);
    }
    credits.appendTo(group);return group;
  }

  const mode=d=>{
    const names={recorded:'Recorded',proposed:'Proposed',hypothetical:'Hypothetical',synthetic:'Synthetic'};
    requireValue(Object.hasOwn(names,d.mode));
    return names[d.mode];
  };
  const sides=['away','home'];
  function orders(spec,rows){
    const group=el('div','order-pair'),credits=photoCredits();
    for(const d of rows){
      const order=el('section','order-sheet'),head=el('div','order-heading');
      const t=club(d.team);
      if(t && dated(d.team,d.year))order.style.setProperty('--club',t.color);
      const label=join(mode(d),d.side,d.title || 'Batting order');
      head.append(el('h3','',label));
      if(d.team)head.append(teamLabel(d.team,d.year));
      order.append(head);
      if(d.scope)order.append(el('div','order-status',d.scope));
      const list=el('ol','order-list');
      list.setAttribute('aria-label',label);
      for(const p of d.order){
        const row=el('li','order-row'),bio=el('div','bio');
        row.append(el('span','slot',p.slot??'—'));
        if(!spec.compact){
          const photo=p.player && !p.unresolved && (d.mode==='recorded'?
            resolvePortrait({...p,team:d.team,year:d.year}):identityPhoto(p));
          row.append(credits.portrait(photo,p.name));
        }
        bio.append(el('strong','',p.name || 'Open slot'));
        if(p.unresolved)bio.append(el('div','scope','Identity unresolved'));
        row.append(bio);
        if(p.position)row.append(el('span','order-position',p.position));
        if(p.metrics && Object.keys(p.metrics).length)row.append(measures(p,{}));
        list.append(row);
      }
      order.append(list);
      if(d.source)order.append(el('div','attribution',d.source));
      group.append(order);
    }
    credits.appendTo(group);return group;
  }
  function linescore(d){
    const wrap=el('div','inning-scroll'),table=el('table','innings'),head=el('tr');
    wrap.tabIndex=0;
    const n=Math.max(...sides.map(s=>d[s].innings?.length??0));
    const totals=[['R','runs'],['H','hits'],['E','errors']].filter(([,k])=>sides.some(s=>d[s][k]!=null));
    table.append(el('caption','sr','Runs by inning and supplied game totals'));
    const row=(tag,value,cls='')=>el(tag,cls,String(value??'—'));
    head.append(row('th','Club'));
    for(let i=1;i<=n;i++)head.append(row('th',i));
    for(const [key] of totals)head.append(row('th',key,'total'));
    table.append(head);
    for(const side of sides){
      const team=d[side],tr=el('tr');
      tr.append(row('th',dated(team.team,d.year)?.abbreviation || team.team));
      for(let i=0;i<n;i++)tr.append(row('td',team.innings?.[i]));
      for(const [,key] of totals)tr.append(row('td',team[key],'total'));
      table.append(tr);
    }
    wrap.append(table);return wrap;
  }
  function scoreboard(spec,[d]){
    const box=el('section','game-board'+(spec.compact?' condensed':'')),head=el('div','game-head');
    head.append(el('strong','',join(mode(d),d.competition)),el('span','',join(d.date||d.year,d.park)));
    box.append(head);
    const status=join(d.status,d.inning);
    if(status)box.append(el('div','game-status',status));
    const starts=[];
    for(const side of sides){
      const line=el('div','game-side'),info=d[side],team=dated(info.team,d.year);
      requireValue(info.team);
      line.append(el('span','kicker',side));
      if(team){
        const t=club(team.team);
        line.style.setProperty('--club',t.color);
        line.append(clubMark(t,team.abbreviation,d.year));
      }
      const identity=el('div','game-team');
      identity.append(el('strong','',team?.name || info.team));
      if(info.starter)identity.append(el('div','scope','Starter · '+info.starter));
      line.append(identity);
      if(info.runs!=null)line.append(el('strong','game-runs',String(info.runs)));
      box.append(line);
      if(info.order?.length)starts.push({mode:d.mode,year:d.year,side,team:info.team,order:info.order,title:'Starters'});
    }
    if(!spec.compact){
      if(sides.some(s=>d[s].innings?.length))box.append(linescore(d));
      if(d.summary)box.append(el('p','game-story',d.summary));
      if(starts.length)box.append(orders({},starts));
    }
    if(d.source)box.append(el('div','attribution',d.source));
    return box;
  }

  // Keys identify people across snapshots. Never pair by row number, name,
  // or a slot that may itself have changed. A group has no implied pairing.
  function changes(spec,[d]){
    const box=el('section','change-set'),before=new Map(),after=new Map();
    for(const [rows,index] of [[d.before,before],[d.after,after]]){
      for(const p of rows){
        requireValue(p.key!=null && !index.has(p.key));
        index.set(p.key,p);
      }
    }
    const gone=d.before.filter(p=>!after.has(p.key)),added=d.after.filter(p=>!before.has(p.key));
    const kept=d.before.filter(p=>after.has(p.key));
    const differs=(a,b)=>a!=null && b!=null && a!==b;
    const moved=kept.filter(p=>differs(p.slot,after.get(p.key).slot) || differs(p.position,after.get(p.key).position));
    const stable=kept.filter(p=>p.slot===after.get(p.key).slot && p.position===after.get(p.key).position);
    const partial=kept.filter(p=>!stable.includes(p) && !moved.includes(p));
    const ordered=spec.display==='order' && [d.before,d.after].every(rows=>
      rows.every(p=>Number.isInteger(p.slot) && p.slot>0 && p.slot<=9) &&
      new Set(rows.map(p=>p.slot)).size===rows.length);
    const assign=p=>join(p.slot!=null?'No. '+p.slot:null,p.position);
    const swapped=moved.some(p=>differs(p.position,after.get(p.key).position));
    const title=gone.length || added.length?'Personnel change':swapped?'Reassignment':moved.length?'Reordered':'Selections retained';
    box.append(el('div','kicker',join(mode(d),title)));
    if(d.scope)box.append(el('h3','',d.scope));
    if(ordered){
      const table=el('table','order-diff'),head=el('tr');
      head.append(el('th','','Slot'),el('th','','Before'),el('th','','After'));
      table.append(head);
      const slots=[...new Set([...d.before,...d.after].map(p=>p.slot))].sort((a,b)=>a-b);
      for(const slot of slots){
        const row=el('tr'),a=d.before.find(p=>p.slot===slot),b=d.after.find(p=>p.slot===slot);
        row.append(el('th','',String(slot)));
        if(a?.key!==b?.key || differs(a?.position,b?.position))row.className='revised';
        for(const p of [a,b])row.append(el('td','',p?join(p.name,p.position):'—'));
        table.append(row);
      }
      box.append(table);
    }
    if(gone.length || added.length){
      const single=gone.length===1 && added.length===1;
      if(single)box.append(el('div','change-role',added[0].name+' replaces '+gone[0].name));
      else if(gone.length && added.length)box.append(el('div','scope','Group changes · no individual pairing established'));
      const pair=el('div','change-groups');
      for(const [label,people] of [['Outgoing',gone],['Incoming',added]]){
        if(!people.length)continue;
        const column=el('div','change-column');
        column.append(el('div','kicker',label));
        for(const p of people){
          column.append(el('strong','',p.name),el('div','scope',assign(p)));
          if(p.metrics && Object.keys(p.metrics).length)column.append(measures(p,{}));
        }
        if(pair.children.length)pair.append(el('span','switch-arrow',single?'→':''));
        pair.append(column);
      }
      box.append(pair);
    }
    if(!ordered){
      if(spec.display==='order')box.append(el('div','scope','Slot comparison unavailable · missing or repeated slots'));
      for(const p of partial)box.append(el('div','scope',join('Retained',p.name,'Before '+(assign(p)||'—'),'After '+(assign(after.get(p.key))||'—'))));
      for(const p of moved)box.append(el('div','change-role',join(p.name,(assign(p)||'—')+' → '+(assign(after.get(p.key))||'—'))));
      if(stable.length)box.append(el('div','scope','Unchanged · '+stable.map(p=>p.name).join(', ')));
    }
    if(d.tradeoff)box.append(el('p','game-story',d.tradeoff));
    if(d.source)box.append(el('div','attribution',d.source));
    return box;
  }
  return {directory,profile,orders,scoreboard,changes};
};
