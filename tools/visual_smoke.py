"""Real browser / real loopback API, offline fixture worker. Uses an ephemeral port.

python -m tools.visual_smoke [--screenshots /path/for/pngs] [--chromium /path/to/chrome]
"""
import argparse
import base64
import io
import json
import os
import socket
import time
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch

import uvicorn
from PIL import Image
from playwright.sync_api import sync_playwright

from ballagent import answer, api, artifacts, awareness, credits, delivery, presentation, product, spatial
from ballagent.answer import Assessed

URL = 'http://' + api.HOST
FIXTURES = Path(__file__).resolve().parents[1] / 'ballagent/ui/assets/fixtures.json'


def visual_packet():
    """Compile synthetic comparisons and a possible ground-ball turn, not a live result."""
    run=product.Limits().run()
    run.assessment=Assessed(['fixture'],[],['t0'],[],basis_lines=(0,),table_lines=(('t0',1),))
    grid=dict(source='parquet',years=[2025],columns=['inning',*spatial.COLUMNS],
              version={'processing':'research','source_relations':['pitches'],
                       'spatial':dict(schema='plate-grid-1',zone='personal',groups=['inning'],filters={})},
              rows=[[i,*spatial.counts(24,20,[0]*15+[i]+[0]*92)] for i in range(1,9)])
    run.memory={'native_tables':{'t0':grid},'analytical_focus':{'tables':[dict(ref='t0',citation=1)]}}
    run.event('visual_request',required={'field':1,'density':8})
    board=dict(kind='board',view='field',focus='infield',title='One possible 6–4–3',occupied=['1B'],after=1,
               text='Force at second. Turn only if the relay can beat the batter-runner.',
               marks=[dict(type='marker',at=at,label=name) for at,name in [('SS','SS'),('F4','4'),('F3','3')]]+[
                   dict(type='arrow',action='move',ink='blue',points=[start,end]) for start,end in [('F4','2B'),('F3','1B')]]+[
                   dict(type='arrow',action='throw',ink='brick',points=[start,end]) for start,end in [('SS','F4'),('F4','F3')]]+[
                   dict(type='route',points=['1B','2B']),dict(type='route',points=['H','1B']),
                   dict(type='label',at='2B',label='Force at second')])
    suffix='\n'.join(map(json.dumps,[board,dict(kind='locations',ref='t0',display='density',after=2)]))
    run.presentation=presentation.compile_views(run,suffix,'Illustrate')
    return dict(request=run.id,presentation=run.presentation,activity=api.activity(run),observations=[])


def photo_controls(browser):
    """Test real control behavior with a synthetic order and the shipped catalog."""
    for width in (1280,390,320):
        page=browser.new_page(viewport={'width':width,'height':860},has_touch=width<500)
        page.goto(URL+'/')
        page.evaluate('''async()=>{
          const catalog=await Scorebook.load();
          const players=[660271,605141, ...Array.from({length:7},(_,i)=>900000+i)];
          const positions=['DH','RF','CF','LF','2B','1B','3B','SS','C'];
          const records=Object.fromEntries(players.map((player,i)=>['player:'+player,{
            name:catalog.players.players[player]?.name || 'Fixture '+i,player,position:positions[i],slot:i+1,
            observedSide:'R',measurement:{year:2022,years:[2022],source:'[1] fixture',grain:'test',group:'slot '+(i+1),
              scope:{game_type:'R'},clauses:['Regular season'],metrics:{
                m0:{label:'Hits',column:'h',unit:'',definition:'SUM(hits)',places:0,value:i+10},
                m1:{label:'At bats',column:'ab',unit:'',definition:'SUM(ab)',places:0,value:i+100}}}
          }]));
          const refs=Object.keys(records),spec={v:1,kind:'lineup',mode:'proposed',refs,year:2022};
          const order=refs.map((k,i)=>'①②③④⑤⑥⑦⑧⑨'[i]+' '+records[k].name+' ('+positions[i]+')').join(' · ');
          const card=entry('Baseball Agent',order+'\\n\\nSynthetic order.');
          await Scorebook.place(card,{request:'test',presentation:{v:1,request:'test',items:[{after:1,spec,records}]}});
        }''')
        order=page.locator('.batting-order')
        assert page.locator('.analysis>p').first.is_hidden()
        assert order.locator('.batter').count()==9 and order.locator('.measure').count()==18
        assert order.locator('.batter-position').first.inner_text()=='DH'
        assert order.locator('.batter-side').last.inner_text()=='Batted R'
        assert order.locator('.binding').count()==1 and order.locator('.photo-credit').count()==1
        assert 'Archive photo' not in order.inner_text()
        toggle=order.locator('.photo-credit summary')
        if width<500:
            toggle.tap()
        else:
            toggle.focus()
            page.keyboard.press('Enter')
        assert order.locator('.photo-credit[open]').count()==1
        assert order.evaluate('''async box=>{
          const catalog=await Scorebook.load(),entries=box.querySelectorAll('.photo-entry');
          const imgs=[...box.querySelectorAll('.portrait img')];
          return imgs.length===2 && imgs.every((img,i)=>{
            const asset=catalog.players.assets[img.src.split('/').pop().split('.')[0]];
            const credit=entries[i],links=credit.querySelectorAll('a');
            return ['credit','context','title','changes','version','license','capture'].every(k=>credit.innerText.includes(asset[k])) &&
              links[0].getAttribute('href')===asset.source && links[1].getAttribute('href')===asset.licenseUrl;
          }) && document.body.scrollWidth<=innerWidth &&
            [...box.querySelectorAll('details')].every(d=>d.scrollWidth<=d.clientWidth+1);
        }''')
        toggle.press('Space')
        assert order.locator('.photo-credit[open]').count()==0
        page.emulate_media(media='print')
        assert order.locator('.photo-entry').first.is_visible()
        page.close()
    print('Measured order, single fallback, keyboard and touch photograph credits passed')


def preferences(browser):
    for width in (1280,390,320):
        page=browser.new_page(viewport={'width':width,'height':844},has_touch=width<500)
        asks=[]
        page.on('request', lambda req: asks.append(req.url) if req.method=='POST' else None)
        page.goto(URL+'/')
        profile, effort=page.locator('#profile'),page.locator('#effort')
        assert (profile.input_value(),effort.input_value())==('Standard','Medium')
        assert page.get_by_label('Research profile').count()==1 and page.get_by_label('Thinking effort').count()==1
        for mode in ('Light','Standard','Expert'):
            for level in ('Low','Medium','High'):
                profile.select_option(label=mode)
                effort.select_option(label=level)
                assert page.evaluate('document.body.scrollWidth<=innerWidth')
        page.reload()
        assert (profile.input_value(),effort.input_value())==('Expert','High')
        for selector in ('#sources','#restore'):
            if width<500:page.tap(selector)
            else:page.press(selector,'Enter')
        assert (profile.input_value(),effort.input_value())==('Standard','Medium')
        assert not asks
        for mode in ('Light','Standard','Expert'):
            for level in ('Low','Medium','High'):
                profile.select_option(label=mode)
                effort.select_option(label=level)
                page.fill('#question','Profile fixture')
                page.click('#send')
                page.get_by_text('Received '+mode+' '+level,exact=True).wait_for(timeout=5000)
                assert page.evaluate('document.body.scrollWidth<=innerWidth')
        assert len(asks)==9
        page.close()
    print('All nine submissions, local preferences and reset passed at 1280/390/320')


def credit_controls(browser):
    for width in (1280,390,320):
        page=browser.new_page(viewport={'width':width,'height':860},has_touch=width<500)
        page.goto(URL+'/')
        for turn in range(2):
            page.fill('#question','Credit fixture')
            page.click('#send')
            page.locator('.credit-link').nth(turn).wait_for(timeout=5000)
        assert 'copyrighted' not in page.inner_text('#thread')
        assert page.inner_text('#data-credits').count(credits.RETROSHEET)==1
        assert page.locator('#data-credits a').evaluate_all('links=>links.map(a=>a.href)')==[
            'https://www.retrosheet.org/', 'https://github.com/chadwickbureau/register',
            'https://opendatacommons.org/licenses/by/1-0/']
        page.locator('.credit-link').first.click()
        assert page.locator('#data-credits').evaluate('e=>e===document.activeElement')
        assert page.evaluate('document.body.scrollWidth<=innerWidth')
        copy_selection='''selector=>{
          const range=document.createRange(), selection=getSelection();
          range.selectNodeContents(document.querySelector(selector));selection.removeAllRanges();
          selection.addRange(range);
          const event=new ClipboardEvent('copy',{clipboardData:new DataTransfer(),cancelable:true});
          document.dispatchEvent(event);
          selection.removeAllRanges();
          return event.clipboardData.getData('text/plain');
        }'''
        for selector in ['.reply .analysis','#thread','#desk .column']:
            copied=page.evaluate(copy_selection,selector)
            assert 'Scoring evidence' in copied and all(copied.count(note)==1 for note in credits.NOTICES.values())
            assert copied.count('Chadwick Baseball Bureau Persons Register')==1
        page.get_by_text('row from python').first.click()
        with page.expect_response(lambda r: '/api/artifact?' in r.url and 'offset=0' in r.url) as received:
            page.get_by_text('Inspect method').first.click()
        assert received.value.json()['data_credits']==credits.NOTICES
        with page.expect_download() as dl, page.expect_response(lambda r: 'format=png' in r.url) as image:
            page.get_by_text('Download PNG').first.click()
        assert image.value.headers['data-credits']==' '.join(credits.NOTICES.values())
        assert dl.value.suggested_filename=='t0-credited.png'
        with Image.open(dl.value.path()) as export:
            assert export.height>50 and export.crop((0,50,export.width,export.height)).convert('L').getextrema()[0]<100
        page.emulate_media(media='print')
        assert page.locator('.evidence p').first.is_visible() and page.is_visible('#credit-register')
        assert page.is_hidden('#dock')
        page.emulate_media(media='screen')
        page.click('#new')
        assert page.is_hidden('#data-credits')
        page.evaluate('''notice=>{
          entry('Baseball Agent','Finding.\\n\\n'+notice,{retrosheet:notice});
        }''',credits.RETROSHEET)
        assert page.is_visible('#credit-retrosheet') and page.is_hidden('#credit-register')
        page.evaluate("entry('Baseball Agent','Finding and another credit.',{retrosheet:'another credit.'})")
        assert 'another credit.' in page.inner_text('#thread')
        page.close()
    print('Shared source notices, copy, links, credited PNG, print and reset passed at 1280/390/320')


def open_section(page, key):
    section=page.locator(f'#sections a[href="#{key}"]')
    category=section.locator('..').get_attribute('data-category')
    if not section.is_visible():
        if page.is_visible('#category'):
            page.select_option('#category',label=category)
        else:
            page.locator('#categories').get_by_text(category,exact=True).click()
        section.wait_for()
    section.click()
    page.wait_for_selector(f'#sections a[href="#{key}"][aria-current=page]')
    assert page.locator('#categories a[aria-current=true]').text_content()==category
    assert page.locator('#category option:checked').text_content()==category
    assert 2<=page.locator('#sections a:visible').count()<=3


def gallery_controls(page, capture, width):
    """Exercise the shipped packets, controls and gallery-only registration."""
    for key, count in [('games',3),('clubs',3),('profiles',4),('orders',5),('changes',4),
                       ('defense',2),('events',3),('spray',2),('pitch',5),('sequences',5),('charts',4)]:
        open_section(page,key)
        assert page.locator('.library-example').count()==count,key
        assert page.evaluate('''()=>[...document.querySelectorAll('.library-example svg')].every(
            svg=>!/NaN|Infinity/.test(svg.outerHTML))'''),key
        capture(f'{key}-{width}')
        text=page.inner_text('#exhibit')
        if key=='games':
            assert page.locator('.game-runs').all_text_contents()==['1','2','1','2']
            assert page.locator('.innings tr').count()==3 and page.locator('.order-row').count()==18
            assert 'Hypothetical' in text and 'Montreal Expos' in text and 'Oakland Athletics' in text
            assert not page.locator('.game-board').last.locator('.game-runs,.innings').count()
        if key=='clubs':
            assert page.locator('.club-grid .monogram').count()==30
            assert page.evaluate(r'''()=>[...document.querySelectorAll('.club-grid .monogram')].every(m=>{
              const rgb=getComputedStyle(m).backgroundColor.match(/\d+/g).map(v=>v/255)
              const lum=rgb.reduce((s,c,i)=>s+[.2126,.7152,.0722][i]*(c<=.04045?c/12.92:((c+.055)/1.055)**2.4),0);
              return getComputedStyle(m).color==='rgb(255, 255, 255)' && 1.05/(lum+.05)>=4.5;
            })''')
        if key=='profiles':
            mixed=page.locator('.player-files').nth(1)
            assert mixed.locator('.monogram').all_text_contents()==['WSH','SD']
            assert not mixed.locator('img').count() and 'n = 885' in text and 'n = 886' in text
        if key=='orders':
            assert page.locator('.order-row').count()==36
            assert page.locator('.batting-order .batter').count()==9
            assert 'Identity unresolved' in text and 'Proposed' in text
        if key=='changes':
            assert page.locator('.change-set').last.locator('.change-column').count()==0
            assert page.locator('.order-diff tr.revised').count()==4
            assert 'Unchanged' in text and 'No. 1 · CF → No. 2 · LF' in text
            fallback=page.evaluate('''()=>{
              const view=Scorebook.render({v:1,kind:'changes',refs:['x'],display:'order'},{x:{
                mode:'proposed',before:[{key:'a',name:'A',position:'CF'},{key:'b',name:'B'}],
                after:[{key:'a',name:'A'},{key:'b',name:'B'}]}});
              return view.textContent;
            }''')
            assert 'Slot comparison unavailable' in fallback and 'Retained · A' in fallback
            assert 'Unchanged · B' in fallback and '→' not in fallback
        if key=='defense':
            assert 'CONFLICT' in text.upper() and 'OPEN' in text.upper() and 'Generic field' in text
        if key=='events':
            assert 'Fenway Park' in text and not page.locator('.field-card').first.locator('.field-step').count()
            assert page.locator('.field-step').count()==4
            assert page.evaluate('''()=>{
              const {spec,records}=fieldExamples().events[0], view=()=>Scorebook.render(spec,records);
              const original=view().querySelector('.board').textContent;
              records.play.steps=[{action:'throw',points:['SS','1B']}];
              records.play.participants[0].at=[9,7];
              if(view().querySelector('.field-step') || original!==view().querySelector('.board').textContent)return false;
              records.play.mode='measured';records.play.frame='chart';records.play.points=[{x:5,y:5}];
              return view().className==='unavailable';
            }''')
        if key=='spray':
            assert '17 of 18' in text
            page.select_option('.field-filter select','Ground ball')
            assert '6 of 7' in page.inner_text('#exhibit')
        if key=='pitch':
            assert 'BINNED SCATTER' in text.upper() and '40 of 62 located' in text
            first, sample=page.locator('.pv').nth(0),page.locator('.pv').nth(1)
            first.get_by_text('Switch to pitcher view').click()
            assert 'Pitcher view' in first.inner_text()
            sample.locator('.pv-list button').nth(1).click()
            assert 'Zone bounds unavailable' in sample.inner_text()
            sample.locator('.pv-list button').nth(2).click()
            assert 'Location unavailable' in sample.inner_text()
            zones=page.locator('.pv').nth(2)
            values=zones.locator('.pv-value')
            assert values.count()==13 and values.nth(10).text_content()=='—'
            for metric in ('count','share','swing','contact','change','whiff'):
                zones.locator('select').select_option(metric)
                assert values.count()==13
                if metric=='count':assert values.nth(10).text_content()=='4'
                if metric=='share':assert '4 / 163' in zones.inner_text()
                if metric=='change':assert 'percentage points' in zones.inner_text()
            assert page.locator('.pv-small .pv-value').nth(9).text_content()=='0'
        if key=='sequences':
            assert 'Missing #2' in text and 'Truncated sequence' in text and '3 of 4 plotted' in text
        if key=='charts':
            assert page.locator('.lines svg circle').count()==8 and 'Whiskers' in text
            assert page.locator('.group-bar').count()==9 and page.locator('.scatter svg circle').count()==7
            page.locator('.lines summary').click()
            assert '91.2' in page.inner_text('.lines table')
        assert page.evaluate('document.body.scrollWidth<=innerWidth'),key
    page.click('#to-sections')
    assert page.evaluate("document.activeElement.hash==='#charts'")


def smoke(browser, out, cancelled, prior):
    preferences(browser)
    credit_controls(browser)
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
    assert page.is_visible('#question') and page.is_hidden('#gallery')
    page.click('#sources');page.click('#connect');page.keyboard.press('Escape')
    page.click('#ideas button:first-of-type')
    assert 'Fried' in page.input_value('#question')
    page.fill('#question','Compare the pitchers. 比较两位投手。')
    page.press('#question','Control+Enter')
    page.wait_for_selector('#samples summary')
    assert page.is_enabled('#finish') and page.is_enabled('#cancel')
    # The active receipt remains Standard / Medium. Both controls remain usable.
    page.select_option('#profile','Expert')
    page.select_option('#effort','High')
    assert 'Standard · Medium' in page.inner_text('#working')
    page.click('#library')
    page.wait_for_selector('#exhibit .game-board')
    page.click('#atlas')
    page.wait_for_selector('#stadium')
    page.click('#home')
    assert page.is_visible('#samples summary') and page.is_enabled('#finish')
    page.click('#finish')
    page.wait_for_selector('#draft:not(:empty)')
    assert '草稿' in page.inner_text('#draft') and page.is_disabled('#finish')
    page.wait_for_selector('.native .player')
    wait('document.querySelector(".analysis img")?.naturalWidth===180')
    wait('document.querySelector(".visual-receipt")?.textContent.split("Browser: ")[1]?.includes("python")')
    assert 'Partial visual delivery' not in page.locator('#thread').text_content()
    assert page.is_hidden('#live') and not page.locator('#thread details[open]').count()
    assert 'Finished early' in page.inner_text('#status') and '94.01' in page.inner_text('.native')
    assert page.locator('.mix .pitch').count()==6 and page.locator('.comparison table').count()==1
    assert page.locator('#thread script').count()==0
    page.get_by_text('row from python').click()
    page.get_by_text('Inspect method').click()
    wait('document.querySelector("pre").textContent.includes("Rows 1")')
    assert 'Standard · Medium' in page.locator('#thread').text_content()
    assert page.input_value('#profile')=='Expert' and page.input_value('#effort')=='High'
    page.fill('#question','Follow up')
    page.click('#library')
    page.evaluate("location.hash='report'")
    page.wait_for_selector('#exhibit .analysis .player')
    page.evaluate("location.hash='states'")
    page.wait_for_selector('#example-live')
    page.click('#home')
    assert page.input_value('#question')=='Follow up' and page.locator('#thread .reply').count()==1
    page.click('#send');page.wait_for_selector('#samples summary');page.click('#cancel')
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
        assert page.is_visible('#category')==(width<=840)
        assert page.locator('#categories a').count()==6
        assert page.locator('#sections a[aria-current=page]').get_attribute('href')=='#players'
        gallery_controls(page,capture,width)
        page.go_back()
        page.wait_for_selector('#sections a[href="#spray"][aria-current=page]')
        page.go_forward()
        page.wait_for_selector('#sections a[href="#charts"][aria-current=page]')
        page.click('#atlas')
        assert page.is_hidden('#library-nav')
        page.wait_for_selector('.park-profile .board')
        if width in [390,1400]:capture('parks'+mobile)
        # Inspect every generated path at every width, not just the first selected park.
        plans=page.evaluate('''()=>[...document.querySelectorAll('.park-index button')].map(b=>{
          b.click();const drawing=document.querySelector('.park-profile svg');
          if(!drawing || /NaN|Infinity/.test(drawing.outerHTML) || document.body.scrollWidth>innerWidth)throw Error('bad field '+b.textContent);
          return drawing.querySelector('path').getAttribute('d');
        })''')
        assert len(set(plans))==30
        page.click('#library')
        page.wait_for_selector('#exhibit .game-board')
        open_section(page,'boards');page.wait_for_selector('.diagram .board')
        assert page.locator('.diagram .board').count()==4
        assert page.locator('.diagram:last-child').last.inner_text().count('598')==1
        if width==1400:capture('tactics')
        open_section(page,'report');page.wait_for_selector('.analysis .player')
        page.wait_for_selector('.analysis .game-board')
        assert page.locator('.analysis .field-card').count()==1
        assert '四缝线' in page.inner_text('.question') and '解读' in page.inner_text('.analysis')
        wait('Array.from(document.querySelectorAll(".portrait img")).every(i=>i.naturalWidth>0)')
        if width in [390,1400]:capture('answer'+mobile)
        open_section(page,'states');page.wait_for_selector('#example-live:not([hidden])')
        assert page.locator('.portrait svg').count()==1 and '—' in page.inner_text('.player')
        if width==390:
            wait('document.querySelector("#example-draft").textContent.endsWith("sizes.")')
            capture('stream-narrow')
        assert page.evaluate('document.body.scrollWidth<=innerWidth')
    # Exercise the terminal renderer and its own browser receipt. No visual
    # plan is accepted by an endpoint. The same packet tests partial failure.
    page.goto(URL+'/')
    packet=visual_packet()
    receipt=page.evaluate('''async data=>{
      const card=entry('Baseball Agent','First paragraph.\\n\\nSecond paragraph.');
      present(card,data);await Scorebook.load();await new Promise(requestAnimationFrame);
      return card.querySelector('.visual-receipt').textContent;
    }''',packet)
    assert 'Browser: field, density × 8' in receipt,receipt
    assert page.locator('.analysis>p+.native .diagram').count()==1
    assert page.locator('.analysis>p:nth-of-type(2)+.native .locations').count()==2
    assert page.locator('.locations section').count()==8 and page.locator('.locations .board').count()==8
    assert all('40.00%' in caption for caption in page.locator('.locations figcaption').all_text_contents())
    assert '↑ z (%)' in page.locator('.locations .board').first.text_content()
    assert page.locator('.diagram svg rect[rx]').count()==2
    assert page.locator('.diagram svg polyline[stroke-dasharray]').count()>=4
    assert page.locator('.diagram svg').evaluate('el=>el.viewBox.baseVal.width<320')
    for width in (320,390,1400):
        page.set_viewport_size({'width':width,'height':920})
        assert page.evaluate('document.body.scrollWidth<=innerWidth')
        assert page.locator('.diagram svg').evaluate('''el=>{
          const box=el.getBoundingClientRect();const labels=[...el.querySelectorAll('text')].map(t=>t.getBoundingClientRect());
          return labels.every((r,i)=>r.left>=box.left && r.right<=box.right && r.top>=box.top && r.bottom<=box.bottom &&
            labels.slice(i+1).every(q=>r.right<=q.left || q.right<=r.left || r.bottom<=q.top || q.bottom<=r.top));
        }''')
    assert page.evaluate('''async data=>{
      const card=entry('Baseball Agent','Keep this prose.');
      data.presentation.items[0].spec.marks[0].ink='invalid';
      present(card,data);await Scorebook.load();await new Promise(requestAnimationFrame);
      return card.textContent.includes('Keep this prose.') && card.textContent.includes('Partial visual delivery') &&
         card.querySelector('.visual-receipt').textContent.includes('renderer rejected') && card.querySelectorAll('.locations section').length===8;
    }''',packet)
    assert page.evaluate('''async data=>{
      const card=entry('Baseball Agent','Extra component unavailable.');
      const bad=structuredClone(data.presentation.items[0]);bad.spec.marks[0].ink='unknown';
      data.presentation.items.push(bad);
      present(card,data);await Scorebook.load();await new Promise(requestAnimationFrame);
      return !card.textContent.includes('Partial visual delivery') && card.textContent.includes('renderer rejected') &&
        card.querySelector('.visual-receipt').textContent.includes('Browser: field, density × 8');
    }''',packet)
    print('Compiled infield labels, distinct arrows, split scale, placement, browser receipt and partial delivery passed')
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
    # Editorial identity, measured seasonal profile and pooled card are
    # distinct display contracts. These are synthetic renderer fixtures.
    assert page.evaluate('''()=>{
      const player=660271, name='Shohei Ohtani';
      const identity=Scorebook.render({v:1,kind:'identity',refs:['player:660271','team:LAD']},
        {'player:660271':{player,name},'team:LAD':{team:'LAD',name:'Los Angeles Dodgers'}});
      const fixture={player,name,year:2021,role:'pitcher',period:'Regular season',source:'fixture',
        metrics:{m0:{label:'Example',unit:'mph',places:1,value:90,n:70}}};
      const profile=Scorebook.render({v:1,kind:'players',refs:['a','b'],profile:true},
        {a:fixture,b:{...fixture,year:2022}});
      const pooled=Scorebook.render({v:1,kind:'players',refs:['a']},
        {a:{...fixture,year:null,pooledYears:[2021,2022,2023]}});
      const rateRow={...fixture,metrics:{m0:{label:'Miss rate',column:'rate',unit:'%',places:1,value:25,
          counts:{numerator:7,denominator:28,columns:['misses','swings']}}}};
      const rate=Scorebook.render({v:1,kind:'players',refs:['a']},{a:rateRow});
      const line=Scorebook.render({v:1,kind:'trend',metric:'m0',refs:['a','b']},
        {a:rateRow,b:{...rateRow,year:2022}});
      const population={...rateRow,player:null,role:null,name:'Observed population'};
      const panel=Scorebook.render({v:1,kind:'trend',metric:'m0',refs:['a','b']},
        {a:population,b:{...population,year:2025}});
      return panel.textContent.includes('Observed population') && panel.textContent.includes('intervening seasons not shown') &&
        !!panel.querySelector('svg polyline[stroke-dasharray]') && !line.querySelector('svg polyline[stroke-dasharray]') &&
        identity.querySelectorAll('.identity-tag').length===2 && !identity.querySelector('.measure') &&
        identity.querySelector('.monogram')?.textContent==='LAD' && !!identity.querySelector('.photo-credit a') &&
        profile.querySelectorAll('.portrait').length===1 && profile.querySelectorAll('.profile-line .sample').length===2 &&
        pooled.textContent.includes('Pooled · 2021, 2022, 2023') && !pooled.textContent.includes('LAD') &&
        !!pooled.querySelector('.photo-credit a') && rate.querySelector('.measure .sample')?.textContent==='7 / 28' &&
        rate.querySelector('.measure')?.title.includes('misses / swings') &&
        line.querySelector('svg')?.textContent.split('7 / 28').length===3;
    }''')
    print('Identity, seasonal profile, scoped portrait and pooled sample passed')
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
    assert page.locator('.analysis .portrait svg').count()==2 and not page.locator('.analysis .photo-credit').count()
    page.route('**/assets/templates.json',lambda r:r.abort())
    page.goto(URL+'/')
    assert page.evaluate('''async data=>{
      const card=entry('Baseball Agent','Explanation survives.');
      present(card,data);await Scorebook.load();await new Promise(requestAnimationFrame);
      return card.textContent.includes('drawing catalog unavailable') && card.textContent.includes('Partial visual delivery') &&
        card.textContent.includes('Explanation survives.') && !card.querySelector('.native');
    }''',packet)
    assert not errors,errors
    photo_controls(browser)
    print('Gallery packets, scoreboards, changes, field views, pitch controls, zone metrics and statistical charts passed')
    print('All 30 venues at 320/390/768/1400, gallery navigation, fallback, CJK, measured & schematic validation passed')


def adapter_controls(browser):
    """A private swatch stands in for operator artwork. No licensed files required."""
    from hashlib import sha256
    from ballagent import sql_tools
    png=io.BytesIO()
    Image.new('RGB',(27,27),'navy').save(png,format='PNG')
    digest=sha256(png.getvalue()).hexdigest()
    marks=[dict(club_id=111,variant='cap',surface='light',first=2025,last=2025,
                credit='Synthetic swatch',sha256=digest)]
    sql='SELECT zone AS cell, COUNT(*) AS seen FROM pitches GROUP BY 1'
    tree=sql_tools.compile_query(sql,'parquet',{'pitches'})[2]
    run=product.Limits().run()
    run.assessment=Assessed(['fixture'],[],['t0'],[],basis_lines=(0,),table_lines=(('t0',1),))
    table=dict(source='parquet',years=[2025],columns=['cell','seen'],rows=[[2,16],[12,15],[None,3]],
               version=dict(sql_tools.display_bindings(tree),processing='research',source_relations=['pitches']))
    run.memory={'native_tables':{'t0':table},'analytical_focus':{'tables':[dict(ref='t0',citation=1)]}}
    selector=dict(kind='chart',ref='t0',display='bars',metrics=['seen'])
    packet=presentation.compile_views(run,json.dumps(selector),'Group pitches')
    assert packet['items'], 'Expected an authorized measured chart'
    for width in (1280,320):
        page=browser.new_page(viewport={'width':width,'height':850})
        page.set_default_timeout(5000)
        page.route('**/assets/marks.json',lambda r:r.fulfill(json=marks))
        path=URL+'/assets/marks/'+digest+'.png'
        page.route(path,lambda r:r.fulfill(body=png.getvalue(),content_type='image/png'))
        page.goto(URL+'/gallery#games')
        image=page.locator('.game-board img.club-mark').first
        image.wait_for()
        assert image.evaluate('async e=>{await e.decode();return e.naturalWidth}')==27
        assert image.get_attribute('alt')=='BOS'
        assert page.locator('.game-board .monogram').count()>=4
        page.unroute(path)
        page.route(path,lambda r:r.abort())
        page.reload()
        page.wait_for_selector('.game-board .monogram')
        page.wait_for_function('document.querySelectorAll(".game-board img.club-mark").length===0')
        page.click('#home')
        page.evaluate('''async presentation=>{
          const card=entry('Baseball Agent','Example');
          await Scorebook.place(card,{request:presentation.request,presentation});
        }''',packet)
        page.wait_for_selector('#thread .pv-value')
        assert page.locator('#thread .pv-value').all_text_contents()[1]=='16'
        assert page.locator('#thread .group-bar').count()==3
        assert page.evaluate('document.body.scrollWidth<=innerWidth')
        page.close()
    print('Local artwork, missing file fallback and aggregate Gameday map passed')


def run(args):
    prior=[];cancelled=Event()
    sample=json.loads(FIXTURES.read_text())['friedMix']
    def worker(question,run,*,previous,cancel,finish_now,progress):
        choice=run.product_meter.selection
        if question=='Profile fixture':
            run.memory={'question':question,'observations':[]}
            return f'Received {choice.profile} {choice.effort}'
        if question=='Credit fixture':
            png=io.BytesIO();Image.new('RGB',(180,50),'navy').save(png,format='PNG')
            table=dict(png=base64.b64encode(png.getvalue()).decode(),columns=['n'],rows=[[10]],code='fixture',
                       source='python',version={'retrosheet':True},years=[2022],inputs=[],digest='fixture',executed='fixture')
            handle=dict(ref='t0',source='python',total_rows=1,citation=1,figure=artifacts.figure(table))
            run.memory={'analytical_focus':{'tables':[handle]},'native_tables':{'t0':table}}
            return answer.finish(run,'Scoring evidence [1].\n\nEvidence:\n[1] Fixture.', 'assessed', 'composer')
        assert (choice.profile,choice.effort)==(('Expert','High') if previous else ('Standard','Medium'))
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
        run.event('visual_request',required={'python':1})
        run.event('objective_terminal',reason='finish_now',status='partial')
        scope=dict(player='Max Fried',role='pitcher',competition='regular',year=2022)
        run.published=[dict(player_id=608331,scope=dict(scope,pitch='FF',metric='pitch_speed'),source='fixture',value=94.01,samples=885),
                       dict(player_id=608331,scope=dict(scope,metric='pitch_rows'),source='fixture',value=2818,samples=2818,breakdown=sample['breakdown'])]
        return '## Test summary\n**Example** <script> [1].\n\n| Q | A |\n|---|---|\n| n | 10 |\n\nEvidence:\n[1] Fixture.'

    fake={'archive':{},'postgres':{},'shared_knowledge':{},'web':{}}
    with TemporaryDirectory() as home, socket.socket() as sock, sync_playwright() as pw:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        global URL
        sock.bind(('127.0.0.1',0))
        host='127.0.0.1:'+str(sock.getsockname()[1])
        URL='http://'+host
        browser=pw.chromium.launch(executable_path=args.chromium)
        with patch.object(api,'HOST',host), patch.dict(os.environ,{'HOME':home,'BASEBALL_PRODUCT_PROCESSING':'research','OPENAI_API_KEY':'test-double','DEEPSEEK_API_KEY':'local-test-double','BASEBALL_WEB_ENABLED':'0','BASEBALL_PRODUCT_DIAGNOSTICS':'0','BASEBALL_CLUB_MARKS':''}), \
             patch.object(delivery,'deliver',worker), patch.object(product,'status',return_value={}), patch.object(awareness,'catalog',return_value=fake):
            policy=product.directory()/'interactive.json'
            policy.touch(mode=0o600)
            policy.write_text(json.dumps(dict(research=True,deepseek_cents=200,openai_cents=200)))
            server=uvicorn.Server(uvicorn.Config(api.create_app(limits=product.Limits()),log_level='error',proxy_headers=False))
            thread=Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);thread.start()
            try:
                for _ in range(100):
                    if server.started:break
                    time.sleep(.02)
                assert server.started
                adapter_controls(browser)
                smoke(browser,args.screenshots,cancelled,prior)
                print('Chromium',browser.version)
            finally:
                browser.close();server.should_exit=True;thread.join(4)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots',type=Path)
    parser.add_argument('--chromium')
    run(parser.parse_args())
