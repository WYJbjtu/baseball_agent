"""Scoped findings survive new evidence without becoming proof of another claim."""
from ballagent import answer, lab, planning, product, product_composer
from ballagent.domain import Observation, ProductVerdict, Scope
from ballagent.execution import Execution
from ballagent.runtime import Passage
from test_research_desk import desk


def count(work, column):
    lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],
                        sql=f'SELECT COUNT({column}) AS n FROM pitches'),work,{})


def caveat(outcome, ref):
    return dict(outcome=outcome,ref=ref,status='incomplete',summary='This is the full population, not a count of non-null speeds.')


def test_one_result_can_be_direct_and_contextual_on_different_outcomes(desk):
    run=product.Limits().run();q='Count pitches in 2021. How many had speed readings?'
    work=Execution(run,desk,q,{},False);run.task.question=q
    for phrase in ('Count pitches in 2021','How many had speed readings'):
        run.task.add(phrase,'coordinator','measurement')
    count(work,'*')
    note=caveat('o1','t0')
    first=ProductVerdict(findings={'o0':['t0'],'o1':['t0']},partial=['o1'],notes=[note])
    answer.assess(q,[],first,run)
    total,speed=run.task.requirements
    assert total.status=='supported' and speed.status=='partial'
    assert speed.refs==total.refs==('t0',) and run.assessment.ref_citations=={'t0':1}
    assert product_composer.context(q,run,True)['analysis_tables'][0]['rows']==[[7]]

    # Another eligible finding advances the question but doesn't transform
    # observed pitches into measured speeds. The original caveat still applies.
    run.retain([Passage('Method','https://example.org/report',0,'Some observations lack tracked speed.')])
    answer.assess(q,[],ProductVerdict(findings={'o1':['p0']}),run,run.passages)
    assert speed.status=='partial' and set(speed.refs)=={'t0','p0'}
    assert planning.summaries(run)['notes']==[note]
    assert run.assessment.ref_citations=={'t0':1,'p0':2}

    # The actual denominator can close the outcome. Retained context doesn't
    # poison this or subsequent reviews, nor lose its scope qualification.
    count(work,'release_speed')
    for delta in ({'o1':['t1']},{}):
        answer.assess(q,[],ProductVerdict(findings=delta),run,run.passages)
        assert run.task.status=='supported' and set(speed.refs)=={'t0','t1','p0'}
        assert note in planning.summaries(run)['notes']
        assert run.memory['native_tables']['t1']['rows']==[[6]]
        c=run.assessment.ref_citations
        assert c['p0']==3 and set(c.values())=={1,2,3}
        assert all(i-1 in run.assessment.basis_lines for i in c.values())
    answer.assess(q,[],ProductVerdict(findings={'o1':['t1']},withdraw=['o1']),run,run.passages)
    assert speed.refs==('t1',) and total.refs==('t0',) and not planning.summaries(run).get('notes')


def test_scoped_passage_is_not_a_dependency_or_a_positive_note_approval(desk):
    run=product.Limits().run();q='Who started the deciding game?'
    run.task.question=q;run.task.add(q,'coordinator',temporal='historical')
    run.retain([Passage('Appearance','https://example.org/report',0,'The pitcher appeared that day.'),
                Passage('Starting order','https://example.org/box',0,'The first pitcher started.')])
    limited=dict(outcome='o0',ref='p00',status='incomplete',summary='An appearance is not a start.')
    answer.assess(q,[],ProductVerdict(findings={'o0':['p0']},notes=[limited]),run,run.passages)
    req,=run.task.requirements
    assert req.status=='partial' and not run.task.supporting_refs(req)
    note=dict(outcome='o0',ref='p0',status='supported',summary='No finding attached.')
    answer.assess(q,[],ProductVerdict(findings={},notes=[note]),run,run.passages)
    assert req.status=='partial' and planning.summaries(run)['notes'][0]['status']=='incomplete'
    answer.assess(q,[],ProductVerdict(findings={'o0':['p1']}),run,run.passages)
    assert req.status=='supported' and req.refs==('p0','p1') and run.task.supporting_refs(req)==('p1',)


def test_context_is_not_admission_or_permission_to_ignore_source_and_time(desk):
    run=product.Limits().run();q='Check current availability in the original release.'
    work=Execution(run,desk,q,{},False);run.task.question=q
    run.task.add(q,'coordinator','original',temporal='current_state')
    count(work,'*')
    run.retain([Passage('Historical','https://example.org/report',0,'A prior appearance.')])
    verdict=ProductVerdict(findings={'o0':['t0','p0']},partial=['o0'],
                           notes=[caveat('o0','t0'),caveat('o0','p0')])
    material=answer.assess(q,[],verdict,run,run.passages)
    assert not material.refs and not material.ref_citations and not run.memory
    run.assessment=None  # losing the display projection must not undo an assessment
    assert not answer.native_material(run,provisional=True)


def test_rejected_delta_cannot_promote_partial_and_notes_never_admit(desk):
    run=product.Limits().run();q='Compare tracked and total pitch counts.'
    work=Execution(run,desk,q,{},False);run.task.question=q
    run.task.add(q,'coordinator','measurement')
    count(work,'*');count(work,'pitch_type')
    answer.assess(q,[],ProductVerdict(findings={'o0':['t0']},partial=['o0'],notes=[caveat('o0','t1')]),run)
    assert run.assessment.refs==['t0'] and set(run.memory['native_tables'])=={'t0'}
    wrong=dict(outcome='o0',ref='t1',status='irrelevant',summary='Counts classified pitches instead.')
    answer.assess(q,[],ProductVerdict(findings={'o0':['t1']},notes=[wrong]),run)
    assert run.task.status=='partial' and run.assessment.refs==['t0']
    assert [t['ref'] for t in product_composer.context(q,run,True)['analysis_tables']]==['t0']


def test_scoped_observation_and_passage_citations_are_native_not_inferred(desk):
    run=product.Limits().run();q='Explain the velocity trend.'
    run.task.question=q;run.task.add(q,'coordinator','measurement')
    row=Observation(Scope(player='Jane Able',year=2021,competition='regular',metric='pitch_speed'),101,'archive',80,3)
    run.results.append(row)
    run.retain([Passage('Context','https://example.org/history',0,'The sample covers one outing.')])
    notes=[dict(outcome='o0',ref=ref,status='incomplete',summary='One outing does not establish a trend.') for ref in ('r0','p0')]
    verdict=ProductVerdict(findings={'o0':['p0','r0']},notes=notes)
    material=answer.assess(q,run.results,verdict,run,run.passages)
    assert run.task.status=='partial' and material.ref_citations=={'r0':1,'p0':2}
    assert 'Jane Able' in material.lines[0] and 'one outing' in material.lines[1]
    context=product_composer.context(q,run,True)
    assert {n['ref']:n['citation'] for n in context['scope_caveats_not_evidence']}=={'r0':1,'p0':2}
    assert run.memory['provenance']['assessment']['projection'][0]['status_at_retention']=='partial'


def test_related_passage_cannot_establish_identity_for_a_later_measurement(desk):
    run=product.Limits().run();q='Who started the game?'
    run.task.question=q;run.task.add(q,'semantic',temporal='historical')
    run.retain([Passage('Appearance','https://example.org/box',0,'Jane Able pitched in the game.')])
    verdict=ProductVerdict(findings={'o0':['p0']},referent={'name':'Jane Able','passage':0},
        notes=[dict(outcome='o0',ref='p0',status='incomplete',summary='Appearance only, order unknown.')])
    answer.assess(q,[],verdict,run,run.passages)
    assert run.assessment.refs==['p0'] and run.task.status=='partial'
    assert not run.established_subject and 'cited_name' not in run.memory
    assert 'only limited context' in run.assessment.lines[-1] and 'order unknown' not in str(run.assessment.lines)
    assert not run.task.supporting_refs(run.task.requirements[0])


def test_review_failure_never_publishes_an_unreviewed_script_or_current_claim(desk):
    for current in (True,False):
        run=product.Limits().run();q='Count pitches.';run.task.question=q
        run.task.add(q,'semantic','measurement',temporal='current_state' if current else 'historical')
        count(Execution(run,desk,q,{},False),'*')
        if not current:run.tables['t0']['source']='python'
        assert not answer.native_material(run,provisional=True)
        assert not run.assessment and not run.memory
