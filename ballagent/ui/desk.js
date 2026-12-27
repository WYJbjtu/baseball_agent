'use strict';
// This navigation is intentionally tab-local. No second transcript, URL IDs or browser storage.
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
    node('working').textContent='Researching…';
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
  node('status').textContent=modelUnavailable?'Archive only. Use Exact lookup for a measurement.':
    'Live questions and eligible evidence go to '+node('status').dataset.processor+'. Context expires after 15 minutes.';
  if(modelUnavailable){
    node('hint').textContent='Live questions off';
    node('ideas').hidden=true;
    node('open-lookup').className='';
  }
})();
