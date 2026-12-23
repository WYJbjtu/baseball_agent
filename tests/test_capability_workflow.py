"""Development desk: isolated ledgers, fake wire, real planner loop and DuckDB."""
import asyncio
from datetime import date
import json
import time

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import (agent, answer, artifacts, deepseek_web, knowledge_runtime, lab, model,
                       product, product_composer, research, role_settings, source_http, telemetry, web)
from ballagent.domain import Verdict
from ballagent.execution import Execution
from test_native_deepseek import HOST, URL, reply, tools, wire
from test_research_desk import desk


def test_development_and_cloud_are_separate_policies(desk,monkeypatch):
    dev=product.Limits.configured();r=dev.run()
    assert (r.seconds,dev.research_rounds,dev.replan_rounds)==(900,15,8)
    assert r.web_left>=3*dev.research_rounds and r.db_left>=dev.analytics_steps*7
    assert not dev.daily_input_tokens and not dev.daily_output_tokens and r.can_send(1000)
    assert r.finalization_seconds==180
    monkeypatch.setenv('BASEBALL_PRODUCT_SECONDS','40')
    assert 0<product.Limits.configured().run().finalization_seconds<20
    monkeypatch.delenv('BASEBALL_PRODUCT_SECONDS')
    monkeypatch.setenv('BASEBALL_PRODUCT_PROFILE','cloud')
    cloud=product.Limits.configured();assert cloud.daily_output_tokens and cloud.seconds==180
    assert cloud.run().web_left==8 and cloud.sql_seconds is None and role_settings.settings('analytics').output==8192


def test_discovery_is_not_access_or_an_implicit_host_filter(tools,monkeypatch):
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps({HOST:'/press/'}))
    r=tools;r.diagnostics=True
    async def post(run,operation,payload):
        assert operation=='search' and payload==dict(query='Japan baseball site:sports.example lang:ja',count=6,need_content=False)
        return {'results':[dict(title='Modern result',url='https://sports.example/story#1',summary='not authorized',snippet='unlicensed text',content='not permitted'),
                           dict(title='Another',url='https://sports.example/story?key=private')]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    for host in ('api.crossref.org','mcp.exa.ai','bad/host'):
        assert asyncio.run(web.search_collection('public site:'+host,r,'web'))[1]
        assert web.available(r)==['web']
    asyncio.run(web.search_collection('Japan baseball site:sports.example lang:ja',r,'web'))
    assert len(r.index_leads)==1 and not r.documents
    assert all(s not in str((r.events,r.index_leads)) for s in ('not authorized','unlicensed text','not permitted','key=private'))
    a,b=[e for e in r.events if e['event']=='provider_hit']
    assert a['supplied_characters']['snippet'] and not a['metadata_exclusion'] and b['metadata_exclusion']
    assert next(e for e in r.events if e['event']=='discovery_filter')['eligible']==0


def test_search_role_can_replace_a_planner_seed_before_the_only_paid_send(tools,monkeypatch):
    sent=[];q='用中文回答：最近的球员交易？';terms='球员交易'
    def server(req):
        payload=json.loads(req.content);sent.append(payload)
        return reply({'results':[dict(title='Lead only',url='https://sports.example/story',snippet='discarded')]})
    wire(monkeypatch,server)
    async def decide(role,prompt,data,schema,run):
        assert role=='web_research' and not sent and data['suggested_terms_not_sent']==terms
        return schema(action='search',query='player trades after:2026-01-01',publishers=['sports.example'])
    gap=asyncio.run(research.investigate(q,tools,decide,seed=(terms,'web',())))
    assert [s['query'] for s in sent]==['player trades after:2026-01-01 site:sports.example']
    assert 'no eligible document' in gap and not tools.documents and not tools.passages
    assert tools.research_rounds==1 and len(product.status(tools.limits,tools.id)['research_tools'])==1


def test_no_billed_source_or_db_work_starts_inside_finalization(tools,monkeypatch):
    r=tools;r.started=time.monotonic()-(r.seconds-r.finalization_seconds+1)
    wire(monkeypatch,lambda req:pytest.fail('no transport once acquisition has closed'))
    with pytest.raises(model.FinalizationReserve):asyncio.run(deepseek_web.search('baseball',r,()))
    with pytest.raises(model.FinalizationReserve):r.db_call('execute_sql')
    assert not product.status(r.limits,r.id)['research_tools'] and not r.web_closed
    assert not r.begin_research('open') and not r.research_rounds and r.role_seconds('composer')>100


def test_extended_navigation_is_usable_and_never_auto_admits_passages(tools,monkeypatch):
    r=product.Limits().run();n=0
    # Six hits per discovery. Use the full local allowance without the old
    # document or wire cap starving later requests. No actual network calls.
    def server(req):
        nonlocal n
        n+=1
        assert req.url.path.endswith('/search')
        return reply({'results':[dict(title=f'Article {i}',url=URL+f'-{n}-{i}',content='A legitimate but irrelevant piece of reporting.') for i in range(6)]})
    wire(monkeypatch,server)
    async def decide(role,prompt,d,s,run):
        if n==15:
            assert len(d['documents'])==90 and d['document']==84
            return s(action='finish',keep=[])
        return s(action='search',source='web',query=f'baseball player {n}')
    assert asyncio.run(research.investigate('Look for this transaction',r,decide))
    assert n==r.research_rounds==15 and not r.passages
    assert len(product.status(r.limits,r.id)['research_tools'])==15


def test_separate_licensed_snippet_no_fetch_no_original_no_memory(tools,monkeypatch):
    r=tools;monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS','[]')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_EXCERPT_HOSTS',json.dumps([HOST]))
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS','{}')
    excerpt='The club announced that Jane Able joined its pitching staff last week.'
    def mock(req):
        assert req.url.path.endswith('search') and not json.loads(req.content)['need_content']
        return reply({'results':[dict(title='Pitcher trade',url=URL,snippet=excerpt,summary='do not quote this',content='unexpected body')]})
    wire(monkeypatch,mock)
    q='Who joined the club?';r.task.question=q;r.task.add(q,'request clause')
    async def decide(role,prompt,data,schema,run):
        if not data['searches']:return schema(action='search',query='pitcher trade',publishers=[HOST])
        assert data['window'][0]['text']==excerpt and 'do not quote this' not in str(data)
        return schema(keep=[0])
    assert not asyncio.run(research.investigate(q,r,decide))
    assert r.passages[0].fetched_from==source_http.DS_SNIPPET and not deepseek_web.allowed(r,URL)
    verdict=Verdict(findings={'o0':['p0']})
    a=answer.assess(q,[],verdict,r,r.passages)
    assert 'provider snippet' in a.lines[0] and not r.memory
    assert len(product.status(r.limits,r.id)['research_tools'])==1
    r.task.add(q,'coordinator','original');assert not answer.assess(q,[],verdict,r,r.passages).refs
    monkeypatch.setenv('BASEBALL_DEEPSEEK_FETCH_PATHS',json.dumps({HOST:'/press/'}))
    assert not research.window(r,0,0)


def test_club_terminology_is_not_player_or_membership_and_sql_uses_observed_fields(desk):
    table=pa.table(dict(game_date=[date(2021,7,1)]*6,game_pk=[1]*6,game_type=['R']*6,player_name=['A, B']*6,
        home_team=['KC']*6,away_team=['DET']*6,inning_topbot=['Top']*4+['Bot']*2,
        inning=[1,2,7,8,1,9],pitcher=[110,110,112,112,900,902]))
    pq.write_table(table,desk/'mlb_statcast_2021.parquet')
    r=product.Limits().run();w=Execution(r,desk,'Team workload',{},False)
    def use(**kw):return lab.dispatch(lab.Action(**kw),w,r.entity_candidates)
    found=use(tool='resolve_entity',entity_type='team',query='Kansas City Royals')
    assert found['candidates']==[{'name':'Kansas City Royals','abbreviation':'KC'}] and not r.entity_candidates
    assert len(use(tool='resolve_entity',entity_type='team',query='Chicago')['candidates'])==2
    schema=use(tool='inspect_schema',source='parquet',years=[2021])['pitches']
    assert 'inning_topbot' in schema and 'is_starter' not in schema
    data=use(tool='execute_sql',years=[2021],source='parquet',sql='''
        WITH apps AS (SELECT game_pk,pitcher,MIN(inning) AS first_obs,COUNT(*) AS pitches_seen
          FROM pitches WHERE game_type='R' AND CASE WHEN inning_topbot='Top' THEN home_team ELSE away_team END='KC'
          GROUP BY game_pk,pitcher)
        SELECT game_pk, SUM(pitches_seen) AS n, SUM(CASE WHEN first_obs>1 THEN pitches_seen ELSE 0 END) AS after_first
        FROM apps GROUP BY game_pk''')
    assert data['rows']==[[1,4,2]]


def test_shared_opponent_cohort_requires_aggregate_on_every_path(desk):
    from ballagent.sql_tools import compile_query, private_result
    # A faced only the first pitcher. Another shared hitter links the second.
    # Same IDs on another date and the opposite side are not part of the cohort.
    table=pa.table(dict(game_date=[date(2021,6,1)]*4+[date(2021,6,2)],game_pk=[1,1,1,1,2],
                        player_name=['A, B']*5,game_type=['R']*5,
                        pitcher=[100,100,200,300,300],batter=[500,600,600,400,600],inning=[1,1,8,2,1]))
    pq.write_table(table,desk/'mlb_statcast_2021.parquet')
    r=product.Limits().run();w=Execution(r,desk,'Pitchers against A',{'a':500},False)
    ctes='''WITH seed AS (SELECT DISTINCT game_pk,pitcher FROM pitches WHERE batter=500),
      hitters AS (SELECT DISTINCT p.game_pk,p.batter FROM pitches p JOIN seed s
                   ON s.game_pk=p.game_pk AND s.pitcher=p.pitcher),
      members AS (SELECT DISTINCT p.game_pk,p.pitcher FROM pitches p JOIN hitters h
                   ON p.game_pk=h.game_pk AND p.batter=h.batter) '''
    aggregate='''SELECT p.game_pk,p.pitcher,COUNT(*) AS n,MIN(p.inning) AS first_seen
      FROM pitches p JOIN members m ON p.game_pk=m.game_pk AND p.pitcher=m.pitcher
      GROUP BY p.game_pk,p.pitcher ORDER BY p.pitcher'''
    def private(sql):return private_result(compile_query(sql,'postgres',{'pitches'})[2],{})
    assert not private(ctes+aggregate)
    assert private(ctes+'SELECT * FROM members')
    assert private(ctes+aggregate+' UNION ALL SELECT game_pk,pitcher,1,1 FROM members')
    for unsafe in ('p.batter,p.release_speed','p.release_speed AS batter','p.*','s.pitcher AS batter'):
        assert private(ctes.replace('p.batter FROM pitches',unsafe+' FROM pitches')+aggregate)
    a=lab.Action(tool='execute_sql',years=[2021],source='parquet',sql=ctes+aggregate)
    assert lab.tool(a,w,r.entity_candidates)['rows']==[[1,100,2,1],[1,200,1,8]]


def test_two_way_specialist_requests_replan_from_actual_artifacts(tools,desk,monkeypatch):
    r=product.Limits(research_rounds=2).run();q='Measure 2021 regular season pitches for the player in the announcement.'
    body='The club announced that Jane Able joined its rotation.'
    async def post(run,op,params):
        assert op=='search' and params['query']=='pitcher announcement site:'+HOST
        return {'results':[dict(title='Signing',url=URL,content=body)]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    plans=0
    async def roles(role,prompt,d,s,run):
        nonlocal plans
        if role=='semantic_interpreter':return s(intent=q,outcome='Pitch count for the named player',depth='Identify then measure',requirements=[dict(quote=q,evidence='measurement')])
        if role=='orchestrator':
            if d['phase']=='initialize':return s(action='plan')
            if d['objective_status']=='supported':return s(action='finalize',reason='sufficient_evidence')
            assert d['specialist_requests_not_evidence']
            return s(action='plan',reason='change_strategy')
        if role=='planner':
            plans+=1
            if plans==2:
                assert d['specialist_requests_not_evidence'][-1]['to']=='web_research' and d['observed_logical_fields']
                return s(research='Identify the pitcher')
            if plans==3:
                assert body not in str(d) and d['specialist_requests_not_evidence'][-1]['available_refs']==['p0']
                assert 'p0' in d['artifact_index']
                return s(retrieve={'artifacts':{'p0':0}})
            if plans==4:
                assert d['requested_context']['artifacts_untrusted']['p0']['text']==body
            return s(analysis=True)
        if role=='analytics':
            if not d['source_passages']:return s(tool='request_research',query='Identify the pitcher in the announcement')
            if not d['entities']:return s(tool='resolve_entity',query='Jane Able',years=[2021])
            if not run.tables:
                sql='SELECT COUNT(*) AS n FROM pitches WHERE pitcher=101 AND game_type=\'R\''
                return s(tool='execute_sql',sql=sql,years=[2021])
            return s(tool='finish')
        if role=='web_research':
            if not d['window']:return s(action='search',query='pitcher announcement',publishers=[HOST])
            return s(action='request_analysis',keep=[0],objective='Measure 2021 regular season pitches for the named player')
        if role=='judge':return s(findings={'o0':['p0']+(['t0'] if run.tables else [])})
        assert role=='composer' and d['analysis_tables'][0]['rows']==[[4]]
        return s(answer='Jane Able recorded four pitches. [1]')
    assert 'Jane Able recorded' in asyncio.run(agent.ask(q,root=desk,run=r,call=roles))
    assert plans==4 and r.task.status=='supported'
    assert sum(e['event']=='plan' for e in r.events)==3  # detail is not a replan
    assert [e['target'] for e in r.events if e['event']=='tool_request']==['web_research','analytics']
    assert not product.Limits().run().context.assistance and body not in str(r.memory)


def test_soft_deadline_preserves_latest_table_and_composes(desk):
    r=product.Limits(seconds=100,finalization_seconds=35).run();calls=[]
    def tick(event):
        if event['event']=='analysis_result':r.started=time.monotonic()-68
    r.emit=tick
    async def roles(role,prompt,data,s,run):
        calls.append(role)
        if role=='semantic_interpreter':return s(intent=data['question'],outcome='Row count',depth='One number')
        if role=='orchestrator':return s(action='plan')
        if role=='planner':return s(analysis=True)
        if role=='analytics':return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches')
        if role=='judge':return s(findings={'o0':['t0']})
        assert data['analysis_tables'][0]['rows']==[[7]] and run.role_seconds('composer')>25
        return s(answer='Seven pitches were recorded. [1]')
    out=asyncio.run(agent.ask('Count the rows in 2021.',root=desk,run=r,call=roles))
    assert calls==['semantic_interpreter','orchestrator','planner','analytics','judge','composer'] and out.startswith('Seven')
    assert r.task.terminal=='acquisition_deadline' and r.memory['native_tables']['t0']['rows']==[[7]]


def test_inflight_phase_timer_is_not_a_transport_retry(desk,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    r=product.Limits(seconds=100,finalization_seconds=35).run();sent=[]
    async def server(req):
        sent.append(req)
        if len(sent)==1:await asyncio.sleep(1)
        return reply({'choices':[{'message':{'content':'Final prose.'},'finish_reason':'stop'}],
                      'usage':{'prompt_tokens':50,'completion_tokens':3}})
    wire(monkeypatch,server)
    r.started=time.monotonic()-63.8
    with pytest.raises(model.FinalizationReserve):asyncio.run(model.complete('analytics','Choose.',{},lab.Action,r))
    assert not r.acquiring() and not r.restricted and r.role_seconds('judge')>10
    assert asyncio.run(model.complete('composer','Write.',{},product_composer.Article,r)).answer=='Final prose.'
    accounting=product.status(r.limits,r.id)
    assert len(sent)==2 and accounting['turn']['unsettled']==1 and accounting['model_bounds_today']['reserved']==0
    assert accounting['turn']['output_tokens']==role_settings.settings('analytics').output+3


def test_research_ceiling_does_not_kill_independent_measurement(desk,monkeypatch):
    r=product.Limits(research_rounds=1).run();plans=0
    async def empty(*args,**kwargs):return [],'no search results'
    monkeypatch.setattr(web,'search_collection',empty)
    async def roles(role,prompt,d,s,run):
        nonlocal plans
        if role=='semantic_interpreter':return s(intent=d['question'],outcome='Count and trade',depth='Two independent facts',requirements=[dict(quote='Count 2021 pitches',evidence='measurement')])
        if role=='orchestrator':
            if d['phase']=='initialize':return s(action='plan')
            assert d['external_acquisition_stopped']=='research_limit'
            return s(action='plan',reason='change_strategy')
        if role=='planner':
            plans+=1
            if plans==1:return s(research=True,analysis=True,research_first=True)
            return s(analysis='Count 2021 pitches')
        if role=='web_research':return s(action='search',query='baseball trade',source='web')
        if role=='analytics':return s(tool='finish') if run.tables else s(tool='execute_sql',years=[2021],sql='SELECT count(*) AS n FROM pitches')
        if role=='judge':return s(findings={'o0':['t0']})
        return s(answer='Seven pitches. [1] No verified trade.')
    text=asyncio.run(agent.ask('Count 2021 pitches. Who was traded?',run=r,root=desk,call=roles))
    assert plans==2 and text.startswith('Seven') and r.task.status=='partial' and r.task.terminal=='research_limit'
    assert sum(e['event']=='research_round' for e in r.events)==1


def test_oversize_single_python_row_keeps_scalars_and_pages_with_original_paths(desk):
    r=product.Limits().run();q='Explain the simulation.';r.task.question=q;r.task.add(q,'coordinator','measurement')
    t=dict(source='python',years=[2021],inputs=[],code='example',version={},digest='x',
           **lab.python_table({'draws':[{'z':k,'y':k*k} for k in range(7000)],'summary':{'mean':3499.5},'n':7000}))
    r.tables={'t0':t};answer.assess(q,[],Verdict(findings={'o0':['t0']}),r)
    data=product_composer.context(q,r,True);v=data['analysis_tables'][0]
    assert not v['rows'] and not v['complete']
    partial=v['structured_sample'];assert (['summary','mean'],3499.5) in partial['path_values']
    i=partial['next_value_offset'];page=knowledge_runtime.inspect_task(r,'t0','composer',offset=i)
    assert page['structured_sample']['offset']==i and page['structured_sample']['path_values'][0] not in partial['path_values']
    assert not artifacts.preview('t1',t|{'local_only':True}).get('structured_sample')


def test_projection_repages_only_selected_handles_without_trimming_scope(desk,monkeypatch):
    from ballagent.prompts import Prompts
    monkeypatch.setenv('BASEBALL_PRODUCT_CONTEXT_COMPOSER','12000')
    r=product.Limits().run()
    r.tables={'t0':dict(source='python',years=[2021],inputs=[],code='example',
                        **lab.python_table({'values':list(range(1500)),'mean':749.5})),
              't1':dict(source='python',years=[2021],inputs=[],code='excluded',columns=['y'],rows=[[99]])}
    original=artifacts.preview('t0',r.tables['t0'],budget=10000)
    assert original['complete']
    scope='测量'*300
    data={'question':scope,'requested_pages':[{'method':'m'*6800}],
          'analysis_tables':[original|{'citation':3,'prior_turn':True}]}
    p=Prompts(r,Execution(r,desk,scope,{},False),{})
    projection=p.build('composer',data,product_composer.Article)
    assert artifacts.size(projection)<=12000 and projection['question']==scope
    assert projection['requested_pages']==data['requested_pages']
    page,=projection['analysis_tables']
    assert page['ref']=='t0' and page['citation']==3 and page['prior_turn'] and not page['complete']
    assert [['mean'],749.5] in page['structured_sample']['path_values']


@pytest.mark.parametrize('content',[None,'','{"tool":"execute_s'])
def test_real_wire_length_settles_then_one_fresh_tool_decision(desk,monkeypatch,content):
    monkeypatch.setenv('DEEPSEEK_API_KEY','test-token')
    r=product.Limits().run();r.diagnostics=True;sent=[]
    choices=['{"intent":"Count 2021 pitches","outcome":"Count","depth":"One number"}',
             '{"action":"plan"}','{"analysis":true}',content,
             json.dumps(dict(tool='execute_sql',years=[2021],sql='SELECT count(*) AS n FROM pitches')),
             '{"tool":"finish"}','{"findings":{"o0":["t0"]}}',
             '{"action":"finalize","reason":"sufficient_evidence"}','Measured 7 pitches. [1]']
    def mock(req):
        payload=json.loads(req.content);sent.append(payload);i=len(sent)-1
        assert 'private chain' not in str(payload)
        n=payload['max_tokens'] if i==3 else 20
        return reply({'choices':[{'finish_reason':'length' if i==3 else 'stop','message':{'content':choices[i],'reasoning_content':'private chain'}}],
                      'usage':{'completion_tokens':n,'prompt_tokens':100,'prompt_cache_hit_tokens':60,'completion_tokens_details':{'reasoning_tokens':n if i==3 else 0}}})
    wire(monkeypatch,mock)
    out=asyncio.run(agent.ask('Measure the pitch count in 2021.',root=desk,run=r))
    assert out.startswith('Measured') and 'private chain' not in str(r.events)
    assert [v['thinking']['type'] for v in sent[3:6]]==['enabled','disabled','enabled']
    assert 'reasoning_effort' not in sent[4] and sent[4]['max_tokens']==sent[3]['max_tokens']
    assert product.status(r.limits,r.id)['turn']['unsettled']==0
    stats=telemetry.summary(r);assert stats['generation_recoveries']==1 and stats['sql_executions']==1 and stats['composed']
    assert stats['model_sends'][0]['role']=='semantic_interpreter'
    assert stats['model_sends'][3]['finish_reason']=='length' and stats['estimated_model_nano_usd']>0
    product.record_turn(r)
    with product.transaction() as c:
        text=c.execute('SELECT metrics FROM turn_metrics WHERE request=?',(r.id,)).fetchone()[0]
        assert 'private chain' not in text and 'SELECT' not in text and json.loads(text)==stats


def test_second_exhaustion_never_executes_fragment_or_loses_prior_result(desk,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture');r=product.Limits().run();calls=[]
    sql='SELECT count(*) AS n FROM pitches'
    decisions=['{"intent":"Count 2021 rows","outcome":"Count","depth":"One number"}',
               '{"action":"plan"}','{"analysis":true}',json.dumps(dict(tool='execute_sql',years=[2021],sql=sql)),
               '',json.dumps(dict(tool='execute_sql',years=[2021],sql='SELECT count(pitcher) AS m FROM pitches')),
               '{"findings":{"o0":["t0"]}}','{"action":"finalize","reason":"sufficient_evidence"}',
               'Seven recorded pitches. [1]']
    def server(req):
        i=len(calls);calls.append(json.loads(req.content))
        # No final content even though the provider reported stop, then length
        # on a syntactically valid object. Neither is permission to execute it.
        usage={'prompt_tokens':100,'completion_tokens':55}
        if i==4:usage['completion_tokens_details']={'reasoning_tokens':55}
        return reply({'choices':[{'finish_reason':'length' if i==5 else 'stop','message':{'content':decisions[i]}}],'usage':usage})
    wire(monkeypatch,server)
    out=asyncio.run(agent.ask('Count the rows in 2021.',root=desk,run=r))
    assert out.startswith('Seven recorded') and len(calls)==len(decisions) and list(r.tables)==['t0']
    stats=telemetry.summary(r)
    assert stats['model_sends'][4]['reasoning_only'] and stats['generation_recoveries']==1 and stats['composed']
    assert stats['unpriced_sends']==len(decisions) and product.status(r.limits,r.id)['turn']['unsettled']==0


def test_explicit_thinking_setting_is_not_overridden(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_EFFORT_ANALYTICS','max')
    assert role_settings.settings('analytics').recovery=='same'
    monkeypatch.setenv('BASEBALL_PRODUCT_RECOVERY_ANALYTICS','off')
    assert role_settings.settings('analytics').recovery=='off'
    monkeypatch.setenv('BASEBALL_PRODUCT_RECOVERY_ANALYTICS','arbitrary')
    with pytest.raises(model.Stop):role_settings.settings('analytics')
