'use strict';
// Only projected, release-cleared records belong here. None of these views
// reads a table, infers individual points from bins or grants disclosure.
globalThis.PitchViews=({el,number,pitchNames})=>{
  const {svg}=Boards, finite=Number.isFinite;
  const inks={FF:'#ab3229',CH:'#006951',SL:'#205591',ST:'#67409a',SI:'#883a69',FC:'#8a4d04',CU:'#006479',FS:'#4b6231'};
  const ink=p=>Object.hasOwn(inks,p.pitch_type)?inks[p.pitch_type]:'#425569';
  const type=p=>Object.hasOwn(pitchNames,p.pitch_type)?pitchNames[p.pitch_type]:p.pitch_type||'Unclassified';
  const speed=p=>finite(p.release_speed)?number(p.release_speed,1)+' mph':'';
  const count=p=>Number.isInteger(p.balls)&&p.balls>=0&&p.balls<=3&&Number.isInteger(p.strikes)&&p.strikes>=0&&p.strikes<=2?p.balls+'–'+p.strikes:'';
  const join=items=>items.filter(Boolean).join(' · ');
  const note=text=>el('div','pv-note',text);
  const art=(width,height,label)=>svg('svg',{viewBox:`0 0 ${width} ${height}`,role:'img','aria-label':label});
  const text=(x,y,value,fill='#142b44',size=16)=>svg('text',{x,y,fill,'text-anchor':'middle',
    'dominant-baseline':'central','font-size':size,'font-weight':600},String(value));
  function symbol(p,x,y,second,r){
    const attrs={fill:ink(p),stroke:'white','stroke-width':1.5};
    return second?svg('path',{d:`M${x} ${y-r}l${r} ${r} -${r} ${r} -${r} -${r}Z`,...attrs}):
      svg('circle',{cx:x,cy:y,r,...attrs});
  }
  function badge(p,value,second=false){
    const s=svg('svg',{viewBox:'0 0 32 32',role:'img','aria-label':(second?'Diamond ':'Circle ')+value,class:'pv-badge'});
    s.append(symbol(p,16,16,second,15),text(16,16,value,'white',second?13:15));return s;
  }
  function metricTable(headers,rows){
    const table=el('table'),head=table.createTHead().insertRow(),body=table.createTBody();
    for(const h of headers)head.append(el('th','',h));
    for(const cells of rows){
      const tr=body.insertRow();
      for(const cell of cells)tr.insertCell().append(cell);
    }
    return table;
  }
  function panel(title,d,extra=''){
    const mode={synthetic:'Synthetic',proposed:'Proposed',recorded:'Recorded',aggregate:'Aggregate'};
    if(!Object.hasOwn(mode,d.mode))throw new TypeError('Missing display context');
    const box=el('figure','pv '+extra),header=el('figcaption','pv-head');
    const context=join([d.scope,d.year,d.pitcher&&'Pitcher '+d.pitcher,d.batter&&'Batter '+d.batter,d.stand&&'Bats '+d.stand]);
    header.append(el('span','kicker',mode[d.mode]+' · '+title));
    if(context)header.append(el('strong','',context));
    box.append(header);return box;
  }

  const located=p=>finite(p.plate_x)&&finite(p.plate_z);
  const bounded=p=>finite(p.sz_bot)&&finite(p.sz_top)&&p.sz_top>p.sz_bot;
  const frame=d=>d.mode==='proposed'?'Illustrative targets':!Number.isInteger(d.year)?'Plate plane unspecified':
    d.year>=2026?'Middle of plate · ABS era':'Front of plate · pre-ABS';
  const orientation=view=>view==='pitcher'?'Pitcher view':'Catcher view';
  const velocityNote=d=>Number.isInteger(d.year)&&d.year<=2016&&d.pitches.some(speed)&&'Adjusted PITCHf/x speeds';
  const coordinates=p=>located(p)?`x ${p.plate_x} · z ${p.plate_z} ft`:'Location unavailable';

  // Physical feet on both axes. Keep x and z in the source frame even when
  // the display is mirrored. Only the selected pitch supplies the box.
  function crossings(pitches,focus,view,mini=false){
    const p=pitches[focus],side=view==='pitcher'?-1:1;
    const points=pitches.filter(located);
    const extent=Math.max(4.45,...points.map(t=>t.plate_z),bounded(p)?p.sz_top:0);
    const low=Math.min(0,...points.map(t=>t.plate_z),bounded(p)?p.sz_bot:0);
    const scale=Math.min(272/(extent-low),94/Math.max(1,...points.map(t=>Math.abs(t.plate_x))));
    const x=v=>180+side*v*scale,y=v=>300-(v-low)*scale,w=17/24*scale;
    const s=art(360,350,join([orientation(view),coordinates(p),bounded(p)?`Box ${p.sz_bot}–${p.sz_top} ft`:'No box']));
    s.append(svg('rect',{width:360,height:350,fill:'#10263e'}));
    if(bounded(p)){
      const t=y(p.sz_top),b=y(p.sz_bot);
      s.append(svg('rect',{x:180-w,y:t,width:w*2,height:b-t,fill:'#243e58',stroke:'white','stroke-width':mini?6:2}));
      for(const f of [1/3,2/3]){
        const col=180-w+2*w*f,row=t+(b-t)*f;
        s.append(svg('path',{d:`M${col} ${t}V${b}M${180-w} ${row}h${2*w}`,stroke:'#adc3d6','stroke-dasharray':'4 4'}));
      }
      if(!mini&&b-t>22){
        for(const h of [p.sz_top,p.sz_bot])s.append(text(322,y(h),number(h,2)+' ft','#d5e1eb'));
      }
    }
    const ground=y(0)+(side===1?4:21);
    s.append(svg('path',{d:`M${180-w} ${ground}h${2*w}v${7*side}l-${w} ${10*side} -${w} ${-10*side}Z`,fill:'#e3e9ed'}));
    if(!mini){
      s.append(text(180,334,'17″ plate','#d5e1eb'),text(54,334,side===1?'−x':'+x','#d5e1eb'),text(306,334,side===1?'+x':'−x','#d5e1eb'));
    }
    function point(t,i){
      if(!located(t))return;
      const cx=x(t.plate_x),cy=y(t.plate_z);
      if(i===focus&&!mini)s.append(svg('circle',{cx,cy,r:20,fill:'none',stroke:'#ffd672','stroke-width':3}));
      s.append(symbol(t,cx,cy,false,mini?21:14));
      if(!mini)s.append(text(cx,cy,i+1,'white',15));
    }
    pitches.forEach((t,i)=>{if(i!==focus)point(t,i);});
    point(p,focus);return s;
  }

  function strikezone(spec,[d]){
    const pitches=d.pitches,box=panel(d.sampleOf!=null?'Location sample':'Pitch locations',d);
    const split=el('div','pv-split'),plot=el('div','pv-plot'),info=el('div'),list=el('div','pv-list');
    const detail=note(''),toggle=el('button','subtle');
    const summary=join([frame(d),velocityNote(d),`${pitches.filter(located).length} of ${pitches.length} located`,
      d.sampleOf!=null&&`Sample from ${d.sampleOf} pitches`]);
    let view=spec.view==='pitcher'?'pitcher':'catcher';
    let selected=Number.isInteger(spec.selected)&&pitches[spec.selected]?spec.selected:0;
    detail.setAttribute('aria-live','polite');toggle.type='button';
    function draw(){
      const p=pitches[selected];
      plot.replaceChildren(crossings(pitches,selected,view));
      toggle.textContent='Switch to '+(view==='catcher'?'pitcher':'catcher')+' view';
      detail.textContent=join([orientation(view),'#'+(selected+1),coordinates(p),
        bounded(p)?`Box for #${selected+1} · ${p.sz_bot}–${p.sz_top} ft`:'Zone bounds unavailable']);
      [...list.children].forEach((btn,i)=>btn.setAttribute('aria-pressed',String(i===selected)));
    }
    pitches.forEach((p,i)=>{
      const btn=el('button','subtle'),name=el('span','',type(p));btn.type='button';
      if(p.outcome)name.append(note(p.outcome));
      btn.append(badge(p,i+1),name,el('span','',speed(p)),el('b','',count(p)));
      btn.onclick=()=>{selected=i;draw();};list.append(btn);
    });
    toggle.onclick=()=>{view=view==='catcher'?'pitcher':'catcher';draw();};
    info.append(note(summary),note(join(['Select a pitch',pitches.some(count)&&'Counts before pitch'])),list,detail,toggle);
    split.append(plot,info);box.append(split);draw();return box;
  }

  // One PA or one plan per record. Never repair a gap or guess an order
  // from count changes, lineup position or physical row order.
  function sequence(spec,[d]){
    const box=panel(d.mode==='proposed'?'Pitch plan':'Plate appearance',d);
    const strip=el('ol','pv-strip');
    const hasLocation=d.pitches.some(located);
    let previous=0;
    for(const p of d.pitches){
      const id=p.pitch_number;
      if(!Number.isSafeInteger(id)||id<=previous)throw new TypeError('Ambiguous pitch order');
      if(id>previous+1)strip.append(el('li','pv-gap',`Missing #${previous+1}`+(id-previous>2?'–'+(id-1):'')));
      previous=id;
      const item=el('li'),meta=el('div'),title=el('div','pv-type');
      item.setAttribute('aria-label',join(['Pitch '+id,type(p),speed(p),count(p),p.outcome]));
      title.append(badge(p,id),type(p));meta.append(title);
      if(speed(p)||count(p))meta.append(note(join([speed(p),count(p)])));
      if(hasLocation)item.append(located(p)?crossings([p],0,spec.view,true):note('No location'));
      if(p.outcome)meta.append(el('b','',p.outcome));
      item.append(meta);strip.append(item);
    }
    box.append(note(join([hasLocation&&orientation(spec.view),hasLocation&&frame(d),velocityNote(d),
      d.pitches.some(count)&&'Counts before pitch'])),strip);
    if(d.truncated||d.result)box.append(el('strong','',join([d.truncated&&'Truncated sequence',d.result])));
    return box;
  }

  // Gameday zone IDs, never a binning algorithm. The four outer regions
  // follow the L-shaped quadrants in Savant's CSV documentation diagram.
  const ids=[1,2,3,4,5,6,7,8,9,11,12,13,14];
  const metrics={
    count:['Pitch count','Pitches in each zone'],
    share:['Pitch share','Pitches in zone / all scoped pitches'],
    swing:['Swing rate','Swings / pitches in zone'],
    whiff:['Whiff rate','Whiffs / swings in zone'],
    contact:['Contact rate','Contacts / swings in zone'],
    change:['Share change','Pitch share less baseline share · percentage points']
  };
  function measure(metric,c,d){
    if(metric==='count')return {value:c.n};
    const [a,b]=({share:[c.n,d.n],swing:[c.swings,c.n],whiff:[c.whiffs,c.swings],
      contact:[c.contact,c.swings],change:[c.n,d.n]})[metric];
    const rate=(x,n)=>finite(x)&&finite(n)&&n>0?100*x/n:null;
    const fraction=(x,n)=>number(x)+' / '+number(n);
    const current=rate(a,b),basis=fraction(a,b);
    if(metric!=='change')return {value:current,basis};
    const base=rate(c.baselineN,d.baselineTotal);
    return {value:current==null||base==null?null:current-base,basis:basis+' vs '+fraction(c.baselineN,d.baselineTotal)};
  }
  function zones(spec,[d]){
    const box=panel('Gameday zones · catcher view',d,spec.compact?'pv-small':'');
    const split=el('div','pv-split'),plot=el('div','pv-plot'),info=el('div');
    const select=el('select'),legend=note(''),definitions=note(''),numbers=el(spec.compact?'details':'div');
    const cells=ids.map(id=>d.cells.find(c=>c.zone===id)||{zone:id});
    select.setAttribute('aria-label','Zone metric');
    for(const [key,[title]] of Object.entries(metrics)){
      if(key!==(spec.metric||'count')&&!cells.some(c=>finite(measure(key,c,d).value)))continue;
      const option=el('option','',title);option.value=key;select.append(option);
    }
    select.value=spec.metric||'count';
    select.hidden=select.options.length===1;
    definitions.setAttribute('aria-live','polite');
    function draw(){
      const metric=select.value,[name,description]=metrics[metric];
      const values=cells.map(c=>measure(metric,c,d)),counts=metric==='count',signed=metric==='change';
      const max=Math.max(0,...values.filter(v=>finite(v.value)).map(v=>Math.abs(v.value)));
      const scale=signed||counts?max:100;
      const fmt=v=>!finite(v)?'—':(signed&&v>0?'+':'')+number(v,counts?0:Math.abs(v)<.05&&v!==0?2:1)+(counts||signed?'':'%');
      const s=art(360,360,name+' by Gameday zone, catcher view');
      const rows=[];
      values.forEach(({value,basis},i)=>{
        const id=ids[i],outer=id>9,h=(id-11)%2,v=id>=13;
        const x=outer?90+h*180:108+i%3*72,y=outer?(v?324:36):108+Math.floor(i/3)*72;
        const level=!finite(value)?-1:!scale?0:Math.round(4*Math.abs(value)/scale);
        const colors=counts||signed&&value<0?['#ecf1f4','#c4ddec','#83b6d7','#306887','#143450']:
          ['#f7f0e7','#f5d6bb','#edaa84','#ae402d','#722739'];
        const fill=colors[level]||'#e4e3dd',fg=level>2?'white':'#142b44';
        const shape=outer?svg('path',{d:'M0 0H180V72H72V180H0Z',
          transform:`translate(${h*360} ${v?360:0}) scale(${h?-1:1} ${v?-1:1})`,fill}):
          svg('rect',{x:x-36,y:y-36,width:72,height:72,fill});
        shape.setAttribute('stroke','white');shape.setAttribute('stroke-width',2);
        const valueLabel=fmt(value);
        const label=text(x,y+10,valueLabel,fg,24);
        label.setAttribute('class','pv-value');
        if(valueLabel.length>5){label.setAttribute('textLength',60);label.setAttribute('lengthAdjust','spacingAndGlyphs');}
        s.append(shape,text(x,y-16,'Z'+id,fg,16),label);
        rows.push(counts?[id,valueLabel]:[id,basis,valueLabel]);
      });
      s.append(svg('rect',{x:72,y:72,width:216,height:216,fill:'none',stroke:'#142b44','stroke-width':2}));
      const scaleText=signed?'Blue decreases · red increases · ±'+number(scale,1)+' pp':
        counts?'Count scale 0–'+number(scale):'Rate scale 0–100%';
      plot.replaceChildren(s,legend);legend.textContent=scaleText+' · — unavailable';
      definitions.textContent=join([description,signed&&d.baselineScope,finite(d.n)&&number(d.n)+' pitches',
        finite(d.unclassified)&&number(d.unclassified)+' unclassified']);
      numbers.replaceChildren();
      if(spec.compact)numbers.append(el('summary','','Zone values'));
      numbers.append(metricTable(counts?['Zone','Pitches']:['Zone','Basis',signed?'Δ pp':'Rate'],rows));
    }
    select.onchange=draw;
    info.append(select,definitions,numbers);split.append(plot,info);box.append(split);draw();return box;
  }

  function movement(spec,data){
    const d=data[0],means=d.form==='means';
    if(data.length>2||!['means','points'].includes(d.form)||data.some(row=>row.form!==d.form||row.mode!==d.mode))
      throw new TypeError('Incompatible movement comparison');
    const box=panel(means?'Mean movement by pitch type':'Individual pitch movement',{mode:d.mode});
    const split=el('div','pv-split'),info=el('div'),s=art(360,360,'Catcher view movement in feet. Horizontal x increases right, vertical z increases up.');
    const complete=p=>finite(p.pfx_x)&&finite(p.pfx_z);
    const pairs=data.flatMap(row=>row.pitches.filter(complete));
    const step=Math.max(.5,...pairs.map(p=>Math.ceil(2*Math.max(Math.abs(p.pfx_x),Math.abs(p.pfx_z)))/4));
    const x=v=>188+65*v/step,y=v=>165-65*v/step;
    for(let i=-2;i<=2;i++){
      const v=i*step;
      s.append(svg('path',{d:`M${x(v)} 20V310M43 ${y(v)}H333`,stroke:i?'#c9ccc6':'#546473','stroke-width':i?1:2}),
        text(x(v),321,v),text(20,y(v),v));
    }
    s.append(text(188,343,'Horizontal · ft'),text(188,10,'Vertical · ft'));
    data.forEach((row,k)=>{
      const hasSpeed=row.pitches.some(speed),hasN=means&&row.pitches.some(p=>finite(p.n));
      const rows=row.pitches.map((p,i)=>{
        const second=k===1,tag=el('span','pv-type'),id=i+1;
        tag.append(badge(p,id,second),type(p));
        if(complete(p)){
          const cx=x(p.pfx_x),cy=y(p.pfx_z);
          s.append(symbol(p,cx,cy,second,second?16:13),text(cx,cy,id,'white',14));
        }
        return [tag,number(p.pfx_x,2),number(p.pfx_z,2),...(hasN?[number(p.n)]:[]),...(hasSpeed?[number(p.release_speed,1)]:[])];
      });
      info.append(el('strong','',join([row.scope,row.year,row.pitcher,velocityNote(row),
        `${row.pitches.filter(complete).length} of ${row.pitches.length} plotted`])),
        metricTable(['Pitch','x','z',...(hasN?['n']:[]),...(hasSpeed?['mph']:[])],rows));
    });
    if(data.length===2)box.append(note('Circles · first group     /     Diamonds · second group'));
    split.append(s,info);
    box.append(note('Catcher view · paired pfx_x and pfx_z in feet · positive right and up. These measures cannot establish total drop or a flight path.'));
    if(data.some(r=>r.year<2020)&&data.some(r=>r.year>=2020))box.append(note('Tracking changed to Hawk-Eye in 2020. Compare eras with care.'));
    box.append(split);
    return box;
  }
  return {strikezone,zones,sequence,movement};
};
