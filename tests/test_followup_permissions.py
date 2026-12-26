"""A previous table is usable only under this request's source grants."""
import asyncio

import pytest

from ballagent import agent, knowledge_runtime, lab, product, semantic, sql_tools
from test_research_desk import desk
from test_workbench_lineage import workbench, sql


def prior_table(*, source='parquet', flags=None, inputs=()):
    subject={'name':'Example Starter','mlbam':101,'role':'pitcher'}
    return dict(source=source,columns=['n'],rows=[[7]],years=[2021],code='SELECT COUNT(*) AS n FROM pitches',
                digest='synthetic',inputs=list(inputs),version={'subjects':[subject],**(flags or {})})


def prior(tables):
    return {'question':'The earlier count','observations':[],
            'analytical_focus':{'request':'old','tables':[
                {'ref':key,'rows':[['stale preview']],'version':{'subjects':[{'name':'Stale Label','mlbam':1234}]}}
                for key in tables]},'native_tables':tables}


@pytest.mark.parametrize('table',[
    prior_table(source='Retrosheet'),
    prior_table(flags={'retrosheet':True}),
    prior_table(flags={'packaged_retrosheet':True}),
    prior_table(flags={'register_identity':True}),
    prior_table() | {'local_only':True},
])
def test_denied_source_never_seeds_semantic_focus_or_dependent_tables(desk,table):
    memo=prior({'t0':table, 't1':prior_table(source='artifacts',inputs=['t0'])})
    run=product.Limits().run()
    q='Continue without Retrosheet. Use only Wikipedia.'
    knowledge_runtime.constrain_request(run,q)
    context,ids,_=semantic.candidates(q,memo,run)
    assert not ids and 'earlier_turn' not in context
    assert 'Example Starter' not in str(semantic.focus(run,context))
    assert not lab.import_tables(run,memo) and not run.tables
    # Never use a detached preview to infer permission or rebind its labels.
    memo.pop('native_tables')
    assert 'earlier_turn' not in semantic.candidates(q,memo,run)[0]


def test_live_artifact_handles_replace_past_previews_after_filtering(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','0')
    memo=prior({'t0':prior_table(flags={'register_identity':True}),'t4':prior_table()})
    run=product.Limits().run()
    initial,ids,_=semantic.candidates('Same sample.',memo,run)
    assert not ids  # waits for the continuation decision
    assert 'stale preview' not in str(initial) and 'Stale Label' not in str(initial)
    assert semantic.focus(run,initial)['retained_subject']==dict(name='Example Starter',player_id=101)
    analysis=lab.import_tables(run,memo)
    assert [v['ref'] for v in analysis['tables']]==['t0']
    assert analysis['tables'][0]['years']==[2021] and 'rows' not in str(analysis)
    assert run.tables['t0']['version']['retained_from']=='old:t4'


@pytest.mark.parametrize('lost',[True,False])
def test_recheck_before_analytics_when_continuation_narrows_scope(desk,monkeypatch,lost):
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','1')
    old=prior({'t4':prior_table(flags={'register_identity':True})})
    old['conversation_context']={'question':old['question']}
    r=product.Limits().run()
    seen=[]
    async def role(name,prompt,data,schema,run):
        seen.append(name)
        assert 'stale preview' not in str(data) and 'Stale Label' not in str(data)
        if name=='semantic_interpreter':
            assert data['retained_subject']['name']=='Example Starter'
            return schema(intent='Additional count',outcome='Measured count',depth='Count',
                          use_prior_subject=True,verify_prior_online=lost)
        if name=='orchestrator':
            return schema() if data['phase']=='initialize' else schema(action='finalize',reason='no_feasible_path')
        if name=='planner':
            return schema(analysis=True)
        if name=='analytics':
            if lost:
                assert run.context.verify_prior
                assert not run.tables and not data['prior_ids'] and 'analytical_focus' not in data['earlier']
                assert 'Example Starter' not in str(data)
            else:
                assert data['prior_ids']=={'example starter':101}
                assert data['earlier']['analytical_focus']['tables'][0]['ref']=='t0'
                assert run.tables['t0']['rows']==[[7]]
            return schema(tool='finish')
        if name=='web_research':return schema(action='finish')
        if name=='judge':return schema(findings={'o0':['t0']})
        assert name=='composer'
        return schema(answer='Further evidence is missing.')
    asyncio.run(agent.ask('Revisit this count.',root=desk,previous=old,run=r,call=role))
    assert 'analytics' in seen


def test_packaged_logs_and_descendants_use_independent_permission(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','1')
    monkeypatch.setenv('BASEBALL_RETROSHEET','1')
    monkeypatch.setenv('BASEBALL_FOUNDATION_LOGS','0')  # does not govern packaged inputs
    work=workbench(desk)
    work.run.tables['t0']=prior_table(source='Retrosheet')
    result=sql(work,'SELECT SUM(n) AS total FROM t0','artifacts')
    assert result['rows']==[[7]]
    derived=work.run.tables['t1']
    assert derived['version']['packaged_retrosheet']
    monkeypatch.setenv('BASEBALL_RETROSHEET','0')
    for key in ('t0','t1'):
        with pytest.raises(sql_tools.ToolError,match='permission'):
            lab.tool(lab.Action(tool='inspect_artifact',input_artifacts=[key]),work,{})
    assert not lab.import_tables(product.Limits().run(),prior({'t1':derived}))
