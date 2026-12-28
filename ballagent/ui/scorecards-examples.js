'use strict';
// Public box-score facts, packaged archive examples and separate invented cases.
// None of these packets enters a research request or the conversation archive.
globalThis.scorecardExamples=(catalog,archive)=>{
  const exhibit=(kind,title,rows,options={},caption)=>{
    const records=Object.fromEntries(rows.map((d,i)=>['demo:'+i,d]));
    return {title,caption,spec:{v:1,kind,refs:Object.keys(records),...options},records};
  };
  // MLB Gameday 777537. Cross-check and player labels in COMPONENT_LIBRARY.md.
  const starters=rows=>rows.map(([name,position,player],i)=>({slot:i+1,name,position,player}));
  const source='MLB Gameday · Game 777537 · Box score';
  const game={mode:'recorded',date:'June 13, 2025',year:2025,park:'Fenway Park',competition:'Regular season',
    status:'Final',inning:'10 innings',source,
    away:{team:'NYY',runs:1,hits:4,errors:0,starter:'Ryan Yarbrough',innings:[0,0,0,0,0,0,0,0,1,0],
      order:starters([['Paul Goldschmidt','1B',502671],['Ben Rice','DH'],['Aaron Judge','RF',592450],
        ['Cody Bellinger','CF',641355],['Anthony Volpe','SS',683011],['Jasson Domínguez','LF'],
        ['DJ LeMahieu','2B'],['Austin Wells','C',669224],['Oswald Peraza','3B',672724]])},
    home:{team:'BOS',runs:2,hits:6,errors:1,starter:'Garrett Crochet',innings:[0,1,0,0,0,0,0,0,0,1],
      order:starters([['Rob Refsnyder','LF'],['Rafael Devers','DH',646240],['Romy Gonzalez','1B'],
        ['Carlos Narváez','C'],['Roman Anthony','RF',701350],['Trevor Story','SS',596115],
        ['Abraham Toro','3B'],['Ceddanne Rafaela','CF'],['Kristian Campbell','2B']])},
    summary:'Aaron Judge tied it with a solo homer in the ninth. Carlos Narváez singled home the winning run in the tenth.'};
  const games=[
    exhibit('scoreboard','Extra innings in Boston',[game]),
    exhibit('scoreboard','Compact result',[game],{compact:true}),
    exhibit('scoreboard','Historical club names',[{mode:'hypothetical',year:2003,competition:'Postseason scenario',
      away:{team:'WSH'},home:{team:'ATH'}}],{compact:true},'Illustrative matchup only. No game or score is implied.')
  ];
  const clubs=[exhibit('directory','2025 edition',[{year:2025}])];
  for(const [year,team] of [[2004,'WSH'],[2024,'ATH']]){
    const t=catalog.parks.teams?.find(t=>t.code===team);
    const era=catalog['club-eras']?.[team]?.find(([a,b])=>a<=year && year<=b);
    if(!t || !era)continue;
    const [,,abbreviation,name]=era;
    const ref='team:'+team;
    clubs.push({title:year===2004?'Historical badges':null,spec:{v:1,kind:'team',refs:[ref],display:'badge'},
      records:{[ref]:{team,year,name,abbreviation,teamId:t.id}}});
  }
  const measure=(label,value,n)=>({label,value,n,places:0,unit:''});
  const offense=(walks,hr,n)=>({m0:measure('Walks',walks,n),m1:measure('Home runs',hr,n)});
  const synthetic='Synthetic · 2025 practice games · n = plate appearances';
  const choice={key:'a',name:'Milo Ellis',position:'LF',slot:2,metrics:offense(35,6,300)};
  const option={key:'b',name:'Ismael Vega',position:'LF',slot:2,metrics:offense(23,14,300)};
  const profiles=[
    exhibit('profile','Nameplates',[{name:'Aaron Judge',player:592450},{name:'Alexandra Montgomery-Santos'}],{compact:true},
      'Identity only · the second name is synthetic.'),
    exhibit('profile','One season, two clubs',[{name:'Juan Soto',player:665742,year:2022,role:'Batter',
      source:'Season directory · mixed affiliations, no single uniform selected'}]),
    exhibit('profile','Four-seam comparison',[archive.fried,archive.snell],{},
      'Packaged archive measurements. Each statistic keeps its own sample.'),
    exhibit('profile','Candidates for left field',[{...choice,candidate:'Selected',bats:'L',throws:'R',experience:'CF, RF'},
      {...option,candidate:'Alternative',bats:'R'}].map(p=>({...p,proposed:true,clubs:['SEA'],year:2025,source:synthetic})),{},
      'Synthetic candidates and measurements. Seattle is a proposed destination.'),
  ];
  const group=['Kai Ellis','Milo Ellis','Parker Quinn','Noel Rivera','Cameron Lee','Jules Moore','Henry Woods','Raúl Santos','Ken Cho']
    .map((name,i)=>({key:'slot-demo-'+i,name,slot:i+1,position:['CF','LF','RF','DH','3B','SS','1B','C','2B'][i]}));
  const draft=group.map((p,i)=>({...p,...(i!==2?{metrics:offense(30-i,8+i,275)}:{})}));
  const revised=[group[1],group[0],group[3],group[2],...group.slice(4)].map((p,i)=>({...p,slot:i+1}));
  const reorder=exhibit('changes','Same nine, different order',[{mode:'proposed',scope:'Before and after · synthetic lineup',before:group,after:revised}],{display:'order'});
  const orders=[
    exhibit('orders','Starting lineups',['away','home'].map(side=>({mode:'recorded',side,year:2025,scope:game.date,source,...game[side]})),{compact:true}),
    exhibit('orders','Proposed assignments',[{mode:'proposed',team:'SEA',year:2025,order:draft,scope:synthetic}],{},
      'Synthetic nine. The third hitter has no measured line.'),
    exhibit('orders','Batting slots only',[{mode:'proposed',scope:'Synthetic · identity review pending in slot 5',
      order:revised.map(({name,slot})=>({name,slot,unresolved:slot===5}))}],{compact:true}),reorder
  ];
  // Also exercise the original, strict single-order renderer. Names and
  // identities come only from the bundled catalog. No claims of team eligibility.
  const pool=[683011,646240,592450,502671,641355,701350,596115,669224,672724];
  if(pool.every(id=>catalog.players.players?.[id])){
    const refs=pool.map(id=>'player:'+id);
    orders.push({title:'A hypothetical nine',caption:'Original single-order renderer · an editorial sequence across clubs.',
      spec:{v:1,kind:'lineup',mode:'hypothetical',refs},records:Object.fromEntries(pool.map((player,i)=>
        [refs[i],{slot:i+1,player,name:catalog.players.players[player].name}]))});
  }
  const changes=[
    exhibit('changes','One substitution',[{mode:'proposed',scope:'Second spot · Left field',before:[choice],after:[option],
      tradeoff:'Vega has eight more homers and twelve fewer walks in equal samples.',source:synthetic}]),
    exhibit('changes','A change without numbers',[{mode:'proposed',scope:'Pinch hitter',before:[{key:'r',name:'Robin Hale',slot:7,position:'1B'}],
      after:[{key:'s',name:'Taylor Rivera',slot:7,position:'PH'}]}]),
    exhibit('changes','Reworking the outfield',[{mode:'proposed',scope:'Four selections · two new players',
      before:[group[0],group[1],group[2],group[3]],
      after:[{...group[0],slot:2,position:'LF'},{key:'m',name:'Tomas Lee',slot:3,position:'CF'},
        {key:'n',name:'Kiran Cole',slot:1,position:'RF'},group[3]]}],{},'The two groups show membership. No individual swaps are asserted.'),
    reorder
  ];
  const speed={column:'speed',label:'Mean release speed',definition:'Arithmetic mean over measured pitches',unit:'mph'};
  const chart=(title,display,metrics,rows,options={})=>exhibit('chart',title,rows,{
    display,metrics,periods:[2025],grain:'pitches',scope:{game_type:'R'},total:rows.length,
    sources:{demo:'Synthetic · n = measured pitches'},clauses:[],...options});
  const charts=[
    chart('Release speed by season','lines',[speed],['North','South'].flatMap((group,j)=>
      [91.5,92.7,93.4,93.3].map((v,i)=>{
        const value=j?[93.8,93.6,92.7,92.2][i]:v;
        return {year:2022+i,group,values:[{value,n:400+i*21+j*15,low:value-.3,high:value+.3}]};
      })),{periods:[2022,2023,2024,2025],interval:'Whiskers show supplied illustrative ranges (mph)'}),
    chart('Grouped bars','bars',['L','R'].map(stand=>({...speed,split:{stand}})),
      ['FF','SI','SL'].map((pitch,i)=>({group:'pitch type='+pitch,values:[{value:[95,94,85][i],n:300},{value:[96,93,null][i],n:i===2?0:200}]})),
      {subject:{name:'Synthetic pitching staff · 2025',team:'SEA',year:2025}}),
    chart('Ranked samples','bars',[speed],['West','North','East'].map((group,i)=>({group,rank:i+1,values:[{value:98-i,n:320+i*3}]}))),
    chart('Paired measurements','scatter',[speed,{column:'spin',label:'Mean spin',unit:'rpm',definition:'Mean spin rate in the same sample'}],
      [2020,2310,2180,2110,2430,2370,2270].map((value,i)=>({group:'Group '+(i+1),values:[{value:90+i,n:100},{value,n:100}]})))
  ];
  return {games,clubs,profiles,orders,changes,charts};
};
