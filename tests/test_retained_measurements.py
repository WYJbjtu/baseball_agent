"""Synthetic continuation, source revalidation and delivery through native local tools."""
import asyncio

import pytest

from ballagent import agent, answer, artifacts, lab, populations, product, semantic, sql_tools, visual_delivery
from ballagent.domain import ProductVerdict
from ballagent.stores import ConversationStore
from test_research_desk import desk
from test_workbench_lineage import workbench, sql


def measured(store,desk,where=''):
    w=workbench(desk)
    previous=store.get('one')
    if previous:lab.import_tables(w.run,previous)
    w.run.event('conversation_focus',reuse=bool(previous),changed=False,action='plan')
    result=sql(w,'SELECT COUNT(*) AS n FROM pitches '+where)
    answer.assess(w.question,[],ProductVerdict(findings={'o0':[result['ref']]}),w.run)
    store.commit('one',w.question,w.run)
    return w.run


def test_revised_population_keeps_baseline_for_later_analysis_review_and_article(desk):
    store=ConversationStore()
    base=measured(store,desk)
    revised=measured(store,desk,"WHERE game_type='R'")
    # The second turn delivered just its revision. No new citation to the old result.
    assert set(revised.memory['native_tables'])=={'t1'}
    assert store.artifact('one',revised.id,'t0') is None
    previous=store.get('one')
    assert previous['earlier_measurements'][0]['analytical_focus']['request']==base.id
    q='Subtract the second count from the first.'
    run=product.Limits().run()
    seen=[]
    async def role(name,prompt,data,schema,r):
        if name=='semantic_interpreter':
            counts=data['conversation']['available_prior_measurements']
            assert len(counts)==2 and counts[1]['older_measurement']==1 and 'rows' not in str(counts)
            return schema(intent=q,outcome='A difference',depth='Two prior results',
                          prior_measurement_quote='second count from the first')
        if name=='orchestrator':
            if data['phase']=='initialize':
                assert data['continuation']
                return schema(action='explain')  # Requires re-assessment, not an ungrounded explanation.
            return schema(action='finalize',reason='sufficient_evidence')
        if name=='planner':
            assert list(r.tables)==['t0','t1']
            return schema(analysis=True)
        seen.append(name)
        if name=='analytics':
            assert {t['ref']:t['rows'] for t in data['artifacts']}=={'t0':[[6]],'t1':[[7]]}
            assert {t['ref']:t['code'] for t in data['input_methods']}=={
                't0':revised.tables['t1']['code'],'t1':base.tables['t0']['code']}
            return schema(tool='execute_sql',source='artifacts',input_artifacts=['t1','t0'],
                sql='SELECT t1.n - t0.n AS remainder FROM t1 CROSS JOIN t0', complete_on_success=True)
        tables={t['ref']:t for t in data['analysis_tables']}
        assert set(tables)=={'t0','t1','t2'} and tables['t2']['rows']==[[1]]
        if name=='judge':return schema(findings={'o0':['t0','t1','t2']})
        assert name=='composer' and tables['t0']['prior_turn'] and tables['t1']['prior_turn']
        return schema(answer='The difference is 1 [3].')
    text=asyncio.run(agent.ask(q,root=desk,run=run,previous=previous,call=role))
    assert 'difference is 1' in text and seen==['analytics','judge','composer']
    assert [e['prior'] for e in run.events if e['event']=='reuse_table']==[revised.id+':t1',base.id+':t0']
    store.commit('one',q,run)
    # Re-admitted inputs are already in the latest native closure.
    assert 'earlier_measurements' not in store.get('one')


def test_restrictions_retractions_expiry_and_bound(desk):
    clock=[0]
    store=ConversationStore(lambda:clock[0])
    jobs=[measured(store,desk) for _ in range(4)]
    old=store.get('one')
    assert len(old['earlier_measurements'])==2
    w=workbench(desk)
    lab.import_tables(w.run,old)
    assert [v['version']['retained_from'] for v in w.run.tables.values()]==[r.id+':t'+str(i) for i,r in reversed(list(enumerate(jobs))) if i]
    assert len(w.run.tables)==3
    # A later, narrower grant must revalidate each snapshot.
    denied=product.Limits().run()
    denied.context.local_source='logs'
    assert not lab.import_tables(denied,old) and not denied.tables
    w.run.event('conversation_focus',reuse=True,changed=False,action='plan')
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0']},notes=[
        dict(outcome='o0',ref='t1',status='incorrect',summary='Incorrect eligibility')]),w.run)
    store.commit('one',w.question,w.run)
    new=product.Limits().run()
    lab.import_tables(new,store.get('one'))
    assert len(new.tables)==2 and all(t['version']['retained_from']!=jobs[2].id+':t2' for t in new.tables.values())
    clock[0]+=901
    assert store.get('one') is None


def test_old_dependencies_survive_renumbering_with_explicit_method_map(desk):
    store=ConversationStore()
    w=workbench(desk)
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    sql(w,'SELECT SUM(n) AS m FROM t0','artifacts')
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t1']}),w.run)
    store.commit('one',w.question,w.run)
    measured(store,desk,"WHERE game_type='R'")
    r=product.Limits().run()
    lab.import_tables(r,store.get('one'))
    assert list(r.tables)==['t0','t1','t2']
    assert r.tables['t2']['inputs']==['t1']
    assert artifacts.methods(r.tables,['t2'])[0]['inputs_in_original_code']=={'t0':'t1'}
    assert artifacts.preview('t2',r.tables['t2'])['inputs_in_original_code']=={'t0':'t1'}


@pytest.mark.parametrize('anchor,changed',[('invented reference',False),('previous count',True)])
def test_only_actual_continuation_can_select_measurements(anchor,changed):
    reading=semantic.Anchors(prior_measurement_quote=anchor,changed_subject=changed)
    assert not semantic.measurement_dependency(reading,'Use the previous count.',{'earlier_turn':{'analytical_focus':{'request':'old'}}})


def test_logs_grain_and_coverage_checks():
    def check(query):
        tree=sql_tools.compile_query(query,'parquet',{'logs'})[2]
        version={}
        populations.inspect(tree,{'rows':[]},version)
        return version
    v=check("SELECT 'full' AS sample,SUM(outs) AS n FROM logs WHERE is_home AND lineup_order=1")
    assert v['designated_side']=='home' and v['review_calculation']
    assert any('Batting order' in note for note in v['population_checks'])
    assert check('SELECT COUNT(*) FROM logs WHERE NOT is_home')['designated_side']=='away'
    assert 'designated_side' not in check('SELECT COUNT(*) FROM logs WHERE is_home OR is_starter')
    assert any('headcount' in note for note in check(
        'SELECT COUNT(DISTINCT retro_id),SUM(ab) FROM logs')['population_checks'])
    t=dict(columns=['sample','n'],rows=[['full',10]],version=v,source='parquet',inputs=[],years=[2021])
    assert 'designated home side' in artifacts.display('t0',t,2000)


def test_delivered_python_bar_plot_pays_one_unscoped_bar_debt(desk):
    if lab.sandbox.health()['state']!='verified isolated interpreter':pytest.skip('isolated interpreter unavailable')
    w=workbench(desk)
    sql(w,'SELECT pitcher, COUNT(*) AS n FROM pitches GROUP BY pitcher')
    r=w.run
    lab.tool(lab.Action(tool='execute_python',input_artifacts=['t0'],code="""
from matplotlib.figure import Figure
figure=Figure(figsize=(3,2))
ax=figure.subplots()
values=[row[1] for row in t0['rows']]
ax.barh(range(len(values)),values)
result={'total':sum(values)}
"""),w,{})
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t1']}),r)
    r.task.visuals=[dict(kind='bars',count=1,quote='Bars')]
    report=visual_delivery.report(r)
    assert report['delivered']=={'python':1} and not report['missing']
    assert report['matched_figures']=={artifacts.figure(r.memory['native_tables']['t1'])['sha256']:'bars'}
    r.task.visuals.append(dict(kind='python',count=1,quote='Python figure'))
    assert sum(visual_delivery.report(r)['missing'].values())==1
    r.task.visuals.pop()
    r.task.visuals[0]['members']=[dict(year=2021)]
    assert visual_delivery.report(r)['missing']=={'bars':1}
    assert visual_delivery.report(r)['unconfirmed_scope']=={'bars':1}
    r.task.visuals[0].pop('members')
    r.memory['native_tables']['t1']['version'].pop('raster_bars')
    assert visual_delivery.report(r)['missing']=={'bars':1}
    assert visual_delivery.report(r)['unconfirmed_plot']=={'bars':1}


def test_scatter_artist_confirms_only_one_unscoped_relationship(desk):
    if lab.sandbox.health()['state']!='verified isolated interpreter':pytest.skip('isolated interpreter unavailable')
    w=workbench(desk)
    sql(w,'SELECT pitcher, COUNT(*) AS n FROM pitches GROUP BY pitcher')
    r=w.run
    lab.tool(lab.Action(tool='execute_python',input_artifacts=['t0'],code="""
from matplotlib.figure import Figure
figure=Figure(figsize=(3,2))
x,y=zip(*t0['rows'])
figure.subplots().scatter(x,y)
result={'total':sum(y)}
"""),w,{})
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t1']}),r)
    need=dict(kind='relationship',count=1,quote='Scatter plot')
    r.task.visuals=[need]
    report=visual_delivery.report(r)
    digest=artifacts.figure(r.memory['native_tables']['t1'])['sha256']
    assert report['matched_figures']=={digest:'relationship'} and not report['missing']
    r.task.visuals=[dict(need,count=2)]
    assert visual_delivery.report(r)['absent']=={'relationship':1}
    r.task.visuals=[dict(need,members=[dict(year=2021)])]
    assert visual_delivery.report(r)['unconfirmed_scope']=={'relationship':1}
    r.task.visuals=[dict(need,kind='scatter')]
    assert visual_delivery.report(r)['missing']=={'scatter':1}
    r.task.visuals=[need]
    r.memory['analytical_focus']['tables'][0]['figure']['sha256']='changed'
    assert visual_delivery.report(r)['unconfirmed_plot']=={'relationship':1}


def test_scatter_requires_distinct_visible_numeric_points():
    from matplotlib.figure import Figure
    from ballagent.sandbox_worker import scatter_plot
    f=Figure()
    axis=f.subplots()
    points=axis.scatter([1,2],[2,1])
    axis.autoscale_view()
    assert scatter_plot(f)
    points.set_visible(False)
    assert not scatter_plot(f)
    points.set_visible(True)
    axis.set_xlim(0,1.5)
    assert not scatter_plot(f)
    axis.clear()
    axis.scatter(['A','B'],[2,1])
    assert not scatter_plot(f)
    axis.clear()
    axis.scatter([1,2],[2,1],alpha=0)
    assert not scatter_plot(f)
    axis.clear()
    axis.scatter([1,2],[2,1])
    axis.set_position([2,2,1,1])
    assert not scatter_plot(f)
