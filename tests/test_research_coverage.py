"""No network or operator state. Real licensed rows, synthetic provider representations."""
import asyncio
from dataclasses import replace
import json

import httpx
import pytest

from ballagent import (agent, answer, api, deepseek_web, knowledge_runtime, locators, product,
                       product_composer, research, retrosheet, source_http, telemetry, web)
from ballagent.domain import Verdict
from test_native_deepseek import BODY, HOST, reply, tools, wire
from test_research_desk import desk


def test_interactive_search_is_not_an_original_grant_or_a_quotation(tools,monkeypatch):
    r=tools;question='Who signed?';r.task.question=question;r.task.add(question,'request clause')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps({HOST:'/press/'}))
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{"protected.example":{"process":false}}')
    r.web_closed.add('held.example')
    url='https://beat.example/story?date=2026-04-01&teamId=123'
    async def post(run,op,payload):
        assert op=='search' and not payload['need_content']
        return {'results':[dict(title='Report',url=u,summary=BODY,content='unwanted article') for u in (
            url.replace('beat','BEAT')+'#1','https://news.example/not-press','https://protected.example/article',
            'https://www.nytimes.com/athletic/article','https://held.example/story','https://other.example/story?token=PRIVATE')]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    asyncio.run(web.search_collection('signings',r,'web'))
    assert list(r.documents)==[url] and not r.passages and not deepseek_web.allowed(r,url)
    p,=research.window(r,0,0);assert p.fetched_from==source_http.DS_SUMMARY and p.text==BODY
    r.retain([p]);verdict=Verdict(findings={'o0':['p0']});a=answer.assess(question,[],verdict,r,r.passages)
    assert a.refs==['p0'] and not r.memory and url in a.lines[0] and BODY not in str(a.lines)
    assert BODY in str(product_composer.context(question,r,True)['evidence_lines'])
    assert not product_composer.publishable(r,BODY) and product_composer.publishable(r,'The catcher signed for two years [1].')
    inspector=str(api.activity(r));assert all(v not in inspector for v in (BODY,'unwanted article','PRIVATE','teamId=123'))
    r.task.add(question,'coordinator','original');assert not answer.assess(question,[],verdict,r,r.passages).refs
    monkeypatch.setenv('BASEBALL_DISCOVERY_ONLY','1');assert not research.window(r,0,0) and not knowledge_runtime.source_allowed(r,p)


def test_one_search_reaches_composer_and_copied_draft_is_rewritten(tools,monkeypatch):
    from test_responsive import streamed
    public=[];tools.live=public.append
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps({HOST:'/press/'}))
    url='https://beat.example/recap?story_id=43'
    prose='The catcher signed for two years, per the indexed report [1].'
    decisions=iter([dict(intent='Check announcement',outcome='Club news',depth='Brief fact'),
                    dict(action='plan'),dict(research=True),dict(action='search',source='web',query='catcher'),
                    dict(keep=[0]),dict(findings={'o0':['p0']}),BODY,prose])
    def server(req):
        obj=json.loads(req.content)
        if req.url.path.endswith('/search'):
            assert not obj['need_content']
            return reply({'results':[dict(title='Club report',url=url+'#1',summary=BODY)]})
        assert req.url.path=='/chat/completions' and not obj.get('tools')
        decision=next(decisions)
        if isinstance(decision,str):
            content=obj['messages'][-1]['content']
            data=json.loads(content[0]['text'] if isinstance(content,list) else content)
            assert data['evidence_lines'][0]['facts_only_do_not_quote']==BODY
            descriptor=data['evidence_lines'][0]['evidence']
            assert descriptor['publisher_host']=='beat.example' and descriptor['document']==1
            assert 'Club report' not in str(descriptor)
            if decision==prose:
                assert data['rejected_wording'] and len(str(data['rejected_wording']))<150
            assert obj['stream']
            return streamed(decision[:23],decision[23:])
        return reply({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(decision)}}],
                      'usage':{'prompt_tokens':80,'completion_tokens':24}})
    wire(monkeypatch,server)
    out=asyncio.run(agent.ask('What did the club announce?',root=None,run=tools))
    inspection=api.activity(tools)['research_inspector']
    assert url in out and prose in out and BODY not in out+str(inspection) and not tools.memory
    assert inspection['composer_sources']==[1] and inspection['evidence'][0]['inline']
    assert 'The club announced' not in str(public) and not product_composer.publishable(tools,'Report: “signed a two-year deal”.')
    assert len(product.status(tools.limits,tools.id)['research_tools'])==1


@pytest.mark.parametrize('keep',[[],[0]],ids=['unretained','uncited'])
def test_unlinked_window_copy_is_protected_before_publication(tools,monkeypatch,keep):
    from ballagent import model_stream
    from test_presentation import BOARD, PARK, views
    from test_responsive import streamed
    run=tools
    q='What was reported?'
    run.task.question=q
    run.task.add(q,'coordinator')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts')
    async def post(*args):
        return {'results':[dict(title='Report',url='https://beat.example/report',summary=BODY)]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    asyncio.run(web.search_collection('club report',run,'web'))
    async def inspect(role,prompt,data,schema,run):
        assert role=='web_research' and data['window'][0]['text']==BODY
        return schema(action='finish',keep=keep,updates=[dict(content={'working':[BODY]})])
    asyncio.run(research.investigate(q,run,inspect,suggested_ref=0))
    assert len(run.passages)==len(keep)
    material=answer.assess(q,[],Verdict(findings={}),run,run.passages)
    assert not material.private_lines and not material.refs and not product_composer.evidence_lines(run)
    assert run.workspace.read(run,'composer','f0')['content']=={'working':[BODY]}
    assert product_composer.copy_conflict(run,BODY)=={'protected_window':True}
    assert not product_composer.publishable(run,'The report says “signed a two-year deal”.')
    assert not product_composer.publishable(run,'THE CLUB announced, on Monday, that its catcher had signed.')
    assert product_composer.publishable(run,'The report describes a two-year contract.')
    assert product_composer.publishable(product.Limits().run(),BODY)
    public=[]
    run.live=public.append
    asyncio.run(model_stream.article(streamed(BODY[:25],BODY[25:]),run,set(),200))
    assert not public
    park,=views(run,BOARD,PARK)
    assert park['spec']['kind']=='park'
    safe='I could not verify the report.'
    async def write(role,prompt,data,schema,run):
        assert role=='composer' and BODY not in str(data)
        if 'rejected_wording' in data:
            assert data['rejected_wording']=={'protected_window':True}
            return schema(answer=safe)
        return schema(answer=BODY)
    result=asyncio.run(product_composer.compose(q,run,write))
    assert safe in result and BODY not in str((public,result,api.activity(run),run.memory))
    async def unsafe_edit(role,prompt,data,schema,run):
        return schema(edits=[dict(before=safe,after=BODY)])
    packet=dict(check_decision=True,counts_to_trace=[],within_card_only=[])
    assert asyncio.run(product_composer.proofread(run,safe,packet,unsafe_edit))==safe


def test_one_summary_cannot_unlock_a_market_recommendation(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts')
    run=tools;question='Which unsigned catchers are currently eligible?'
    run.external_prerequisite=run.task.question=question
    run.task.add(question,'coordinator',temporal='current_state')
    async def post(*args):
        return {'results':[dict(title='Market',url='https://beat.example/players',summary=BODY+'\n'+BODY)]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    asyncio.run(web.search_collection('catchers',run,'web'))
    run.retain(research.window(run,0,0))
    a=answer.assess(question,[],Verdict(findings={'o0':['p0','p1']}),run,run.passages)
    assert a.refs==['p0','p1'] and run.task.status=='partial' and question in a.gaps


def test_pages_and_snippets_are_distinct_and_do_not_authorize_fetch(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','pages')
    async def post(run,op,payload):
        assert op=='search' and payload['need_content']
        return {'results':[dict(title='First',url='https://club.example/release',content=BODY,summary='different'),
                dict(title='Second',url='http://beat.example/update',snippet=BODY),
                dict(title='Locked',url='https://beat.example/hidden',summary=BODY,content='Subscribe to read this story')]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    asyncio.run(web.search_collection('club update',tools,'web'))
    assert [d.fetched_from for d in tools.documents.values()]==[source_http.DS_FACT_PAGE,source_http.DS_FACT_SNIPPET]
    assert all(not d.provider_fetch and d.blocks==[BODY] for d in tools.documents.values())
    assert not any(deepseek_web.allowed(tools,u) for u in tools.documents)


def test_targeted_pages_do_not_override_restricted_sources(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','pages')
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{"other.example":{"process":false}}')
    async def post(run,op,payload):
        assert op=='search' and not payload['need_content']
        return {'results':[dict(title='Result',url=f'https://{host}/story',summary=BODY+notice,content=BODY)
                for host,notice in [('www.mlb.com',''),('other.example',''),('wire.example',' (AP)'),('press.example',' noai')]]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    for h in ('www.mlb.com','other.example'):
        asyncio.run(web.search_collection('baseball site:'+h,tools,'web'))
        assert not tools.documents and not tools.passages


def test_original_query_survives_robots_wire_and_canonical_check_without_quote_rights(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS',json.dumps({HOST:None}))
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS',json.dumps({HOST:{'process':True}}))
    path='/Recap.php?gamePk=123&date=2023-04-01';url='https://'+HOST+path;calls=[]
    def server(req):
        assert req.headers['host']==HOST and 'authorization' not in req.headers
        calls.append(req.url.raw_path.decode())
        kind,data=('text/plain','User-agent: *\nAllow: /') if req.url.path=='/robots.txt' else ('text/html',
            f'<link rel="canonical" href="{url}"><article><h1>Recap</h1><p>{BODY}</p></article>')
        return httpx.Response(200,stream=httpx.ByteStream(data.encode()),headers={'content-type':kind})
    wire(monkeypatch,server)
    web.user_links(tools,url);ps,gap=asyncio.run(web.read_document(0,tools,'club',[]))
    assert not gap and calls==['/robots.txt',path] and ps[0].url==url
    tools.task.question='Recap';tools.task.add('Recap','request clause')
    assessed=answer.assess('Recap',[],Verdict(findings={'o0':['p0']}),tools,tools.passages)
    assert assessed.private_lines=={0:BODY} and BODY not in str(assessed.lines) and not tools.memory
    for suffix in ('?id=4&id=5','?next=elsewhere','?url=https://elsewhere','?date=%2f','?password=x','?id=1#x'):
        assert locators.issue('https://beat.example/story'+suffix)


@pytest.mark.parametrize('key',['?p=1','?gamePk=123&team_id=44','?date=2023-04-01&teamId=123'])
def test_query_is_part_of_the_exact_robots_identity(tools,monkeypatch,key):
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS',json.dumps({HOST:None}))
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS',json.dumps({HOST:{'process':True}}))
    url='https://'+HOST+'/report'+key
    def robots(req):
        assert req.url.path=='/robots.txt'
        return httpx.Response(200,stream=httpx.ByteStream(('User-agent: *\nDisallow: /report'+key+'$\n').encode()),headers={'content-type':'text/plain'})
    wire(monkeypatch,robots)
    web.user_links(tools,url);assert list(tools.documents)==[url]
    ps,gap=asyncio.run(web.read_document(0,tools,'club',[]))
    assert not ps and 'robots' in gap and HOST in tools.web_closed


def test_native_search_isolated_metered_and_snippet_only(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts');monkeypatch.setenv('BASEBALL_DEEPSEEK_NATIVE_SEARCH','1')
    assert not deepseek_web.native_available(tools)  # Pro stays Pro
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL_WEB_RESEARCH','deepseek-flash')
    assert not deepseek_web.native_available(tools)  # Ordinary Flash research keeps thinking on.
    monkeypatch.setenv('BASEBALL_PRODUCT_THINKING_WEB_RESEARCH','disabled')
    tools.task.question='PRIVATE user context'
    def server(req):
        obj=json.loads(req.content);assert obj['tools']==[{'type':'deepseek_web_search'}]
        assert obj['thinking']['type']=='disabled' and 'PRIVATE' not in str(obj)
        sources=[dict(type='url',title='Report',url='https://beat.example/story#1',snippet=BODY.replace(' ','\n'))]
        call=dict(kind='search',type='deepseek_web_search',action={'type':'search'},sources=sources,status='completed')
        message={'content':'Never treat this text as evidence','server_tool_calls':[{'calls':[call]}]}
        return reply({'choices':[{'message':message,'finish_reason':'stop'}],
                      'usage':{'prompt_tokens':7100,'completion_tokens':64,'server_tool_use':{'tool_search':2,'tool_fetch':0}}})
    wire(monkeypatch,server)
    asyncio.run(web.search_collection('club signings',tools,'web',channel='native_search'))
    p,=research.window(tools,0,0);assert p.fetched_from==source_http.DS_NATIVE and p.text==BODY
    assert not deepseek_web.native_available(tools) and not tools.passages
    assert api.activity(tools)['index_hits']==1
    assert telemetry.summary(tools)['model_sends'][0]['server_searches']==2
    status=product.status(tools.limits,tools.id)
    assert not status['research_tools'] and status['turn']['input_tokens']==7100 and not status['turn']['unsettled']


def test_native_declines_unexpected_page_access_and_incomplete_tools(tools):
    from ballagent.runtime import Stop
    with pytest.raises(Stop):deepseek_web.native_hits({},{'server_tool_use':{'tool_fetch':1}},tools)
    bad={'type':'deepseek_web_search','kind':'search','status':'failed'}
    with pytest.raises(Stop):deepseek_web.native_hits({'server_tool_calls':[{'calls':[bad]}]},{},tools)
    assert not tools.documents and not tools.passages


def test_retrosheet_regular_season_stints_not_transaction_dates(desk,monkeypatch):
    r=product.Limits().run();r.context.publisher_scope=(retrosheet.HOST,)
    a=research.Navigate(action='retrosheet',season=2017,player='Justin Verlander',record='affiliations',competition='regular')
    k,gap=retrosheet.lookup(r,a)
    assert not gap and k==0 and not api.activity(r).get('source_http')
    rows=next(iter(r.documents.values())).records[0]
    assert [(row['team'],row['pitched']) for row in rows]==[('DET',28),('HOU',5)]
    assert rows[0]['last_game']=='2017-08-30' and rows[1]['first_game']=='2017-09-05'
    assert retrosheet.lookup(r,a.model_copy(update={'season':1900}))[0] is None
    monkeypatch.setenv('BASEBALL_RETROSHEET','0');assert not research.window(r,k,0)


def test_dated_retrosheet_appearance_to_analytics_is_not_roster_eligibility(desk):
    r=product.Limits().run();q='Who started?';r.task.question=q;r.task.add(q,'request clause',temporal='historical')
    a=research.Navigate(action='retrosheet',season=2023,team='TEX',date='2023-11-01',record='pitching')
    k,gap=retrosheet.lookup(r,a);assert gap is None
    p=research.window(r,k,0)[0];assert 'player=Nathan Eovaldi' in p.text and 'pitcher_order=1, outs=18' in p.text
    assert not knowledge_runtime.source_allowed(r,replace(p,text='Eovaldi'))
    r.retain([p]);retrosheet.inputs(r,enumerate(r.passages))
    t=r.tables['t0'];assert t['inputs']==['p0'] and t['rows'][0][t['columns'].index('outs')]==18
    v=Verdict(findings={'o0':['p0']});a=answer.assess(q,[],v,r,r.passages)
    assert a.refs==['p0'] and p.url in a.lines[0] and retrosheet.CREDIT in answer.finish(r,'Done','assessed','composer')
    r.task.add(q,'coordinator',temporal='current_state');assert not answer.assess(q,[],v,r,r.passages).refs
    r.context.publisher_scope=('www.nps.gov',);assert not research.window(r,k,0) and not knowledge_runtime.source_allowed(r,p)
