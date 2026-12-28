"""Independent native contributions, revocation and subsequent recovery."""
import pytest

from ballagent import answer, assessment, continuity, knowledge_runtime, product_composer, semantic
from ballagent.domain import ProductVerdict
from ballagent.stores import ConversationStore
from test_research_desk import desk
from test_workbench_lineage import sql, workbench


def review(w, refs=(), **kwargs):
    verdict=ProductVerdict(findings={'o0':list(refs)},**kwargs)
    return answer.assess(w.question,[],verdict,w.run)


def report(**override):
    return dict(dict(outcome='o0',ref='t0',status='incorrect',summary='Count includes unmeasured pitches.',
                     defect='interpretation',columns=['measured']),**override)


def mixed(w):
    sql(w,"SELECT AVG(release_speed) AS speed, COUNT(*) AS measured FROM pitches WHERE game_type='R'")
    sql(w,'SELECT speed AS velocity FROM t0','artifacts')
    sql(w,'SELECT measured FROM t0','artifacts')
    sql(w,'SELECT speed FROM t0 WHERE measured > 1','artifacts')
    sql(w,'SELECT measured + 1 AS derived FROM t0','artifacts')
    sql(w,'SELECT derived FROM t4','artifacts')
    sql(w,'SELECT velocity FROM t1','artifacts')
    assert w.run.tables['t0']['rows']==[[81.2,6]]
    assert w.run.tables['t1']['rows']==w.run.tables['t3']['rows']==[[81.2]]


def test_partial_defect_preserves_only_verified_independent_projections(desk):
    w=workbench(desk)
    mixed(w)
    review(w,w.run.tables)
    original=w.run.tables['t0']
    assert review(w,notes=[report()]).refs==['t1','t6']
    assert w.run.task.status=='partial'
    assert assessment.defective_refs(w.run)=={'t0','t2','t3','t4','t5'}
    assert w.run.tables['t0']['rows'] is original['rows']
    assert 'withdrawn_outputs' not in original['version']
    assert w.run.task.inspect_assessment('t0')['notes'][0]['columns']==['measured']
    latest=w.run.task.inspect_assessment('t3')
    assert latest['id']=='a1' and latest['table_use']=={'t3':'defective or disputed lineage'}
    assert 't3' in w.run.task.inspect_assessment('a0')['admitted']
    assert knowledge_runtime.inspect_task(w.run,'t0','composer') is None
    page=knowledge_runtime.inspect_task(w.run,'t0','judge')
    assert page['withdrawn_outputs']==['measured'] and 'rows' not in page
    assert page['columns_available_for_projection']==['speed']
    assert {v['ref'] for v in product_composer.context(w.question,w.run,True)['analysis_tables']}=={'t1','t6'}
    # Repeated nomination of a blocked result cannot rehabilitate it.
    assert review(w,['t2']).refs==['t1','t6']
    # A replacement measurement still requires a fresh admitted finding.
    sql(w,"SELECT COUNT(release_speed) AS actual FROM pitches WHERE game_type='R'")
    assert review(w,['t7'],notes=[dict(outcome='o0',ref='t7',status='supported',summary='Counts measured speeds.')]).refs==['t1','t6','t7']
    assert w.run.task.status=='supported'
    # A shared scope defect overrides the earlier output-level finding.
    assert review(w,notes=[report(defect='population')]).refs==['t7']
    assert review(w,['t1'],notes=[report()]).refs==['t7']


@pytest.mark.parametrize('bad',[dict(columns=['missing']),dict(columns=['measured','speed']),
                    dict(defect='method'),dict(defect='identity'),dict(defect='permission'),dict(defect=None)])
def test_unproved_independence_retracts_all_descendants(desk,bad):
    w=workbench(desk)
    mixed(w)
    assert not review(w,w.run.tables,notes=[report(**bad)]).refs
    assert assessment.defective_refs(w.run)==set(w.run.tables)


def test_no_sibling_rescue_from_repeated_calculation(desk):
    w=workbench(desk)
    sql(w,'SELECT COUNT(*) AS n, COUNT(*) AS measured FROM pitches')
    sql(w,'SELECT n FROM t0','artifacts')
    assert not review(w,['t1'],notes=[report(defect='measurement')]).refs


def test_retract_prior_contribution_with_offline_dependents(desk):
    store=ConversationStore()
    w=workbench(desk)
    mixed(w)
    review(w,w.run.tables)
    store.commit('thread',w.question,w.run)
    assert store.artifact('thread',w.run.id,'t0')
    later=workbench(desk)
    semantic.candidates('Inspect.',store.get('thread'),later.run)
    assert continuity.retrieve(later.run,'h0','planner')=='t0'
    assert len(later.run.tables)==1
    review(later,notes=[report()])
    # The browser keeps only the smaller visible child after archive eviction.
    store.pages['thread']['evicted']={'t3':w.run.tables['t3']}
    for round_ in range(2):
        inventory,blocked=continuity.inventory(later.run)
        assert set(inventory)=={w.run.id+':t1',w.run.id+':t6'}
        assert set(blocked)=={w.run.id+':'+k for k in ('t0','t2','t3','t4','t5')}
        assert not continuity.retrieve(later.run,'h0','analytics')
        assert not continuity.retrieve(later.run,'h2','analytics')
        if not round_:
            store.commit('thread',later.question,later.run)
            assert store.artifact('thread',w.run.id,'t0') is None
            assert store.artifact('thread',w.run.id,'t3') is None
            assert store.artifact('thread','evicted','t3') is None
            assert store.artifact('thread',w.run.id,'t1')['rows']==[[81.2]]
            later=workbench(desk)
            semantic.candidates('Verify again.',store.get('thread'),later.run)
    # Original t0 is now a local t1. An earlier method still uses its original input name.
    sql(later,'SELECT COUNT(*) AS n FROM pitches')
    assert continuity.retrieve(later.run,'h1','judge')=='t2'
    assert review(later,['t1','t2']).refs==['t2']
    assert knowledge_runtime.inspect_task(later.run,'t1','composer') is None
    assert not continuity.retrieve(later.run,'h0','judge')


def test_recover_sibling_as_fresh_projection_and_carry_only_permitted_handles(desk):
    w=workbench(desk)
    sql(w,'SELECT pitcher, AVG(release_speed) AS v, COUNT(*) AS n FROM pitches GROUP BY pitcher')
    assert not review(w,['t0'],notes=[report(defect='measurement',columns=['n'])]).refs
    sql(w,'SELECT pitcher, v FROM t0','artifacts')
    assert review(w,['t1']).refs==['t1']
    store=ConversationStore()
    store.commit('thread',w.question,w.run)
    other=workbench(desk)
    semantic.candidates('Inspect.',store.get('thread'),other.run)
    assert set(continuity.inventory(other.run)[0])=={w.run.id+':t1'}
    assert continuity.retrieve(other.run,'h0','judge')=='t1'
    assert review(other,['t1']).refs==['t1']
    assert not any(e['event']=='invalid_prior_columns' for e in other.run.events)
    assert store.artifact('thread',w.run.id,'t0') is None
    other.run.context.local_source='logs'
    assert not continuity.inventory(other.run)[0]
