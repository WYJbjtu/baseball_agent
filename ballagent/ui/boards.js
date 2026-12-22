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
  function zone(z){
    const {left:x,bottom:y,width:w,height:h,divisions:n}=z;
    const g=svg('g');
    g.append(svg('rect',{x,y:y-h,width:w,height:h,fill:'#fcfbf5',stroke:'#17314b','stroke-width':2}));
    for(let i=1;i<n;i++)g.append(svg('path',{d:`M${x+w*i/n} ${y}v${-h}M${x} ${y-h*i/n}h${w}`,stroke:'#8e9aa6','stroke-dasharray':'5 3'}));
    g.append(svg('path',{d:'M130 366h220v23l-110 28-110-28z',fill:'#edebe1',stroke:'#687686','stroke-width':2}),
      label(240,387,'HOME PLATE','#556675',13),label(240,22,'CATCHER’S VIEW','#556675',14));
    return g;
  }
  function draw(spec,templates,park,measured){
    const diamond=spec.view==='field', z=templates.zone, inks=templates.inks;
    check((diamond || spec.view==='zone') && (!park || diamond));
    check(['illustrative','measured','schematic'].includes(spec.mode));
    const marks=spec.mode==='measured'?measured:spec.marks;
    check(Array.isArray(marks) && marks.length<=120 && (spec.mode!=='schematic'|| !marks.length));
    check(spec.mode!=='measured'|| (marks.length>0 && !spec.marks));
    const root=svg('svg',{viewBox:diamond?'-330 -490 660 590':'0 0 480 444',class:'board',role:'img','aria-label':spec.title});
    root.append(svg('title',{},spec.title),diamond?field(templates.field,park,spec.dimensions):zone(z));
    function project(point){
      check(Array.isArray(point) && point.length===2 && point.every(Number.isFinite));
      const [x,y]=point;
      if(diamond){check(Math.abs(x)<=310 && y>=-75 && y<=460);return fieldPoint(point);}
      check(x>=-.48 && x<=1.48 && y>=-.33 && y<=1.18);
      return [z.left+x*z.width,z.bottom-y*z.height];
    }
    for(const m of marks){
      check(templates.marks.includes(m.type) && Object.hasOwn(inks,m.ink));
      if(spec.mode==='measured')check(['point','cloud','heat'].includes(m.type) && !m.label);
      const fill=inks[m.ink];
      if(m.type==='heat'){
        check(!diamond && m.cells.length===9 && m.cells.every(n=>Number.isSafeInteger(n) && n>=0));
        const max=Math.max(1,...m.cells), w=z.width/3,h=z.height/3;
        m.cells.forEach((value,i)=>{
          const x=z.left+(i%3)*w,y=z.bottom-z.height+Math.floor(i/3)*h;
          root.append(svg('rect',{x:x+1,y:y+1,width:w-2,height:h-2,fill,opacity:value/max}),
            label(x+w/2,y+h/2,String(value),value/max>.74?'white':'#081b2c',20));
        });
      }else if(['line','arrow','area','cloud'].includes(m.type)){
        check(Array.isArray(m.points) && m.points.length<=(m.type==='cloud'?1500:40));
        const pts=m.points.map(project);
        if(m.type==='cloud'){
          for(const [cx,cy] of pts)root.append(svg('circle',{cx,cy,r:5,fill,opacity:'.58'}));
          continue;
        }
        check(pts.length>=(m.type==='area'?3:2));
        if(m.type==='area'){
          root.append(svg('polygon',{points:pairs(pts),stroke:fill,'stroke-width':2,fill,'fill-opacity':'.24'}));continue;
        }
        root.append(svg('polyline',{points:pairs(pts),fill:'none',stroke:fill,'stroke-linejoin':'round','stroke-width':4,'stroke-dasharray':m.dashed?'8 5':'none'}));
        if(m.type==='arrow'){
          const [x,y]=pts.at(-1),[a,b]=pts.at(-2);check(x!==a||y!==b);
          root.append(svg('path',{d:'M0 0L-17 -8-14 0-17 8Z',fill,transform:`translate(${x} ${y}) rotate(${Math.atan2(y-b,x-a)*180/Math.PI})`}));
        }
      }else{
        const [cx,cy]=project(m.at),text=m.label || '';
        check(typeof text==='string' && text.length<=(m.type==='label'?36:3));
        if(m.type==='label'){
          const tag=label(cx,cy,text,fill,diamond?21:16);tag.setAttribute('class','halo');root.append(tag);
        }else{
          const r=m.type==='point'?6:diamond?19:15;
          root.append(svg('circle',{cx,cy,r,fill,stroke:'#fffefa','stroke-width':2}));
          if(text)root.append(label(cx,cy,text,'white',diamond?19:16));
        }
      }
    }
    return root;
  }
  return {draw,svg};
})();
