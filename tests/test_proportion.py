"""End-to-end role boundaries with synthetic pitch data, no model or source access."""
import asyncio
import json

import pytest

from ballagent import agent, answer, artifacts, knowledge_runtime, model, product, sql_tools, telemetry
from ballagent.execution import Execution
from ballagent.prompts import Prompts
from ballagent.runtime import Document, Passage, Stop
from ballagent.stores import ConversationStore
from test_native_deepseek import reply, wire
from test_research_desk import desk


def test_concept_uses_semantic_delegation_not_a_question_classifier(desk):
    q='Why might a pitcher prefer a slower pitch here?';r=product.Limits().run();calls=[]
    async def roles(role,prompt,d,s,run):
        calls.append(role)
        if role=='semantic_interpreter':return s(intent=q,outcome='Mechanism',depth='Brief explanation',requirements=[dict(quote=q,temporal='timeless')])
        assert d['reading_not_evidence']['outcome']=='Mechanism'
        if role=='orchestrator':return s(action='explain')
        assert role=='composer' and d['question']==q and not d['basis_lines']
        assert 'analysis_tables' not in d and 'catalog_not_evidence' not in d
        return s(answer='Changing speeds can disrupt timing. [1]')
    assert asyncio.run(agent.ask(q,root=desk,run=r,call=roles))=='Changing speeds can disrupt timing.'
    assert calls==['semantic_interpreter','orchestrator','composer'] and r.task.status=='explained'
    assert not r.task.assessments and not r.task.gaps and not r.memory and not r.tables
    assert not any(e['event']=='plan' for e in r.events)


@pytest.mark.parametrize('evidence,temporal',[('finding',None),('finding','current_state'),('measurement','historical'),('original','timeless')])
def test_inconsistent_explanation_must_not_supersede_a_concrete_requirement(desk,evidence,temporal):
    r=product.Limits().run();q='Explain the result.';calls=[]
    async def roles(role,prompt,d,s,run):
        calls.append(role)
        if role=='semantic_interpreter':return s(intent=q,outcome='Evidence and interpretation',depth='Explain the result',requirements=[dict(quote=q,evidence=evidence,temporal=temporal)])
        if role=='orchestrator':return s(action='explain')
        if role=='planner':return s(no_alternative=True)
        assert not run.explanation and not d['basis_lines'];return s(answer='Not established.')
    assert asyncio.run(agent.ask(q,root=desk,run=r,call=roles))=='Not established.'
    assert calls==['semantic_interpreter','orchestrator','planner','composer'] and r.task.status=='unanswered'


def test_direct_native_scalar_is_not_a_semantic_verdict(desk):
    r=product.Limits().run();calls=[];q='What was the average recorded pitch speed in the 2021 regular season?'
    async def roles(role,prompt,d,s,run):
        calls.append(role)
        if role=='semantic_interpreter':return s(intent=q,outcome='Mean speed',depth='One measurement')
        if role=='orchestrator':return s(direct_analysis=True)
        if role=='analytics':return s(tool='execute_sql',years=[2021],complete_on_success=True,
            sql="SELECT AVG(release_speed) AS mph, COUNT(release_speed) AS n FROM pitches WHERE game_type='R'")
        assert role=='composer' and d['native_not_semantically_reviewed']==['t0']
        assert d['analysis_tables'][0]['rows']==[[81.2,5]]
        return s(answer='81.2 mph over five measured pitches. [1]')
    out=asyncio.run(agent.ask(q,root=desk,run=r,call=roles))
    assert calls==['semantic_interpreter','orchestrator','analytics','composer'] and r.task.status=='measured'
    assert 'Native measurement' in out and not r.task.assessments and not r.assessment.refs
    store=ConversationStore();store.commit('here',q,r)
    assert store.artifact('here',r.id,'t0')['rows']==[[81.2,5]] and not store.artifact('there',r.id,'t0')
    assert not store.get('here')['conversation_context']['obligations']


def test_protected_dependency_survives_paraphrase_and_no_route(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','0')
    r=product.Limits().run();q='Which available players could the team sign?';calls=[]
    async def roles(role,prompt,d,s,run):
        calls.append(role)
        if role=='semantic_interpreter':return s(intent=q,outcome='Signing options',depth='Verify availability',
            requirements=[dict(quote='available players',temporal='current_state')])
        if role=='orchestrator':return s(action='plan',external_prerequisite='UNTRUSTED paraphrase',direct_analysis=True)
        assert role=='composer' and 'UNTRUSTED' not in str(d) and not d['basis_lines']
        assert 'available players' in d['limitations'][0]
        return s(answer='No current eligibility evidence is available.')
    assert 'eligibility' in asyncio.run(agent.ask(q,root=desk,run=r,call=roles))
    assert calls==['semantic_interpreter','orchestrator','composer'] and not r.tables and r.task.terminal=='dependency_unavailable'
    store=ConversationStore();store.commit('thread',q,r)
    async def resume(role,prompt,d,s,run):
        if role=='semantic_interpreter':
            assert d['conversation']['outstanding']=={'u0':'available players'}
            return s(intent=q,outcome='Signing options',depth='Verify availability',resume_unresolved=True)
        if role=='orchestrator':return s()
        assert role=='composer' and d['external_fact_required_before_analysis']=='available players'
        return s(answer='Still not established.')
    resumed=product.Limits().run()
    asyncio.run(agent.ask('Try again.',root=desk,run=resumed,call=resume,previous=store.get('thread')))
    assert resumed.task.terminal=='dependency_unavailable' and not resumed.tables


def test_unrelated_passage_does_not_unlock_dependent_analysis(desk,monkeypatch):
    r=product.Limits().run();q='For the eligible cohort, measure speed.';calls=[]
    async def acquire(plan,work,*args):
        assert plan.research_first and plan.research
        work.run.retain([Passage('Report','https://example.org/a',0,'A different club played yesterday.')])
    monkeypatch.setattr(agent.research,'acquire_batch',acquire)
    async def roles(role,prompt,d,s,run):
        calls.append(role)
        if role=='semantic_interpreter':return s(intent=q,outcome='Speed',depth='Check eligibility')
        if role=='orchestrator':
            if d['phase']=='initialize':return s(external_prerequisite='eligible cohort')
            assert 'eligible cohort' in d['limitations']['research']
            return s(action='finalize',reason='no_feasible_path')
        if role=='planner':return s(analysis=True)  # can't silently drop the outside prerequisite
        if role=='judge':return s(findings={'o0':[]})
        assert role=='composer' and not d['basis_lines'];return s(answer='Eligibility not established.')
    assert asyncio.run(agent.ask(q,root=desk,run=r,call=roles)).startswith('Eligibility')
    assert calls==['semantic_interpreter','orchestrator','planner','judge','orchestrator','composer'] and not r.tables


@pytest.mark.parametrize('anchor',[None,'eligible'])
def test_assessed_prerequisite_unlocks_only_its_authorized_inputs(desk,monkeypatch,anchor):
    r=product.Limits().run();q='For the eligible cohort, count 2021 pitches.';calls=[]
    url='https://www.nps.gov/people/announcement.htm';text='All pitchers from the 2021 season are eligible.'
    async def acquire(plan,work,*args):
        r.documents[url]=Document('Announcement',url,[text,'A separate story.'],fetched_from=url)
        r.retain([Passage('Announcement',url,i,b,fetched_from=url) for i,b in enumerate(r.documents[url].blocks)])
    monkeypatch.setattr(agent.research,'acquire_batch',acquire)
    async def roles(role,prompt,d,s,run):
        calls.append(role)
        if role=='semantic_interpreter':return s(intent=q,outcome='Cohort pitch count',depth='Check eligibility',
            requirements=[dict(quote='eligible cohort',temporal='current_state'),dict(quote='count 2021 pitches',evidence='measurement',temporal='historical')])
        if role=='orchestrator':return s(external_prerequisite=anchor) if d['phase']=='initialize' else s(action='finalize',reason='sufficient_evidence')
        if role=='planner':return s(research=True,analysis='count 2021 pitches',research_first=True)
        if role=='judge':
            assert len(d['requirements'])==2 and d['external_fact_required_before_analysis']=='eligible cohort'
            return s(findings={'o0':['p0'],'o1':['t0'] if run.tables else []})
        if role=='analytics':
            assert [x['text'] for x in d['source_passages']]==[text]
            return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
        assert role=='composer' and d['analysis_tables'][0]['rows']==[[7]];return s(answer='Seven.')
    assert asyncio.run(agent.ask(q,root=desk,run=r,call=roles)).startswith('Seven.')
    assert calls==['semantic_interpreter','orchestrator','planner','judge','analytics','judge','orchestrator','composer']
    assert r.task.status=='supported' and r.assessment.refs==['p0','t0']


def test_judge_length_then_malformed_direct_generation_still_composes(desk,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture');monkeypatch.setenv('BASEBALL_PRODUCT_THINKING_JUDGE','enabled')
    monkeypatch.setenv('BASEBALL_PRODUCT_RECOVERY_JUDGE','direct')
    r=product.Limits().run();sent=[]
    decisions=['{"intent":"Count 2021 pitches","outcome":"Count","depth":"One number"}','{"action":"plan"}','{"analysis":true}',
               json.dumps(dict(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)),
               '', '{"findings":{"o0":"t0"}}', 'Seven pitch rows. [1]']
    def server(req):
        body=json.loads(req.content);i=len(sent);sent.append(body)
        if i==6:
            data=json.loads(body['messages'][1]['content'])
            assert data['analysis_tables'][0]['rows']==[[7]] and data['native_not_semantically_reviewed']==['t0']
            assert 'private analysis' not in str(body) and not data['assessment']
        n=8192 if i==4 else 40
        return reply({'choices':[{'finish_reason':'length' if i==4 else 'stop','message':{
              'content':decisions[i],'reasoning_content':'private analysis'}}], 'usage':{'prompt_tokens':120,'completion_tokens':n,
              'completion_tokens_details':{'reasoning_tokens':n if i==4 else 0}}})
    wire(monkeypatch,server)
    out=asyncio.run(agent.ask('Count the 2021 pitch rows.',root=desk,run=r))
    assert out.startswith('**Provisional') and 'Seven pitch rows.' in out and 'independent scope and method review did not complete' in out
    assert len(sent)==7 and sent[4]['thinking']['type']=='enabled' and sent[5]['thinking']['type']=='disabled'
    assert not r.memory and not r.published and not r.task.assessments and not r.assessment.refs
    assert r.task.status=='partial' and r.task.terminal=='generation_exhausted'
    stats=telemetry.summary(r)
    assert stats['model_sends'][4]['issues']==['thinking_budget_exhausted']
    assert stats['model_sends'][5]['issues']==['list_type'] and stats['model_sends'][5]['recovery']
    assert stats['assessment_unavailable']==1 and stats['composed'] and 'private analysis' not in str(stats)
    assert product.status(r.limits,r.id)['turn']['unsettled']==0


def test_no_model_recovery_after_refusal(desk):
    r=product.Limits().run();calls=[]
    async def roles(role,prompt,d,s,run):
        calls.append(role)
        if role=='semantic_interpreter':return s(intent=d['question'],outcome='Row count',depth='One number')
        if role=='orchestrator':return s()
        if role=='planner':return s(analysis=True)
        if role=='analytics':return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
        assert role=='judge';run.event('model_refusal',role=role);raise Stop('model_refusal')
    asyncio.run(agent.ask('Count the rows.',root=desk,run=r,call=roles))
    assert 'composer' not in calls and not r.memory and not r.assessment


def test_reassessment_exhaustion_preserves_first_review_not_an_unreviewed_repair(desk):
    r=product.Limits().run();calls=[]
    async def roles(role,p,d,s,run):
        calls.append(role)
        if role=='semantic_interpreter':return s(intent=d['question'],outcome='All and measured counts',depth='Compare coverage')
        if role=='orchestrator':return s() if d['phase']=='initialize' else s(action='plan',reason='change_strategy')
        if role=='planner':
            if run.tables:
                assert d['assessment_not_evidence']['repair_suggestion']=='Count non-null speed'
                return s(analysis='Count non-null speed')
            return s(analysis=True)
        if role=='analytics':
            sql='SELECT COUNT(release_speed) AS measured FROM pitches' if run.tables else 'SELECT COUNT(*) AS total FROM pitches'
            return s(tool='execute_sql',years=[2021],sql=sql,complete_on_success=True)
        if role=='judge':
            if len(run.tables)==1:return s(findings={'o0':['t0']},partial=['o0'],repair='Count non-null speed')
            raise model.GenerationExhausted('model_schema_mismatch')
        assert role=='composer' and [v['ref'] for v in d['analysis_tables']]==['t0']
        assert 'native_not_semantically_reviewed' not in d
        return s(answer='I verified seven pitch rows. [1]')
    out=asyncio.run(agent.ask('Count all rows and those with measured speed.',run=r,root=desk,call=roles))
    assert 'seven' in out and len(r.tables)==2 and calls.count('judge')==3
    assert r.task.status=='partial' and set(r.memory['native_tables'])=={'t0'}


def test_projection_focus_deduplicates_methods_preserves_scope_and_inspection(desk):
    r=product.Limits().run();w=Execution(r,desk,'Compare groups.',{},False)
    rows=[[i,i/3,100-i,i*i] for i in range(215)]
    for i in range(11):
        r.tables[f't{i}']=dict(source='parquet',years=[2021],inputs=[],columns=['pitcher','mph','count','square'],
                              code='SELECT ...'*120,version={'subjects':[{'mlbam':99}]},rows=rows)
    r.tables['t11']=r.tables['t0']|dict(local_only=True,code='private method')
    r.analysis_focus=('t10',)
    before=artifacts.evidence_views(r.tables,128000)
    views=Prompts(r,w,{}).evidence(None,None)['analysis_tables']
    assert len(views)==12 and artifacts.size(views)<artifacts.size(before)//2
    assert sum('method' in t for t in views)==1 and views[0]['method_ref']=='t10'
    assert views[10]['full_table_summary']['mph']['first_max_row']==214
    assert all(v['years']==[2021] and v['version']['subjects'] for v in views[:-1])
    assert 'private method' not in str(views) and 'rows' not in views[-1]
    page=knowledge_runtime.inspection(r,'judge',{'t0':201})['requested_pages'][0]
    assert page['method']==r.tables['t0']['code'] and page['rows']==rows[201:]
    assert not knowledge_runtime.inspection(r,'composer',{'t0':201})['requested_pages']


def test_unreviewed_never_means_private_prior_or_previously_rejected_tables(desk):
    r=product.Limits().run();r.tables={'t0':dict(local_only=True,inputs=[],rows=[[1]]),
        't1':dict(inputs=[],version={'retained_from':'before'},rows=[[2]])}
    for k,t in r.tables.items():r.event('analysis_result',ref=k,local_only=t.get('local_only',False),rows=1)
    assert not answer.native_material(r,provisional=True)
    r.assessment=answer.Assessed(['Declined.'],[],[],[])
    assert not answer.native_material(r,provisional=True)


def test_exact_order_ties_and_nulls_use_native_rows():
    t=dict(columns=['name','mph'],rows=[['First',84],['Other',None],['Last',89],['Tied',89]])
    assert artifacts.comparisons({'t2':t})==[dict(ref='t2',column='mph',descending_row_groups=[[2,3],[0]])]
    stats=artifacts.profile(t['columns'],t['rows'])['mph']
    assert stats['max_ties']==2 and stats['first_max_row']==2 and stats['measured']==3
    assert not artifacts.comparisons({'t0':t|{'local_only':True}})


@pytest.mark.parametrize('engine',['parquet','postgres'])
def test_aggregate_arithmetic_obeys_measured_denominator(engine):
    def tree(sql):return sql_tools.compile_query(sql,engine,{'pitches'})[2]
    base="SELECT COUNT(*) AS n, SUM(launch_speed) AS mph_sum, SUM(CASE WHEN launch_speed>=95 THEN 1 ELSE 0 END) AS hard FROM pitches"
    unfiltered=tree(base)
    assert sql_tools.ratio_columns(unfiltered)==[(2,0)]  # not a mean when missing EV is possible
    assert 'fouls' in str(sql_tools.method_notes(unfiltered))
    valid=tree(base+" WHERE description='hit_into_play' AND launch_speed IS NOT NULL")
    assert not sql_tools.method_notes(valid)
    ratios=sql_tools.ratio_columns(valid);assert ratios==[(1,0),(2,0)]
    count_column=base.replace('COUNT(*)','COUNT(launch_speed)')
    assert sql_tools.ratio_columns(tree(count_column+' WHERE launch_speed IS NOT NULL'))==ratios
    assert sql_tools.ratio_columns(tree(count_column))==[(1,0)]
    assert not sql_tools.ratio_columns(tree(base.replace('COUNT(*)','COUNT(DISTINCT pitcher)')))
    assert 'fouls' in str(sql_tools.method_notes(tree(base+" WHERE description != 'called_strike'")))
    tab=dict(version={'ratio_columns':ratios},inputs=[],columns=['n','mph_sum','hard'],rows=[[5,490,4]],source=engine,years=[2021])
    assert artifacts.preview('t0',tab)['computed_ratios']=={'mph_sum / n':[98.0],'hard / n':[0.8]}
    checks=artifacts.comparisons({'t0':tab,'t1':tab|{'rows':[[10,960,6]]}})[0]
    assert checks['same_named_columns_only']['hard / n']['difference']==pytest.approx(-.2)
    assert checks['same_named_columns_only']['mph_sum / n']['difference']==-2
    assert 'identical eligible rows' in str(sql_tools.method_notes(tree('SELECT SUM(estimated_ba_using_speedangle) FROM pitches')))
    by_season="SELECT AVG(release_speed) AS mph, COUNT(*) AS n FROM pitches WHERE game_type='R'"
    assert not sql_tools.plain_aggregate(tree(by_season))
    assert sql_tools.plain_aggregate(tree(by_season.replace('COUNT(*)','COUNT(release_speed)')))
    a,b=artifacts.methods({'t0':tab|{'code':base},'t1':tab|{'code':base,'years':[2022]}},['t0','t1'],deduplicate=True)
    assert a['code']==base and 'code' not in b and b['method_ref']==a['ref'] and b['years']==[2022]
