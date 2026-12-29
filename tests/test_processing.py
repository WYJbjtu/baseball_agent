"""Synthetic common-profile checks. No API, real player data or live source grants."""
import asyncio
import pytest

from ballagent import agent, foundation_reader, foundation_names, knowledge_runtime as kr, lab, processing, product, semantic, sql_tools, web
from ballagent.runtime import Passage, Stop
from ballagent.stores import ConversationStore
from test_foundation import staged, desk
from test_source_handoff import with_log_slots, edition


@pytest.fixture
def limited(monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','common')


def test_log_projection_is_physical_and_released_only(with_log_slots,limited,monkeypatch):
    w=desk(with_log_slots)
    assert not foundation_names.enabled(w.run)
    assert not web.available(w.run) and not web.readers(w.run)
    assert foundation_reader.analytical_sources(w.run)=={'logs'}
    view=lab.schema_views(w)['parquet']
    assert not view['pitches'] and 'statcast_competition_years_not_census' not in view
    assert 'game_pk' not in view['relation_columns']['logs']
    def tool(kind,**kwargs):
        return lab.tool(lab.Action(tool=kind,source='parquet',years=[2021],**kwargs),w,{})
    columns=tool('inspect_schema',query='logs')['logs']
    assert 'gid' in columns and 'retro_id' in columns and not {'game_pk','player_id'}.intersection(columns)
    with pytest.raises(sql_tools.ToolError):
        tool('inspect_schema',query='pitches')
    for sql in ['SELECT COUNT(*) AS n FROM pitches','SELECT COUNT(*) AS n FROM appearances',
                'SELECT COUNT(game_pk) AS n FROM logs','SELECT COUNT(player_id) AS n FROM logs']:
        with pytest.raises(sql_tools.ToolError):
            tool('execute_sql',sql=sql)
    table=tool('execute_sql',sql='SELECT COUNT(*) AS n FROM logs')
    assert table['rows']==[[9]]
    history=processing.history_view(w.run,w.run.tables)
    processing.authorize(w.run,dict(analysis_tables=[table],archived_analyses_not_current=history))
    monkeypatch.setenv('BASEBALL_RETROSHEET','0')
    with pytest.raises(Stop):processing.authorize(w.run,dict(analysis_tables=[table]))
    assert not lab.reusable_tables(w.run,{'native_tables':w.run.tables})


def test_no_handoff_from_another_policy(with_log_slots,monkeypatch):
    w=desk(with_log_slots)
    lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],
        sql='SELECT COUNT(*) AS n FROM logs'),w,{})
    store=ConversationStore()
    store.commit('one','Previous conversation',w.run)
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','common')
    with pytest.raises(Stop):processing.authorize(w.run,{})
    assert not lab.reusable_tables(w.run,{'native_tables':w.run.tables})
    fresh=product.Limits().run()
    assert semantic.candidates('Earlier?',store.get('one'),fresh)==({'question':'Earlier?'},{},False)
    assert fresh.context.prior is None
    store.commit('two','Within policy',fresh)
    semantic.candidates('Again?',store.get('two'),fresh)
    assert fresh.context.prior['processing']=='common'
    processing.authorize(fresh,{'question':'Again?'})


def test_no_external_or_unbound_material(limited,edition):
    r=product.Limits().run()
    for data in [{'analysis_tables':[{'ref':'t1','rows':[[1]]}]},{'visual_refs':['t0']},
                 {'archived_analyses_not_current':[{}]},{'a':{'local_only':True,'rows':[[1]]}}]:
        with pytest.raises(Stop):processing.authorize(r,data)
    r.retain([kr.snapshot(edition.inspect('pitch:FS'))])
    processing.authorize(r,{})
    r.retain([Passage('Unavailable','https://example.org/',0,'Body')])
    with pytest.raises(Stop):processing.authorize(r,{})


def test_shared_analytics_to_composer(with_log_slots,limited):
    r=product.Limits().run()
    q='Count 2021 entries.'
    seen=[]
    async def role(name,prompt,data,s,run):
        processing.authorize(run,data)
        seen.append(name)
        if name=='semantic_interpreter':
            return s(intent='Count',outcome='Count',depth='Brief',requirements=[dict(quote=q,evidence='measurement')])
        if name=='orchestrator':
            return s() if data['phase']=='initialize' else s(action='finalize',reason='sufficient_evidence')
        if name=='planner':return s(analysis=True)
        if name=='analytics':
            assert set(data['logical_schema']['parquet']['relations'])=={'logs'}
            return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM logs',complete_on_success=True)
        if name=='judge':return s(findings={'o0':['t0']})
        assert name=='composer' and data['analysis_tables'][0]['rows']==[[9]]
        return s(answer='Nine recorded entries [1].')
    asyncio.run(agent.ask(q,root=with_log_slots,run=r,call=role))
    assert {'judge','composer'}<=set(seen) and r.task.status=='supported'


def test_no_discovery_under_common_grant(limited,monkeypatch):
    from ballagent import deepseek_web, source_http
    r=product.Limits().run()
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','1')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_NATIVE_SEARCH','1')
    assert not deepseek_web.native_available(r)
    assert not web.provider_allowed(r,'https://example.org/story')
    assert not kr.source_allowed(r,Passage('Unavailable','https://example.org/',0,'No origin'))
    assert not source_http.document_rights('en.wikipedia.org',r)['process']
    assert not asyncio.run(web.discovery('synthetic',r,'nps'))[0]
    with pytest.raises(Stop,match='source disabled'):
        asyncio.run(source_http.get('en.wikipedia.org','/',{},'discovery',r,[]))


def test_recovery_can_see_only_the_redacted_entry(with_log_slots,limited):
    from ballagent.artifacts import preview
    w=desk(with_log_slots)
    def query(sql):
        return lab.tool(lab.Action(tool='execute_sql',source='parquet',sql=sql,years=[2021]),w,{})
    assert query('SELECT gid FROM logs')['rows']
    # Simulate a separately restricted table in the permitted source inventory.
    w.run.tables['t0']['local_only']=True
    redacted=preview('t0',w.run.tables['t0'])
    public=query('SELECT COUNT(*) AS n FROM logs')
    processing.authorize(w.run,dict(analysis_tables=[redacted,public]))
    for bad in (redacted|{'rows':[[1]]}, public|{'rows':[[77]]}):
        with pytest.raises(Stop):processing.authorize(w.run,dict(analysis_tables=[bad]))
    with pytest.raises(Stop):
        processing.authorize(w.run,dict(passages=[dict(ref='p0',text='Unbound')]))


@pytest.mark.parametrize('pin',['deepseek-flash','gpt-6.2-sol','gpt-6.3-astra'])
def test_research_rechecks_projection_on_both_wires(pin,with_log_slots,monkeypatch):
    import json
    from ballagent import model, responses, role_settings
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL_ANALYTICS',pin)
    w=desk(with_log_slots)
    assert foundation_reader.analytical_sources(w.run)=={
        'pitches','logs','appearances','plate_appearances','games','player_seasons','team_seasons','fielding','savant_defense',
        'player_season_profiles','player_batting_seasons','player_pitching_seasons','player_fielding_seasons',
        'club_seasons','game_summaries','game_starting_lineups'}
    assert not {'fielding','savant_defense',*foundation_reader.MART} & lab.schema_views(w)['parquet']['relations'].keys()
    def query(sql):
        return lab.tool(lab.Action(tool='execute_sql',source='parquet',sql=sql,years=[2021]),w,{})
    detail=query('SELECT release_speed FROM pitches')
    measure=query('SELECT count(*) AS n FROM pitches')
    assert detail['rows']==w.run.tables['t0']['rows'] and measure['rows']==[[6]]
    data=dict(recent_tools=[dict(result=detail),dict(result=measure)],analysis_tables=[detail,measure])
    processing.authorize(w.run,data)
    config=role_settings.settings('analytics')
    content,images=model.user_content(w.run,'analytics',data,config.images)
    ai=config.provider=='openai'
    body=(responses.request(config,'Test',content,{'type':'text'},False) if ai else
          json.dumps(dict(messages=[dict(role='system',content='Test'),dict(role='user',content=content)])))
    def check(payload):
        processing.verify_wire(w.run,'analytics',payload,ai,'Test',content,images)
    check(body)
    for extra in [dict(tools=[]),dict(previous_response_id='external')]:
        with pytest.raises(Stop):check(json.dumps(json.loads(body)|extra))
    with pytest.raises(Stop):check(body.replace(b'Test',b'Other') if ai else body.replace('Test','Other'))
    w.run.tables['t0']['local_only']=True
    private=lab.preview('t0',w.run.tables['t0'])
    for field in ['rows','figure','method','structured_sample']:
        with pytest.raises(Stop):processing.authorize(w.run,dict(recent_tools=[dict(result=private|{field:['private']})]))
    w.run.tables['t0']['local_only']=False
    w.run.context.local_source='logs'
    with pytest.raises(Stop):processing.authorize(w.run,data)
    assert not lab.reusable_tables(w.run,dict(native_tables=w.run.tables))


def test_research_is_not_a_blanket_content_grant(monkeypatch):
    from ballagent import deepseek_web,source_http
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','1')
    run=product.Limits().run()
    assert not deepseek_web.search_use()
    assert not source_http.document_rights('example.com',run)['process']
    assert not web.provider_allowed(run,'https://example.com/news/story',source_http.DS_SUMMARY)
    assert source_http.document_rights('www.nps.gov',run)['process']
    monkeypatch.setenv('BASEBALL_PG_ENABLED','1')
    with pytest.raises(Stop):product.configure_sources()


def test_openai_research_loads_file_only_for_opted_in_standalone(monkeypatch):
    import os
    from ballagent import addresses, deepseek_web
    monkeypatch.setattr(addresses,'prepare',lambda _:None)
    base = dict(HOME=os.environ['HOME'], OPENAI_API_KEY='offline-placeholder',
                BASEBALL_PRODUCT_MODEL='gpt-6.3-astra', BASEBALL_PRODUCT_PROCESSING='research')
    opt = product.directory()/'deepseek-tools.json'
    opt.write_text('{"standalone_tools":true}')
    opt.chmod(0o600)
    path = product.directory()/'deepseek.key'

    def startup(**overrides):
        monkeypatch.setattr(os,'environ',base | overrides)
        product.credentials()
        product.configure_sources()
        return deepseek_web.enabled()

    assert not startup() and product.configured()
    path.write_text('offline-tool-fixture\n')
    path.chmod(0o644)
    for override in [dict(BASEBALL_WEB_ENABLED='0'),dict(BASEBALL_SEARCH_INDEX='mwmbl'),
                     dict(BASEBALL_DEEPSEEK_TOOLS='0'),dict(DEEPSEEK_API_KEY='')]:
        assert not startup(**override) and not os.getenv('DEEPSEEK_API_KEY')
    assert startup(DEEPSEEK_API_KEY='explicit-fixture') and os.getenv('DEEPSEEK_API_KEY')=='explicit-fixture'
    with pytest.raises(Stop,match='unsafe'):
        startup()
    assert 'DEEPSEEK_API_KEY' not in os.environ
    path.chmod(0o600)
    assert startup() and os.getenv('DEEPSEEK_API_KEY')=='offline-tool-fixture'


def test_scoped_inspection_is_rechecked_with_its_current_handle(with_log_slots,monkeypatch):
    from ballagent.artifacts import inspect_page
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    w=desk(with_log_slots)
    lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],
                        sql='SELECT game_pk,release_speed FROM pitches ORDER BY game_pk'),w,{})
    tab=w.run.tables['t0']
    page=inspect_page('t0',tab,columns=['release_speed'],where={'game_pk':1},offset=1)
    assert page['rows']
    for wrap in (lambda p:dict(requested_pages=[p]), lambda p:dict(recent_tools=[dict(result=[p])]),
                 lambda p:dict(artifacts=[p])):
        processing.authorize(w.run,wrap(page))
        with pytest.raises(Stop):processing.authorize(product.Limits().run(),wrap(page))
        for stale in (dict(rows=[[9876.54]]),dict(method='unrelated'),dict(ref='t1')):
            with pytest.raises(Stop):processing.authorize(w.run,wrap(page|stale))
