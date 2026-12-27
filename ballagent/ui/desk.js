'use strict';
// This navigation is intentionally tab-local. Only the two preferences persist across sessions.
(() => {
  const input=node('question'), turns=node('turns'), desk=node('desk');
  node('home').setAttribute('aria-current','page');
  for(const item of [node('home'),document.querySelector('.brand')])item.onclick=event=>{
    event.preventDefault();window.scrollTo(0,0);
  };
  for(const link of [node('atlas'),node('library')]){
    link.target='_blank';link.rel='noopener';link.title='Open in a new tab';
  }
  const resize=()=>{
    input.style.height='auto';
    input.style.height=Math.min(180,input.scrollHeight)+'px';
  };
  function show(element){element?.scrollIntoView({block:'start'});}
  function track(card,label,text){
    const lookup=label==='Archive measurement';
    if(label==='You' || lookup){
      desk.classList.add('reading');
      const link=document.createElement('button');link.type='button';
      link.textContent=lookup?`${node('player').value} · ${node('year').value} · ${node('pitch').value || 'All pitches'}`:text;
      link.title=link.textContent;
      link.addEventListener('click',()=>show(card));turns.append(link);
      requestAnimationFrame(()=>show(card));
    }
    input.placeholder='Ask a follow-up…';
  }
  globalThis.deskUI={track,reset(){
    turns.replaceChildren();desk.classList.remove('reading');
    input.placeholder='What would you like to know?';resize();window.scrollTo(0,0);
  },busy(on){
    node('open-lookup').disabled=on;
    const prefs=node('preferences');
    node('working').textContent='Researching…';
    if(selectable){
      if(on){
        node('working').textContent=profile.value+' · '+effort.value+' in progress';
        node('working').after(prefs);
      }else node('hint').before(prefs);
    }
    if(!on)resize();
  }};
  node('latest').addEventListener('click',()=>show(node('live').hidden?node('thread').lastElementChild:node('live')));
  input.addEventListener('input',resize);
  input.addEventListener('keydown',event=>{
    if(!event.isComposing && event.key==='Enter' && (event.ctrlKey || event.metaKey)){
      event.preventDefault();node('ask').requestSubmit();
    }
  });
  node('sources').onclick=()=>node('inventory').showModal();
  node('open-lookup').onclick=()=>node('exact').showModal();
  for(const button of node('ideas').querySelectorAll('button'))button.onclick=()=>{
    input.value=button.querySelector('strong').textContent;resize();input.focus();
  };
  const profile=node('profile'), effort=node('effort'), selectable=!node('preferences').hidden;
  if(selectable){
    const key='baseball.research.preferences.v1';
    const restore=(values={})=>{
      for(const select of [profile,effort]){
        const match=Array.from(select.options).find(o=>o.value===values?.[select.id]);
        select.value=(match || Array.from(select.options).find(o=>o.defaultSelected)).value;
      }
    };
    const choices=()=>({profile:profile.value,effort:effort.value});
    let limits;
    const describe=()=>{
      const text=node('profile-description');
      const expert=profile.value==='Expert', provider=expert?'openai':'deepseek';
      const remaining=limits?.interactive?.[provider]?.remaining_nano;
      let note=profile.selectedOptions[0].title;
      if(limits?.[provider+'_paused'])note='Provider paused. Review Sources & usage.';
      else if(remaining!=null && remaining<=(expert?800000000:20000000))
        note='Insufficient interactive allowance after holds. Review Sources & usage or run ./start-local --setup.';
      text.hidden=false;text.textContent=profile.title=note;
      node('status').dataset.processor=expert?'OpenAI':'DeepSeek';
      if(!controller && !modelUnavailable)node('status').textContent=
        'Live questions and eligible evidence go to '+node('status').dataset.processor+'. Context expires after 15 minutes.';
    };
    const save=()=>{
      describe();
      try{localStorage.setItem(key,JSON.stringify(choices()));}
      catch{node('status').textContent='Preferences apply to this tab only. Local storage is unavailable.';}
    };
    try{restore(JSON.parse(localStorage.getItem(key)));}catch{restore();}
    profile.onchange=effort.onchange=save;
    node('restore').hidden=false;
    node('restore').onclick=()=>{restore();save();node('inventory').close();};
    deskUI.choices=choices;
    deskUI.updateLimits=a=>{limits=a;describe();};
    describe();
  }
  node('status').textContent=modelUnavailable?'Archive only. Use Exact lookup for a measurement.':
    'Live questions and eligible evidence go to '+node('status').dataset.processor+'. Context expires after 15 minutes.';
  if(modelUnavailable){
    node('hint').textContent='Live questions off';
    node('ideas').hidden=true;
    node('open-lookup').className='';
  }
})();
