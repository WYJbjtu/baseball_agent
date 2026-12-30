"""Product-only controls. Fake HTTPS and local fixtures, no account or article access."""
import asyncio
import json

import httpx

from ballagent import (agent, api, deepseek_web, knowledge_runtime, product, research,
                       role_settings, source_http, teams, web)
from ballagent.stores import ConversationStore
from test_native_deepseek import BODY, HOST, SECRET, URL, reply, tools, wire
from test_research_desk import desk


def test_local_role_experiment_and_precedence(desk,monkeypatch):
    monkeypatch.delenv('BASEBALL_PRODUCT_MODEL',raising=False)
    models=role_settings.catalog()
    pro={'semantic_interpreter','web_research','planner'}
    assert {k for k,v in models.items() if v['model']=='deepseek-v4-pro'}==pro
    assert all(not models[k]['images'] and models[k]['thinking']=='enabled' for k in pro)
    assert models['composer']['images']==2 and not any(m['adaptive'] for m in models.values())
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL','deepseek-flash')
    assert role_settings.settings('planner').model=='deepseek-flash'
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL_PLANNER','deepseek-v4-pro')
    assert role_settings.settings('planner').model=='deepseek-v4-pro'
    monkeypatch.delenv('BASEBALL_PRODUCT_MODEL');monkeypatch.delenv('BASEBALL_PRODUCT_MODEL_PLANNER')
    monkeypatch.setenv('BASEBALL_PRODUCT_PROFILE','cloud')
    assert {v['model'] for v in role_settings.catalog().values()}=={'deepseek-flash'}


def test_vocabulary_is_cross_lingual_and_not_a_roster(desk,monkeypatch):
    assert teams.candidates('ドジャース')==teams.candidates('躲人')==teams.candidates('LAD')
    assert teams.candidates('釀酒人')==teams.candidates('MIL')
    assert teams.vocabulary('Relevista de los Padres')['possible_MLB_clubs']=={'SD':'San Diego Padres'}
    assert 'sign stealing' in str(teams.vocabulary('用敲击声传球种，什么梗？'))
    assert 'Astros' not in str(teams.vocabulary('用敲击声传球种，什么梗？'))
    assert not teams.vocabulary('How did he fare against the fastest runner?')
    assert set(teams.vocabulary('Yankees vs Red Sox')['possible_MLB_clubs'])=={'NYY','BOS'}
    assert not teams.vocabulary('鼓励年轻球员')
    assert not teams.vocabulary('Los Angeles')
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    guide=knowledge_runtime.source_guide('自由球员 阵容 补强 bullpen payroll',desk_run:=product.Limits().run())
    assert 'RosterResource' in guide['matches'][0]['name']
    assert all({'use','terms','limits','freshness','entries'}<=row.keys() for row in guide['matches'])
    assert not desk_run.documents and not desk_run.passages and not desk_run.research_rounds
    assert not source_http.document_rights('www.fangraphs.com')['process']
    assert 'www.fangraphs.com' not in web.readers(desk_run)
    for q,match in [('韓職 선수등록','NPB, KBO'),('球迷梗','Baseball communities'),('自由市場 補強','FanGraphs RosterResource')]:
        assert knowledge_runtime.source_guide(q,desk_run)['matches'][0]['name'].startswith(match)
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','0')
    assert not knowledge_runtime.source_guide('roster',desk_run)


def test_guide_alone_never_populates_documents_even_with_direct_rights(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    host='www.mlb.com';url='https://www.mlb.com/transactions'
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS',json.dumps({host:None}))
    asked=[]
    async def original(link,run):
        asked.append(link);return 'Transaction article',[BODY]
    monkeypatch.setattr(web,'original',original)
    async def decide(role,prompt,data,schema,run):
        assert 'source_guide_not_evidence' in data and not data['searches']
        if not data['documents']:return schema(action='finish')
        doc=next(d for d in data['documents'] if d['url']==url)
        return schema(action='finish',keep=[0]) if data['window'] else schema(action='open',document=doc['read'])
    def go(link=False):
        r=product.Limits().run()
        if link:web.user_links(r,url)
        asyncio.run(research.investigate('Which trade did MLB Transactions record?',r,decide));return r
    assert not go(link=True).documents and not asked
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS',json.dumps({host:dict(process=True,quote=True)}))
    assert not go().documents and not asked
    r=go(link=True);assert asked==[url] and r.passages[0].url==url and not r.discoveries
    assert api.activity(r)['research_inspector']['reads'][0]['route']=='original'


def test_no_keyword_shuffle_or_implicit_planner_reader_lock(tools,monkeypatch):
    assert research.same_discovery('team 2024 pitching needs','Pitching needs of the Team 2024')
    for q in ['team 2025 pitching needs','team 2024 pitching needs site:club.example',
              'team 2024 pitching needs -bullpen','"pitching needs" team 2024','team 2024 pitching news']:
        assert not research.same_discovery('team 2024 pitching needs',q)
    sent=[]
    async def post(r,op,payload):
        sent.append(payload['query']);return {'results':[{'title':'Pitching','url':'https://other.example/p'}]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    r=product.Limits(research_rounds=2).run()
    queries=iter(['team 2024 pitching needs','Pitching needs of the Team 2024','team site:club.example'])
    async def decide(role,p,d,s,run):
        if role=='semantic_interpreter':return s(intent=d['question'],outcome='Team needs',depth='Research priorities')
        if role=='orchestrator':return s()
        if role=='planner':return s(research=True,publishers=web.readers(run))
        if role=='web_research':return s(action='search',source='web',query=next(queries))
        assert role=='composer';return s(answer='Not established.')
    asyncio.run(agent.ask('What does this team need?',root=None,run=r,call=decide))
    assert sent==['team 2024 pitching needs','team site:club.example']
    assert api.activity(r)['research_inspector']['skipped'][0]['search']==0
    r=product.Limits().run();r.context.publisher_scope=('www.nps.gov',)
    asyncio.run(web.search_collection('team',r,'web'))
    assert sent[-1]=='team site:www.nps.gov' and not r.documents


def test_actual_wire_projection_selection_extraction_and_inline_citation(tools,monkeypatch):
    r=tools;target='https://news.example/press/recap';ban='PRIVATE-SNIPPET'
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps({HOST:'/press/'}))
    actions=iter([dict(intent='Identify the announcement',outcome='Club news',depth='Brief fact'),
                  dict(action='plan'),dict(research=True),dict(action='search',source='web',query='catcher lang:en'),
                  dict(document=0),dict(keep=[0]),dict(findings={'o0':['p0']}),'An announcement. [1]'])
    def server(req):
        if req.url.path=='/robots.txt':
            return httpx.Response(200,stream=httpx.ByteStream(b'User-agent: *\nAllow: /'),headers={'content-type':'text/plain'})
        payload=json.loads(req.content)
        if req.url.path.endswith('/search'):
            assert payload=={'query':'catcher lang:en','count':6,'need_content':False}
            return reply({'results':[
                dict(title='Club report',url=target+'#content#12',date='2026-12-02T03:40:00Z',authority=3,rerank_score=2.8,snippet=ban,summary=ban,content=ban),
                dict(title='Reporter',url='https://other.example/topic?session=PRIVATE-URL#2',snippet=ban),
                dict(title='Outside scope',url=URL),dict(title=SECRET,url='https://other.example/story'),
                dict(title='Archive tag',url='https://prologue.blogs.archives.gov/tag/baseball/'),
                dict(title='Duplicate',url=target+'#2')]})
        if req.url.path.endswith('/fetch'):
            assert payload=={'url':target};return reply({'title':'Club report','content':BODY})
        assert ban not in req.content.decode() and 'PRIVATE-URL' not in req.content.decode()
        decision=next(actions)
        return reply({'choices':[{'finish_reason':'stop','message':{'reasoning_content':'PRIVATE-REASONING',
                      'content':decision if isinstance(decision,str) else json.dumps(decision)}}],
                      'usage':{'prompt_tokens':90,'completion_tokens':16}})
    wire(monkeypatch,server)
    out=asyncio.run(agent.ask('What did the club announce?',root=None,run=r))
    assert target in out and r.task.status=='supported' and not r.memory
    a=api.activity(r);ins=a['research_inspector'];s,=ins['searches'];first,second,third,fourth,fifth,last=s['candidates']
    assert s['request']['operators']==['lang:en'] and s['hits']==6 and s['eligible']==1
    assert first['url'].endswith('#content#12') and first['normalized_url']==target
    assert first['published']=='2026-12-02T03:40:00+00:00' and first['rank']==1
    assert not first['metadata_shown'] and last['metadata_shown'] and last['offered'] and last['selected']
    assert second['url'] is None and second['host']=='other.example' and second['metadata_shown'] and not second['offered']
    assert third['exclusion']=='outside granted Fetch directory' and 'no original' in fourth['exclusion']
    assert 'listing' in fifth['exclusion'] and not fifth['eligible']
    assert [d['action'] for d in ins['decisions']]==['search','open','finish']
    assert ins['reads'][0]['tool']['status']==200 and ins['reads'][0]['http'][0]['stage']=='robots'
    assert ins['reads'][0]['paragraphs']==1
    assert [a['stage'] for a in s['attempts']]==['discovery']
    assert [a['stage'] for a in ins['reads'][0]['attempts']]==['robots','provider_fetch']
    assert ins['evidence']==[dict(ref='p0',document=0,paragraph=0,representation='DeepSeek Fetch Markdown',reviewed=True,citation=1,disputed=False,inline=True)]
    assert ins['terminal']['status']=='supported' and not product.status(r.limits,r.id)['turn']['unsettled']
    assert all(word not in json.dumps(a) for word in (BODY,ban,SECRET,'PRIVATE-URL','PRIVATE-REASONING',r.id))
    product.record_turn(r)
    with product.transaction() as c:
        metrics,=c.execute('select metrics from turn_metrics where request=?',(r.id,)).fetchone()
    assert 'catcher lang:en' not in metrics and 'news.example' not in metrics
    cloud=product.Limits(profile='cloud').run();cloud.events=r.events
    assert 'research_inspector' not in api.activity(cloud)


def test_retained_baseball_locators_stop_before_read(tools,monkeypatch):
    # Synthetic locators preserve the 25-hit, seven-query shape without shipping provider logs.
    paths={'www.padilla.senate.gov':'/newsroom/press-releases/','www.schiff.senate.gov':'/news/press-releases/'}
    monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS',json.dumps(list(paths)))
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps(paths))
    async def post(run,operation,payload):
        assert operation=='search' and payload=={'query':s['query'],'count':6,'need_content':False}
        return {'results':[{'title':h['title'],'url':h['url']} for h in retained]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    counts=[]
    for case,sizes in enumerate(((4,5,6),(2,1,3,4))):
        r=product.Limits().run()
        for i,size in enumerate(sizes):
            s={'query':f'baseball game {case} {i}'}
            retained=[{'title':f'Game recap {j}', 'url':f'https://news.example/reports/baseball-{case}-{i}-{j}',
                       'exclusion':'discovery only; no original or provider content permission'} for j in range(size)]
            counts.append(len(retained))
            asyncio.run(web.search_collection(s['query'],r,'web'))
            actual=api.activity(r)['research_inspector']['searches'][-1]['candidates']
            assert [(c['url'],c['exclusion']) for c in actual]==[(h['url'],h['exclusion']) for h in retained]
            assert not r.documents and not r.passages
    assert counts==[4,5,6,2,1,3,4]


def test_deepseek_dns_case_preserves_path_and_grants(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps({HOST:'/press/'}))
    raw='https://NEWS.Example/press/Recap';target='https://news.example/press/Recap'
    async def post(run,operation,payload):
        assert operation=='search'
        return {'results':[dict(title='Report',url=u) for u in (
            raw+'#content#1',target+'#2',raw.replace('press','Press'),raw.replace('NEWS','other'),
            raw+'/../item',raw+'//item')]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    asyncio.run(web.search_collection('recap',tools,'web'))
    rows=api.activity(tools)['research_inspector']['searches'][0]['candidates']
    assert list(tools.documents)==[target] and tools.documents[target].provider_fetch
    assert rows[0]['url']==raw+'#content#1' and rows[0]['normalized_url']==target
    assert [c['document'] for c in rows if c['eligible']]==[0,0]
    assert rows[2]['exclusion']=='outside granted Fetch directory' and 'no original' in rows[3]['exclusion']
    assert all(c['exclusion']=='unsafe or non-article path' for c in rows[4:])
    r=product.Limits().run();r.web_closed.add(HOST)
    asyncio.run(web.search_collection('recap',r,'web'))
    assert not r.documents and r.index_leads[target]['access']=='held or closed origin'


def test_deepseek_locator_diagnostics_do_not_repair_targets(tools,monkeypatch):
    cases=[(URL+'#part?PRIVATE','unsupported URL fragment'),(URL+'?PRIVATE#1','URL parameters withheld'),
           (URL+'?','URL parameters withheld'),(URL+'#','unsupported URL fragment'),
           (URL+'%E7%90%83#1','encoded URL path withheld'),(URL+'%ZZ','malformed URL path escape'),
           (URL+'%2f..%2fsecret','encoded URL path withheld'),(URL+'a'*401,'URL path too long'),
           ('http://news.example/story?PRIVATE','URL parameters withheld'),
           (URL+'#١','unsupported URL fragment'),(URL+'/ſtory','URL outside safe metadata shape'),
           ('https://Klub.example/story','invalid or unsupported URL authority'),
           ('https://PRIVATE@NEWS.example/story','invalid or unsupported URL authority'),
           ('https://NEWS.example:443/story','invalid or unsupported URL authority')]
    async def post(run,operation,payload):
        assert operation=='search'
        return {'results':[dict(title='Report',url=u) for u,_ in cases]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    asyncio.run(web.search_collection('reports',tools,'web'))
    rows=api.activity(tools)['research_inspector']['searches'][0]['candidates']
    assert [c['exclusion'] for c in rows]==[reason for _,reason in cases]
    assert all(not c['eligible'] and c['url'] is None for c in rows)
    assert all(c['host'] in (None,HOST) for c in rows)  # no Unicode alias promoted to klub.example
    assert not tools.index_leads and not tools.documents and 'PRIVATE' not in str((rows,tools.title_hints))


def test_rejected_search_is_not_a_zero_hit_send(tools,monkeypatch):
    def fail(_):raise AssertionError('must reject before transport')
    wire(monkeypatch,fail)
    asyncio.run(web.search_collection('roster site:mcp.exa.ai',tools,'web'))
    search,=api.activity(tools)['research_inspector']['searches']
    assert not search['attempts'] and 'held' in search['reason'] and 'hits' not in search
    assert not tools.discoveries and not tools.documents


def test_fetch_refusal_is_separate_from_eligibility(tools,monkeypatch):
    r=tools
    def mock(req):
        if req.url.path=='/robots.txt':return httpx.Response(200,stream=httpx.ByteStream(b'User-agent: *\nAllow: /'),headers={'content-type':'text/plain'})
        if req.url.path.endswith('/search'):return reply({'results':[dict(title='Item',url=URL)]})
        return reply({'error':{'message':'do not expose'}},403)
    wire(monkeypatch,mock)
    asyncio.run(web.search_collection('pitching',r,'web'))
    asyncio.run(web.read_document(0,r,'pitching',[]))
    ins=api.activity(r)['research_inspector'];read,=ins['reads']
    assert read['tool']['status']==403 and '403' in read['reason'] and 'do not expose' not in str(ins)
    assert ins['searches'][0]['candidates'][0]['selected'] and not ins['evidence']
    assert not deepseek_web.allowed(r,URL) and deepseek_web.allowed(r,URL+'-other')


def test_guide_refocus_is_context_not_a_search_or_finding(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    async def navigate(role,p,d,s,r):
        if not d['limitation']:return s(action='retrieve_context',query='Baseball Savant')
        assert d['source_guide_not_evidence']['matches'][0]['name']=='Baseball Savant'
        assert not d['retained_passages'] and not d['documents']
        return s(action='finish')
    asyncio.run(research.investigate('Tell me about Statcast and signings',tools,navigate))
    assert not tools.discoveries and not tools.passages and not tools.research_rounds
    guide=api.activity(tools)['research_inspector']['guide']
    assert len(guide)==2 and guide[0]['edition'].startswith('baseball-research-')


def test_independent_analytics_does_not_need_the_researched_sibling(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','0')
    r=product.Limits(replan_rounds=0).run()
    external='Who won the series?';count='Count the pitches in 2021.'
    async def decide(role,p,d,s,run):
        if role=='semantic_interpreter':return s(intent=d['question'],outcome='Winner and count',depth='Two independent facts',requirements=[dict(quote=external),dict(quote=count,evidence='measurement')])
        if role=='orchestrator':return s()
        if role=='planner':return s(research=external,analysis=count)
        if role=='analytics':
            assert d['assignment_split']['local_outcomes']==[count] and d['objective']==count
            return s(tool='execute_sql',source='parquet',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
        if role=='judge':return s(findings={'o1':['t0']})
        assert role=='composer' and d['analysis_tables'][0]['rows']==[[7]]
        return s(answer='Seven pitches. [1] Series not verified.')
    out=asyncio.run(agent.ask(external+' '+count,root=desk,run=r,call=decide))
    assert out.startswith('Seven') and r.task.status=='partial' and not r.discoveries
    assert 'no enabled external source' in api.activity(r)['research_inspector']['stops'][0]['reason']


def test_online_verification_is_not_paid_by_local_measurement(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','0')
    store=ConversationStore();store.commit('thread','How many pitches in 2021?',product.Limits().run())
    for turn,q in enumerate(['Verify that online.', 'And now?']):
        r=product.Limits(replan_rounds=0).run()
        async def decide(role,p,d,s,run):
            if role=='semantic_interpreter':return s(intent='Verify 2021 count online',outcome='Corroboration',depth='Independent check',verify_prior_online=not turn,resume_unresolved=bool(turn))
            if role=='orchestrator':return s()
            if role=='planner':return s(analysis='Count 2021 pitches.')
            if role=='analytics':return s(tool='execute_sql',source='parquet',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
            if role=='judge':return s(findings={'o0':['t0']})
            assert role=='composer' and d['selected_user_scope']['verify_online'] and d['unresolved']
            return s(answer='Seven local pitches; no online verification. [1]')
        asyncio.run(agent.ask(q,root=desk,run=r,call=decide,previous=store.get('thread')))
        assert r.task.status=='partial' and r.task.requirements[0].reason=='online verification not established'
        store.commit('thread',q,r)
        assert store.get('thread')['conversation_context']['source_scope']['verify_online']


def test_retry_anchors_across_failures_and_subject_reset(tools,monkeypatch):
    store=ConversationStore();topic='谈谈休斯顿太空人偷暗号事件。';goal='参与者现在的去向？'
    qlist=[topic,goal,'那你查询网络核实一下','核实一下人物去向','核实一下参与这次作弊事件的人物的去向','改谈墨西哥联盟的赛制。']
    async def post(r,op,payload):
        return {'results':[{'title':'Do not carry','url':'https://sports.example/news'}]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    for turn,q in enumerate(qlist):
        r=product.Limits(research_rounds=1).run()
        async def decide(role,p,d,s,run):
            if role=='semantic_interpreter':
                if turn==0:return s(intent=q,outcome='Incident overview',depth='Background')
                if turn==5:return s(intent=q,outcome='League structure',depth='Overview',changed_subject=True,resume_unresolved=True,use_prior_subject=True)
                assert d['conversation']['subject_question']==topic and 'Do not carry' not in str(d)
                reading=dict(intent=goal,outcome='Participants today',depth='Current verification',use_prior_subject=True)
                if turn==1:return s(**reading,requirements=[dict(quote=goal,temporal='current_state')])
                assert d['conversation']['outstanding']=={'u0':goal}
                return s(**reading,verify_prior_online=turn==2,resume_unresolved=turn!=2)
            if role=='orchestrator':return s(action='explain' if turn in (0,5) else 'plan')
            if role=='planner':return s(research=True)
            if role=='web_research':
                assert d['selected_user_scope']['subject']==topic and d['current_request']==q
                if turn>=2:
                    assert d['selected_user_scope']['refinement']==goal and goal in d['resumed_user_requests'].values()
                    assert d['prior_navigation_not_evidence']['eligible']==0 and d['selected_user_scope']['verify_online']
                    assert 'PRIVATE-ANSWER' not in str(d) and 'Do not carry' not in str(d)
                return s(action='search',source='web',query='Houston Astros current coaches')
            assert role=='composer'
            if turn==5:assert topic not in str(d) and goal not in str(d)
            return s(answer='PRIVATE-ANSWER')
        asyncio.run(agent.ask(q,root=None,run=r,call=decide,previous=store.get('thread')))
        store.commit('thread',q,r)
        if turn in range(1,5):assert len(r.discoveries)==1 and not r.memory and not r.passages
        if turn==2:
            interrupted=product.Limits().run();store.commit('thread','再看看',interrupted)
        assert store.get('other') is None
    ctx=store.get('thread')['conversation_context']
    assert ctx['subject_question']==qlist[-1] and not ctx['unresolved'] and 'previous_discovery' not in ctx
