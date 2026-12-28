'use strict';
// Hand-authored synthetic records. No game, pitch table or disclosure grant.
globalThis.pitchExamples=()=>{
  function exhibit(kind,title,caption,a,options={},b){
    const records=b?{a,b}:{a};
    return {title,caption,spec:{v:1,kind,refs:Object.keys(records),...options},records};
  }
  const mode='synthetic',pitcher='Reed',batter='Lee',stand='L';
  const duel={mode,year:2025,pitcher,batter,stand,result:'Strikeout',pitches:[
    {pitch_number:1,pitch_type:'FF',plate_x:-.55,plate_z:3.21,sz_bot:1.55,sz_top:3.45,release_speed:96.1,balls:0,strikes:0,outcome:'Called strike'},
    {pitch_number:2,pitch_type:'CH',plate_x:-.83,plate_z:1.42,sz_bot:1.52,sz_top:3.42,release_speed:86.5,balls:0,strikes:1,outcome:'Ball'},
    {pitch_number:3,pitch_type:'SL',plate_x:.43,plate_z:2.15,sz_bot:1.5,sz_top:3.41,release_speed:85.2,balls:1,strikes:1,outcome:'Foul'},
    {pitch_number:4,pitch_type:'FF',plate_x:.25,plate_z:3.81,sz_bot:1.53,sz_top:3.42,release_speed:97,balls:1,strikes:2,outcome:'Ball'},
    {pitch_number:5,pitch_type:'CH',plate_x:-.14,plate_z:1.26,sz_bot:1.54,sz_top:3.44,release_speed:86.9,balls:2,strikes:2,outcome:'Swing and miss'}
  ]};
  const sample={mode,year:2026,pitcher,stand:'R',sampleOf:48,pitches:[
    {pitch_type:'SI',plate_x:-.88,plate_z:2.5,sz_bot:1.61,sz_top:3.63},
    {pitch_type:'SI',plate_x:-.6,plate_z:1.72},
    {pitch_type:'SL',outcome:'Foul'}
  ]};
  const distribution={mode,scope:'2025 · Sliders vs left-handed batters',unclassified:3,baselineScope:'Baseline 2024',
    cells:[
      [1,4,1,1,0,8],[2,7,4,1,3,10],[3,4,1,0,1,3],
      [4,8,5,1,4,8],[5,13,10,0,10,18],[6,8,6,1,5,12],
      [7,14,10,3,7,6],[8,19,16,5,11,14],[9,12,9,4,5,11],
      [11,9,3,1,2,6],[12,4,0,0,0,3],[13,26,8,5,3,11],[14,32,15,9,6,10]
    ].map(([zone,n,swings,whiffs,contact,baselineN])=>({zone,n,swings,whiffs,contact,baselineN}))};
  distribution.n=distribution.cells.reduce((sum,c)=>sum+c.n,distribution.unclassified);
  distribution.baselineTotal=distribution.cells.reduce((sum,c)=>sum+c.baselineN,0);
  const plan={mode:'proposed',pitches:[
    {pitch_number:1,pitch_type:'FF',plate_x:.21,plate_z:3.25,sz_bot:1.5,sz_top:3.5},
    {pitch_number:2,pitch_type:'SL',plate_x:.53,plate_z:1.65,sz_bot:1.5,sz_top:3.5},
    {pitch_number:3,pitch_type:'CH',plate_x:-.3,plate_z:1.35,sz_bot:1.5,sz_top:3.5}
  ]};
  function arsenal(year,values,form='means'){
    return {mode,year,pitcher,form,pitches:values.map(([pitch_type,pfx_x,pfx_z,n,release_speed])=>
      ({pitch_type,pfx_x,pfx_z,n,release_speed}))};
  }
  // The existing locations renderer receives counts only. This small
  // histogram is independent of both the PA and the Gameday ID examples.
  const density=Array(108).fill(0);
  for(const [i,n] of [[14,5],[15,1],[16,4],[20,3],[28,4],[31,5],[33,3],[40,5],
                       [43,2],[54,8],[59,3],[68,6],[76,2],[84,1],[92,7]])density[i]=n;
  const histogram={zone:'personal',n:65,located:62,plane:'front',source:'Synthetic counts',
    label:'Synthetic · 2025 · Sliders',cells:[9,0,8,5,8,2,2,0,6],inside:40,window:59,density};
  return {
    pitch:[
      exhibit('strikezone','Five pitches, one hitter','Follow each pitch in a synthetic at-bat. The box follows the selected pitch’s bounds.',duel,{selected:4}),
      exhibit('strikezone','A sample from the mound','Synthetic sample. Select #2 for missing bounds or #3 for an unlocated pitch. Numbers identify rows only.',sample,{view:'pitcher'}),
      exhibit('zones','Where the swings missed','Synthetic Gameday zones. Compare whiff rate to pitch share or change from the prior season. A zone with no swings has no whiff rate.',distribution,{metric:'whiff'}),
      exhibit('zones','Compact count map','A smaller synthetic population with zero pitches in zone 11.',{mode,scope:'2026 · Four-seamers',n:26,unclassified:1,
        cells:[1,2,3,4,5,6,7,8,9,11,12,13,14].map((zone,i)=>({zone,n:[1,5,3,2,3,3,1,1,2,0,2,1,1][i]}))},{compact:true}),
      exhibit('locations','Aggregate bin centers','The existing scatter renderer sizes each circle by bin share. These synthetic counts carry no individual pitch coordinates.',
        histogram,{display:'scatter',synthetic:true})
    ],
    sequences:[
      exhibit('sequence','Pitch by pitch','The five-pitch synthetic example in order. Each box uses its own bounds.',duel),
      exhibit('sequence','Missing observations','The same synthetic sequence with a gap and no ending.',{...duel,pitches:[duel.pitches[0],duel.pitches[2]],truncated:true,result:null}),
      exhibit('sequence','Change eye level','A proposed three-pitch plan with illustrative targets and a 1.5–3.5 ft reference box.',plan),
      exhibit('movement','Year-over-year movement','Synthetic means. Circles show 2024 and diamonds show 2025. Each sample counts pitches with both movement measurements.',
        arsenal(2024,[['FF',-.74,1.13,327,95.8],['CH',-1.37,.63,214,85.9],['SL',.46,-.09,183,86.5],['CU',.7,-1.17,82,78.8]]),{},
        arsenal(2025,[['FF',-.39,1.44,386,96.3],['CH',-1.04,.19,249,86.7],['SL',.93,.01,134,85.4],['CU',.53,-.68,56,81.7]])),
      exhibit('movement','Single-pitch detail','Synthetic observations. The final pitch is missing vertical movement and stays in the table.',
        arsenal(2025,[['FF',-.57,1.48],['FF',-.24,1.2],['SL',.45,.14],['SL',.71,null]],'points'))
    ]
  };
};
