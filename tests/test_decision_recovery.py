"""Synthetic Composer choices and assessed measurements, without any provider."""
import asyncio
from copy import deepcopy

import pytest

from ballagent import (assignments, decisions, editorial, presentation, product_composer,
                       sql_tools, visual_delivery)
from test_assignments import revise
from test_decisions import PICKS, POSITIONS, selection


IDS=[870000+i for i in PICKS]


def admit(run, ref, table):
    run.tables[ref]=table
    n=len(run.assessment.lines)+1
    run.assessment.lines.append('Synthetic independent evidence.')
    run.assessment.refs.append(ref)
    run.assessment.ref_citations[ref]=n
    run.assessment.table_lines+=((ref,n),)
    run.assessment.basis_lines+=(n-1,)
    run.memory['analytical_focus']['tables'].append(dict(ref=ref,citation=n))


def assigned():
    run=selection()
    revise(run,fielding='experience',batting_rule='dh')
    run.task.visuals=[dict(kind='lineup',count=1)]
    positions=[[pid,pos] for pid,pos in zip(IDS,POSITIONS) if pos!='DH']
    # Two players can cover second, only one can cover short.
    positions.append([IDS[1],'2B'])
    sql='SELECT player_id, position, SUM(fielding_outs) AS outs FROM fielding GROUP BY 1,2'
    tree=sql_tools.compile_query(sql,'parquet',{'fielding'})[2]
    admit(run,'t1',dict(source='parquet',version=sql_tools.display_bindings(tree),
                        columns=['player_id','position','outs'],rows=[[*pair,33] for pair in positions],
                        inputs=[],code=sql,years=[2024]))
    return run


def test_minimum_reassignment_preserves_nine_and_needs_composer_endorsement():
    run=assigned()
    calls=[]
    wrong=[*POSITIONS]
    wrong[1:3]=['2B','SS']

    async def choose(role,prompt,data,schema,r):
        calls.append(schema)
        if len(calls)==1:
            return schema(selector=dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS,positions=wrong))
        if len(calls)==2:
            assert not any(e['event']=='order_selected' for e in r.events)
            repair=data['possible_reassign_not_evidence']
            assert repair=={'2':'SS','3':'2B'}
            assert data['previous_selector_not_evidence']['rows']==PICKS
            return schema(reassign=repair)
        slots=data['selected_order']['slots']
        assert [row['player_id'] for row in slots]==IDS
        assert [row['position'] for row in slots]==POSITIONS
        return schema(answer='The swap keeps the batting sequence and uses observed positions [2].')

    answer=asyncio.run(product_composer.compose(run.task.question,run,choose))
    assert calls==[editorial.OrderChoice,editorial.OrderChoice,product_composer.Article]
    card,=run.presentation['items']
    assert answer.startswith(editorial.order_text(card))
    assert [p['operand']['row'] for p in decisions.chosen_order(run,answer)['slots']]==PICKS


def test_assignment_correction_refuses_missing_people_positions_and_ambiguous_rules():
    rows=[dict(slot=i,player=pid,position=pos) for i,(pid,pos) in enumerate(zip(IDS,POSITIONS),1)]
    eligible=assignments.admitted_groups(assigned())
    changed=[dict(r,position=None) if r['position']=='DH' else r for r in rows]
    assert assignments.position_correction(changed,'DH',eligible)=={'4':'DH'}
    assert assignments.position_correction(changed,None,eligible) is None
    assert assignments.position_correction(rows,'P',eligible) is None
    assert assignments.position_correction(rows,'DH',None) is None
    assert assignments.position_correction(rows[:-1],'DH',eligible) is None
    for invalid in (dict(slot=1),dict(player=IDS[0]),dict(player=None),dict(player=999999)):
        assert assignments.position_correction([*rows[:-1],dict(rows[-1],**invalid)],'DH',eligible) is None
    # Unselected alternatives cannot replace the nine supplied identities.
    eligible['t1']['CF']=[999999]
    assert assignments.position_correction(rows,'DH',eligible) is None


def test_suggested_correction_never_plays_without_endorsement():
    run=assigned()
    calls=[]

    async def choose(role,prompt,data,schema,r):
        calls.append(schema)
        if len(calls)==1:
            return schema(selector=dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS,
                                        positions=[*POSITIONS[:-1],None]))
        assert data['possible_reassign_not_evidence']=={'9':'CF'}
        return schema()

    answer=asyncio.run(product_composer.compose(run.task.question,run,choose))
    assert calls==[editorial.OrderChoice]*2
    assert 'Missing CF' in answer and not decisions.chosen_order(run,answer)
    assert not any(e['event']=='order_selected' for e in run.events)


def mixed(run):
    other=deepcopy(run.tables['t0'])
    other['rows'].reverse()
    admit(run,'t2',other)
    return dict(kind='lineup',mode='proposed',team='SEA',year=2024,metrics=['h','unknown'],
                order=[dict(ref='t0' if i%2==0 else 't2',player_id=pid,position=pos)
                       for i,(pid,pos) in enumerate(zip(IDS,POSITIONS))])


def test_multi_table_ids_use_their_own_rows_and_omit_only_unbound_measure():
    run=assigned()
    raw=mixed(run)
    raw['order'][1]['metrics']=['n','unbound']
    calls=[]

    async def choose(role,prompt,data,schema,r):
        calls.append(schema)
        if schema is editorial.OrderChoice:
            assert 'verified_batting_rows' in data['presentation_options_not_evidence']
            index=data['presentation_options_not_evidence']['verified_batting_rows']
            assert set(index)=={'t0','t2'}
            return schema(selector=raw)
        slots=data['selected_order']['slots']
        assert [row['player_id'] for row in slots]==IDS
        assert [row['position'] for row in slots]==POSITIONS
        assert slots[0]['metrics']=={'h':52} and slots[1]['metrics']=={'n':101}
        return schema(answer='The on-field roles follow the observed groups [2].')

    answer=asyncio.run(product_composer.compose(run.task.question,run,choose))
    assert calls==[editorial.OrderChoice,product_composer.Article]
    assert [e['count'] for e in run.events if e['event']=='order_metric_omitted']==[9]
    for i,slot in enumerate(decisions.chosen_order(run,answer)['slots']):
        assert slot['operand']==dict(original_ref='t0' if i%2==0 else 't2',
                                    row=PICKS[i] if i%2==0 else 9-PICKS[i],
                                    columns=['n'] if i==1 else ['h'])


def test_unknown_optional_measure_cannot_erase_constraints_or_choose_between_rows():
    run=assigned()
    raw=mixed(run)
    index={ref:dict(rows=[[i,row[1],None] for i,row in enumerate(run.tables[ref]['rows'])])
           for ref in ('t0','t2')}
    resolved=editorial.indexed_choice(raw,index)
    for bad in (dict(team='BOS'),dict(year=2023),dict(mode='recorded')):
        with pytest.raises(ValueError):
            editorial.bind_order(run,dict(resolved,**bad))
    with pytest.raises(ValueError):
        editorial.bind_order(run,dict(resolved,order=[*resolved['order'][:-1],resolved['order'][0]]))
    # Distinct rows on distinct refs can still be the same person.
    duplicate=dict(resolved['order'][-1],ref='t2',row=9-PICKS[0])
    with pytest.raises(assignments.IncompleteOrder,match='Duplicate batter') as failure:
        editorial.bind_order(run,dict(resolved,order=[*resolved['order'][:-1],duplicate]))
    assert failure.value.corrections is None
    for bad in (dict(player_id=True),dict(row=0),dict(player_id=999999),dict(ref='t3')):
        with pytest.raises(presentation.Rejected):
            editorial.indexed_choice(dict(raw,order=[dict(raw['order'][0],**bad),*raw['order'][1:]]),index)
    index['t0']['rows'].append([10,IDS[0],None])
    with pytest.raises(presentation.Rejected,match='ambiguous'):
        editorial.indexed_choice(raw,index)
    assert not any(e['event']=='order_metric_omitted' for e in run.events)


def partial(draft):
    run=selection()
    run.delivered_slots=dict(slots=[dict(slot=i) for i in range(1,10)])
    run.task.assessments.append(dict(id=1,notes=[],conflicts=[]))
    calls=[]

    async def choose(role,prompt,data,schema,r):
        calls.append(schema)
        if schema is editorial.OrderChoice:
            return schema(selector=dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS,
                                        positions=[*POSITIONS[:-1],None]))
        assert data['assignment_unresolved'] and data['article_only']
        assert 'previous_selector_not_evidence' not in data and 'selected_order' not in data
        assert data['basis_lines']==[1] and data['analysis_tables'][0]['ref']=='t0'
        return schema(answer=draft)

    answer=asyncio.run(product_composer.compose(run.task.question,run,choose))
    assert calls==[editorial.OrderChoice,editorial.OrderChoice,product_composer.Article]
    assert not run.presentation and run.delivered_slots is None and not decisions.chosen_order(run,answer)
    assert visual_delivery.terminal(run)['status']=='partial'
    assert 'Missing CF' in answer and 'Test Hitter 8 (C)' in answer
    return answer,run


def test_unresolved_assignment_can_keep_a_separate_cited_finding():
    draft='Test Hitter 8 collected 52 hits in 108 observed trips [1]. That supports considering the bat, with defensive fit still open.'
    answer,run=partial(draft)
    assert answer.startswith(draft) and run.delivered_summary==draft
    assert [e['inline_citations'] for e in run.events if e['event']=='composition']==[[1]]


@pytest.mark.parametrize('draft',[
    'Invented result without evidence.',
    'Invented citation [9].',
    'Invented controls [1].\n:::visuals\n{"kind":"lineup"}',
    'Invented order [1]. '+', '.join('Hitter '+str(i) for i in range(9)),
    'Invented order [1]. '+' '.join(f'{i}) Hitter {i}' for i in range(1,10)),
    'Invented order [1]. '+' / '.join(f'Hitter {i}' for i in range(1,10)),
    'Invented order [1]. '+' '.join(f'Test Hitter {i}' for i in range(1,10)),
])
def test_failed_selection_cannot_return_an_invented_nine_or_fake_citation(draft):
    answer,run=partial(draft)
    assert 'Invented' not in answer
    assert not any(e['event']=='composition' for e in run.events)
