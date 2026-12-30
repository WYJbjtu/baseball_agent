"""Product wire and decision boundaries. No DNS, provider calls or operator ledger."""
import asyncio
import base64
from hashlib import sha256
import json
from io import BytesIO

import httpx
import pytest

from ballagent import (access, agent, answer, artifacts, composer, deepseek_web, knowledge, knowledge_runtime, model, product,
                       research, role_settings, search, source_http, web)
from ballagent.domain import TableReview, Verdict
from ballagent.product_composer import Article, render
from ballagent.runtime import Run, Stop
from test_research_desk import desk


HOST='news.example'
URL='https://news.example/recap'
SECRET='fixture-token'
BODY='The club announced on Monday that its catcher had signed a two-year deal.'


def wire(monkeypatch,handler):
    client=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(handler),**kw))


def reply(obj,status=200):
    return httpx.Response(status,stream=httpx.ByteStream(json.dumps(obj).encode()),headers={'content-type':'application/json'})


@pytest.fixture
def tools(desk,monkeypatch):
    for k,v in {'DEEPSEEK_API_KEY':SECRET,'BASEBALL_SEARCH_INDEX':'deepseek','BASEBALL_DEEPSEEK_TOOLS':'1',
                'BASEBALL_DEEPSEEK_CONTENT_HOSTS':json.dumps([HOST]),'BASEBALL_DEEPSEEK_IPV4':'1.1.1.1',
                'BASEBALL_DISCOVERY_ONLY':'0'}.items():monkeypatch.setenv(k,v)
    monkeypatch.setattr(product,'verified_pin',lambda h:'8.8.8.8' if h==HOST else None)
    return product.Limits(research_rounds=1).run()


def test_no_spending_without_explicit_operator_selection(tools,monkeypatch):
    monkeypatch.delenv('BASEBALL_DEEPSEEK_TOOLS')
    wire(monkeypatch,lambda req:pytest.fail('no paid route'))
    assert not search.index() and not web.available(tools)
    with pytest.raises(Stop):asyncio.run(deepseek_web.search('news',tools,()))
    monkeypatch.setenv('BASEBALL_DEEPSEEK_TOOLS','1')
    assert not web.available(Run())
    with pytest.raises(Stop):asyncio.run(deepseek_web.search('news',Run(),()))
    with pytest.raises(Stop):asyncio.run(source_http.get('api.deepseek.com','/v1/tools/fetch',{},'discovery',tools,web.JSON))
    for q in ('a'*129,'game site:api.crossref.org','game site:mcp.exa.ai'):
        with pytest.raises(Stop):asyncio.run(deepseek_web.search(q,tools,()))
    assert not product.status(tools.limits,tools.id)['research_tools']


@pytest.mark.parametrize('with_content',[True,False])
def test_search_to_window_assessment_and_citation(tools,monkeypatch,with_content):
    r=tools;r.diagnostics=True;sent=[];q='What was announced?';r.task.question=q;r.task.add(q,'request clause')
    def mock(req):
        sent.append(req.url.path)
        if req.url.path=='/robots.txt':
            assert req.method=='GET' and req.headers['host']==HOST and 'authorization' not in req.headers
            return httpx.Response(200,stream=httpx.ByteStream(b'User-agent: *\nDisallow: /private'),headers={'content-type':'text/plain'})
        assert req.headers['host']=='api.deepseek.com' and req.extensions['sni_hostname']=='api.deepseek.com'
        assert req.method=='POST' and req.headers['authorization']=='Bearer '+SECRET
        if req.url.path=='/v1/tools/search':
            assert json.loads(req.content)=={'query':'catcher after:2025','count':6,'need_content':True}
            return reply({'results':[{'title':'Signing','url':URL,'date':'2026-01-02T00:00:00Z','authority':3,'rerank_score':2.8,
                          'summary':'Not factual support','content':BODY if with_content else ''},
                         {'title':'Other','url':'https://other.example/new','content':'unapproved copy','summary':'private detail'}]})
        assert req.url.path=='/v1/tools/fetch' and json.loads(req.content)=={'url':URL}
        return reply({'title':'Club announcement','content':'# Announcement\n\n'+BODY})
    wire(monkeypatch,mock)
    async def decide(role,prompt,data,schema,run):
        assert role=='web_research' and 'unapproved copy' not in str(data) and 'private detail' not in str(data)
        if not data['searches']:return schema(action='search',source='web',query='catcher after:2025')
        assert not r.passages
        lead=data['index_metadata_not_evidence'][0]
        assert lead['authority']==3 and lead['rerank_score']==2.8 and lead['description']=='Not factual support'
        if not data['window']:return schema(document=0) if schema is research.SelectOriginal else schema(action='open',document=0)
        assert data['window'][0]['text']==BODY and 'provider_excerpt_window' in data
        assert schema is research.SelectPassages and data['additional_open_capacity']==0
        return schema(action='finish',keep=[0])
    assert not asyncio.run(research.investigate(q,r,decide))
    assert sent==['/v1/tools/search']+([] if with_content else ['/robots.txt','/v1/tools/fetch'])
    assert r.research_rounds==1 and len(r.passages)==1 and BODY not in str(r.events) and SECRET not in str(r.events)
    assert 'Not factual support' not in str(r.events)
    p=r.passages[0];assert p.fetched_from==(source_http.DS_SEARCH if with_content else source_http.DS_FETCH)
    assert p.index_published.startswith('2026-01-02') and p.text==BODY
    def assess():return answer.assess(q,[],Verdict(findings={'o0':['p0']}),r,r.passages)
    a=assess();assert a.refs==['p0'] and 'DeepSeek' in a.lines[0] and 'not an original read' in a.lines[0] and not r.memory
    async def compose(role,prompt,data,schema,run):
        assert BODY in str(data['evidence_lines']) and 'Not factual support' not in str(data)
        return schema(answer='The club announced a two-year deal for its catcher. [1]')
    result=asyncio.run(composer.deliver_answer(q,r,compose))
    assert URL in result and BODY in result and result.startswith('The club announced')
    assert all(x['estimated_micro_usd']==750 and x['latency_ms']>=0 for x in product.status(r.limits,r.id)['research_tools'])
    assert not any(e['event']=='document_selected' for e in r.events)
    r.task.add(q,'coordinator','original');assert not assess().refs
    r.context.publisher_scope=(HOST,);assert not knowledge_runtime.source_allowed(r,p) and not research.window(r,0,0)
    r.context.publisher_scope=None;monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS','[]');assert not research.window(r,0,0)


@pytest.mark.parametrize('status,obj,cost,held',[(200,{'results':[]},0,False),(200,{'error':{}},None,True),(429,{},0,True),(302,{},0,False)])
def test_provider_errors_and_empty_accounting(tools,monkeypatch,status,obj,cost,held):
    def mock(req):return reply(obj,status)
    wire(monkeypatch,mock)
    _,gap=asyncio.run(web.search_collection('baseball',tools,'web'));assert gap
    row,=product.status(tools.limits,tools.id)['research_tools']
    assert row['estimated_micro_usd']==cost and row['status']==status
    assert product.status(tools.limits)['research_today']['search']=={
        'attempts':1,'unknown':int(cost is None),'estimated_micro_usd':cost}
    assert access.receipt(source_http.DEEPSEEK)['held']==held
    assert not tools.documents and not tools.passages


def test_local_measurement_attribution_does_not_name_a_publisher():
    q='Who won? Look it up online. Separately, how many homers, according to our local PostgreSQL pitch data?'
    assert knowledge.publisher_scope(q) is None
    assert knowledge.publisher_scope(q+' According to NPS, who played?')==('www.nps.gov',)
    assert knowledge.publisher_scope('Use only our local PostgreSQL pitch data.')==()
    assert knowledge.publisher_scope('According to local Statcast records or this newspaper, who won?')==()
    assert knowledge.publisher_scope('According to our local paper, who played?')==()


def test_no_provider_bypass_or_freeform_fetch(tools,monkeypatch):
    held=['api.crossref.org','mcp.exa.ai','en.wikipedia.org','blogs.loc.gov','www.nps.gov',HOST]
    monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS',json.dumps(held+['unreviewed.example']))
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS',json.dumps({HOST:{'process':False}}))
    assert deepseek_web.content_hosts()==('unreviewed.example',)
    wire(monkeypatch,lambda req:pytest.fail('untrusted target'))
    for url in ['https://'+host+'/abc' for host in held]+['file:///tmp/example','https://127.0.0.1/a','https://unreviewed.example/../admin',
            'https://unreviewed.example/a?next=example','https://user@unreviewed.example/article','https://unreviewed.example/a%20b']:
        assert not deepseek_web.allowed(tools,url)
    with pytest.raises(Stop):asyncio.run(deepseek_web.fetch(tools,'https://unreviewed.example/x'))
    with pytest.raises(Stop):asyncio.run(source_http.get('unreviewed.example','/abc',{},'article',tools,('text/html',)))


def test_path_limited_search_real_locators_then_selected_fetch(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps({HOST:'/press/'}))
    r=tools;r.diagnostics=True;sent=[];target='https://news.example/press/number-one/'
    def mock(req):
        sent.append(req.url.path)
        if req.url.path=='/robots.txt':
            assert 'authorization' not in req.headers
            return httpx.Response(200,stream=httpx.ByteStream(b'User-agent: *\nDisallow: /deny'),headers={'content-type':'text/plain'})
        payload=json.loads(req.content)
        if req.url.path.endswith('/search'):
            assert not payload['need_content']
            if len(sent)>1:
                assert payload['query']=='new search'
                return reply({'results':[]})
            assert payload['query']=='baseball'  # no implicit narrowing to Fetch-only hosts
            return reply({'results':[{'title':'Release','url':u,'content':'unsolicited body','summary':'unsolicited text'}
                         for u in (target+'#1',target+'#17#19#17',target+'#content#1',URL+'#1',
                                   target+'x#other#1',target+'x?a#1',target+'../x#1',target+'%23#1',
                                   'https://news.example/press-room/x#1','https://news.example/press/#1')]})
        assert payload=={'url':target}
        return reply({'title':'Announcement','content':BODY})
    wire(monkeypatch,mock)
    assert web.channels(r)['provider_fetch_only']=={HOST:'/press/'}
    assert not asyncio.run(web.search_collection('baseball',r,'web'))[1]
    assert list(r.documents)==[target] and r.documents[target].provider_fetch
    assert 'unsolicited' not in str((r.index_leads,r.documents,r.events)) and not r.passages
    assert not asyncio.run(web.read_document(0,r,'baseball',[]))[1]
    assert research.window(r,0,0)[0].text==BODY and not r.passages
    assert asyncio.run(web.search_collection('new search',r,'web'))[1]=='no search results'
    assert sent==['/v1/tools/search','/robots.txt','/v1/tools/fetch','/v1/tools/search']
    assert [e['query'] for e in r.events if e['event']=='deepseek_query']==['baseball','new search']
    assert product.status(r.limits)['research_today']=={
        'search':{'attempts':2,'unknown':0,'estimated_micro_usd':750},
        'fetch':{'attempts':1,'unknown':0,'estimated_micro_usd':750}}


@pytest.mark.parametrize('raw',['{}','null','[]','{','{"news.example":"/"}',
    '{"news.example":"/press/../"}','{"news.example":"/foo/","news.example":"/bar/"}',
    '{"news.example":"/press"}','{"other.example":"/press/"}'])
def test_bad_or_disjoint_paths_grant_nothing(tools,monkeypatch,raw):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',raw)
    assert not deepseek_web.content_hosts() and not deepseek_web.allowed(tools,URL)


def test_no_implicit_site_filter_for_original_or_long_query(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps({HOST:'/press/'}))
    sent=[]
    def mock(req):
        sent.append(json.loads(req.content)['query']);return reply({'results':[]})
    wire(monkeypatch,mock)
    asyncio.run(deepseek_web.search('x'*128,tools,()))
    asyncio.run(deepseek_web.search('player site:'+HOST,tools,()))
    tools.task.question='Read the original';tools.task.add(tools.task.question,'coordinator','original')
    asyncio.run(deepseek_web.search('player',tools,()))
    tools.task.requirements.clear();tools.task.add(tools.task.question,'coordinator',temporal='current_state')
    asyncio.run(deepseek_web.search('current',tools,()))
    assert sent==['x'*128,'player site:'+HOST,'player','current']


def image_run():
    r=product.Limits().run();r.diagnostics=True
    from PIL import Image
    stream=BytesIO()
    Image.new('RGB',(810,540),'white').save(stream,format='PNG')
    png=stream.getvalue()
    t=dict(source='python',inputs=['t0'],columns=['n'],years=[2025],rows=[[315]],code='result=315',version={},digest='version')
    r.tables={'t0':t|dict(source='postgres',inputs=[]),'t1':t|dict(png=base64.b64encode(png).decode()),'t2':t|dict(local_only=True,png='secret')}
    r.task.question='Explain';r.task.add('Explain','request clause')
    answer.assess('Explain',[],Verdict(findings={'o0':['t1']}),r)
    return r,png


def test_real_png_wire_is_selective_and_reasoning_stays_private(desk,monkeypatch):
    r,png=image_run();monkeypatch.setenv('DEEPSEEK_API_KEY',SECRET)
    def mock(req):
        b=json.loads(req.content)
        assert b['model']=='deepseek-flash' and b['thinking']=={'type':'enabled'} and b['reasoning_effort']=='high'
        assert 'tools' not in b and b['response_format']=={'type':'text'} and b['max_tokens']==32768
        text,block=b['messages'][1]['content'];assert block['type']=='image_url'
        assert base64.b64decode(block['image_url']['url'].split(',')[1])==png
        data=json.loads(text['text']);meta,=data['attached_images_in_order']
        assert meta['width']==810 and meta['height']==540 and meta['sha256']==sha256(png).hexdigest()
        assert 'secret' not in text['text'] and '315' in text['text']
        return reply({'model':'deepseek-flash','choices':[{'finish_reason':'stop','message':{'content':'A spread. [1]','reasoning_content':'private chain'}}],
                      'usage':{'prompt_tokens':1000,'completion_tokens':80,'completion_tokens_details':{'reasoning_tokens':70}}})
    wire(monkeypatch,mock)
    result=asyncio.run(composer.deliver_answer('Explain',r,model.complete))
    assert result.startswith('A spread. [1]') and 'private chain' not in str(r.events)+result+str(r.memory)
    assert 'base64' not in str(r.events) and next(e for e in r.events if e['event']=='model_usage')['reasoning_tokens']==70
    assert not knowledge_runtime.visual_selection(r,'composer',r.tables)
    for role in ('planner','web_research','orchestrator'):
        assert not knowledge_runtime.inspect_task(r,'t1',role,visual=True)
    for role in ('analytics','judge','composer'):
        for ref in ('t2','https://host/image.png','/etc/passwd','t99'):
            assert not knowledge_runtime.inspect_task(r,ref,role,visual=True)
    r.tables['t3']=r.tables['t1'];assert not knowledge_runtime.inspect_task(r,'t3','composer',visual=True)
    assert knowledge_runtime.inspect_task(r,'t3','analytics',visual=True)
    r.knowledge_local=True;assert not knowledge_runtime.inspect_task(r,'t1','judge',visual=True)


def test_per_role_overrides_never_send_images_to_pro(desk,monkeypatch):
    r,_=image_run();monkeypatch.setenv('BASEBALL_PRODUCT_MODEL_JUDGE','deepseek-v4-pro')
    monkeypatch.setenv('BASEBALL_PRODUCT_EFFORT_JUDGE','max');monkeypatch.setenv('BASEBALL_PRODUCT_OUTPUT_JUDGE','9200')
    monkeypatch.setenv('BASEBALL_PRODUCT_THINKING_PLANNER','disabled')
    assert role_settings.settings('planner').parameters()=={'thinking':{'type':'disabled'}}
    assert role_settings.settings('judge').effort=='max' and role_settings.settings('judge').output==9200
    assert not knowledge_runtime.inspect_task(r,'t1','judge',visual=True)
    assert role_settings.settings('composer').images==2
    monkeypatch.setenv('BASEBALL_PRODUCT_VISION_JUDGE','1')
    with pytest.raises(Stop):role_settings.settings('judge')


def test_prose_retains_whole_interpretation_and_inspection_is_bounded(desk):
    r,_=image_run();calls=[]
    async def call(role,prompt,data,schema,run):
        calls.append(role);assert schema==Article and 'lead' not in schema.model_fields
        if len(calls)==1:return schema(inspect={'t1':0,'t2':0})
        assert [p['ref'] for p in data['requested_pages']]==['t1']
        return schema(answer='**Main finding** [1, 88]\n\n速度差距约 0.503 mph，方向很重要。 [1]')
    text=asyncio.run(composer.deliver_answer('Explain',r,call));assert calls==['composer','composer']
    assert text.startswith('**Main finding** [1]\n\n速度差距约 0.503 mph，方向很重要。 [1]') and '88' not in text
    assert render('[1] https://example.org [2]',{'1'})=='[1]'
    assert render('Some [2–4] [14-16] [0,1]',{'2','3','4'})=='Some [2, 3, 4]  [0,1]'
    assert '\n\nEvidence:\n' not in render('Some\n\nEvidence:\nextra',set())


@pytest.mark.parametrize('reason,content',[('stop','    '),('length',''),('length','{"findings":{}')])
def test_documented_json_mask_settles_but_is_not_a_decision(desk,monkeypatch,reason,content):
    r=product.Limits().run();monkeypatch.setenv('DEEPSEEK_API_KEY',SECRET)
    wire(monkeypatch,lambda req:reply({'choices':[{'finish_reason':reason,'message':{'content':content}}],
                                      'usage':{'prompt_tokens':40,'completion_tokens':60}}))
    with pytest.raises(model.ResponseSchemaError):asyncio.run(model.complete('judge','review',{},TableReview,r))
    assert not r.restricted and product.status(r.limits,r.id)['turn']['unsettled']==0


def test_denied_robots_cannot_buy_a_fetch(tools,monkeypatch):
    calls=[]
    def mock(req):
        calls.append(req.url.path)
        if req.url.path=='/robots.txt':
            return httpx.Response(200,stream=httpx.ByteStream(b'User-agent: *\nDisallow: /'),headers={'content-type':'text/plain'})
        assert req.url.path=='/v1/tools/search'
        return reply({'results':[dict(title='Report',url=URL,content='')]})
    wire(monkeypatch,mock)
    asyncio.run(web.discovery('event',tools,'web'))
    assert tools.documents[URL].provider_fetch
    assert 'robots' in asyncio.run(web.read_document(0,tools,'event',[]))[1]
    assert calls==['/v1/tools/search','/robots.txt'] and not tools.passages
    assert len(product.status(tools.limits,tools.id)['research_tools'])==1


def test_held_or_unknown_source_input_is_not_guessed_by_analytics(desk,monkeypatch):
    assert knowledge.publisher_scope('According to an online U.S. National Archives Prologue article about baseball, which team?')==('prologue.blogs.archives.gov',)
    q='According to an unknown publisher, when did they play? Count games that day.'
    r=product.Limits(replan_rounds=0).run()
    async def roles(role,prompt,data,schema,run):
        if role=='semantic_interpreter':return schema(intent=q,outcome='Dated game count',depth='Establish the date before the count')
        if role=='orchestrator':return schema(action='plan')
        if role=='planner':return schema(research=True,analysis=True,research_first=True)
        assert role=='composer' and not data['basis_lines'];return schema(answer='No verified date available.')
    assert asyncio.run(agent.ask(q,root=desk,run=r,call=roles))=='No verified date available.'
    assert any(e['event']=='analysis_deferred' for e in r.events) and not r.tables


def test_guidance_cannot_hide_conflicts_or_independent_rows(desk):
    r=product.Limits().run()
    r.assessment=answer.Assessed(['No single conclusion','First report','Second report'],['When?'],[],[0,1],(0,1,2))
    async def guidance(role,prompt,data,schema,run):
        assert not data['basis_lines']
        return schema(answer='The reports disagree. [2]')
    text=asyncio.run(composer.deliver_answer('When?',r,guidance))
    assert text=='The reports disagree.\n\nEvidence:\n[1] No single conclusion\n[2] First report\n[3] Second report'
    r.selection={'rejected':True}
    r.assessment=answer.Assessed(['Measured row','Selection not verified'],['Which?'],['r0'],[],basis_lines=(0,))
    assert asyncio.run(composer.deliver_answer('Which?',r,guidance))=='Measured row\nSelection not verified'


def test_full_range_has_the_player_from_beyond_the_preview(desk):
    t={'columns':['pitcher','mph'],'rows':[[i,i/10] for i in range(700)],'labels':{'699':'Last'},
       'inputs':[],'years':[2023],'source':'parquet','code':'method'}
    v,=artifacts.evidence_views({'t0':t})
    assert not v['complete'] and len(v['rows'])<700
    assert v['full_table_summary']['mph']['first_max_row']==699
    assert v['extrema_rows'][699]==[699,69.9] and v['directory_labels']['699']=='Last'
    assert not artifacts.evidence_views({'t0':t|{'local_only':True}})[0].get('rows')


def test_disabled_vision_and_invalid_raster_do_not_send_pixels(desk,monkeypatch):
    r,_=image_run();r.tables['t1']['png']='not an image'
    assert knowledge_runtime.inspect_task(r,'t1','composer',visual=True) is None
    monkeypatch.setenv('BASEBALL_PRODUCT_VISION_COMPOSER','0')
    assert role_settings.settings('composer').images==0
    assert knowledge_runtime.visual_selection(r,'composer',r.tables)==[]
    monkeypatch.setenv('BASEBALL_PRODUCT_TEMPERATURE_COMPOSER','1.2')
    with pytest.raises(Stop):role_settings.settings('composer')
    monkeypatch.setenv('BASEBALL_PRODUCT_THINKING_COMPOSER','disabled')
    assert role_settings.settings('composer').parameters()=={'thinking':{'type':'disabled'},'temperature':1.2}
    monkeypatch.setenv('BASEBALL_PRODUCT_TOP_P_COMPOSER','0.95')
    with pytest.raises(Stop):role_settings.settings('composer')
