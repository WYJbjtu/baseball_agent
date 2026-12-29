"""Checked role and season dimensions survive without display or metric bindings."""
import pytest

from ballagent import assignments, foundation_fielding, lab, sql_tools
from test_fielding import linked
from test_foundation import desk
from test_artifact_lifecycle_audit import sql


@pytest.fixture
def work(linked, tmp_path, monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    root=tmp_path/'extended'
    foundation_fielding.extend(linked,tmp_path,root)
    return desk(root)


def positions(w, **kwargs):
    return lab.dispatch(lab.Action(tool='lookup_positions',years=[2018],**kwargs),w,w.run.entity_candidates)


def test_lookup_from_repeated_cohort_and_workload_shares(work, monkeypatch):
    # Same player both positions. Repeating the source membership must not double exposure.
    sql(work,'SELECT player_id AS who, position, COUNT(*) AS n FROM fielding WHERE player_id IS NOT NULL GROUP BY 1,2',2018)
    response=positions(work,input_artifacts=['t0'],player_ids=[451])
    table=work.run.tables[response['ref']]
    assert response['rows']==[
        [451,'batha004',2018,'R','ATH','2B',2,2,0,30,pytest.approx(30/36)],
        [451,'batha004',2018,'R','ATH','SS',2,0,2,6,pytest.approx(6/36)]]
    assert table['inputs']==['t0'] and table['version']['retrosheet']
    assert 'COUNT_IF' in table['code'] and 't0' in table['executed']
    assert assignments.position_groups(table,year=2018)=={'2B':[451],'SS':[451]}
    assert not assignments.position_groups(table,year=2019)
    assert positions(work,input_artifacts=['t0'],player_ids=[451])['ref']==response['ref']
    assert len(work.run.tables)==2
    separate=positions(work,query='logs',input_artifacts=['t0'])
    assert separate['rows']==[] and 'dh_games' in separate['columns']
    assert not assignments.position_groups(work.run.tables[separate['ref']])
    with pytest.raises(sql_tools.ToolError, match='outside supplied cohort'):
        positions(work,input_artifacts=['t0'],player_ids=[999])
    monkeypatch.setenv('BASEBALL_RETROSHEET','0')
    with pytest.raises(sql_tools.ToolError,match='permission'):
        positions(work,input_artifacts=['t0'])


def test_literal_id_guard_follows_observed_cohort_keys_after_join(work):
    sql(work,'SELECT player_id AS who, position, COUNT(*) AS n FROM fielding WHERE player_id IS NOT NULL GROUP BY 1,2',2018)
    for alias in ('player_id','who','athlete'):
        joined=sql(work,f'SELECT a.who AS {alias}, a.n FROM t0 a JOIN t0 b USING(who,position)',None)
        assert len(positions(work,input_artifacts=[joined['ref']],player_ids=[451])['rows'])==2


def test_lookup_rejects_unknown_ids_and_unverified_sources(work,monkeypatch):
    with pytest.raises(sql_tools.ToolError, match='unbound MLBAM'):
        positions(work,player_ids=[451])
    work.run.entity_candidates.update(verified=[{'name':'Test','mlbam':451}])
    assert len(positions(work,player_ids=[451])['rows'])==2
    sql(work,"SELECT 451 AS player_id, COUNT(*) AS n FROM fielding",2018)
    sql(work,"SELECT player_id,fielding_outs FROM fielding",2018)
    with pytest.raises(sql_tools.ToolError,match='authorized MLBAM'):
        positions(work,input_artifacts=['t1'])  # a literal labelled as an ID
    # An observed ID on a detailed fielding row is a valid cohort key.
    assert len(positions(work,input_artifacts=['t2'],player_ids=[451])['rows'])==2
    work.run.tables['t2']['local_only']=True
    with pytest.raises(sql_tools.ToolError,match='authorized MLBAM'):
        positions(work,input_artifacts=['t2'])
    work.run.context.local_source='logs'
    with pytest.raises(sql_tools.ToolError,match='permission'):
        positions(work,player_ids=[451])
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','common')
    with pytest.raises(sql_tools.ToolError,match='permission'):
        positions(work,query='logs',player_ids=[451])


def test_key_lineage_distinguishes_actual_pairs_from_mixed_sides(work):
    sql(work,"SELECT player_id AS id, position AS pos, SUM(fielding_outs) AS outs FROM fielding WHERE player_id IS NOT NULL GROUP BY 1,2",2018)
    sql(work,"SELECT a.id, b.pos, a.outs FROM t0 a JOIN t0 b ON a.pos=b.pos",None)
    sql(work,"SELECT id, 'SS' AS pos, outs FROM t0 WHERE pos='SS'",None)
    sql(work,"SELECT id+0 AS id, pos, outs FROM t0",None)
    sql(work,"WITH chosen AS (SELECT a.id AS x, a.pos AS y, a.outs AS z FROM t0 a JOIN t0 b ON a.id=b.id) SELECT x,y,SUM(z) AS inflated FROM chosen GROUP BY 1,2",None)
    for ref in ('t1','t2','t3'):
        assert not assignments.position_groups(work.run.tables[ref])
    # The inflated sum is not an unchanged measurement. Only the native
    # pairing travelled through both stages, independent of that mistake.
    t4=work.run.tables['t4']
    def pairs(t):
        return {(pid,pos) for pos,ids in assignments.position_groups(t).items() for pid in ids}
    assert pairs(t4)==pairs(work.run.tables['t0'])
    assert not t4['version'].get('statistical')
    assert not assignments.admitted_groups(work.run)


def test_proposal_without_metric_binding_retains_batter_row_references(tmp_path):
    from ballagent import editorial, foundation, presentation
    from ballagent.domain import Understanding
    from test_foundation import observation, store_day
    from test_artifact_lifecycle_audit import admit

    store_day(tmp_path,[observation(i,batter=10000+i) for i in range(1,10)])
    root=tmp_path/'edition'
    foundation.build(tmp_path/'raw',root,[2021])
    w=desk(root)
    r=w.run
    r.task.question='Inspect the observed batter cohort and order the hitters.'
    r.task.add(r.task.question,'coordinator','measurement')
    r.task.understanding=Understanding(intent='Review hitters',outcome='Sequence',depth='Brief',
                                      deliverables=['batting_order'])
    sql(w,'SELECT batter AS who, COUNT(*) AS exposure FROM pitches GROUP BY 1')
    sql(w,'SELECT a.who AS participant, a.exposure AS n FROM t0 a JOIN t0 b USING(who) ORDER BY 1',None)
    assert admit(r,'t1').refs==['t1']
    assert 'statistical' not in r.tables['t1']['version']
    selector=dict(kind='lineup',mode='proposed',ref='t1',rows=list(range(9)))
    item=editorial.bind_order(r,selector)
    assert list(item['records'])==[f'player:{i}' for i in range(10001,10010)]
    for i,row in enumerate(item['records'].values()):
        assert row['measurement']['sourceRow']==f't1:{i}' and not row['measurement']['metrics']
    for bad in (dict(year=2021),dict(team='BOS'),dict(vs='L'),dict(metrics=['n'])):
        with pytest.raises(presentation.Rejected):
            editorial.bind_order(r,selector|bad)
    admit(r,'t0','t1')
    r.context.local_source='logs'
    for ref in ('t0','t1'):
        with pytest.raises(presentation.Rejected):
            editorial.bind_order(r,selector|dict(ref=ref))
    r.context.local_source=None
    r.memory['native_tables']['t0']['digest']='wrong'
    with pytest.raises(KeyError):
        editorial.bind_order(r,selector)


def test_late_recovery_uses_batting_cohort_and_linked_fielding_once(tmp_path,request,monkeypatch):
    """An initially supported analysis omits defense. Reconsider only that gap."""
    import asyncio
    import test_fielding
    from ballagent import agent, editorial, product, recovery, visual_delivery

    original=test_fielding.records
    def complete_crosswalk():
        data,pitches,pairs=original()
        pairs.extend((f'batha{i:03}',447+i) for i in range(1,10) if i!=4)
        return data,pitches,pairs
    monkeypatch.setattr(test_fielding,'records',complete_crosswalk)
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    base=request.getfixturevalue('linked')
    root=tmp_path/'extended'
    foundation_fielding.extend(base,tmp_path,root)
    r=product.Limits().run()
    q='Review 2018 batting opportunities and observed positions for a proposed DH lineup.'
    async def role(name,prompt,data,schema,run):
        if name=='semantic_interpreter':
            return schema(intent=q,outcome='Propose a starting lineup',depth='Explain fit',
                          deliverables=['batting_order'],fielding='experience',batting_rule='dh',
                          requirements=[dict(quote=q,evidence='measurement')])
        if name=='orchestrator':
            if data['phase']=='initialize':return schema()
            if data['phase']=='material decision dependency':
                assert data['decision_dependency_not_evidence']['issue']=='experience'
                return schema(action='plan',reason='dependent_work',focus='Check observed positions')
            return schema(action='finalize',reason='sufficient_evidence')
        if name=='planner':
            if not run.reconsideration:return schema(analysis='Measure batting opportunities')
            assert data['coordination']['decision_dependency']['issue']=='experience'
            return schema(analysis='Look up defensive usage for this exact batting cohort')
        if name=='analytics':
            if not run.tables:
                return schema(tool='execute_sql',years=[2018],source='parquet',complete_on_success=True,
                    sql="SELECT player_id, SUM(pa) AS trips FROM logs WHERE player_id IS NOT NULL AND pa>0 GROUP BY 1 ORDER BY 1")
            assert run.reconsideration
            if len(run.tables)==1:
                return schema(tool='lookup_positions',years=[2018],input_artifacts=['t0'],complete_on_success=True)
            return schema(tool='finish',input_artifacts=list(run.tables))
        if name=='judge':
            return schema(findings={'o0':list(run.tables)})
        assert name=='composer' and run.reconsideration
        if schema is editorial.OrderChoice:
            groups=data['presentation_options_not_evidence']['position_groups_to_check']['t1']
            assert set(groups)==set(assignments.FIELD)
            return schema(selector=dict(kind='lineup',mode='proposed',ref='t0',rows=list(range(9)),
                                        positions=['DH',*assignments.FIELD]))
        return schema(answer='The order uses recorded appearances [1] and verified assignments [2].')
    article=asyncio.run(agent.ask(q,root=root,run=r,call=role))
    assert '⑨' in article and 'RF' in article and not recovery.pending(r)
    assert visual_delivery.terminal(r)['status']=='supported'
    assert len(r.task.assessments)==2 and r.tables['t1']['inputs']==['t0']
    assert sum(e['event']=='sql_execution' for e in r.events)==2
    assert sum(e['event']=='decision_need' for e in r.events)==1


def test_explicit_lineup_season_cannot_reuse_other_year_of_experience():
    from test_assignments import groups, revise
    from test_decisions import PICKS, POSITIONS, selection
    from ballagent import editorial
    r=selection()
    revise(r,fielding='experience',batting_rule='dh')
    positions=groups([[870000+i,p] for i,p in zip(PICKS,POSITIONS) if p!='DH'])
    r.tables['t1']=positions
    r.assessment.table_lines+=(('t1',2),)
    r.assessment.basis_lines+=(1,)
    r.assessment.refs.append('t1')
    r.memory['analytical_focus']['tables'].append(dict(ref='t1',citation=2))
    selector=dict(kind='lineup',mode='proposed',ref='t0',year=2024,rows=PICKS,positions=POSITIONS)
    assert editorial.bind_order(r,selector)['spec']['year']==2024
    positions['years']=[2023]
    with pytest.raises(assignments.IncompleteOrder,match='No matched experience'):
        editorial.bind_order(r,selector)


def test_unverified_associations_stay_unbound(work):
    sql(work,'SELECT player_id AS id, position AS pos, SUM(fielding_outs) AS outs FROM fielding WHERE player_id IS NOT NULL GROUP BY 1,2',2018)
    for query in (
        "SELECT id, (SELECT MAX(pos) FROM t0) AS pos FROM t0",
        "SELECT (SELECT MAX(id) FROM t0) AS id, pos FROM t0",
        "SELECT m.id, m.pos FROM t0 AS m(outs,pos,id)",
        "WITH m AS (SELECT id, 'SS' AS pos FROM t0) SELECT id,pos FROM m",
        "SELECT id, pos FROM (SELECT id, 'SS' AS pos FROM t0) m",
        "WITH m AS (SELECT a.id, b.pos FROM t0 a JOIN t0 b ON a.id=b.id) SELECT id,pos FROM m",
    ):
        page=sql(work,query,None)
        assert not assignments.position_groups(work.run.tables[page['ref']])
    with pytest.raises(sql_tools.ToolError,match='same column'):
        sql(work,'WITH q AS (SELECT id, pos, 451 AS ID FROM t0) SELECT id,pos FROM q',None)
