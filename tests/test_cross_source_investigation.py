"""Scripted handoffs over real local calculations and synthetic source bodies."""
import asyncio
from contextvars import Context
import json

from ballagent import agent, deepseek_web, lab, planning, product, research, role_settings, web
from ballagent.domain import Plan
from ballagent.execution import Execution
from test_native_deepseek import HOST, URL, tools
from test_research_desk import desk


def test_shared_read_permissions_do_not_depend_on_role_allocation(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    host='www.padilla.senate.gov'
    prefix='/newsroom/press-releases/'
    monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS',json.dumps([host]))
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps({host:prefix}))
    def check(profile):
        r=product.Limits().run()
        r.product_meter.selection=role_settings.snapshot(profile,'Medium')
        role_settings.activate(r.product_meter.selection)
        r.web_closed.add('blogs.loc.gov')
        channels=web.channels(r)
        assert web.available(r)==['web'] and 'metadata discovery only' in channels['index']
        assert channels['provider_fetch_only']=={host:prefix}
        assert 'blogs.loc.gov' not in channels['reviewed_originals']['eligible_hosts']
        assert set(channels['reviewed_originals']['eligible_hosts'])==set(web.readers(r))<=set(product.REVIEWED)
        assert not {'native_search','interactive_search','search_pages','fetch','originals'} & channels.keys()
        assert not web.reader_allowed(r,HOST) and not web.provider_allowed(r,URL,web.DS_SEARCH)
        assert not web.provider_allowed(r,'https://'+host+'/unrelated/article',web.DS_FETCH)
        assert research.viable_strategy(r,Plan(research='Check a release',strategy='page_content'))
        r.context.publisher_scope=(web.ARCHIVES['archives_history'],)
        scoped=web.channels(r)
        assert 'provider_fetch_only' not in scoped
        assert scoped['reviewed_originals']['eligible_hosts']==list(r.context.publisher_scope)
        assert not any(e['event']=='web_send' for e in r.events)
        return channels
    light,standard,expert=[Context().run(check,profile) for profile in role_settings.PROFILES]
    assert light==standard==expert


def test_same_objective_can_pivot_after_unreadable_source(tools,desk):
    r=tools
    r.task.question='What did the report establish?'
    w=Execution(r,desk,r.task.question,{},False)
    r.context.navigation_targets.append(dict(strategy=None,target=web.terms(r.task.question),
                                             basis=research.research_basis(r)))
    r.research_stalled=True
    r.web_closed.add('blocked.example')
    duplicate=Plan(research=r.task.question)
    assert not planning.feasible(duplicate,w,set()).research
    assert r.research_stop()=='no_progress'
    pivot=Plan(research=r.task.question,strategy='new_source')
    assert planning.feasible(pivot,w,set()).research
    assert not r.research_stop() and 'blocked.example' in r.web_closed
    assert not r.discoveries and not r.passages


def test_analytics_can_direct_web_to_an_older_result_without_leaking_rows(desk):
    r=product.Limits().run()
    r.task.question='Check how the recorded sample relates to the report.'
    w=Execution(r,desk,r.task.question,{},False)
    for n in range(7):
        lab.tool(lab.Action(tool='execute_sql',years=[2021],source='parquet',
                           sql=f'SELECT COUNT(*) AS n FROM pitches WHERE game_pk>={n}'),w,{})
    # A withheld extract cannot be nominated, even by an explicit reference.
    r.tables['t6']['local_only']=True
    assert r.context.request_help(r,'analytics','Check context of full sample',['t0','t6','t99'])
    assert r.context.assistance[-1]['available_refs']==['t0']
    async def respond(role,prompt,d,schema,run):
        assert role=='web_research'
        refs=[v['ref'] for v in d['analysis_results']]
        assert refs[0]=='t0' and 't6' not in refs and d['analysis_results'][0]['rows']==[[7]]
        return schema(action='finish')
    asyncio.run(research.acquire_batch(Plan(research='Check context'),w,respond,set(),None))
    assert r.context.delegate(r,'web_research')==()


def test_analytics_and_web_follow_up_in_both_directions(tools,desk,monkeypatch):
    r=product.Limits(research_rounds=3,no_progress_rounds=1).run()
    account='What did the report say about pitch coverage?'
    count='Count measured speeds in the 2021 sample.'
    question=account+' '+count
    body='The 2021 report warns that speed readings were missing for some pitches.'
    plan=[]
    async def post(run,operation,params):
        assert operation=='search' and 't0' not in params['query']
        return {'results':[dict(title='Coverage report',url=URL,content=body)]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    async def respond(role,prompt,d,s,run):
        if role=='semantic_interpreter':
            return s(intent=question,outcome='Report and coverage',depth='Compare with records',
                     requirements=[dict(quote=account,temporal='historical'),
                                   dict(quote=count,evidence='measurement',temporal='historical')])
        if role=='orchestrator':
            # A single local aggregate cannot close the historical question.
            if d['phase']=='initialize':return s(direct_analysis=True)
            if run.task.status=='supported':return s(action='finalize',reason='sufficient_evidence')
            return s(action='plan',reason='dependent_work')
        if role=='planner':
            plan.append(d)
            if len(plan)==1:return s(analysis='Establish sample size and flag any need for a report')
            if len(plan)==2:
                assert d['specialist_requests_not_evidence'][-1]['available_refs']==['t0']
                return s(research='Identify reporting on data coverage')
            assert d['specialist_requests_not_evidence'][-1]['available_refs']==['p0','t0']
            return s(analysis='Count speeds on the same population')
        if role=='analytics':
            if not run.tables:return s(tool='execute_sql',years=[2021],sql='SELECT count(*) AS n FROM pitches')
            if not run.passages:
                return s(tool='request_research',query='How did the report describe coverage?',
                         input_artifacts=['t0'])
            assert d['source_passages'][0]['text']==body
            assert any(v['ref']=='t0' for v in d['artifacts'])
            return s(tool='execute_sql',years=[2021],sql='SELECT count(release_speed) AS observed FROM pitches',
                     complete_on_success=True)
        if role=='web_research':
            assert d['analysis_results'][0]['rows']==[[7]]
            if not d['window']:return s(action='search',query='pitch speed coverage',publishers=[HOST])
            return s(action='request_analysis',keep=[0],compare=['t0'],objective='Measure recorded speeds vs sample',
                     updates=[dict(text='The report warns of missing speed records.',evidence=['w0'])])
        if role=='judge':
            if not run.passages:return s(findings={'o0':[],'o1':[]})
            assert d['passages'][0]['text']==body
            if len(run.tables)==1:
                return s(findings={'o0':['p0']},reviews=[dict(id='f0',revision=1,status='supported',
                                                              basis='Attributed coverage warning only.')])
            return s(findings={'o1':['t0','t1']})
        assert role=='composer' and 'Attributed coverage warning' in str(d)
        assert {v['ref'] for v in d['analysis_tables']}=={'t0','t1'}
        return s(answer='The report warned of missing readings. Six of seven records have speeds. [1, 2, 3]')
    answer=asyncio.run(agent.ask(question,root=desk,run=r,call=respond))
    assert len(plan)==3 and len(r.discoveries)==1 and r.task.status=='supported'
    assert [e['target'] for e in r.events if e['event']=='assistance_delegated']==['web_research','analytics']
    assert 'Six of seven' in answer and r.tables['t1']['rows']==[[6]]


def test_shared_processing_pivot_from_metadata_to_authorized_original(tools,desk,monkeypatch):
    """Both HTTP transports are replaced. Keep the actual eligibility checks and reader."""
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    run=product.Limits(research_rounds=4).run()
    host=web.ARCHIVES['archives_history']
    url='https://'+host+'/baseball-exhibition/'
    question='Which event preceded the first pitch at the exhibition?'
    body='The exhibition committee honored the visiting team before the first pitch.'
    denied='Forbidden third-party content'
    requests=[]
    async def post(r,operation,params):
        assert operation=='search' and not params['need_content']
        requests.append('index')
        if len(requests)==1:
            return {'results':[dict(title='Uninspected highlight',url=URL,content=denied)]}
        assert 'site:'+host in params['query']
        return {'results':[dict(title='The baseball exhibition',url=url)]}
    async def get(origin,path,query,stage,r,*args,**kwargs):
        assert origin==host and kwargs['target']==url
        requests.append(stage)
        if stage=='robots':return b'User-agent: *\nAllow: /'
        return f'<link rel="canonical" href="{url}"><article><h1>Baseball</h1><p>{body}</p></article>'.encode()
    monkeypatch.setattr(deepseek_web,'_post',post)
    monkeypatch.setattr(web,'get',get)
    async def respond(role,prompt,d,s,r):
        assert denied not in str(d)
        if role=='semantic_interpreter':
            return s(intent=question,outcome='Sequence',depth='Event context',
                     requirements=[dict(quote=question,temporal='historical')])
        if role=='orchestrator':
            if d['phase']=='initialize':return s()
            return s(action='finalize',reason='sufficient_evidence')
        if role=='planner':
            scope=d['capabilities_not_evidence']['web_research']['reading_scope']
            assert host in scope['reviewed_originals']['eligible_hosts']
            return s(research=True)
        if role=='web_research':
            if not requests:return s(action='search',query='baseball exhibition')
            if len(requests)==1:
                assert not r.passages and not r.documents
                return s(action='search',query='baseball ceremony site:'+host)
            if s is research.SelectOriginal:return s(document=0)
            if not d['window']:return s(action='open',document=0)
            assert body==d['window'][0]['text']
            return s(action='finish',keep=[0])
        if role=='judge':
            assert d['passages'][0]['text']==body and d['passages'][0]['url']==url
            return s(findings={'o0':['p0']})
        assert role=='composer' and body in str(d)
        return s(answer='The visiting team was honored before the first pitch. [1]')
    text=asyncio.run(agent.ask(question,root=desk,run=run,call=respond))
    assert 'visiting team' in text and run.task.status=='supported'
    assert requests==['index','index','robots','article'] and not run.tables
    assert run.passages[0].fetched_from==url


def test_judge_inspects_only_retained_neighbors_from_same_document_version(tools,desk,monkeypatch):
    from ballagent import knowledge_runtime
    from ballagent.runtime import Document
    r=tools
    question='What happened before the exhibition was suspended?'
    objective='Check the event sequence and the limits of the report.'
    published='2023-05-09T12:00:00+00:00'
    blocks=['The exhibition took place on May 7.', 'Rain interrupted play before the suspension.',
            'No restart time was reported.', 'Unretained background paragraph.']
    # Two representations of one URL. The older version also has paragraph zero.
    r.documents[URL]=Document('Recap',URL,['Earlier representation.'],fetched_from=web.DS_SEARCH,
                              index_published=published,origin=(0,1))
    r.documents['provider:1']=Document('Recap',URL,blocks,fetched_from=web.DS_FETCH,
                                        index_published=published,origin=(0,1))
    r.retain(research.window(r,0,0))
    inspected=[]
    async def respond(role,prompt,d,s,run):
        if role=='semantic_interpreter':
            return s(intent=question,outcome='Event sequence',depth='Check chronology',
                     requirements=[dict(quote=question,temporal='historical')])
        if role=='orchestrator':
            if d['phase']=='initialize':return s()
            return s(action='finalize',reason='sufficient_evidence')
        if role=='planner':return s(research=objective,read=1)
        if role=='web_research':
            assert d['document']==1 and len(d['window'])==4
            return s(action='finish',keep=[0,1,2])
        assert blocks[3] not in str(d)
        if role=='judge':
            assert any(v['assignment']==objective and set(v['refs'])=={'p1','p2','p3'}
                       for v in d['research_objectives_not_evidence'])
            if not d.get('inspection_complete'):return s(inspect={'p2':0})
            page,=d['requested_pages']
            assert page['ref']=='p2' and page['text']==blocks[1]
            assert page['index_published']==published and page['fetched_from']==web.DS_FETCH
            assert page['document']==1 and page['url']==URL
            assert page['retained_neighbors']==[dict(ref='p1',paragraph=0,text=blocks[0]),
                                                  dict(ref='p3',paragraph=2,text=blocks[2])]
            inspected.append(page)
            return s(findings={'o0':['p2']})
        assert role=='composer'
        if not d.get('inspection_complete'):return s(inspect={'p2':0,'p1':0})
        page,=d['requested_pages']
        assert page==dict(d['evidence_lines'][0],ref='p2')
        assert blocks[0] not in str(page) and blocks[2] not in str(page)
        assert r.workspace.authorized(r,'composer',d)
        assert not r.workspace.authorized(r,'composer',{**d,'basis_lines':[]})
        return s(answer='Rain interrupted play before the suspension. [1]')
    asyncio.run(agent.ask(question,root=desk,run=r,call=respond))
    assert len(inspected)==1 and not r.tables
    from ballagent import artifacts
    assert r.workspace.authorized(r,'judge',dict(requested_pages=inspected))
    altered=dict(inspected[0],retained_neighbors=[dict(ref='p1',paragraph=0,text='Unretained text')])
    assert not r.workspace.authorized(r,'judge',dict(requested_pages=[altered]))
    fitted=artifacts.reduce_page(inspected[0],artifacts.size(inspected[0])-1)
    assert fitted['neighbors_omitted'] and fitted['text']==blocks[1]
    assert r.workspace.authorized(r,'judge',dict(requested_pages=[fitted]))
    monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS','[]')
    assert not r.workspace.authorized(r,'judge',dict(requested_pages=inspected))
    denied=knowledge_runtime.inspection(r,'judge',{'p2':0})
    assert not denied['requested_pages'] and denied['page_unavailable']
    assert not r.workspace.purposes(r,'judge',{'requested_pages':inspected},4096)
