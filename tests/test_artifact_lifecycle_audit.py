"""Regression cases from the original lifecycle characterization.
All measurements use invented inputs and the offline suite's temporary locations.
"""
import asyncio

import pytest

from ballagent import (agent, answer, artifacts, assignments, continuity, editorial,
                       foundation, foundation_fielding, knowledge_runtime, lab, presentation, product,
                       product_composer, prompts, sql_tools, visual_delivery)
from ballagent.domain import ProductVerdict
from ballagent.stores import ConversationStore
from test_fielding import linked
from test_foundation import desk as edition, observation, store_day
from test_research_desk import desk
from test_workbench_lineage import workbench


def sql(work, program, year=2021):
    action = lab.Action(tool='execute_sql', sql=program, source='parquet' if year else 'artifacts',
                        years=[year] if year else [])
    return lab.dispatch(action, work, work.run.entity_candidates)


def admit(run, *refs, **delta):
    return answer.assess(run.task.question, [], ProductVerdict(findings={'o0':list(refs)}, **delta), run)


def test_position_lineage_across_equivalent_methods(linked, tmp_path, monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING', 'research')
    root = tmp_path / 'extended'
    foundation_fielding.extend(linked, tmp_path, root)
    work = edition(root)
    run = work.run
    run.task.question = 'Count defensive outs by identified player and position in 2018.'
    run.task.add(run.task.question, 'coordinator', 'measurement')
    direct = """SELECT player_id AS who, position AS station, SUM(fielding_outs) AS workload
                FROM fielding WHERE player_id IS NOT NULL AND position IN ('2B','SS')
                GROUP BY 1,2"""
    methods = [
        (direct, 2018),
        (f"WITH d AS ({direct}), e AS (SELECT who,station,workload FROM d) SELECT * FROM e", 2018),
        ("SELECT who,station,workload FROM t0", None),
        ("SELECT who,station,SUM(workload) AS workload FROM t0 GROUP BY 1,2", None),
        ("SELECT a.who, a.station, a.workload FROM t0 a JOIN t1 b USING(who,station)", None)
    ]
    for program, year in methods:
        view = sql(work, program, year)
        tab = run.tables[view['ref']]
        assert sorted(view['rows']) == [[451, '2B', 30], [451, 'SS', 6]]
        assert not tab['local_only']
    assert admit(run, *run.tables).refs == ['t0', 't1', 't2', 't3', 't4']
    assert run.task.status == 'supported'
    assert assignments.admitted_groups(run) == {
        k:{'2B':[451], 'SS':[451]} for k in run.tables}
    for ref in ('t3', 't4'):
        assert not run.tables[ref]['version'].get('statistical')
        assert presentation.table(run, ref)[0] == run.tables[ref]
    print("fielding / same two rows, five admitted, five with recognized positions")


def test_alias_does_not_end_an_experience_constrained_order(desk):
    ids = list(range(880010,880019))
    rows = []
    for half, offset in [('Top', 100), ('Bot', 0)]:
        players = {f'fielder_{n}':ids[n-2]+offset for n in range(2,10)}
        for player in ids:
            rows.append(observation(len(rows)+1, inning_topbot=half, batter=player+100-offset,
                                    events='single', **players))
    store_day(desk, rows)
    root = desk / 'synthetic'
    foundation.build(desk/'raw',root,[2021])
    question = 'Review batter appearances and defensive observations in 2021 to propose a DH order.'
    for alias in ('lane','pos'):
        run = product.Limits().run()
        def groups(first,last,tag):
            return ' UNION ALL '.join(
                f"SELECT fielder_{i} AS player_id, '{assignments.FIELD[i-2]}' AS {tag}, "
                "COUNT(*) AS n FROM pitches WHERE inning_topbot='Bot' GROUP BY 1"
                for i in range(first,last))
        methods = ["SELECT batter, COUNT(*) AS n FROM pitches WHERE inning_topbot='Top' GROUP BY 1 ORDER BY 1",
                   groups(2,8,"lane"), groups(8,10,alias)]
        calls=[]
        async def role(name, prompt, data, schema, r):
            calls.append((name,schema.__name__))
            if name=='semantic_interpreter':
                return schema(intent=question,outcome='Propose a starting lineup',depth='Explain fit',
                              deliverables=['batting_order'],fielding='experience',batting_rule='dh',
                              requirements=[dict(quote=question,evidence='measurement')])
            if name=='orchestrator':
                return schema() if data['phase']=='initialize' else schema(action='finalize',reason='sufficient_evidence')
            if name=='planner':
                return schema(analysis='Measure hitters and observed defensive assignments')
            if name=='analytics':
                assert len(calls) <= 9
                if len(r.tables)==3:
                    return schema(tool='finish',input_artifacts=list(r.tables))
                return schema(tool='execute_sql',years=[2021],sql=methods[len(r.tables)])
            if name=='judge' or schema is editorial.OrderChoice:
                page = next(v for v in data['analysis_tables'] if v['ref']=='t2')
                assert sorted(page['rows']) == [[ids[6],'CF',9],[ids[7],'RF',9]]
            if name=='judge':
                return schema(findings={'o0':list(r.tables)})
            assert name=='composer'
            if schema is editorial.OrderChoice:
                groups_sent = data['presentation_options_not_evidence']['position_groups_to_check']
                assert groups_sent['t2'] == {'CF':[ids[6]],'RF':[ids[7]]}
                return schema(selector=dict(kind='lineup',mode='proposed',ref='t0',rows=list(range(9)),
                                            positions=[*assignments.FIELD,'DH']))
            return schema(answer='Positions reflect observed usage [2] [3].')
        article = asyncio.run(agent.ask(question, root=root, run=run, call=role))
        terminal = visual_delivery.terminal(run)
        admitted = assignments.admitted_groups(run)
        assert run.task.status == 'supported' and run.assessment.refs == ['t0','t1','t2']
        assert sorted(run.tables['t2']['rows']) == [[ids[6],'CF',9],[ids[7],'RF',9]]
        assert len(admitted['t1']) == 6
        store = ConversationStore()
        store.commit('synthetic',question,run)
        context = store.get('synthetic')['conversation_context']
        assert context['status'] == terminal['status'] and not context['obligations']
        assert store.artifact('synthetic',run.id,'t2')['rows'] == run.tables['t2']['rows']
        assert context['editorial_order']
        assert admitted['t2'] == {'CF':[ids[6]],'RF':[ids[7]]}
        assert terminal['status'] == 'supported' and '⑨' in article
        assert calls[-2:] == [('composer','OrderChoice'),('composer','Article')]
        run.context.local_source='logs'
        assert not assignments.admitted_groups(run)
        assert not assignments.research_context(run)['position_refs']
        print(alias, run.assessment.refs, run.task.status, terminal['reason'], calls[-2:])


def test_worker_result_boundary(desk):
    w = workbench(desk)
    query = 'SELECT '+','.join(f'COUNT(*) AS n{i}' for i in range(41))+' FROM pitches'
    with pytest.raises(sql_tools.ToolError, match='40 outputs'):
        sql(w,query)
    assert any(e['event']=='sql_execution' for e in w.run.events)
    receipt,=[e for e in w.run.events if e['event']=='result_unregistered']
    assert receipt['stage']=='normalization' and receipt['remedy']=='columns'
    with pytest.raises(sql_tools.ToolError,match='not registered'):
        sql(w,query)
    assert sum(e['event']=='sql_execution' for e in w.run.events)==1
    assert not w.run.tables
    # Empty and private tables, in contrast, are registered.
    empty = sql(w,"SELECT pitcher, COUNT(*) AS n FROM pitches WHERE game_type='D' GROUP BY 1")
    private = sql(w,"SELECT pitcher,release_speed FROM pitches WHERE game_type='R'")
    assert empty['rows'] == [] and 'rows' not in private
    assert w.run.tables['t1']['local_only'] and len(w.run.tables['t1']['rows']) == 6
    released = sql(w,"SELECT pitcher, AVG(release_speed) AS v, COUNT(release_speed) AS n "
                     "FROM t1 GROUP BY pitcher ORDER BY pitcher",None)
    assert released['rows'] == [[101,80.,3],[102,83.,2]]
    assert admit(w.run, 't0','t1','t2').refs == ['t2']
    assert w.run.task.status == 'partial'
    assert list(w.run.memory['native_tables']) == ['t2']
    projected=sql(w,'SELECT COUNT(*) AS n0, COUNT(*) AS n40 FROM pitches')
    assert projected['rows']==[[7,7]]
    assert projected['ref']=='t3' and 't3' not in w.run.assessment.refs
    print("execution receipt, repeated operation suppressed, revised projection unassessed")


def test_dependency_only_and_unselected_access(desk):
    w = workbench(desk)
    run = w.run
    raw = "SELECT pitcher, AVG(release_speed) AS v, COUNT(release_speed) AS n FROM pitches " \
          "WHERE game_type='R' GROUP BY 1 ORDER BY 1"
    sql(w, raw)
    program = '#'+('x'*5300)+"\nresult = {'gap': t0['rows'][1][1]-t0['rows'][0][1]}"
    page = lab.dispatch(lab.Action(tool='execute_python', code=program, input_artifacts=['t0']), w, {})
    assert page['rows'] == [[3.0]]
    sql(w, 'SELECT COUNT(*) AS observed FROM pitches')
    t0, t1, t2 = run.tables.values()
    assert t0['code']==raw and t0['executed']!=raw
    assert t1['code']==t1['executed']==program
    assert artifacts.review_views(run.tables,48000)[1]['method']==program
    assert artifacts.review_views(run.tables,5000)[1]['method_omitted']
    assert knowledge_runtime.inspect_task(run,'t1','judge')['method']==program
    assert admit(run,'t1').refs==['t1']
    ctx = product_composer.context(run.task.question,run,True)
    assert [v['ref'] for v in ctx['analysis_tables']] == ['t1']
    assert [v['code'] for v in ctx['methods']] == [program,raw]
    assert ctx['methods'][1]['dependency_only']
    assert knowledge_runtime.inspect_task(run,'t0','composer') is None
    assert knowledge_runtime.inspect_task(run,'t0','judge')['rows']==t0['rows']
    assert knowledge_runtime.inspect_task(run,'t2','composer') is None
    assert t2['rows']==[[7]] and set(run.memory['native_tables'])=={'t0','t1'}
    store = ConversationStore()
    store.commit('synthetic',run.task.question,run)
    assert store.artifact('synthetic',run.id,'t0') is None
    assert store.artifact('synthetic',run.id,'t1')['executed']==program
    other = workbench(desk)
    later = other.run
    later.context.history = store.get('synthetic')['research_archive']
    assert len(continuity.inventory(later)[0])==2
    catalog=continuity.project(later,'planner',{})['history_index']
    assert catalog['h1']['dependency_only'] and not catalog['h0'].get('dependency_only')
    assert continuity.authorized(later,{'history_index':catalog})
    assert knowledge_runtime.inspect_task(later,'h0','composer') is None
    sql(other,'SELECT COUNT(pitch_type) AS n FROM pitches')
    assert continuity.retrieve(later,'h0','planner')=='t2'
    restored = knowledge_runtime.inspect_task(later,'t2','judge')
    assert restored['inputs_in_original_code']=={'t0':'t1'}
    assert restored['method']==program and 'executed' not in restored
    assert later.tables['t1']['executed']==t0['executed']
    assert continuity.retrieve(later,'h1','planner')=='t1'
    restricted=workbench(desk).run
    restricted.context.history=later.context.history
    restricted.context.local_source='logs'
    assert not continuity.inventory(restricted)[0] and not continuity.retrieve(restricted,'h1','planner')
    assert not restricted.tables
    print("dependency-only method marked / separate historical parent handle / permissions rechecked")


def test_artifact_level_withdrawal_and_independent_evidence(desk):
    w = workbench(desk)
    # Correct speed and an intentionally mislabeled auxiliary count in one result.
    sql(w,"SELECT AVG(release_speed) AS speed, COUNT(*) AS measured "
          "FROM pitches WHERE game_type='R'")
    sql(w,'SELECT speed FROM t0',None)
    sql(w,"SELECT COUNT(release_speed) AS actual_n FROM pitches WHERE game_type='R'")
    assert w.run.tables['t0']['rows']==[[81.2,6]]
    assert w.run.tables['t1']['rows']==[[81.2]]
    assert w.run.tables['t2']['rows']==[[5]]
    admit(w.run,'t0','t1','t2')
    material = admit(w.run, notes=[dict(outcome='o0',ref='t0',status='incorrect',
                                       summary='One decision lacks a speed.')])
    assert material.refs==['t2'] and w.run.task.status=='partial'
    assert set(w.run.memory['native_tables'])=={'t2'}
    assert set(w.run.tables)=={'t0','t1','t2'}
    print("incorrect table / speed-only descendant excluded / independent count retained")


def test_closure_larger_than_retention_allowance(desk,monkeypatch):
    w = workbench(desk)
    run = w.run
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    # Five intentionally large derived tables. Each fits the per-result ceiling.
    for i in range(1,6):
        ref = f't{i-1}'
        code = f"result = [{{'n': {ref}['rows'][0][0], 'i':i, 'pad': 'x'*230}} for i in range(1800)]"
        action = lab.Action(tool='execute_python', code=code, input_artifacts=[ref])
        assert lab.dispatch(action, w, {})['total_rows'] == 1800
    material = admit(run,'t5','t0')
    assert material.refs==['t0','t5'] and run.task.status=='supported'
    page = knowledge_runtime.inspection(run, 'composer', {'t5': 1234})
    assert page['requested_pages'][0]['rows'][0][1] == 1234
    producer = prompts.Prompts(run, w, {})
    for capacity in (112000,8192):
        monkeypatch.setenv('BASEBALL_PRODUCT_CONTEXT_COMPOSER',str(capacity))
        ctx = product_composer.context(run.task.question,run,True)
        projected = producer.project('composer', ctx | page, product_composer.Article)
        assert projected['inspection_complete']
        visible,=projected['requested_pages']
        assert visible['offset']==1234 and visible['rows'][0][1]==1234
        assert visible['rows']==run.tables['t5']['rows'][1234:visible['next_offset']]
        assert dict(material.table_lines)['t5'] in projected['basis_lines']
        assert artifacts.size(projected)<=capacity
        if capacity==8192:
            assert visible['projection_limited'] and not visible['complete']
            assert any(e['event']=='inspection_reduced' for e in run.events)
    assert run.tables['t5']['rows'][1234][1] == 1234
    assert set(run.memory['native_tables'])==set(run.tables)
    assert presentation.table(run,'t5')[0]['rows']==run.tables['t5']['rows']
    store = ConversationStore()
    store.commit('synthetic',run.task.question,run)
    assert store.artifact('synthetic',run.id,'t5')['rows'][1234][1]==1234
    assert store.artifact('synthetic',run.id,'t0')['rows']==[[7]]
    assert store.artifact('synthetic',run.id,'t1') is None
    previous=store.get('synthetic')
    assert list(previous['native_tables'])==['t0']
    later=workbench(desk).run
    later.context.history=previous['research_archive']
    assert artifacts.size(later.context.history)<=4_000_000
    handle=continuity.inventory(later)[0][run.id+':t5'][0]
    assert continuity.retrieve(later,handle,'analytics')=='t5'
    assert later.tables['t5']['rows'][1234][1]==1234 and len(later.tables)==6
    assert not store.get('other')
    store.forget('synthetic')
    assert not store.artifact('synthetic',run.id,'t5') and not store.get('synthetic')
    print("row 1234 / preserved at both capacities / browser page and on-demand complete closure")
