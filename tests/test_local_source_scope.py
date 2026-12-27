"""Closed source labels, execution grants and completed conversations."""
import asyncio
import pytest

from ballagent import agent, foundation_reader, knowledge_runtime as kr, lab, planning, product, retrosheet, sql_tools, web
from ballagent.domain import Plan
from ballagent.stores import ConversationStore
from test_source_handoff import with_log_slots, staged, edition


def scoped(q):
    r=product.Limits().run()
    kr.constrain_request(r,q)
    return r


@pytest.mark.parametrize('directive',[
    'Use only Retrosheet Daily Logs.', 'Consult the Daily Logs exclusively.',
    'Use our local Retrosheet Daily Logs as your only source.',
    "Limit your sources to Retrosheet’s daily logs.", 'Using only the local logs table, count games.',
    '只用本地逐日日志，计算场次。',
])
def test_local_logs_only(monkeypatch,directive):
    for key in ('WEB_ENABLED','RETROSHEET','FOUNDATION_LOGS'):
        monkeypatch.setenv('BASEBALL_'+key,'1')
    r=scoped(directive)
    assert r.context.local_source=='logs' and r.context.publisher_scope is None
    assert not r.context.publisher_only and not web.available(r) and not kr.planner_wiki_allowed(r)
    assert foundation_reader.analytical_sources(r)=={'logs'} and retrosheet.available(r)
    assert planning.normalize_handoff(Plan(analysis=True),r).analysis
    for key in ('WEB_ENABLED','RETROSHEET','FOUNDATION_LOGS'):
        with monkeypatch.context() as m:
            m.setenv('BASEBALL_'+key,'0')
            assert not foundation_reader.analytical_sources(r)


@pytest.mark.parametrize('label',[
    'our local glossary','shared knowledge','the local metric glossary','local knowledge base',
    'the local Wiki','local Baseball Wiki','the local metric collection'])
def test_knowledge_is_not_a_publisher(edition,label):
    r=scoped(f'According to {label}, what is a slider?')
    assert kr.planner_wiki_allowed(r) and not r.context.local_source
    r=scoped(f'Use only {label}.')
    assert kr.planner_wiki_allowed(r) and r.context.local_source=='knowledge'
    assert not web.available(r) and not foundation_reader.analytical_sources(r)
    assert not planning.normalize_handoff(Plan(analysis=True),r).analysis
    if 'metric' in label:assert r.context.required_collection=='metric'


@pytest.mark.parametrize('label',[
    'local glossary Weekly','Retrosheet Daily Logs online','Local Wiki News','daily-logs.example',
    'Daily Logs or the North Field Gazette','local archive Daily Summary','local knowledge.org','local archive and news.example'])
def test_unknown_or_publisher_titles_are_never_opened_as_local(label):
    r=scoped(f'Use only {label}.')
    assert r.context.publisher_only and not kr.planner_wiki_allowed(r)
    assert not foundation_reader.analytical_sources(r)


def test_selected_relation_and_descendants(with_log_slots):
    from test_foundation import desk
    w=desk(with_log_slots)
    def query(sql):
        return lab.tool(lab.Action(tool='execute_sql',years=[2021],source='parquet',sql=sql),w,{})
    query('SELECT COUNT(*) AS n FROM pitches')
    query('SELECT COUNT(*) AS n FROM logs')
    query('SELECT COUNT(*) AS n FROM logs JOIN pitches USING(game_pk)')
    kr.constrain_request(w.run,'Use only the Daily Logs.')
    assert set(lab.reusable_tables(w.run,dict(native_tables=w.run.tables)))=={'t1'}
    with pytest.raises(sql_tools.ToolError,match='source scope'):
        query('SELECT COUNT(*) AS n FROM pitches')
    with pytest.raises(sql_tools.ToolError,match='permission'):
        lab.tool(lab.Action(tool='inspect_artifact',input_artifacts=['t2']),w,{})
    assert query('SELECT COUNT(*) AS n FROM logs')['rows']==[[9]]


def test_exclusive_logs_dispatch_and_completed_followup(with_log_slots):
    q='Using only Retrosheet Daily Logs, count 2021 entries.'
    store=ConversationStore()
    async def role(name,prompt,data,s,r):
        if name=='semantic_interpreter':
            return s(intent='Count',outcome='Count',depth='Brief',use_prior_subject=r.task.question!=q,
                     requirements=[dict(quote='count 2021 entries',evidence='measurement')])
        if name=='orchestrator':
            if data['phase']=='initialize':return s()
            return s(action='finalize',reason='sufficient_evidence')
        if name=='planner':
            assert data['source_constraints']['eligible_relations']==['logs']
            return s(research=True,strategy='structured')
        if name=='analytics':
            return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM logs',complete_on_success=True)
        if name=='judge':return s(findings={'o0':['t0']})
        assert name=='composer' and data['analysis_tables'][0]['rows']==[[9]]
        return s(answer='Nine recorded entries [1].')
    for text in (q,'Again, count 2021 entries.'):
        r=product.Limits().run()
        asyncio.run(agent.ask(text,root=with_log_slots,previous=store.get('thread'),run=r,call=role))
        assert r.task.status=='supported' and r.context.local_source=='logs' and not r.passages
        store.commit('thread',text,r)
        assert store.get('thread')['conversation_context']['source_scope']['local_source']=='logs'


def test_attribution_and_scope_conflict(monkeypatch):
    for key in ('WEB_ENABLED','RETROSHEET','FOUNDATION_LOGS'):
        monkeypatch.setenv('BASEBALL_'+key,'1')
    r=scoped('According to Retrosheet Daily Logs, who appeared?')
    assert r.context.named_logs and foundation_reader.logs_allowed(r)
    assert not r.context.local_source
    r=scoped('Use only the local metric collection. Use only park records.')
    assert r.context.local_source=='conflict' and not kr.planner_wiki_allowed(r)
    assert not web.available(r) and not foundation_reader.analytical_sources(r)
