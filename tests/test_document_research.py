"""Document identity, local navigation and the product research wire, with no network."""
import asyncio
from datetime import UTC, date, datetime
import json

import httpx
import pytest

from ballagent import (agent, answer, api, artifacts, deepseek_web, knowledge_runtime, product,
                       research, source_http, temporal, web)
from ballagent.domain import Plan, Verdict
from ballagent.runtime import Document, Passage, Stop
from test_native_deepseek import HOST, URL, reply, tools, wire
from test_research_desk import desk


def test_abstract_to_page_same_query_preserves_cited_version_and_row(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','pages')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS','[]')
    url='https://club.example/bulletin';sent=[]
    abstract='The club said the upcoming schedule would change.'
    text='\n'.join(['Introductory matter.']*61+['## Makeup games','The last game was postponed.',
                 'The makeup game is set for June 12.','No replacement venue was named.'])
    r=product.Limits(research_rounds=2).run()
    async def post(run,op,payload):
        sent.append((op,payload['need_content']))
        if not payload['need_content']:return {'results':[dict(title='Preview',url=url,summary=abstract,content='unsolicited')]}
        return {'results':[dict(title='Schedule',url=url+'#1',content=text,date='2026-04-02T00:00:00Z'),
                           dict(title='Different title',url=url+'#2',content='',date='2025-04-01T00:00:00Z')]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    async def choose(role,prompt,d,s,run):
        if not sent:return s(action='search',query='club schedule',need_content=False)
        if len(sent)==1:
            assert d['documents'][0]['state']=='abstract_available' and not d['fetch_ids']
            assert d['window'][0]['text']==abstract
            return s(action='search',query='schedule club',need_content=True,keep=[0])
        assert d['document']==1 and d['documents'][1]['title']=='Schedule'
        info=d['provider_excerpt_window']
        assert info['completeness']=='unknown' and info['returned_chars']==len(text)
        if not info['start']:
            assert info['section_offsets_not_evidence']==[(61,'Makeup games')]
            assert 'June 12' not in str(d) and info['next_offset']==22
            return s(action='inspect',document=1,query='makeup GAME',around=1,compare=['p0'])
        assert d['compare_passages'][0]['text']==abstract
        assert info['matched_block']==62 and [p['paragraph'] for p in d['window']]==[61,62,63]
        return s(action='finish',keep=[1,2])
    assert not asyncio.run(research.investigate('What changed?',r,choose))
    assert sent==[('search',False),('search',True)]
    assert [p.fetched_from for p in r.passages]==[source_http.DS_SUMMARY,source_http.DS_FACT_PAGE,source_http.DS_FACT_PAGE]
    assert all(knowledge_runtime.source_allowed(r,p) for p in r.passages)
    assert r.passages[1].index_published.startswith('2026') and r.passages[0].title=='Preview'
    inspector=api.activity(r)['research_inspector'];rows=inspector['searches'][1]['candidates']
    assert all(h['origin']==[1,1] and h['title_variants'] for h in rows)
    assert rows[0]['provider_pair_sha256']!=rows[1]['provider_pair_sha256']
    assert 'June 12' not in str(inspector) and 'unsolicited' not in str(r.documents)
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts')
    assert not research.window(r,1,0) and research.locate(r,1,0,'makeup') is None
    assert knowledge_runtime.source_allowed(r,r.passages[0]) and not knowledge_runtime.source_allowed(r,r.passages[1])


def test_explicit_fetch_after_inspecting_abstract_and_private_wire_receipts(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts')
    q='Who was sent to the other club?';abstract='The two clubs announced a trade for cash and a player.'
    text='The Orioles received Jane Gray for cash considerations.'
    calls=[]
    actions=iter([dict(intent=q,outcome='Player identity',depth='Brief fact'),
                  dict(action='plan'),dict(research=True),dict(action='search',query='cash trade',need_content=False),
                  dict(action='fetch',document=0,keep=[0]),dict(action='finish',keep=[0]),dict(findings={'o0':['p1']}),
                  'Baltimore got Jane Gray. [1]'])
    def respond(req):
        calls.append(req.url.path)
        if req.url.path=='/robots.txt':
            assert 'authorization' not in req.headers
            return httpx.Response(200,stream=httpx.ByteStream(b'User-agent: *\nAllow: /'),headers={'content-type':'text/plain'})
        wire_data=json.loads(req.content)
        if req.url.path.endswith('/search'):
            assert not wire_data['need_content']
            return reply({'results':[dict(title='Rumours',url=URL,summary=abstract)]})
        if req.url.path.endswith('/fetch'):
            assert wire_data=={'url':URL}
            return reply({'title':'Final trade','content':'# Trade\n\n'+text})
        decision=next(actions)
        if isinstance(decision,dict) and decision.get('action')=='fetch':
            system,data=wire_data['messages']
            assert '"fetch"' in system['content'] and json.loads(data['content'])['fetch_ids']==[0]
        if isinstance(decision,str):assert text in str(wire_data) and abstract not in str(wire_data)
        return reply({'choices':[{'finish_reason':'stop','message':{'content':decision if isinstance(decision,str) else json.dumps(decision)}}],
                      'usage':{'prompt_tokens':80,'completion_tokens':24}})
    wire(monkeypatch,respond)
    out=asyncio.run(agent.ask(q,root=None,run=tools));assert 'Baltimore got Jane Gray.' in out
    inspector=api.activity(tools)['research_inspector']
    assert inspector['counts']==dict(fetch_selections=1,fetch_requests=1,fetch_bodies=1,publisher_retrievals=0,native_calls=0)
    assert inspector['searches'][0]['candidates'][0]['fetch_offered']
    assert inspector['reads'][0]['title_changed'] and inspector['reads'][0]['result_document']==1
    assert [d['blocks_shown'] for d in inspector['documents']]==[[0],[0]]
    assert inspector['decisions'][1]['representation'].startswith('DeepSeek Search summary')
    assert inspector['evidence'][1]['inline'] and inspector['composer_sources']==[1]
    assert text not in str(inspector) and abstract not in str(inspector) and not tools.memory
    assert not any('fetch' in row['actions'] for row in web.candidates(tools))
    assert calls.count('/v1/tools/fetch')==calls.count('/robots.txt')==1


def test_no_grant_cannot_turn_summary_into_fetch_or_buy_keyword_shuffles(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps({HOST:'/press/'}))
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts')
    sent=[];r=product.Limits().run()
    async def post(run,op,payload):
        sent.append(op);assert op=='search' and not payload['need_content']
        return {'results':[dict(title='Club',url='https://localbeat.example/club',summary='Reports indicate a possible move next week.')]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    async def choose(role,prompt,d,s,run):
        if not sent:return s(action='search',query='club update lang:en site:localbeat.example')
        assert not d['fetch_ids'] and d['documents'][0]['actions']==['inspect']
        if not d['limitation']:return s(action='fetch',document=0)
        return s(action='search',query='update club site:localbeat.example lang:en',need_content=True)
    assert asyncio.run(research.investigate('Which move?',r,choose))
    assert sent==['search'] and r.research_stalled and r.research_rounds==1
    assert not r.passages and len(api.activity(r)['research_inspector']['skipped'])==2


def test_scoped_page_preference_narrows_only_explicit_targets(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','pages')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_PAGE_HOSTS','["www.club.example"]')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps({HOST:'/press/'}))
    def effective(q):
        query=deepseek_web.page_query(tools,q,(),True)
        return query,deepseek_web.content_request(tools,query,(),True)
    assert effective('scores site:club.example')==('scores site:www.club.example',True)
    assert effective('scores')==('scores site:www.club.example',True)
    assert deepseek_web.page_query(tools,'scores',(),None)=='scores'
    for query in ('scores -site:www.club.example','site:news.example club','site:mlb.com club','site:club.example OR site:other.example club'):
        assert effective(query)==(query,False)
    assert not deepseek_web.allowed(tools,'https://www.club.example/news')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_PAGE_HOSTS','not JSON')
    assert not effective('scores site:www.club.example')[1]


def test_wrapped_markdown_long_paragraphs_and_real_limits():
    text='# Title\n\nThe following players were named in the official\nannouncement on the following Monday.\n\n'+'甲'*1800+'right at the end.'
    blocks,sections,details=artifacts.document_text(text)
    assert sections==[(0,'Title')] and len(blocks)==4 and 'official announcement' in blocks[0]
    assert blocks[-1].endswith('right at the end.') and max(map(len,blocks))<=650
    assert details['returned_bytes']==len(text.encode()) and details['completeness']=='unknown'
    _,_,details=artifacts.document_text('x'*150000)
    assert details['locally_truncated'] and 94000<details['retained_bytes']<=96000
    assert artifacts.document_text('# Title\n\n![Image](https://somewhere.example/)')[2]['blocks']==0


@pytest.mark.parametrize('clock,q,start,end',[
    ('2026-12-14','What happened this offseason?','2026-10-01','2026-12-14'),
    ('2030-02-02','本休赛期有什么补强？','2029-10-01','2030-02-02'),
    ('2027-03-08','last 10 days','2027-02-27','2027-03-08'),
    ('2028-03-08','last month','2028-02-01','2028-02-29'),
    ('2026-12-14','the 2024-25 offseason','2024-10-01','2025-03-31'),
    ('2026-02-01','since December 12, 2025','2025-12-12','2026-02-01')])
def test_anchored_calendar_periods(clock,q,start,end):
    p=temporal.resolve(q,date.fromisoformat(clock));assert (str(p.start),str(p.end))==(start,end)


def test_stale_query_and_fresh_index_of_old_event_cannot_take_over_replan(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts')
    r=product.Limits().run();r.requested_at=datetime(2026,12,14,tzinfo=UTC)
    q='Which moves did the club confirm this offseason?';sent=[];plans=0;views=[]
    async def post(run,op,payload):
        sent.append(payload['query']);assert 'after:2026-09-30 before:2026-12-15' in sent[-1]
        day='2025-12-09' if len(sent)==1 else '2026-11-14'
        return {'results':[dict(title='Roster',date='2026-12-01T12:00:00Z',url=f'https://club.example/news-{len(sent)}',
                                summary=f'On {day} the club confirmed a new catcher.')]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    async def decide(role,prompt,d,s,run):
        nonlocal plans
        if role=='semantic_interpreter':return s(intent=q,outcome='Roster moves',depth='Confirm current events',requirements=[dict(quote='Which moves',temporal='current_state')])
        if role=='orchestrator' and not plans:return s()
        views.append(d['resolved_time_windows']['o0'])
        if role=='planner':
            plans+=1
            if plans==1:return s(research=True)
            assert d['acquisition_feedback'][-1]['retained']==1
            return s(strategy='official_record',research='Seek a dated release from the club')
        if role=='web_research':
            if d['window']:return s(action='finish',keep=[0])
            if plans==2:return s(action='search',query='roster release site:club.example')
            if not d['limitation']:return s(action='search',query='2025-2026 offseason club transactions')
            assert 'wrong period' in d['limitation'];return s(action='search',query='club transactions offseason 2026 2027')
        if role=='judge':return s(findings={'o0':[f'p{plans-1}']})
        if role=='orchestrator':
            if d['objective_status']=='supported':return s(action='finalize',reason='sufficient_evidence')
            return s(action='plan',reason='change_strategy')
        assert '2025-12-09' not in str(d['evidence_lines']) and '2026-11-14' in str(d['evidence_lines'])
        return s(answer='The team reported adding a catcher in November [1].')
    assert 'November' in asyncio.run(agent.ask(q,root=None,run=r,call=decide))
    assert len(sent)==plans==2 and all(v==views[0] for v in views)
    assert r.task.status=='supported' and r.assessment.refs==['p1']
    assert '2026–2027' in views[0]['period'] and '2025' not in str(sent)


def test_late_document_fact_only_reaches_composer_by_actual_handle(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','pages')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS','[]')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_PAGE_HOSTS','["records.example"]')
    question='Check the document text for the rainout rule.'
    summary='A committee discussed the rules at its annual meeting.'
    detail='The organizers will honor tickets for the rained-out game on July 8.'
    url='https://records.example/meeting';sent=[]
    async def post(run,op,payload):
        assert op=='search' and payload['need_content'] and 'site:records.example' in payload['query']
        sent.append(payload)
        return {'results':[dict(title='Minutes',url=url,summary=summary,
            content='\n'.join([summary]+['Other business.']*90+['## Tickets',detail]))]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    async def roles(role,prompt,data,s,run):
        if role=='semantic_interpreter':return s(intent=question,outcome='Rainout rule',depth='Confirm document text',requirements=[dict(quote=question,evidence='document')])
        if role=='orchestrator':return s() if data['phase']=='initialize' else s(action='finalize',reason='sufficient_evidence')
        if role=='planner':return s(research=True)
        if role=='web_research':
            if not sent:return s(action='search',query='rules rainout')
            if not data['provider_excerpt_window']['start']:
                assert detail not in str(data) and not run.passages
                return s(action='inspect',document=0,query='rained-out',around=1)
            assert data['window'][1]['text']==detail and not run.passages
            return s(action='finish',keep=[1])
        if role=='judge':
            assert data['passage_representations']=={'p0':'DeepSeek Search page content'}
            assert data['passages'][0]['document']==0 and data['passages'][0]['paragraph']==91
            return s(findings={'o0':['p0']})
        assert detail in str(data['evidence_lines']) and summary not in str(data)
        return s(answer='Fans can use their tickets on July 8. [1]')
    text=asyncio.run(agent.ask(question,root=None,run=tools,call=roles))
    assert len(sent)==1 and tools.task.status=='supported' and text.startswith('Fans') and url in text
    assert detail not in text and not tools.memory and tools.passages[0].document==0
    assert api.activity(tools)['research_inspector']['evidence'][0]['block_in_abstract'] is False
    assert not knowledge_runtime.source_allowed(tools,Passage('Minutes',url,91,detail,fetched_from=source_http.DS_FACT_PAGE,document=1))
    tools.task.add(question,'coordinator','original')
    assert not answer.assess(question,[],Verdict(findings={'o0':['p0']}),tools,tools.passages).refs


def test_document_obligation_rejects_abstract_even_for_narrowed_finding(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts')
    q='Read the terms of the trade';tools.task.question=q;tools.task.add(q,'coordinator','document')
    async def post(*a):return {'results':[dict(title='Terms',url=URL,summary='A player was traded for cash this week.')]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    asyncio.run(web.search_collection('trade',tools,'web',need_content=False))
    tools.retain(research.window(tools,0,0))
    assert knowledge_runtime.source_allowed(tools,tools.passages[0])
    assert not answer.assess(q,[],Verdict(findings={'terms of the trade':['p0']}),tools,tools.passages).refs
    assert api.activity(tools)['research_inspector']['evidence'][0]['reason']=='document body required'


def test_failed_fetch_does_not_erase_abstract_or_allow_rediscovery_retry(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts');calls=[]
    async def post(run,op,payload):
        calls.append(op)
        if op=='fetch':raise Stop('provider could not read page')
        return {'results':[dict(title='Preview',url=URL,summary='An announcement is expected later this week.'*len(calls))]}
    async def allowed(*a):pass
    monkeypatch.setattr(web,'check_robots',allowed);monkeypatch.setattr(deepseek_web,'_post',post)
    async def visit():
        await web.search_collection('trade',tools,'web',need_content=False)
        tools.retain(research.window(tools,0,0))
        assert (await web.read_document(0,tools,'trade',[],fetch=True))[1]
        await web.search_collection('press release',tools,'web',need_content=False)
        assert len(tools.documents)==2
        assert all(d['actions']==['inspect'] for d in web.candidates(tools))
        assert knowledge_runtime.source_allowed(tools,tools.passages[0])
        with pytest.raises(Stop):await deepseek_web.fetch(tools,URL)
    asyncio.run(visit());assert calls==['search','fetch','search']


def test_time_filters_sibling_outcomes_future_cutoffs_and_legitimate_retro_queries(tools):
    tools.requested_at=datetime(2026,12,18,tzinfo=UTC)
    q='What happened this offseason? Check current reporting. Who pitched in 2022?'
    tools.task.question=q
    for quote in ('What happened','Check current reporting','Who pitched'):
        tools.task.add(quote,'coordinator',temporal='historical' if quote.startswith('Who') else 'current_state')
    temporal.bind(tools);winter=temporal.for_search(tools,'o0')
    assert winter==temporal.for_search(tools,'o1') and temporal.for_search(tools,None) is None
    assert temporal.for_search(tools,'o2').start.year==2022
    assert temporal.ground('2022 playoffs',temporal.for_search(tools,'o2'))==('2022 playoffs',None)
    for query in ('2025-26 offseason','moves after:2027','moves before:2026-09-30','moves after:2026-02-30',
                  'moves after:2026-11-30 before:2026-11-01','moves before:2026 before:2027'):
        assert temporal.ground(query,winter)[1]
    assert temporal.ground('roster 2026-27',winter,publication=False)==('roster 2026-27',None)
    asof=temporal.resolve('this offseason as of 2026-12-14',tools.requested_at.date())
    assert asof.end==date(2026,12,14) and asof.stale(Passage('Update',URL,0,'Signed on 2026-12-15.'))
    assert not asof.stale(Passage('Update',URL,0,'Signed on 2026-11-15.',index_published='2025-11-01'))
    assert temporal.resolve('last week',date(2027,1,3)).start==date(2026,12,21)
    assert temporal.resolve('last offseason',date(2026,7,15)).start.year==2025


def test_local_lookup_crosses_normalized_block_boundary_without_network():
    doc=Document('Report',URL,['They moved the game to','the following night.'],details={'blocks':2})
    assert artifacts.find_in_document(doc,0,'to the FOLLOWING')==0
    assert artifacts.find_in_document(doc,1,'to the following') is None
    assert len(list(artifacts.document_window(doc,0)))==2


def test_replanning_must_offer_a_distinct_feasible_strategy(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','facts')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS','[]')
    tools.context.navigation_targets.append(dict(strategy='official_record',target=web.terms('league report')))
    assert not research.viable_strategy(tools,Plan(research='report league',strategy='official_record'))
    assert not research.viable_strategy(tools,Plan(research='page details',strategy='page_content'))
    assert not research.viable_strategy(tools,Plan(research='retrieve report',strategy='read'))
    assert research.viable_strategy(tools,Plan(research='transaction from team site',strategy='new_source'))
    assert research.same_discovery('player transaction site:team.example','site:team.example transaction PLAYER')
    assert not research.same_discovery('player transaction site:team.example','player transaction site:other.example')
    assert not research.same_discovery('player transaction 2025','player transaction 2026')
    for term in ('bullpen needs relief pitchers','bullpen needs relief signings'):
        web.record_search(tools,'web',term,6,{})
    action=research.Navigate(action='search',source='web',query='bullpen needs relief moves')
    assert research.needs_pivot(tools,action,False)
    assert not research.needs_pivot(tools,action,True)
    for query in ('bullpen needs relief moves site:record.example','reliever Jane Gray new contract'):
        assert not research.needs_pivot(tools,action.model_copy(update={'query':query}),False)
