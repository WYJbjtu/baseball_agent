'use strict';
// Geometry lives in templates.json and parks.json. Only these drawing functions
// create SVGs. No user-specified paths, SVG strings, URLs, paint or transforms.
const Boards=(()=>{
  const svg=(tag,attrs={},text='')=>{
    const el=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
    if(text)el.textContent=text;
    return el;
  };
  function check(ok){if(!ok)throw new TypeError('Unsupported diagram');}
  const label=(x,y,text,ink='#142d47',size=18)=>svg('text',{
    x,y,fill:ink,'font-size':size,'font-weight':700,'text-anchor':'middle','dominant-baseline':'central'
  },text);
  const polar=(deg,d)=>[Math.sin(deg*Math.PI/180)*d,-Math.cos(deg*Math.PI/180)*d];
  const fieldPoint=([x,y])=>[x,-y];
  const pairs=ps=>ps.map(p=>p.join(',')).join(' ');
  function field(base,park,dimensions){
    const f=park || base, wall=f.wall.map(([a,d])=>polar(a,d)), foul=f.foul.map(fieldPoint);
    const path='M'+pairs([...wall,...foul])+'Z';
    const g=svg('g',{'stroke-linejoin':'round'});
    // The concentric surrounds suggest seating, not a measured seating bowl.
    for(const [w,c] of [[48,'#cbd1ce'],[42,'#e7e6db'],[29,'#fffdf6'],[23,'#d3d4c9'],[11,'#344c53'],[6,'#e2b595']]){
      g.append(svg('path',{d:path,stroke:c,'stroke-width':w,fill:'none'}));
    }
    g.append(svg('path',{d:path,fill:'#d4a581'}));
    const grass=ps=>svg('polygon',{points:pairs(ps),fill:'#799e74'});
    const lawn=wall.map(([x,y])=>[x*.96,y*.96]);
    g.append(grass([...lawn,...foul.map(([x,y])=>[x*.91,y*.91])]));
    // Alternating cuts terminate at the warning track, including re-entrant walls.
    const turf=svg('g',{opacity:'.24'});
    function cut(a,b,left,right){
      const all=[left,...lawn.filter((_,i)=>f.wall[i][0]>a && f.wall[i][0]<b),right];
      turf.append(svg('polygon',{points:pairs([[0,0],...all]),fill:'#4c795a'}));
    }
    function intersect(deg){
      const i=f.wall.findIndex(([a])=>a>=deg);
      if(i<=0)return lawn[0];
      const [x,y]=lawn[i-1],[x2,y2]=lawn[i], [u,v]=polar(deg,1);
      const t=(y*u-x*v)/((x2-x)*v-(y2-y)*u);
      return [x+(x2-x)*t,y+(y2-y)*t];
    }
    for(let a=-45;a<45;a+=12)cut(a,a+6,intersect(a),intersect(a+6));
    g.append(turf);
    const clay='#d9a576';
    g.append(svg('path',{d:'M0 9 L-86 -79 A89 89 0 0 1 86 -79 Z',fill:clay}),
      svg('path',{d:'M0 -10 L-54 -64 0 -118 54 -64Z',fill:'#779c71'}),
      svg('circle',{cy:-60.5,r:10,fill:clay}),svg('path',{d:'M-3 -60.5h6',stroke:'white','stroke-width':2}),
      svg('circle',{r:13,fill:clay}),svg('polyline',{points:pairs([wall[0],[0,0],wall.at(-1)]),fill:'none',stroke:'#fffcef','stroke-width':2.6}));
    for(const [x,y] of Object.values(base.bases)){
      g.append(svg('path',{d:`M${x} ${-y-5}l5 5-5 5-5-5z`,fill:'#fffef6'}));
    }
    // Editorial silhouettes only, following the dated schematic wall. Neither
    // feature changes the fence coordinates or supplies a height measurement.
    if(park?.season===2025 && park.id===3){
      const monster=wall.slice(0,2);
      g.append(svg('polyline',{points:pairs(monster),stroke:'#1f5541','stroke-width':12,fill:'none'}),
        svg('polyline',{points:pairs(monster),stroke:'#dce3cf','stroke-width':2,'stroke-dasharray':'2 13',fill:'none'}));
    }
    if(park?.season===2025 && park.id===2395){
      for(const d of [35,43,51]){
        const water=wall.slice(-4).map(([x,y])=>[x+d*.58,y-d*.8]);
        g.append(svg('polyline',{points:pairs(water),fill:'none',stroke:'#7099a3','stroke-width':4,'stroke-linejoin':'round'}));
      }
    }
    for(const end of [wall[0],wall.at(-1)])g.append(svg('circle',{cx:end[0],cy:end[1],r:5,fill:'#f1bd48',stroke:'#57400d'}));
    if(dimensions && park){
      const angles=f.landmarkAngles;
      f.dimensions.forEach((d,i)=>{
        if(d==null)return;
        const [x,y]=intersect(angles[i]),[u,v]=polar(angles[i],42);
        const tag=label(x+u,y+v,String(d),'#132d48',24);
        tag.setAttribute('class','halo');g.append(tag);
      });
      if(Number.isFinite(f.bearing)){
        const [x,y]=polar(-f.bearing,36);
        g.append(svg('path',{d:'M0 -22L-6 10 0 6 6 10Z',fill:'#142d47',transform:`translate(261 -405) rotate(${-f.bearing})`}),label(261+x,-405+y,'N'));
      }
    }
    return g;
  }
  function zone(z,wide){
    const {left:x,bottom:y,width:w,height:h,divisions:n}=z;
    const g=svg('g');
    g.append(svg('rect',{x,y:y-h,width:w,height:h,fill:'#fcfbf5',stroke:'#17314b','stroke-width':2}));
    for(let i=1;i<n;i++)g.append(svg('path',{d:`M${x+w*i/n} ${y}v${-h}M${x} ${y-h*i/n}h${w}`,stroke:'#8e9aa6','stroke-dasharray':'5 3'}));
    if(!wide)g.append(svg('path',{d:'M130 366h220v23l-110 28-110-28z',fill:'#edebe1',stroke:'#687686','stroke-width':2}),
      label(240,387,'HOME PLATE','#556675',13),label(240,22,'CATCHER’S VIEW','#556675',14));
    return g;
  }
  // The camera uses feet. Scale the annotations with its span, not the field,
  // so a badge stays readable on a phone without hiding a short infield play.
  function fieldFrame(focus,points){
    check(['auto','full','infield','action'].includes(focus));
    if(focus==='auto')focus=points.every(([x,y])=>Math.abs(x)<=145 && y>=-210)?'infield':'full';
    const full={x:-330,y:-490,w:660,h:590,unit:1.6};
    if(focus==='full'||!points.length)return full;
    if(focus==='infield')points.push([-90,-150],[90,20]);
    const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
    const left=Math.min(...xs),right=Math.max(...xs),top=Math.min(...ys),bottom=Math.max(...ys);
    const pad=Math.max(30,.1*Math.max(right-left,bottom-top));
    const w=Math.max(146,right-left+2*pad,bottom-top+2*pad),h=Math.max(.72*w,bottom-top+2*pad);
    if(w>=full.w||h>=full.h)return full;
    return {x:(left+right-w)/2,y:(top+bottom-h)/2,w,h,unit:Math.max(w/390,h/335)};
  }
  // Sample the shaft for label placement. Covering it is less costly than
  // hiding an arrowhead, another label or the precise position of a player.
  function reserveLine(path,unit,obstacles){
    for(let i=1;i<path.length;i++){
      const [a,b]=path[i-1],[x,y]=path[i],steps=Math.hypot(x-a,y-b)/(10*unit);
      for(let j=1;j<steps;j++)obstacles.push({x:a+(x-a)*j/steps,y:b+(y-b)*j/steps,r:2*unit,line:true});
    }
  }
  function fieldArrow(root,m,pts,fill,unit,bases,obstacles,roundTrip){
    const run=m.action==='run',move=m.action==='move';
    check(m.action==null || run || move || m.action==='throw');
    const path=[pts[0]];
    for(let i=1;i<pts.length;i++){
      const [a,b]=pts[i-1],[x,y]=pts[i],dx=x-a,dy=y-b,len=Math.hypot(dx,dy);
      // Keep runners clear of the baselines. Give each direction of a
      // return throw its own narrow lane while preserving both endpoints.
      if(run || roundTrip){
        check(len>0);
        const taper=Math.min(.35,14*unit/len),offset=Math.min(.22,(run?11:6)*unit/len);
        path.push([a+dx*taper-dy*offset,b+dy*taper+dx*offset],
          [x-dx*taper-dy*offset,y-dy*taper+dx*offset]);
      }
      path.push(pts[i]);
    }
    const [x,y]=path.at(-1),[a,b]=path.at(-2),len=Math.hypot(x-a,y-b);
    check(len>0);
    const ux=(x-a)/len,uy=(y-b)/len;
    const bag=bases.some(([u,v])=>Math.hypot(u-x,v-y)<1);
    const inset=Math.min(len*.3,bag?5+unit:2*unit),size=Math.min(unit,(len-inset)/12);
    const tip=[x-ux*inset,y-uy*inset];
    path[path.length-1]=tip;
    const stroke={'stroke-linejoin':'round','stroke-linecap':'round'};
    const line={points:pairs(path),fill:'none',...stroke};
    if(move||run||(!m.action&&m.dashed))line['stroke-dasharray']=`${(move?2:8)*unit} ${6*unit}`;
    root.append(svg('polyline',{...line,stroke:'#fffefa','stroke-width':5*unit}),
      svg('polyline',{...line,stroke:fill,'stroke-width':3*unit}));
    const transform=`translate(${tip}) rotate(${Math.atan2(uy,ux)*180/Math.PI}) scale(${size})`;
    if(move){
      const head={d:'M-9 -6L0 0 -9 6',transform,fill:'none',...stroke};
      root.append(svg('path',{...head,stroke:'#fffefa','stroke-width':5}),svg('path',{...head,stroke:fill,'stroke-width':3}));
    }else root.append(svg('path',{d:'M0 0L-12 -6 -10 0 -12 6Z',transform,fill,stroke:'#fffefa','stroke-width':1,...stroke}));
    obstacles.push({x:tip[0]-ux*5*size,y:tip[1]-uy*5*size,r:7*size});
    reserveLine(path,unit,obstacles);
  }
  function fieldLabels(root,items,frame,obstacles){
    const {x:left,y:top,w,h,unit:s}=frame;
    const leaders=svg('g'),pins=svg('g'),badges=svg('g');
    root.append(leaders,pins,badges);
    obstacles.push(...items.filter(m=>m.type!=='label'));
    for(const item of items){
      const {x,y,type,text,fill}=item,runner=type==='runner',badge=runner||type==='marker';
      if(type==='point'){
        pins.append(svg('circle',{cx:x,cy:y,r:item.r,fill,stroke:'#fffefa','stroke-width':s}));
        if(!text)continue;
      }
      const chars=Array.from(text),font=(badge && chars.length===3?11:14)*s;
      // Budget ems for narrow Latin and full-width characters; SVG textLength
      // keeps the collision boxes stable even before the web font loads.
      let em=0;
      for(const c of chars)em+=/\s/.test(c) ? .3 : /[a-z]/.test(c) ? .49 : /[ -~]/.test(c) ? .6 : 1;
      const width=Math.min(w-16*s,em*font);
      const rx=badge?13*s:width/2+3*s,ry=badge?13*s:10*s;
      // Keep the anchor fixed. Move only the annotation, preferring nearby
      // open space over covering another player, base, arrowhead or label.
      let best;
      function tryAt(u,v){
        const cx=Math.max(left+rx+2*s,Math.min(left+w-rx-2*s,u));
        const cy=Math.max(top+ry+2*s,Math.min(top+h-ry-2*s,v));
        const distance=Math.hypot(cx-x,cy-y)/s;
        let score=distance;
        for(const o of obstacles){
          if(o===item&&badge)continue;
          const dx=cx-o.x,dy=cy-o.y;
          const overlap=type==='marker'&&o.r ? Math.hypot(dx,dy)<rx+o.r+s :
            Math.abs(dx)<rx+(o.rx??o.r)+s && Math.abs(dy)<ry+(o.ry??o.r)+s;
          if(overlap)score+=o.line?12:o.rx?1000:100;
        }
        if(!best||score<best.score)best={cx,cy,score,distance};
      }
      tryAt(x,y);
      for(let gap=12;gap<=60&&best.score>gap;gap+=16){
        for(const [dx,dy] of [[0,-1],[1,0],[-1,0],[0,1],[1,-1],[-1,-1],[1,1],[-1,1]])
          tryAt(x+dx*(rx+gap*s),y+dy*(ry+gap*s));
      }
      const {cx,cy,distance}=best;
      obstacles.push({x:cx,y:cy,rx,ry});
      if(distance>1){
        leaders.append(svg('line',{x1:x,y1:y,x2:cx,y2:cy,stroke:'#fffefa','stroke-width':3*s}),
          svg('line',{x1:x,y1:y,x2:cx,y2:cy,stroke:fill,'stroke-width':1.4*s}));
        if(badge)pins.append(svg('circle',{cx:x,cy:y,r:item.r,fill,stroke:'#fffefa','stroke-width':s}));
      }
      if(runner)badges.append(svg('rect',{x:cx-rx,y:cy-ry,width:2*rx,height:2*ry,rx:4*s,fill:'#fffefa',stroke:fill,'stroke-width':2*s}));
      else if(badge)badges.append(svg('circle',{cx,cy,r:rx,fill,stroke:'#fffefa','stroke-width':1.5*s}));
      if(text){
        const tag=label(cx,cy,text,runner||!badge?fill:'white',font);
        if(!badge){
          tag.setAttribute('paint-order','stroke');tag.setAttribute('stroke','#fffefa');tag.setAttribute('stroke-width',4*s);
        }
        if(!badge||chars.length===3||width>21*s){
          tag.setAttribute('textLength',badge?Math.min(21*s,width):width);tag.setAttribute('lengthAdjust','spacingAndGlyphs');
        }
        badges.append(tag);
      }
    }
  }
  function draw(spec,templates,park,measured){
    const diamond=spec.view==='field', z=templates.zone, inks=templates.inks;
    check((diamond || spec.view==='zone') && (!park || diamond));
    check(['illustrative','measured','schematic'].includes(spec.mode));
    const marks=spec.mode==='measured'?measured:spec.marks;
    check(Array.isArray(marks) && marks.length<=120 && (spec.mode!=='schematic'|| !marks.length));
    check(spec.mode!=='measured'|| (marks.length>0 && !spec.marks));
    const root=svg('svg',{viewBox:diamond?'-330 -490 660 590':'0 0 480 444',class:'board',role:'img','aria-label':spec.title});
    const wide=spec.mode==='measured' && marks.some(m=>['density','scatter'].includes(m.layout));
    root.append(svg('title',{},spec.title),diamond?field(templates.field,park,spec.dimensions):
      zone(z,wide || spec.mode==='measured' && marks.some(m=>m.layout)));
    function project(point){
      check(Array.isArray(point) && point.length===2 && point.every(Number.isFinite));
      const [x,y]=point;
      if(diamond){check(Math.abs(x)<=310 && y>=-75 && y<=460);return fieldPoint(point);}
      check(x>=-.48 && x<=1.48 && y>=-.33 && y<=1.18);
      return [z.left+x*z.width,z.bottom-y*z.height];
    }
    // Keep arrows behind position markers even if Composer describes people first.
    const layers={area:0,line:1,arrow:1,marker:2,runner:2,point:2,label:3};
    const ordered=spec.mode==='illustrative'?[...marks].sort((a,b)=>layers[a.type]-layers[b.type]):marks;
    const tactical=diamond && spec.mode==='illustrative';
    function coordinates(m){
      check((m.type==='runner'?tactical:templates.marks.includes(m.type)) && Object.hasOwn(inks,m.ink));
      if(spec.mode==='measured')check(['point','cloud','heat'].includes(m.type) && !m.label);
      if(m.type==='heat')return [];
      if(!['line','arrow','area','cloud'].includes(m.type))return [project(m.at)];
      check(Array.isArray(m.points) && m.points.length<=(m.type==='cloud'?1500:40));
      return m.points.map(project);
    }
    const drawing=ordered.map(m=>({m,pts:coordinates(m)}));
    const markers=drawing.filter(({m})=>m.type==='marker').map(({pts})=>pts[0]);
    const bases=[],obstacles=[],items=[];
    let frame;
    if(tactical){
      frame=fieldFrame(spec.dimensions?'full':spec.focus??'auto',drawing.flatMap(({pts})=>pts));
      root.setAttribute('viewBox',[frame.x,frame.y,frame.w,frame.h].join(' '));
      bases.push(...Object.values(templates.field.bases).map(fieldPoint));
      for(const [x,y] of bases)obstacles.push({x,y,r:5});
    }
    for(const {m,pts} of drawing){
      const fill=inks[m.ink];
      if(m.type==='heat'){
        check(!diamond && m.cells.length===(wide?108:9) && m.cells.every(n=>Number.isSafeInteger(n) && n>=0));
        const scaled=m.total!=null, cols=wide?12:3,w=z.width/(wide?6:3),h=z.height/(wide?6:3);
        const total=scaled?m.total:1, max=scaled?m.max:Math.max(1,...m.cells);
        check(Number.isSafeInteger(total) && total>0 && Number.isFinite(max) && max>=0 && (!scaled || spec.mode==='measured' && max<=1));
        m.cells.forEach((value,i)=>{
          const x=z.left+(i%cols-(wide?3:0))*w,y=z.bottom-z.height+(Math.floor(i/cols)-(wide?1:0))*h;
          const ratio=value/total, strength=ratio/(max || 1);
          check(strength<=1 && (!scaled || !value || max>0));
          const shape=m.layout==='scatter'?svg('circle',{cx:x+w/2,cy:y+h/2,r:Math.sqrt(strength)*w*.47,fill}):
            svg('rect',{x:x+1,y:y+1,width:w-2,height:h-2,fill,opacity:strength});
          if(scaled)shape.append(svg('title',{},`${value} / ${total} · ${(100*ratio).toFixed(2)}%`));
          root.append(shape);
          if(!wide){
            const ink=strength>.66?'white':'#081b2c';
            root.append(label(x+w/2,y+h/2-(scaled?10:0),String(value),ink,scaled?25:20));
            if(scaled)root.append(label(x+w/2,y+h/2+14,(100*ratio).toFixed(1)+'%',ink,17));
          }
        });
        if(wide)root.append(svg('rect',{x:z.left,y:z.bottom-z.height,width:z.width,height:z.height,fill:'none',stroke:'#142b44','stroke-width':3}));
      }else if(['line','arrow','area','cloud'].includes(m.type)){
        if(m.type==='cloud'){
          for(const [cx,cy] of pts)root.append(svg('circle',{cx,cy,r:5,fill,opacity:'.58'}));
          continue;
        }
        check(pts.length>=(m.type==='area'?3:2));
        if(m.type==='area'){
          root.append(svg('polygon',{points:pairs(pts),stroke:fill,'stroke-width':2,fill,'fill-opacity':'.24'}));continue;
        }
        if(tactical&&m.type==='arrow'){
          const roundTrip=m.action==='throw' && pts.length===2 && drawing.some(d=>
            d.m.action==='throw' && d.pts.length===2 && d.pts.every(([x,y],i)=>
              x===pts[1-i][0] && y===pts[1-i][1]));
          fieldArrow(root,m,pts,fill,frame.unit,bases,obstacles,roundTrip);continue;
        }
        if(tactical)reserveLine(pts,frame.unit,obstacles);
        root.append(svg('polyline',{points:pairs(pts),fill:'none',stroke:fill,'stroke-linejoin':'round','stroke-width':4,'stroke-dasharray':m.dashed?'8 5':'none'}));
        if(m.type==='arrow'){
          const [x,y]=pts.at(-1),[a,b]=pts.at(-2),angle=Math.atan2(y-b,x-a);check(x!==a||y!==b);
          // Leave the tip visible when the receiving player's badge covers
          // the last point. The line itself still reaches the target.
          const inset=markers.some(([u,v])=>Math.hypot(u-x,v-y)<5)?(diamond?23:19):0;
          root.append(svg('path',{d:'M0 0L-17 -8-14 0-17 8Z',fill,stroke:'#fffdf6','stroke-width':1,
            transform:`translate(${x} ${y}) rotate(${angle*180/Math.PI}) translate(${-inset} 0)`}));
        }
      }else{
        const [cx,cy]=pts[0],text=m.label || '';
        check(typeof text==='string' && (tactical?Array.from(text).length:text.length)<=(m.type==='label'?36:3));
        if(tactical){
          const r=(m.type==='point'?4:3)*frame.unit;
          items.push({x:cx,y:cy,r,type:m.type,text,fill});
        }else if(m.type==='label'){
          const size=diamond?21:16, halfWidth=Math.min((diamond?310:230),text.length*size*.47);
          const left=diamond?-320:6,right=diamond?320:474;
          const tag=label(Math.min(right-halfWidth,Math.max(left+halfWidth,cx)),cy,text,fill,size);tag.setAttribute('class','halo');root.append(tag);
        }else{
          const r=m.type==='point'?6:diamond?19:15;
          root.append(svg('circle',{cx,cy,r,fill,stroke:'#fffefa','stroke-width':2}));
          if(text)root.append(label(cx,cy,text,'white',diamond?19:16));
        }
      }
    }
    if(tactical)fieldLabels(root,items,frame,obstacles);
    return root;
  }
  return {draw,svg};
})();
