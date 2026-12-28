'use strict';
// Gallery packets. The public play below uses a manually reviewed scoring
// sequence. Every position, measurement and name in the other cases is invented.
globalThis.fieldExamples=()=>{
  const example=(kind,title,caption,records,options={})=>({
    title,caption,spec:{v:1,kind,refs:Object.keys(records),...options},records
  });
  const fenway={venue:3,year:2025};
  const events=[
    // https://www.mlb.com/gameday/yankees-vs-red-sox/2025/06/13/777537/final/box
    example('event','Turning two at Fenway','The play log establishes the order of the fielders. The drawing uses their position labels.',{
      play:{...fenway,mode:'recorded',title:'4–6–3 double play',scope:'June 13, 2025 · New York Yankees at Boston Red Sox',
        ordered:true,participants:[
          {position:'2B',name:'Kristian Campbell',note:'Fields the ground ball'},
          {position:'SS',name:'Trevor Story',note:'Takes the feed'},
          {position:'1B',name:'Romy Gonzalez',note:'Retires Jasson Domínguez at first'}],
        source:'MLB Gameday · Game 777537 · Play by play'}
    }),
    example('event','The pivot','A coaching example with a runner on first. The arrows show one possible approach to a 4–6–3.',{
      turn:{...fenway,synthetic:true,mode:'illustrative',title:'Cover the bag and turn',focus:'infield',
        participants:[{position:'2B',name:'Sol Vega'},{position:'SS',name:'Leon Hart'},{position:'1B',name:'Peter Lin'}],
        occupied:['1B'],bases:['2B','1B'],steps:[
          {action:'move',points:['SS','2B'],text:'The shortstop covers second.'},
          {action:'throw',points:['F4','2B'],text:'The second baseman feeds the shortstop to force the runner from first (R1).'},
          {action:'throw',points:['2B','1B'],text:'The shortstop throws to first.'},
          {action:'run',points:['H','1B'],text:'The batter-runner races to the bag.'}
        ]}
    }),
    example('event','Field observations','Synthetic coordinates demonstrate the separate view for measurements in a known physical frame.',{
      field:{synthetic:true,mode:'measured',frame:'home-ft',title:'Fielding locations',scope:'Three separate plays · Practice session',
        points:[{label:'Left fielder',x:-164,y:249},{label:'Center fielder',x:-41,y:307},{label:'Right fielder',x:119,y:192}]}
    })
  ];

  const positions=['P','C','1B','2B','3B','SS','LF','CF','RF'];
  const players=['Ari Moreno','Cam Rivers','Peter Lin','Sol Vega','Theo Santos','Leon Hart','Robin Lane','Kai Ellis','Riley Cruz'];
  const before=positions.map((position,i)=>({position,player:'demo-'+i,name:players[i]}));
  const after=before.map(a=>({...a}));
  after[6]={...before[7],position:'LF',at:[-123,233]};
  after[7]={position:'CF',player:'demo-9',name:'Emil Lake',at:[20,322],outs:321,period:'2024'};
  const base={...fenway,synthetic:true,scope:'Home defense · Practice game'};
  const defense=[
    example('alignment','Late-inning changes','Ellis moves to left and Lake enters in center. Blue marks a change of player at that position.',{
      start:{...base,mode:'recorded',title:'Before · Starting defense',assignments:before},
      finish:{...base,mode:'proposed',title:'After · Protecting a lead',assignments:after}
    },{compare:true}),
    example('alignment','Open positions','Two players share a proposed assignment at second. The right field spot is still open.',{
      draft:{synthetic:true,mode:'proposed',title:'Unsettled defense',scope:'Roster exercise · 2024',
        venue:3,year:2024,assignments:[...before.slice(0,-1),{position:'2B',name:'Alexandra Montoya-Johnson'}]}
    })
  ];

  const points=[
    [39,103,'Single','Line drive'],[65,63,'Out','Fly ball'],[165,31,'Home run','Fly ball'],
    [98,98,'Single','Line drive'],[128,142,'Out','Ground ball'],[73,159,'Single','Ground ball'],
    [215,105,'Double','Line drive'],[194,145,'Single','Ground ball'],[134,37,'Out','Fly ball'],
    [147,163,'Out','Ground ball'],[88,40,'Home run','Fly ball'],[152,72,'Out','Fly ball'],
    [32,122,'Double','Line drive'],[87,173,'Out','Ground ball'],[173,108,'Single','Line drive'],
    [117,64,'Triple','Line drive'],[168,171,'Out','Ground ball'],[null,null,'Out','Ground ball']
  ].map(([x,y,outcome,type])=>({x,y,outcome,type}));
  const spray=[
    example('spray','Spray by outcome','Select a batted-ball class to check the sample and its coverage. One ground ball lacks a coordinate pair.',{
      chart:{synthetic:true,mode:'sample',title:'Robin Lane',scope:'2025 · Practice games · Selected balls in play',
        frame:{width:240,height:240,home:[120,220],
          diamond:[[150,190],[120,160],[90,190]],guides:[[0,100],[240,100]]},points}
    }),
    example('spray','Direction across seasons','The percentages include unclassified balls in each sample. A missing direction stays separate from a recorded zero.',{
      earlier:{synthetic:true,mode:'directions',title:'Sol Vega · 2024',scope:'Practice games · Line drives',
        n:45,groups:{left:13,center:20,right:12,unclassified:0}},
      later:{synthetic:true,mode:'directions',title:'Sol Vega · 2025',scope:'Practice games · Line drives',
        n:33,groups:{left:17,center:9,right:null,unclassified:2}}
    })
  ];
  return {events,defense,spray};
};
