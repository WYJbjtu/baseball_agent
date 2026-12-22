"""Real browser / real loopback API, offline fixture worker. Run with port 8765 free.

python -m tools.visual_smoke [--screenshots /path/for/pngs] [--chromium /path/to/chrome]
"""
import argparse
import base64
import io
import json
import os
import socket
import time
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch

import uvicorn
from PIL import Image
from playwright.sync_api import sync_playwright

from ballagent import api, artifacts, awareness, delivery, product

URL = 'http://' + api.HOST
FIXTURES = Path(__file__).resolve().parents[1] / 'ballagent/ui/assets/fixtures.json'


def smoke(browser, out, cancelled, prior):
    page = browser.new_page(viewport={'width':1400, 'height':1000}, reduced_motion='reduce')
    page.set_default_timeout(6000)
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.on('request',lambda r: None if r.url.startswith((URL+'/', 'blob:')) else errors.append('external request'))
    page.on('console',lambda m: errors.append(m.text) if 'Content Security Policy' in m.text else None)

    def wait(condition):
        # Poll from the driver; page-side eval would intentionally fail CSP.
        for _ in range(120):
            if page.evaluate(condition):return
            page.wait_for_timeout(50)
        raise AssertionError(condition)

    def capture(name, full=True):
        page.evaluate('document.fonts.ready')
        assert page.evaluate('document.body.scrollWidth<=innerWidth'),name
        assert not page.locator('.unavailable').count(), name
        if out:
            out.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=out/(name+'.png'),full_page=full)

    page.goto(URL+'/')
    capture('desk')
    page.click('#sources');page.click('#connect');page.keyboard.press('Escape')
    page.click('#ideas button:first-of-type')
    assert 'Fried' in page.input_value('#question')
    page.fill('#question','Compare the pitchers. 比较两位投手。')
    page.press('#question','Control+Enter')
    page.wait_for_selector('#samples summary')
    assert page.is_enabled('#finish') and page.is_enabled('#cancel')
    page.click('#finish')
    page.wait_for_selector('#draft:not(:empty)')
    assert '草稿' in page.inner_text('#draft') and page.is_disabled('#finish')
    page.wait_for_selector('.native .player')
    wait('document.querySelector(".analysis img")?.naturalWidth===180')
    assert page.is_hidden('#live') and not page.locator('#thread details[open]').count()
    assert 'Finished early' in page.inner_text('#status') and '94.01' in page.inner_text('.native')
    assert page.locator('.mix .pitch').count()==6 and page.locator('.comparison table').count()==1
    assert page.locator('#thread script').count()==0
    page.get_by_text('rows from python').click()
    page.get_by_text('Inspect method').click()
    wait('document.querySelector("pre").textContent.includes("Rows 1")')
    page.fill('#question','Follow up');page.click('#send');page.wait_for_selector('#samples summary');page.click('#cancel')
    assert cancelled.wait(4)
    wait('document.querySelector("#status").textContent.includes("Cancelled")')
    assert prior==[False,True] and page.locator('#turns button').count()==2
    page.click('#turns button:first-child');page.click('#latest');page.click('#new')
    assert not page.locator('#thread article').count() and page.is_visible('#welcome')
    print('NDJSON + draft, Finish now, table, session PNG, method, follow-up, cancel and reset passed')

    for width,height in [(1400,1030),(768,960),(390,844),(320,800)]:
        page.set_viewport_size({'width':width,'height':height})
        mobile='-narrow' if width==390 else ''
        page.goto(URL+'/');page.evaluate('document.fonts.ready')
        if width==390:capture('desk-narrow')
        assert page.evaluate('document.body.scrollWidth<=innerWidth')
        page.goto(URL+'/gallery#players')
        page.wait_for_selector('.shelf img');wait('document.querySelector(".portrait img").naturalWidth>0')
        assert page.locator('.player').count()==7 and page.locator('.trend svg').count()==1
        if width in [390,1400]:capture('players'+mobile,False)
        page.fill('.wrap input[type=search]','大谷翔平');assert page.locator('.shelf figure').count()>=2
        page.click('#sections a[href="#parks"]')
        page.wait_for_selector('.park-profile .board')
        if width in [390,1400]:capture('parks'+mobile)
        # Inspect every generated path at every width, not just the first selected park.
        plans=page.evaluate('''()=>[...document.querySelectorAll('.park-index button')].map(b=>{
          b.click();const drawing=document.querySelector('.park-profile svg');
          if(!drawing || /NaN|Infinity/.test(drawing.outerHTML) || document.body.scrollWidth>innerWidth)throw Error('bad field '+b.textContent);
          return drawing.querySelector('path').getAttribute('d');
        })''')
        assert len(set(plans))==30
        page.click('#sections a[href="#boards"]');page.wait_for_selector('.diagram .board')
        assert page.locator('.diagram .board').count()==4
        assert page.locator('.diagram:last-child').last.inner_text().count('598')==1
        if width==1400:capture('tactics')
        page.click('#sections a[href="#report"]');page.wait_for_selector('.analysis .player')
        assert '四缝线' in page.inner_text('.question') and '解读' in page.inner_text('.analysis')
        wait('Array.from(document.querySelectorAll(".portrait img")).every(i=>i.naturalWidth>0)')
        if width in [390,1400]:capture('answer'+mobile)
        page.click('#sections a[href="#states"]');page.wait_for_selector('#live:not([hidden])')
        assert page.locator('.portrait svg').count()==1 and '—' in page.inner_text('.player')
        if width==390:
            wait('document.querySelector("#draft").textContent.endsWith("sizes.")')
            capture('stream-narrow')
        assert page.evaluate('document.body.scrollWidth<=innerWidth')
    # Club, capture date and identity must be independently checked. A
    # transfer year without a narrower sample is not a one-uniform decision.
    assert page.evaluate('''async()=>{
      const pick=(player,year,team)=>Scorebook.resolvePortrait({player,year,team});
      const card={answerBody:document.createElement('div')};card.answerBody.className='analysis';
      card.answerBody.append(document.createElement('p'),document.createElement('p'));
      const item={after:1,spec:{v:1,kind:'park',team:111,venue:3,season:2025},records:{}};
      const data={request:'live',presentation:{v:1,request:'previous',items:[item]}};
      await Scorebook.place(card,data);if(card.answerBody.children.length!==2)return false;
      data.presentation.request='live';data.presentation.items.unshift({...item,spec:{kind:'bad'}});
      await Scorebook.place(card,data);
      return card.answerBody.children.length===3 && !!card.answerBody.children[1].querySelector('.park-profile') &&
        pick(543037,2014)?.team==='PIT' && pick(543037,2019)?.team==='HOU' && pick(543037,2022)?.team==='NYY' &&
        pick(660271,2022)?.capture==='2022-07-08' && pick(660271,2024)?.team==='LAD' &&
        !pick(453286,2021) && pick(453286,2021,'WSH')?.team==='WSH' && !pick(453286,2021,'LAD') &&
        pick(605141,2019)?.team==='BOS' && !pick(999999,2023) && !pick(605483,2022);
    }''')
    # Exercise missing derivatives, malicious labels and rejection of ungrounded motion.
    assert page.evaluate('''()=>{
      const s={v:1,kind:'board',mode:'illustrative',view:'zone',title:'<script>',marks:[{type:'label',at:[0,0],ink:'navy',label:'<img src=x>'}]};
      const bad=(a,d)=>Scorebook.render(a,d).className==='unavailable';
      const out=Scorebook.render(s);
      return !out.querySelector('img,script') && out.textContent.includes('<img src=x>') && bad({...s,view:'html'}) &&
        bad({...s,marks:[{type:'point',ink:'navy',at:[NaN,0]}]}) && bad({...s,mode:'measured',ref:'t0',marks:undefined},
          {t0:{source:'fixture',view:'zone',marks:[{type:'arrow',ink:'navy',points:[[0,0],[1,1]]}]}});
    }''')
    page.route('**/assets/portraits/*',lambda r:r.abort())
    page.goto(URL+'/gallery#report');page.wait_for_selector('.analysis .portrait svg')
    wait('document.querySelectorAll(".analysis .portrait img").length===0')
    assert page.locator('.analysis .portrait svg').count()==2
    assert not errors,errors
    print('All 30 venues at 320/390/768/1400, gallery navigation, fallback, CJK, measured & schematic validation passed')


def run(args):
    prior=[];cancelled=Event()
    sample=json.loads(FIXTURES.read_text())['friedMix']
    def worker(question,run,*,previous,cancel,finish_now,progress):
        prior.append(bool(previous))
        progress({'type':'progress','message':'Reading a local test fixture…'})
        progress({'type':'sample','source':'fixture','years':[2022],'total':1,'rows':[{'n':10}]})
        for _ in range(160):
            if cancel.wait(.05):
                cancelled.set();return 'cancelled'
            if finish_now.is_set():break
        else:raise RuntimeError('no finish signal')
        progress({'type':'draft','text':'草稿 · provisional'})
        time.sleep(.45)
        png=io.BytesIO();Image.new('RGB',(180,50),'navy').save(png,format='PNG')
        t=dict(png=base64.b64encode(png.getvalue()).decode(),columns=['n'],rows=[[10]],code='fixture',
               source='python',version={},years=[2022],inputs=[],digest='fixture',executed='fixture')
        handle=dict(ref='t0',source='python',total_rows=1,citation=1,figure=artifacts.figure(t))
        run.memory={'analytical_focus':{'tables':[handle]},'native_tables':{'t0':t}}
        run.event('objective_terminal',reason='finish_now',status='partial')
        scope=dict(player='Max Fried',role='pitcher',competition='regular',year=2022)
        run.published=[dict(player_id=608331,scope=dict(scope,pitch='FF',metric='pitch_speed'),source='fixture',value=94.01,samples=885),
                       dict(player_id=608331,scope=dict(scope,metric='pitch_rows'),source='fixture',value=2818,samples=2818,breakdown=sample['breakdown'])]
        return '## Test summary\n**Example** <script> [1].\n\n| Q | A |\n|---|---|\n| n | 10 |\n\nEvidence:\n[1] Fixture.'

    fake={'archive':{},'postgres':{},'shared_knowledge':{},'web':{}}
    with socket.socket() as sock, sync_playwright() as pw:
        sock.bind(('127.0.0.1',8765))
        browser=pw.chromium.launch(executable_path=args.chromium)
        with patch.dict(os.environ,{'DEEPSEEK_API_KEY':'local-test-double','BASEBALL_WEB_ENABLED':'0','BASEBALL_PRODUCT_DIAGNOSTICS':'0'}), \
             patch.object(delivery,'deliver',worker), patch.object(product,'status',return_value={}), patch.object(awareness,'catalog',return_value=fake):
            server=uvicorn.Server(uvicorn.Config(api.create_app(limits=product.Limits()),log_level='error',proxy_headers=False))
            thread=Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);thread.start()
            try:
                for _ in range(100):
                    if server.started:break
                    time.sleep(.02)
                assert server.started
                smoke(browser,args.screenshots,cancelled,prior)
                print('Chromium',browser.version)
            finally:
                browser.close();server.should_exit=True;thread.join(4)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots',type=Path)
    parser.add_argument('--chromium')
    run(parser.parse_args())
