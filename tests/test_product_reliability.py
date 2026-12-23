"""Focused controls for native workbench, evidence, and provider boundaries. No live model."""
import asyncio
import json
import pytest

from ballagent import answer, api, artifacts, composer, knowledge_runtime, lab, product, sandbox, search, web
from ballagent.domain import Verdict
from ballagent.execution import Execution
from ballagent.prompts import Prompts
from ballagent.research import window
from ballagent.runtime import Stop
from ballagent.stores import ConversationStore
from test_research_desk import desk


def test_mixed_route_is_disjoint_and_explicit_failures_are_actionable(desk,monkeypatch):
    r=product.Limits().run();w=Execution(r,desk,'across seasons',{},False)
    r.source_catalog={'archive':{'listed_partition_years':[2020,2021]},'postgres':{'date_coverage':['2022-03-01','2024-08-01']}}
    calls=[]
    def execute(action,*args):
        calls.append((action.source,action.years,action.sql));return {'ref':str(len(calls))}
    monkeypatch.setattr(lab,'tool',execute)
    action=lab.Action(tool='execute_sql',years=[2021,2022,2023],sql='SELECT COUNT(*) AS n FROM pitches')
    with pytest.raises(ValueError,match='source=auto'):lab.dispatch(action.model_copy(update={'source':'postgres'}),w,{})
    assert len(lab.dispatch(action,w,{})['separate_results'])==2
    assert calls==[('parquet',[2021],action.sql),('postgres',[2022,2023],action.sql)]
    with pytest.raises(ValueError,match='verified source'):lab.dispatch(action.model_copy(update={'years':[2029]}),w,{})
    assert len(calls)==2


def test_filtered_cte_must_be_aggregated_on_every_path(desk):
    from ballagent.sql_tools import compile_query,private_result
    def private(sql):return private_result(compile_query(sql,'postgres',{'pitches'})[2],{})
    cte="WITH f AS (SELECT pitcher, release_speed FROM pitches WHERE game_type='R') "
    assert not private(cte+'SELECT pitcher,AVG(release_speed) FROM f GROUP BY pitcher')
    by_year='WITH f AS (SELECT EXTRACT(YEAR FROM game_date) AS season,release_speed FROM pitches) SELECT season,AVG(release_speed) FROM f GROUP BY season'
    assert not private(by_year)
    assert private(by_year.replace('EXTRACT(YEAR FROM game_date)','release_speed'))
    assert private(by_year.replace('FROM game_date','FROM release_speed'))
    assert private(cte+'SELECT * FROM f')
    assert private(cte+'SELECT release_speed,COUNT(*) FROM f GROUP BY release_speed')
    assert private('WITH f AS (SELECT release_speed FROM pitches) SELECT release_speed AS pitcher, COUNT(*) FROM f GROUP BY pitcher')
    assert private(cte+'SELECT AVG(release_speed) FROM f UNION ALL SELECT release_speed FROM f')
    assert private(cte+'SELECT pitcher, COUNT(*) FROM f AS x(k,pitcher) GROUP BY pitcher')
    assert private('WITH f AS (SELECT release_speed AS pitcher FROM pitches) SELECT pitcher,COUNT(*) FROM f GROUP BY pitcher')
    assert private_result(compile_query('SELECT COUNT(*) FROM t0','artifacts',{'t0'})[2],{'t0':{'local_only':True}})
    r=product.Limits().run();w=Execution(r,desk,'compare',{},False)
    with pytest.raises(ValueError,match='excluded by years'):
        lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql='SELECT COUNT(*) FROM pitches WHERE EXTRACT(YEAR FROM game_date)=2020'),w,{})


def test_selected_prior_user_scope_after_unanswered_turn_and_time_revision(desk):
    from ballagent.agent import ask
    r=product.Limits().run();store=ConversationStore();old='Measure Jane Able in 2020.'
    store.commit('a',old,r);q='Same pitcher in 2021?';r=product.Limits().run()
    async def roles(role,p,d,s,r):
        if role=='semantic_interpreter':
            assert d['conversation']['subject_question']==old
            return s(intent='Measure Jane Able in 2021',outcome='Pitch count',depth='Single measurement',use_prior_subject=True,
                     requirements=[{'quote':q,'temporal':'current_utc_year','evidence':'measurement'}])
        if role=='orchestrator':return s() if d['phase']=='initialize' else s(action='finalize',reason='sufficient_evidence')
        if role=='planner':
            assert d['earlier_turn']=={'question':old,'scope_only':True}
            return s(analysis=True)
        if role=='analytics':
            assert d['earlier']['question']==old and not d['prior_ids']
            if not d['entities']:return s(tool='resolve_entity',query='Jane Able')
            return s(tool='finish') if r.tables else s(tool='execute_sql',source='parquet',years=[2021],sql='SELECT COUNT(*) FROM pitches WHERE pitcher=101')
        if role=='judge':return s(findings={'o0':['t0']},temporal={'o0':'historical'})
        assert role=='composer';return s()
    asyncio.run(ask(q,root=desk,previous=store.get('a'),run=r,call=roles))
    assert r.assessment.refs==['t0'] and r.task.status=='supported'


def test_views_do_not_infer_population_from_preview(desk):
    r=product.Limits().run();w=Execution(r,desk,'table',{},False)
    t={'source':'python','columns':['key','x'],'rows':[[str(i),i*2] for i in range(237)],'years':[2021],'inputs':[],'code':'method'}
    r.tables['t0']=t
    v=artifacts.preview('t0',t,offset=100,limit=5,summarize=True)
    assert not v['complete'] and v['next_offset']==105 and v['all_matching_rows_summary']['x']['max']==472
    subset=lab.tool(lab.Action(tool='inspect_artifact',input_artifacts=['t0'],where={'key':'214'},columns=['x']),w,{})[0]
    assert subset['total_rows']==237 and subset['matching_rows']==1 and subset['rows']==[[428]] and subset['complete']
    assert 'Row 236: 236 | 472' in artifacts.display('t0',t,2500)
    assert artifacts.preview('t0',t|{'rows':t['rows'][:26]},limit=48)['complete']
    t['local_only']=True
    assert not {'columns','rows','all_matching_rows_summary','method'}.intersection(artifacts.preview('t0',t,summarize=True,method=True))


def test_reusable_measurements_keep_precision_even_on_first_turn(desk):
    from ballagent.domain import Acquisitions
    assert Acquisitions(analysis=True,research=False).research is None
    r=product.Limits().run();w=Execution(r,desk,'speeds',{},False)
    sql=lab.Action(tool='execute_sql',source='parquet',years=[2021],sql='SELECT ROUND(AVG(release_speed),2) AS x FROM pitches')
    with pytest.raises(ValueError,match='native precision'):lab.tool(sql,w,{})
    with pytest.raises(ValueError,match='native precision'):
        lab.tool(lab.Action(tool='execute_python',code='result=df.round(2)'),w,{})
    assert not r.tables
    lab.tool(sql.model_copy(update={'rounding_purpose':'defined_method'}),w,{})
    assert r.tables['t0']['version']['rounding_purpose']=='defined_method'


def test_native_precision_and_percent_presentation(desk):
    t=dict(source='python',years=[2020],columns=['p'],rows=[[1.23456789e-9]],inputs=[])
    line=artifacts.display('t4',t,2000)
    assert '1.23456789e-09' in line
    assert not composer.unsupported_numbers('p = 1.23e-9',line)
    assert composer.unsupported_numbers('p = 0.00000',line)
    assert not composer.unsupported_numbers('24.72% and 1,856, 29.91％','0.24719101 1856 0.299145299')
    assert composer.unsupported_numbers('24.80%','0.24719101')
    assert lab.python_table([{'a':1},{'b':2}])=={'columns':['a','b'],'rows':[[1,None],[None,2]]}


def test_unread_inputs_do_not_become_measurement_dependencies(desk):
    r=product.Limits().run();w=Execution(r,desk,'compare',{},False)
    sql=lab.Action(tool='execute_sql',source='parquet',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches')
    lab.tool(sql,w,{})
    with pytest.raises(ValueError,match='Unused SQL inputs: t0'):
        lab.tool(sql.model_copy(update={'input_artifacts':['t0']}),w,{})
    if sandbox.health()['state']!='verified isolated interpreter':pytest.skip('sandbox not provisioned')
    data={'t0':{'rows':[[6]]},'t1':{'rows':[[2]]}}
    with pytest.raises(ValueError,match='Unread inputs: t1'):
        sandbox.execute("result=t0['rows'][0][0] - (t1['rows'][0][0] if False else 2)",data,10)
    assert sandbox.execute("result=t0['rows'][0][0] - inputs['t1'].get('rows')[0][0]",data,10)==4


def test_print_and_implicit_figure_are_safe_native_outputs(desk):
    if sandbox.health()['state']!='verified isolated interpreter':pytest.skip('sandbox not provisioned')
    pytest.importorskip('matplotlib')
    out=sandbox.execute('import matplotlib.pyplot as plt\nprint("debug log")\nplt.plot(t0["rows"])\nresult={"count":len(t0["rows"])}',{'t0':{'rows':[[1],[3]]}},10)
    assert out['values']=={'count':2} and sandbox.raster(out['__figure_png__']).startswith('iVBOR')


def test_assessment_deltas_and_prior_card_isolation(desk):
    store=ConversationStore();r=product.Limits().run();r.diagnostics=True;r.task.question='Compare.';r.task.add('Compare.','coordinator','measurement')
    w=Execution(r,desk,'Compare.',{},False)
    for i,func in enumerate(('COUNT','AVG')):
        lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql=f'SELECT {func}(release_speed) AS x FROM pitches'),w,{})
        answer.assess(r.task.question,[],Verdict(findings={'o0':[f't{i}']},partial=['o0'] if not i else []),r)
    assert r.assessment.refs==['t0','t1']
    p=Prompts(r,w,{})
    from ballagent.agent import Decision
    p.build('orchestrator',p.coordinate('batch assessed',{},True),Decision)
    store.commit('a','Compare.',r);store.commit('a','Next',product.Limits().run())
    assert store.artifact('a',r.id,'t1') and not store.artifact('b',r.id,'t1')
    assert api.activity(r)['tables_delivered']==2
    store.forget('a');assert not store.artifact('a',r.id,'t1')
    assert answer.assess(r.task.question,[],Verdict(findings={'o0':['t1']},withdraw=['o0']),r).refs==['t1']


def test_provider_excerpt_requires_grant_and_is_not_an_original_or_memory(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_SEARCH_INDEX','brave');monkeypatch.setenv('BASEBALL_BRAVE_API_KEY','fixture')
    url='https://sports.example/recap';excerpt='The event was held on Monday at the stadium.'
    async def result(*args,**kwargs):
        assert args[:2]==('api.search.brave.com','/res/v1/web/search')
        return json.dumps({'web':{'results':[{'url':url,'title':'Game','description':excerpt}]}}).encode()
    monkeypatch.setattr(search,'get',result)
    r=product.Limits().run();r.diagnostics=True
    asyncio.run(web.discovery('event',r,'web'))
    assert web.candidates(r)[0]['actions']==['open'] and not window(r,0,0) and not r.passages
    assert excerpt not in str(r.index_leads)  # unlicensed provider description was discarded
    r=product.Limits().run();r.diagnostics=True
    monkeypatch.setenv('BASEBALL_BRAVE_EVIDENCE','1')
    asyncio.run(web.discovery('event stadium',r,'web'));p=window(r,0,0)[0]
    assert p.text==excerpt and p.url==url and knowledge_runtime.source_allowed(r,p)
    assert not any(e['event']=='document_selected' for e in r.events)
    r.retain([p]);r.task.question='When?';r.task.add('When?','request clause')
    a=answer.assess('When?',[],Verdict(findings={'o0':['p0']}),r,r.passages)
    assert 'Brave Search excerpt' in a.lines[0] and not r.memory and excerpt not in str(r.events)
    r.task.add('When?','coordinator','original')
    assert not answer.assess('When?',[],Verdict(findings={'o0':['p0']}),r,r.passages).refs
    r.context.publisher_scope=('sports.example',);assert not knowledge_runtime.source_allowed(r,p) and not window(r,0,0)
    r.context.publisher_scope=None;monkeypatch.delenv('BASEBALL_BRAVE_EVIDENCE');assert not knowledge_runtime.source_allowed(r,p)
    with pytest.raises(Stop):asyncio.run(web.get('api.search.brave.com','/unapproved',{},'discovery',r,web.JSON))


def test_provider_application_error_stays_held_without_retry(desk,monkeypatch):
    from ballagent import access,source_http
    host=source_http.BRAVE
    monkeypatch.setenv('BASEBALL_SEARCH_INDEX','brave');monkeypatch.setenv('BASEBALL_BRAVE_API_KEY','fixture')
    sent=[]
    async def rejected(*args):
        sent.append(args[0]);args[-1](200,{})
        return b'{"type":"ErrorResponse","error":{"code":"denied"}}'
    monkeypatch.setattr(source_http,'_get',rejected)
    async def attempt():return await search.discover('public query',product.Limits().run())
    with pytest.raises(source_http.SourceRefusal):asyncio.run(attempt())
    assert access.receipt(host)=={'held':True,'last_http_status':200}
    assert 'web' not in web.available(product.Limits().run())
    with pytest.raises(Stop):asyncio.run(attempt())
    assert sent==[host]


def test_relative_season_cannot_be_downgraded_without_explicit_season(desk):
    r=product.Limits().run();q='What is his average this year?';r.task.question=q
    r.task.add(q,'coordinator','measurement',temporal='current_utc_year')
    w=Execution(r,desk,q,{},False)
    lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql='SELECT AVG(release_speed) AS x FROM pitches'),w,{})
    assert not answer.assess(q,[],Verdict(findings={'o0':['t0']},temporal={'o0':'historical'}),r).refs
    assert 'current_utc_year' in r.task.requirements[0].temporal


def test_publisher_navigation_only_uses_followable_scoped_links(desk,monkeypatch):
    r=product.Limits().run();host=web.ARCHIVES['archives_media']
    async def get(h,path,params,*args,**kwargs):
        assert h==host
        if path=='/robots.txt':return b'User-agent: *\nDisallow: /private'
        assert path=='/' and params=={'s':'team'}
        return f'''<meta name="robots" content="noindex, follow"><article><h2>
        <a href="https://{host}/team-film/">never retain this caption</a>
        <a rel="nofollow" href="https://{host}/other/">not accessible</a>
        <a href="https://outside.example/other/">off origin</a></h2></article>'''.encode()
    monkeypatch.setattr(web,'get',get)
    asyncio.run(web.search_collection('team',r,'web',channel='archives_media'))
    assert list(r.documents)==['https://'+host+'/team-film/'] and not r.passages
    assert r.discoveries[0].leads=={0:'team film'}
