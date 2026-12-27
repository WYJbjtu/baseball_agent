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
    query('SELECT gid FROM logs')
    assert w.run.tables['t0']['local_only']
    redacted=preview('t0',w.run.tables['t0'])
    public=query('SELECT COUNT(*) AS n FROM logs')
    processing.authorize(w.run,dict(analysis_tables=[redacted,public]))
    for bad in (redacted|{'rows':[[1]]}, public|{'rows':[[77]]}):
        with pytest.raises(Stop):processing.authorize(w.run,dict(analysis_tables=[bad]))
    with pytest.raises(Stop):
        processing.authorize(w.run,dict(passages=[dict(ref='p0',text='Unbound')]))
