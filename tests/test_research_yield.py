"""Execution, assessment, composition and publication are distinct boundaries."""
import asyncio
import json

import pytest

from ballagent import (answer, artifacts, assessment, lab, planning, presentation,
                       product_composer, prompts, sql_tools, visual_delivery)
from ballagent.domain import Assignment, ProductVerdict
from ballagent.runtime import Passage
from test_presentation import native, request, views
from test_research_desk import desk
from test_workbench_lineage import workbench, sql


def assess(w, refs, **kwargs):
    return answer.assess(w.question, [], ProductVerdict(findings={'o0':refs}, **kwargs), w.run, w.run.passages)


def test_activity_is_not_progress_and_an_alias_is_not_a_new_measurement(desk):
    w=workbench(desk);r=w.run;before=r.progress_marker()
    def compute(column, name):
        return lab.dispatch(lab.Action(tool='execute_sql',years=[2021],
            sql=f'SELECT COUNT({column}) AS {name} FROM pitches'),w,{})
    first=compute('*','total');assert first['rows']==[[7]]
    assert compute('*','other')['ref']=='t0' and len(r.tables)==1
    assert compute('release_speed','other')['rows']==[[6]]
    assert before==r.progress_marker()
    note=dict(outcome='o0',ref='t0',status='incomplete',summary='Recorded rows, not measured velocity.')
    assess(w,['t0'],partial=['o0'],notes=[note]);partial=r.progress_marker()
    assert partial!=before and planning.deliverable_now(r)==dict(established={},qualified_or_incomplete={'o0':['t0']},still_open=['o0'])
    assess(w,[]);assert r.progress_marker()==partial
    r.retain([Passage('Unassessed','https://example.org/first',0,'Not reviewed.')]);assert r.progress_marker()==partial
    assess(w,['t1']);supported=r.progress_marker()
    assert supported!=partial and planning.deliverable_now(r)['established']=={'o0':('t1',)}
    assess(w,['t1'],partial=['o0']);assert supported==r.progress_marker()
    assert sum(e['event']=='sql_execution' for e in r.events)==2


def test_alias_cache_preserves_ordering_and_failures_do_not_discard_siblings(desk):
    w=workbench(desk)
    def job(query, **extra):
        return lab.dispatch(lab.Action(tool='execute_sql',sql=query,years=[2021],source='parquet',**extra),w,{})
    a='SELECT pitcher, COUNT(*) AS total FROM pitches GROUP BY 1 ORDER BY total'
    result=job(a,also_sql=dict(sql='BAD',source='parquet',years=[2021]))
    assert result['separate_results'][0]['ref']=='t0' and result['errors']
    assert job(a.replace('total','renamed'))['ref']=='t1'
    assert job(a+' DESC')['rows']!=result['separate_results'][0]['rows']
    assert Assignment(analysis={'objective':'Compare periods'}).analysis=='Compare periods'
    with pytest.raises(ValueError):Assignment(analysis={'objective':'Compare periods','filter':'remove'})


def test_defective_computation_cannot_return_as_a_renamed_sibling(desk):
    w=workbench(desk)
    def compute(name):
        return lab.dispatch(lab.Action(tool='execute_sql',years=[2021],
            sql=f'SELECT COUNT(*) AS {name} FROM pitches'),w,{})
    compute('measured')
    assess(w,[],notes=[dict(outcome='o0',ref='t0',status='incorrect',summary='Wrong denominator.')])
    for alias in ('measured','updated'):
        with pytest.raises(sql_tools.ToolError,match='defective'):compute(alias)
    assert not w.run.assessment.refs and list(w.run.tables)==['t0']


def test_delta_review_keeps_dependencies_and_final_context_keeps_earlier_findings(desk):
    w=workbench(desk);r=w.run
    sql(w,'SELECT COUNT(*) AS total FROM pitches');assess(w,['t0'])
    sql(w,'SELECT pitcher,COUNT(release_speed) AS measured FROM pitches GROUP BY 1')
    sql(w,'SELECT SUM(measured) AS n FROM t1','artifacts')
    assert list(assessment.review_tables(r))==['t1','t2']
    assert list(assessment.review_tables(r,revisit=True))==['t0','t1','t2']
    data=prompts.Prompts(r,w,{}).evidence(None,None)
    assert data['review_delta']['earlier_tables_inspect_by_ref']=={'t0':'direct'}
    assert {v['ref'] for v in data['analysis_tables']}=={'t1','t2'}
    assess(w,['t2']);assert set(r.assessment.refs)=={'t0','t2'}
    assert set(r.memory['native_tables'])=={'t0','t1','t2'}
    assert [t['rows'] for t in product_composer.context(w.question,r,True)['analysis_tables']]==[[[7]],[[6]]]


def test_finalization_pages_whole_bundles_before_giving_up(desk,monkeypatch):
    w=workbench(desk);r=w.run
    for i in range(10):sql(w,f'SELECT AVG(release_speed) AS v, COUNT(release_speed) AS n FROM pitches WHERE game_pk >= {i%4}')
    assess(w,list(r.tables));r.analysis_focus=('t7',)
    data=product_composer.context(w.question,r,True)
    data['numeric_checks']=['x'*50000]
    from types import SimpleNamespace
    monkeypatch.setattr(prompts,'settings',lambda role:SimpleNamespace(context_bytes=5200,images=0))
    fitted=prompts.Prompts(r,w,{}).project('composer',data,product_composer.Article)
    assert 'projection_limited' in fitted and fitted['question']==w.question
    assert 0<len(fitted['basis_lines'])<len(data['basis_lines'])
    assert fitted['analysis_tables'][0]['ref']=='t7'
    for v in fitted['analysis_tables']:
        assert v['citation'] in fitted['basis_lines'] and v['rows']==r.tables[v['ref']]['rows']
        assert v['native_bindings']['samples']=={'v':['n']}
    assert not r.finalizing_for_capacity


def test_mixed_review_paging_keeps_original_passage_indices_and_fresh_evidence(desk):
    w=workbench(desk);r=w.run
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    data={'question':w.question,'review_delta':{'new_passages':['p2']},
          'passages':[dict(ref=f'p{i}',text=str(i)*1400) for i in range(3)],
          'analysis_tables':[artifacts.preview('t0',r.tables['t0'])]}
    page=prompts.fit_evidence(r,'judge',data,3000)
    assert page['analysis_tables'][0]['rows']==[[7]]
    assert page['passages']==[dict(ref='p2',index=2,text='2'*1400)]
    assert artifacts.size(page)<=3000


def test_failed_page_request_still_writes_from_the_checked_measurement(desk):
    w=workbench(desk);r=w.run
    sql(w,'SELECT COUNT(*) AS n FROM pitches');sql(w,'SELECT release_speed FROM pitches');assess(w,['t0'])
    calls=[]
    async def compose(role,prompt,data,schema,run):
        calls.append(role)
        if len(calls)==1:return schema(inspect={'t1':0})
        assert data['inspection_complete'] and not data['requested_pages']
        assert [v['ref'] for v in data['analysis_tables']]==['t0']
        return schema(answer='Seven recorded rows [1].')
    text=asyncio.run(product_composer.compose(w.question,r,compose))
    assert text.startswith('Seven recorded rows') and calls==['composer','composer'] and 'release_speed' not in text


def test_native_checkpoint_is_disclosed_not_a_verdict_or_conversation_memory(desk):
    w=workbench(desk);r=w.run;checkpoints=[];r.terminal_snapshot=checkpoints.append
    sql(w,'SELECT COUNT(release_speed) AS n FROM pitches')
    assert answer.native_material(r,provisional=True)
    async def compose(role,prompt,data,schema,run):
        assert role=='composer' and len(checkpoints)==1 and checkpoints[0].startswith('Provisional calculation')
        return schema(answer='Six recorded speeds [1].')
    text=asyncio.run(product_composer.compose(w.question,r,compose))
    assert 'Six recorded speeds' in text and text.startswith('**Provisional')
    assert not r.task.assessments and not r.memory


def test_checked_projection_can_keep_scope_not_fabricate_or_swap_values(desk):
    w=workbench(desk);r=w.run
    sql(w,"SELECT pitch_type, AVG(release_speed) AS v,COUNT(release_speed) AS n FROM pitches WHERE game_type='R' GROUP BY 1")
    selected=sql(w,'SELECT pitch_type,v,n FROM t0 WHERE n>0 ORDER BY n DESC LIMIT 2','artifacts')
    assert selected['native_bindings']['projection_of']['rows']==3
    assert selected['native_bindings']['samples']=={'v':['n']}
    for stmt in ('SELECT n AS pitch_type,v,n FROM t0','SELECT pitch_type,v,7 AS n FROM t0','SELECT * FROM t0 AS s(pitch_type,n,v)',
                 'SELECT v,n FROM t0','SELECT pitch_type,v FROM t0'):
        bad=sql(w,stmt,'artifacts');assert 'v' not in bad.get('native_bindings',{}).get('statistical',{}).get('metrics',{})
    assess(w,['t1']);selector=dict(kind='chart',display='bars',ref='t1',metrics=['v'])
    assert selector in presentation.selectors(r)
    item,=views(r,selector);assert len(item['records'])==2 and item['spec']['total']==3
    assert 'WHERE n > 0' in item['spec']['clauses'] and 'LIMIT 2' in item['spec']['clauses']
    del r.memory['native_tables']['t0'];assert not views(r,selector)


def test_only_joined_verified_candidate_keys_can_be_used_without_new_lookup(desk):
    w=workbench(desk)
    sql(w,'SELECT pitcher, COUNT(*) AS n FROM pitches GROUP BY pitcher')
    stmt='SELECT p.pitcher, p.pitch_type, COUNT(*) AS n FROM pitches p JOIN t0 c ON p.pitcher=c.pitcher WHERE c.pitcher=101 GROUP BY 1,2'
    with pytest.raises(sql_tools.ToolError,match='unbound MLBAM'):sql(w,stmt.replace('101','999'))
    assert sum(row[-1] for row in sql(w,stmt)['rows'])==5
    sql(w,'SELECT 999 AS pitcher,COUNT(*) AS n FROM pitches')
    with pytest.raises(sql_tools.ToolError,match='unbound MLBAM'):sql(w,stmt.replace('t0','t2').replace('101','999'))


def test_multiseries_role_scope_and_nonconsecutive_steps():
    statement="""SELECT YEAR(game_date) AS y,pitch_type,AVG(release_speed) AS v,COUNT(release_speed) AS n
        FROM pitches WHERE game_type='R' GROUP BY 1,2"""
    t=native(statement,'y pitch_type v n',[[2023,'SL',80.,20],[2021,'SL',89.,12],[2022,'SL',88.,15],
        [2021,'CH',75.,20],[2023,'CH',91.,16]],(2021,2022,2023))
    r=request(t);q='Show both trends.'
    need=visual_delivery.VisualNeed(kind='trend',quote=q,members=[dict(role='pitcher',pitch_type=pt,game_type='R') for pt in ('SL','CH')])
    visual_delivery.record(r,q,[need]);selector=dict(kind='chart',ref='t0',display='lines',metrics=['v'])
    r.presentation=presentation.compile_views(r,json.dumps(selector),q)
    assert not visual_delivery.outstanding(r)
    r.task.visuals[0]['members'][0]['role']='batter';assert visual_delivery.outstanding(r)
    checks=artifacts.comparisons({'t0':t})[0]
    assert checks['largest_adjacent_annual_changes']==[dict(group={'pitch_type':'SL'},from_row=2,to_row=0,years=[2022,2023],later_minus_earlier=-8)]


def test_mix_allows_verified_companion_name_but_not_additional_splits():
    t=native("SELECT pitch_type,pitch_name,COUNT(*) AS n FROM pitches GROUP BY 1,2",'pitch_type pitch_name n',
             [['CH','Changeup',35],['FT','Two-seam',9],[None,None,1]])
    t['version']['subjects']=[dict(role='pitcher',mlbam=123,name='Example Player')]
    r=request(t);selector=dict(kind='mix',ref='t0',count='n')
    assert selector in presentation.selectors(r)
    assert sum(v['rows'] for v in views(r,selector)[0]['records']['t0']['breakdown'])==45
    t['rows'].append(['CH','Change',7]);assert not views(r,selector)
