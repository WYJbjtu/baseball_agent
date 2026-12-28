'use strict';
// Render already released records. No inference of coordinates from participants,
// classification from positions, or individual contacts from totals.
globalThis.FieldViews=({el,catalog,number})=>{
  const {svg,draw}=Boards;
  const positions=['P','C','1B','2B','3B','SS','LF','CF','RF'];
  const count=n=>Number.isSafeInteger(n) && n>=0;
  const inside=([x,y])=>Number.isFinite(x) && Number.isFinite(y) && Math.abs(x)<=310 && y>=-75 && y<=460;
  const pair=p=>Array.isArray(p) && p.length===2 && inside(p);
  const note=text=>el('div','field-note',text);
  function check(condition){
    if(!condition)throw new TypeError('Unsupported field view');
  }
  function panel(r,status,title){
    const box=el('figure','field-card'),caption=el('figcaption'),body=el('div','field-body');
    caption.append(el('div','kicker',[r.synthetic && 'Synthetic',status].filter(Boolean).join(' · ')),
      el('h3','',r.title || title));
    if(r.scope)caption.append(note(r.scope));
    box.append(caption,body);
    if(r.source)box.append(el('div','field-source',r.source));
    return {box,body};
  }
  function panels(renderOne){
    return (spec,rows)=>{
      const grid=el('div','field-grid');
      rows.forEach((r,i)=>grid.append(renderOne(r,i && spec.compare?rows[i-1]:null)));
      return grid;
    };
  }
  // Only a matching venue edition can supply wall geometry. Its contour is
  // still schematic. An unsupported season keeps the generic field.
  function field(r,marks,title,focus='full',measured=false){
    const park=catalog.parks?.parks?.find(p=>p.id===r.venue && p.season===r.year);
    const plot=el('div','field-plot');
    if(!catalog.templates?.field){
      plot.append(note('Field drawing unavailable'));
      return plot;
    }
    const mode=measured?'measured':'illustrative';
    const spec={view:'field',mode,title,focus};
    if(!measured)spec.marks=marks;
    const drawing=draw(spec,catalog.templates,park,measured?marks:null);
    plot.append(drawing,
      note(park?park.name+' · '+park.season+' schematic':'Generic field · schematic'));
    return plot;
  }
  function item(tag,name,detail,ink='navy'){
    const row=el('li','field-item field-'+ink),text=el('div');
    text.append(el('strong','',name));
    if(detail)text.append(note(detail));
    row.append(el('span','field-pin',tag),text);
    return row;
  }
  function marker(who,allowCustom,ink){
    const at=allowCustom && pair(who.at)?who.at:catalog.templates?.field?.positions?.[who.position];
    return {type:'marker',label:who.position,at,ink};
  }
  function event(r){
    const modes={recorded:'Recorded play',illustrative:'Illustrative reconstruction',measured:'Spatial observations'};
    check(Object.hasOwn(modes,r.mode));
    const {box,body}=panel(r,modes[r.mode],'Play detail'),detail=el('div');
    if(r.mode==='measured'){
      check(r.frame==='home-ft' && Array.isArray(r.points));
      const marks=[],list=el('ul','field-list');
      for(const {x,y,label} of r.points){
        const at=[x,y];
        if(!inside(at))continue;
        marks.push({type:'point',at,ink:'brick'});
        list.append(item(marks.length,label || 'Observation','x '+x+' ft · y '+y+' ft','brick'));
      }
      detail.append(list,note('Feet from home plate. Positive x points toward right field and positive y toward center. Each dot is a separate observation.'));
      if(marks.length<r.points.length)detail.append(note((r.points.length-marks.length)+' missing or outside the drawing'));
      const plot=field(r,marks,'Observed locations in feet','full',marks.length>0);
      const drawing=plot.querySelector('svg');
      // Number separated points. Dense observations keep their own centers.
      if(drawing && marks.length<10 && marks.every(({at:[x,y]},i)=>
          marks.every(({at:[u,v]},j)=>i===j || Math.hypot(x-u,y-v)>50))){
        marks.forEach(({at:[x,y]},i)=>{
          drawing.append(svg('circle',{cx:x,cy:-y,r:21,fill:'#ac382a',stroke:'white','stroke-width':2}),
            svg('text',{x,y:-y,'font-size':28,'text-anchor':'middle','dominant-baseline':'central',fill:'white','font-weight':700},String(i+1)));
        });
      }
      body.append(plot,detail);
      return box;
    }
    const illustrative=r.mode==='illustrative',ordered=r.ordered===true;
    const cast=el(ordered?'ol':'ul','field-list'),marks=[];
    for(const person of r.participants || []){
      const {position,name}=person;
      if(positions.includes(position))marks.push(marker(person,illustrative,'navy'));
      const line=item(position || '—',name || 'Unidentified',person.note);
      if(ordered)line.prepend(el('span','field-sequence',String(cast.children.length+1)));
      cast.append(line);
    }
    for(const base of r.bases || []){
      if(['1B','2B','3B','H'].includes(base))marks.push({type:'label',ink:'brick',at:catalog.templates?.field?.bases[base],label:base==='H'?'Home':base});
    }
    if(cast.children.length){
      detail.append(el('strong','field-heading',ordered?'Scoring order':'Participants'),cast);
    }
    if(illustrative && r.steps?.length){
      const inks={move:'blue',run:'gold',throw:'brick'},stages=el('ol','field-list');
      const template=catalog.templates?.field;
      // Explicit waypoints. As on the teaching board, 2B is the bag and F4
      // the second baseman. Never derive a path from a participant list.
      function waypoint(p){
        if(pair(p))return p;
        if(['1B','2B','3B','H'].includes(p))return template.bases[p];
        const pos=/^F[1-9]$/.test(p)?positions[Number(p[1])-1]:p;
        return marks.find(m=>m.type==='marker' && m.label===pos)?.at;
      }
      for(const base of r.occupied || []){
        if(['1B','2B','3B'].includes(base))marks.push({type:'runner',ink:'gold',at:template?.bases[base],label:'R'+base[0]});
      }
      for(const s of r.steps){
        check(Object.hasOwn(inks,s.action));
        const ink=inks[s.action];
        if(template)marks.push({type:'arrow',points:s.points.map(waypoint),ink,action:s.action});
        const step=el('li','field-step field-'+s.action);
        step.append(el('b','',s.action),el('span','',s.text));
        stages.append(step);
      }
      detail.append(el('strong','field-heading','Possible sequence'),stages);
    }
    detail.append(note(illustrative?'Routes are coaching illustrations. No movement or timing data.':
      'Badges identify roles at conventional positions. Actual locations and paths are unknown.'));
    body.append(field(r,marks,illustrative?'Illustrative routes':'Participating positions',r.focus),detail);
    return box;
  }

  function alignment(r,previous){
    check(['proposed','recorded'].includes(r.mode) && Array.isArray(r.assignments));
    const proposed=r.mode==='proposed',status=proposed?'Proposed assignments':'Recorded assignments';
    const {box,body}=panel(r,status,'Defense'),list=el('ul','field-list field-defense'),marks=[];
    const picks=(row,pos)=>row.assignments.filter(a=>a.position===pos);
    const repeated=key=>key!=null && r.assignments.filter(a=>a.player===key).length>1;
    for(const pos of positions){
      const group=picks(r,pos),first=group[0],prior=previous?picks(previous,pos):[];
      const conflict=group.length>1 || group.some(a=>repeated(a.player));
      const open=!first || (!first.name && first.player==null);
      const changed=prior.length===1 && prior[0].player!=null && first?.player!=null && prior[0].player!==first.player;
      const state=conflict?'Conflict':open?'Open':changed?'Changed':'';
      const ink=conflict || open?'brick':changed?'blue':'navy';
      const name=group.map(a=>a.name || (a.player!=null?'Player '+a.player:'Unresolved')).join(' / ');
      const workload=group.length===1 && count(first.outs) && first.period?
        first.period+' · '+number(first.outs)+' outs at '+pos:'';
      const line=item(pos,name || 'Unassigned',workload,ink);
      if(state)line.append(el('b','field-state',state));
      if(changed && !open && !conflict){
        const from=prior[0].name || 'Player '+prior[0].player;
        line.querySelector('div').append(note('Previously '+from));
      }
      list.append(line);
      marks.push(marker({position:pos,at:first?.at},proposed && !conflict && !open,ink));
    }
    for(const a of r.assignments){
      if(!positions.includes(a.position))list.append(item('—',a.name || 'Unidentified','Position unresolved','brick'));
    }
    const detail=el('div');
    const assigned=positions.filter(pos=>{
      const group=picks(r,pos);
      return group.length===1 && !repeated(group[0].player) && (group[0].player!=null || group[0].name);
    });
    detail.append(el('strong','field-heading',assigned.length+' of 9 positions shown without a listed conflict'));
    detail.append(list,note(proposed?'Proposed locations are illustrative.':'Positions are schematic. No movement data.'));
    body.append(field(r,marks,status),detail);
    return box;
  }

  // Preclassified counts only. Label the sectors at their conventional
  // directions without assuming angle cutoffs, distances, or impact points.
  function directions(r){
    const {box,body}=panel(r,'Direction groups','Batted balls');
    const plot=field(r,[],'Direction groups'),chart=plot.querySelector('svg');
    const detail=el('div'),list=el('dl','field-bars');
    const bins=[['left',-169,-274],['center',0,-342],['right',169,-274],['unclassified']];
    const values=bins.map(([k])=>r.groups[k]).filter(count);
    const hasN=count(r.n) && r.n>=values.reduce((s,x)=>s+x,0);
    const max=hasN?r.n:Math.max(1,...values);
    for(const [key,x,y] of bins){
      if(key==='unclassified' && !Object.hasOwn(r.groups,key))continue;
      const n=r.groups[key],label=key[0].toUpperCase()+key.slice(1);
      const value=count(n)?number(n):'—';
      list.append(el('dt','',label),el('dd','',value+(count(n) && hasN && r.n?' · '+number(n*100/r.n,1)+'%':'')));
      const cell=el('dd','field-bar');
      if(count(n)){
        const bar=svg('svg',{viewBox:'0 0 100 2',preserveAspectRatio:'none','aria-hidden':'true'});
        bar.append(svg('rect',{width:max?n*100/max:0,height:2,fill:'#285f89'}));
        cell.append(bar);
      }
      list.append(cell);
      if(chart && x!=null){
        const g=svg('g',{transform:'translate('+x+' '+y+')','text-anchor':'middle'});
        g.append(svg('rect',{x:-74,y:-45,width:148,height:90,rx:6,fill:'#132d48',stroke:'white','stroke-width':2}),
          svg('text',{y:-10,fill:'white','font-size':27},label),
          svg('text',{y:30,fill:'white','font-size':value.length>6?24:38,'font-weight':700},value));
        chart.append(g);
      }
    }
    detail.append(el('strong','field-heading',hasN?number(r.n)+' batted balls':'Batted ball counts'),list,
      note('Labels show direction groups only. Distances and individual locations are unknown.'));
    body.append(plot,detail);
    return box;
  }

  const results=['Single','Double','Triple','Home run','Out','Other'];
  const paints=['#285f89','#006254','#6d4581','#ac382a','#23374b','#88570b'];
  function symbol(name,x,y){
    const kind=results.indexOf(name);
    const shapes=['M-7 0a7 7 0 1 1 14 0a7 7 0 1 1 -14 0','M-6 -6h12v12h-12z','M0 -9L8 6H-8z',
      'M-9 0L0 -9L9 0L0 9Z','M-7 -4L-4 -7L0 -3L4 -7L7 -4L3 0L7 4L4 7L0 3L-4 7L-7 4L-3 0Z',
      'M-8 -3H-3V-8H3V-3H8V3H3V8H-3V3H-8Z'];
    return svg('path',{d:shapes[kind],fill:paints[kind],stroke:'white','stroke-width':1,transform:'translate('+x+' '+y+')'});
  }
  function contacts(r){
    check(['chart','sample'].includes(r.mode) && Array.isArray(r.points));
    const {box,body}=panel(r,r.mode==='sample'?'Sampled contacts':'Contact chart','Contact locations');
    const {width:w,height:h,home,diamond,guides}=r.frame || {};
    check([w,h].every(n=>Number.isFinite(n) && n>0));
    const insideChart=(x,y)=>Number.isFinite(x) && Number.isFinite(y) && x>=0 && x<=w && y>=0 && y<=h;
    const span=Math.max(w,h),X=x=>400*(x/span),Y=y=>400*(y/span);
    const valid=p=>Array.isArray(p) && p.length===2 && insideChart(...p);
    const group=(ps,n)=>Array.isArray(ps) && ps.length===n && ps.every(valid);
    const xy=ps=>ps.map(([x,y])=>X(x)+','+Y(y)).join(' ');
    const plot=el('div','field-plot'),detail=el('div'),select=el('select');
    const info=el('div');info.setAttribute('aria-live','polite');
    const category=p=>p.type || 'Unclassified';
    const types=new Set(r.points.map(category));
    if(types.size>1){
      const label=el('label','field-filter','Batted-ball class');
      select.append(new Option('All classes',''));
      for(const type of types)select.append(new Option(type,type));
      label.append(select);detail.append(label);
    }else if(types.size)detail.append(el('strong','field-heading',[...types][0]));
    detail.append(info,note('Chart units increase right and down from the top left. These are source marks. They do not establish landing spots or fence clearance.'));
    body.append(plot,detail);
    function update(){
      const points=r.points.filter(p=>!select.value || category(p)===select.value);
      const chart=svg('svg',{viewBox:[-54,-24,X(w)+83,Y(h)+76].join(' '),class:'board',role:'img','aria-label':'Batted-ball outcomes in source chart units'});
      // A chart may supply its own orientation guides. Never calibrate the
      // field atlas against chart units, or infer a fence from those guides.
      if(valid(home) && group(guides,2)){
        const [left,right]=guides;
        chart.append(svg('polygon',{points:xy([home,left,[left[0],0],[right[0],0],right]),fill:'#e2ecdf'}),
          svg('polyline',{points:xy([left,home,right]),fill:'none',stroke:'#638364','stroke-width':2}));
      }
      for(const t of [0,.25,.5,.75,1]){
        const x=X(t*w),y=Y(t*h);
        chart.append(svg('path',{d:'M0 '+y+'h'+X(w)+'M'+x+' 0v'+Y(h),fill:'none',stroke:'#c9ccc6'}),
          svg('text',{x,y:Y(h)+30,'font-size':20,'text-anchor':'middle'},String(t*w)),
          svg('text',{x:-13,y:y+6,'font-size':20,'text-anchor':'end'},String(t*h)));
      }
      if(valid(home)){
        const x=X(home[0]),y=Y(home[1]);
        if(group(diamond,3)){
          chart.append(svg('polygon',{points:xy([home,...diamond]),fill:'none',stroke:'#ac8160','stroke-width':6}));
          for(const [u,v] of diamond){
            chart.append(svg('rect',{x:-4,y:-4,width:8,height:8,fill:'white',stroke:'#142b44',
              transform:'translate('+X(u)+' '+Y(v)+') rotate(45)'}));
          }
        }
        chart.append(svg('path',{d:'M-9 -5H9V3L0 11L-9 3Z',transform:'translate('+x+' '+y+')',fill:'white',stroke:'#142b44','stroke-width':2}));
      }
      const values=el('details','field-values'),counts=new Map(),legend=el('ul','field-list field-keys');
      values.append(el('summary','','Contact records'));
      let shown=0;
      for(const {x,y,outcome,type} of points){
        const kind=results.includes(outcome)?outcome:'Other',label=outcome || 'Outcome unknown';
        const visible=insideChart(x,y),location=visible?'x '+x+' · y '+y:'Location unavailable or outside chart';
        const text=[label,type,location].filter(Boolean).join(' · ');
        values.append(el('div','',text));
        if(!visible)continue;
        const mark=symbol(kind,X(x),Y(y));
        mark.append(svg('title',{},text));chart.append(mark);
        counts.set(kind,(counts.get(kind) || 0)+1);shown++;
      }
      for(const kind of results){
        if(!counts.has(kind))continue;
        const key=el('li'),icon=svg('svg',{viewBox:'-10 -10 20 20','aria-hidden':'true'});
        icon.append(symbol(kind,0,0));
        key.append(icon,el('span','',kind),el('strong','',number(counts.get(kind))));
        legend.append(key);
      }
      plot.replaceChildren(chart,note('Source chart · x across and y down'));
      info.replaceChildren(el('strong','field-heading',shown+' of '+points.length+' contacts plotted'),legend,values);
    }
    select.onchange=update;update();
    return box;
  }
  return {event:panels(event),alignment:panels(alignment),spray:panels(r=>r.mode==='directions'?directions(r):contacts(r))};
};
