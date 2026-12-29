"""Synthetic decision, enrichment and execution across the real desk contracts."""
import asyncio
import pytest
from pydantic import ValidationError

from ballagent import agent, continuity, enrichment, lab, product, product_composer, prompts, recovery, sql_tools, visual_delivery
from ballagent.domain import Annotation
from ballagent.stores import ConversationStore
from test_artifact_lifecycle_audit import admit, sql
from test_research_desk import desk
from test_workbench_lineage import workbench


def test_revisions_preserve_measurements_and_require_every_live_link(desk):
    w=workbench(desk)
    r=w.run
    sql(w,'SELECT COUNT(*) AS reviewed FROM pitches')
    first=dict(ref='t0',topic='sample_basis',description='Recorded decisions in the selected span')
    admit(r,'t0',annotations=[first])
    old=r.tables['t0']
    sql(w,'SELECT COUNT(release_speed) AS observed FROM pitches')
    corrected=dict(first,description='Only non-null speeds form the comparison sample',replace=True,evidence=['t1'])
    admit(r,'t0','t1',annotations=[corrected])
    updated=r.tables['t0']
    assert len(old['annotations'])==1
    assert updated['annotations'][1]['supersedes']==old['annotations'][0]['id']
    assert old['rows'] is updated['rows'] and old['digest']==updated['digest']
    ctx=product_composer.context(w.question,r,True)
    data=prompts.Prompts(r,w,{}).project('composer',ctx,product_composer.Article)
    note,=data['judge_interpretations_not_evidence']
    assert note['description']==corrected['description'] and note['evidence']==['t0','t1']
    store=ConversationStore()
    store.commit('one',w.question,r)
    later=workbench(desk)
    later.run.context.history=store.get('one')['research_archive']
    sql(later,'SELECT COUNT(pitcher) AS sample FROM pitches')
    assert continuity.retrieve(later.run,'h0','planner')=='t1'
    assert not enrichment.visible(later.run,'judge',{'analysis_tables':[dict(ref='t1')]})
    assert continuity.retrieve(later.run,'h1','planner')=='t2'
    packet={'analysis_tables':[dict(ref='t1'),dict(ref='t2')]}
    note,=enrichment.visible(later.run,'judge',packet)
    assert note['ref']=='t1' and note['evidence']==['t1','t2']
    admit(later.run,'t1','t2','t0',annotations=[dict(corrected,ref='t1',evidence=['t2'],description='Revised basis')])
    newest,=enrichment.visible(later.run,'judge',dict(analysis_tables=[*packet['analysis_tables'],dict(ref='t0')]))
    assert newest['description']=='Revised basis'
    assert not enrichment.visible(later.run,'judge',packet)
    later.run.context.local_source='logs'
    assert not enrichment.visible(later.run,'judge',packet)


def test_descriptions_cannot_admit_or_grant(desk):
    w=workbench(desk)
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    sql(w,'SELECT pitcher,release_speed FROM pitches')
    admit(w.run,'t0',annotations=[dict(ref='t0',topic='custom_lens',description='A related view',evidence=['t1'])])
    assert 'annotations' not in w.run.tables['t0'] and w.run.assessment.refs==['t0']
    for extra in [dict(topic='provenance'),dict(local_only=False),dict(description='<script>'),dict(inputs=[])]:
        with pytest.raises(ValidationError):
            Annotation(**(dict(ref='t0',topic='scope',description='Source span')|extra))


@pytest.mark.parametrize('allow',[True,False,'reassess'])
def test_decision_reconsidered_only_by_coordinator(desk,allow):
    r=product.Limits().run()
    question=('How many decisions were observed in 2021 and which population did the count use?'
              if allow=='reassess' else 'Compare the number of decisions with the number of recorded speeds in 2021.')
    async def role(name,prompt,data,schema,run):
        if name=='semantic_interpreter':
            return schema(intent=question,outcome='Comparison',depth='Brief',
                          requirements=[dict(quote=question,evidence='measurement')])
        if name=='orchestrator':
            if data['phase']=='initialize':return schema()
            if data['phase']=='material decision dependency':
                assert data['decision_dependency_not_evidence']['issue']==('method' if allow=='reassess' else 'measurement')
                if allow=='reassess':return schema(action='assess',reason='evidence_ready',focus='Inspect the method')
                if allow:return schema(action='plan',reason='dependent_work',focus='Measure available velocities')
                return schema(action='finalize',reason='no_feasible_path')
            return schema(action='finalize',reason='sufficient_evidence')
        if name=='planner':
            if run.reconsideration:
                assert data['coordination']['decision_dependency']['outcome']=='o0'
                return schema(analysis='Count recorded speeds for the same population')
            return schema(analysis='Count all pitch decisions')
        if name=='analytics':
            second=bool(run.reconsideration)
            if len(run.tables)>int(second):return schema(tool='finish',input_artifacts=list(run.tables))
            value='release_speed' if second else '*'
            return schema(tool='execute_sql',years=[2021],sql=f'SELECT COUNT({value}) AS n FROM pitches')
        if name=='judge':return schema(findings={'o0':list(run.tables)})
        assert name=='composer'
        if schema is product_composer.Proofread:return schema()
        if not run.reconsideration:return schema(review='o0 method' if allow=='reassess' else 'o0 measurement')
        if allow=='reassess':return schema(answer='The method counted all decisions and found seven [1].')
        return schema(answer='Six speeds were recorded [2].' if allow else 'Seven decisions [1]. The speed count is unresolved.')
    article=asyncio.run(agent.ask(question,root=desk,run=r,call=role))
    summary=visual_delivery.terminal(r)
    store=ConversationStore()
    store.commit('thread',question,r)
    ctx=store.get('thread')['conversation_context']
    assert sum(e['event']=='decision_need' for e in r.events)==1
    assert sum(e['event']=='sql_execution' for e in r.events)==1+int(allow is True)
    assert r.task.requirements[0].refs and r.task.requirements[0].status=='supported'
    if allow:
        assert not ctx['obligations'] and not recovery.pending(r)
        assert summary['status']=='supported'
        assert ('Six speeds' if allow is True else 'all decisions') in article
    else:
        assert ctx['obligations'][0]['anchor']==(0,len(question))
        assert summary['status']=='partial' and 'Seven decisions' in article


def test_unresolved_playable_decision_is_retained_independently(desk):
    w=workbench(desk)
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    admit(w.run,'t0')
    w.run.event('objective_terminal',status='supported',reason='sufficient_evidence',
                requirements=w.run.task.terminal_view(None))
    product_composer.partial_order(w.run,{'problem':'An assignment is missing'})
    store=ConversationStore()
    store.commit('turn',w.question,w.run)
    state=store.get('turn')['conversation_context']
    assert state['status']=='partial' and state['unresolved']==[w.question]
    assert store.artifact('turn',w.run.id,'t0')['rows']==[[7]]


def test_unrelated_fresh_measurement_cannot_clear_a_missing_dependency(desk):
    from ballagent import answer
    from ballagent.domain import ProductVerdict
    w=workbench(desk)
    r=w.run
    r.task.question='Count observed pitches. Count speeds.'
    r.task.requirements.clear()
    for quote in ('Count observed pitches.', 'Count speeds.'):
        r.task.add(quote,'coordinator','measurement')
    sql(w,'SELECT COUNT(*) AS observed FROM pitches')
    admit(r,'t0')
    issue=recovery.Reconsider(0,'scope')
    recovery.unresolved(r,issue)
    r.reconsideration=issue.snapshot(r)
    sql(w,'SELECT COUNT(release_speed) AS speeds FROM pitches')
    verdict=ProductVerdict(findings={'o0':['t0'],'o1':['t1']})
    answer.assess(r.task.question,[],verdict,r)
    recovery.reconsidered(r,verdict,False)
    r.event('composition')
    recovery.resolve_after_delivery(r)
    assert r.task.status=='supported' and recovery.pending(r)['issue']=='scope'


def test_python_output_boundary_is_an_execution_receipt(desk):
    w=workbench(desk)
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    for code in ("result={'v':str(t0['rows'])*110000}", "result={str(i):t0['rows'] for i in range(50)}"):
        action=lab.Action(tool='execute_python',code=code,input_artifacts=['t0'])
        with pytest.raises(sql_tools.ToolError,match='not registered'):
            lab.dispatch(action,w,{})
    receipts=[e for e in w.run.events if e['event']=='result_unregistered']
    assert len(receipts)==2 and all('rows' not in e and e['stage']=='capacity' for e in receipts)
    assert [e['remedy'] for e in receipts]==['python_size','columns']
    with pytest.raises(sql_tools.ToolError,match='not registered'):
        lab.dispatch(action.model_copy(update=dict(code="result=[t0['rows'],float('inf')]")),w,{})
    fault=[e for e in w.run.events if e['event']=='result_unregistered'][-1]
    assert fault['stage']=='normalization' and fault['remedy']=='python'
    assert list(w.run.tables)==['t0']
