"""Synthetic Composer choices and assessed measurements, without any provider."""
import asyncio
import json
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


def test_conflicting_slots_do_not_trigger_runtime_assignment_or_invalidate_other_work():
    run=assigned()
    wrong=[*POSITIONS]
    wrong[1:3]=['2B','SS']
    rows=[dict(slot=i,player=pid,position=pos) for i,(pid,pos) in enumerate(zip(IDS,wrong),1)]
    with pytest.raises(assignments.IncompleteOrder,match='No matched experience for SS in slot 3') as issue:
        assignments.validate(rows,complete=True,rule='DH',experience=assignments.admitted_groups(run))
    assert rows[2] not in issue.value.retained and rows[1] in issue.value.retained
    assert rows[2]['position']=='SS' and not decisions.chosen_order(run,'')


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
        return schema(answer='The on-field roles follow the observed groups [2].\n:::visuals\n'+json.dumps(raw))
    answer=asyncio.run(product_composer.compose(run.task.question,run,choose))
    assert calls==[product_composer.Article]
    assert sum(e.get('omitted',0) for e in run.events if e['event']=='visual_skipped')==9
    for i,slot in enumerate(decisions.chosen_order(run,answer)['slots']):
        assert slot['operand']==dict(original_ref='t0' if i%2==0 else 't2',
                                    row=PICKS[i] if i%2==0 else 9-PICKS[i],
                                    columns=['n'] if i==1 else ['h'])


def test_unknown_optional_measure_cannot_erase_constraints_or_choose_between_rows():
    run=assigned()
    raw=mixed(run)
    resolved=presentation.resolve_selections(run,raw.copy())
    for bad in (dict(team='BOS'),dict(year=2023),dict(mode='recorded')):
        with pytest.raises(ValueError):
            editorial.bind_order(run,dict(resolved,**bad))
    with pytest.raises(ValueError):
        editorial.bind_order(run,dict(resolved,order=[*resolved['order'][:-1],resolved['order'][0]]))
    # Distinct rows on distinct refs can still be the same person.
    duplicate=dict(resolved['order'][-1],ref='t2',row=9-PICKS[0])
    with pytest.raises(assignments.IncompleteOrder,match='Duplicate batter') as failure:
        editorial.bind_order(run,dict(resolved,order=[*resolved['order'][:-1],duplicate]))
    assert len(failure.value.retained)==7
    for bad in (dict(player_id=True),dict(row=0),dict(player_id=999999),dict(ref='t3')):
        with pytest.raises(presentation.Rejected):
            presentation.resolve_selections(run,dict(raw,order=[dict(raw['order'][0],**bad),*raw['order'][1:]]))
    run.tables['t0']['rows'].append(run.tables['t0']['rows'][PICKS[0]])
    with pytest.raises(presentation.Rejected,match='ambiguous'):
        presentation.resolve_selections(run,raw)
    assert not any(e['event']=='visual_compiled' for e in run.events)


def test_partial_decision_without_graphic_keeps_valid_citation_and_another_finding():
    run=selection()
    run.task.visuals=[dict(kind='lineup',count=1)]
    async def choose(role,prompt,data,schema,r):
        assert schema is product_composer.Article and 'selected_order' not in data
        return schema(answer='Tentative catcher: Test Hitter 8 [1].\n\nThe remaining selection is unresolved [9].')
    answer=asyncio.run(product_composer.compose(run.task.question,run,choose))
    assert 'Test Hitter 8 [1]' in answer and 'unresolved' in answer and '[9]' not in answer
    assert not decisions.chosen_order(run,answer)
    assert [e['inline_citations'] for e in run.events if e['event']=='composition']==[[1]]
    assert visual_delivery.terminal(run)['status']=='partial'


def test_nested_research_can_select_native_records_without_copying_claims():
    from ballagent.domain import Contribution, ResearchReview
    from test_presentation import views
    run=selection()
    ws=run.workspace
    ws.submit(run,'planner',[Contribution(topic='Approaches',evidence=['t0'],
        content={'pair':[{'who':870008,'guess':123456}], 'other':[True,False]})])
    ws.submit(run,'analytics',[Contribution(op='append',base=1,target='f0',path=['pair'],
        content={'who':870001,'guess':123456})])
    spec=dict(kind='players',ref='t0',metrics=['h'],
              player_ids=dict(artifact='f0',revision=2,path=['pair'],field='who'))
    def show(role):
        ws.projected(run,role,{'research_contributions':[ws.read(run,role,'f0')]})
    show('composer')
    assert not views(run,spec)  # seen but unreviewed
    show('judge')
    run.task.assessments.append(dict(id=1,conflicts=[],notes=[]))
    ws.assess(run,[ResearchReview(id='f0',revision=2,status='supported',basis='The two participants are present.')])
    show('composer')
    card,=views(run,spec)
    assert list(card['records'])==['t0:8','t0:1'] and '123456' not in str(card)
    assert [row['metrics']['m0']['value'] for row in card['records'].values()]==[52,59]
    assert [e['revision'] for e in run.events if e['event']=='visual_artifact_selection']==[2]
    for bad in [dict(revision=1),dict(field='guess'),dict(path=['other']),dict(path=[-1]),dict(field='missing')]:
        assert not views(run,dict(spec,player_ids=spec['player_ids']|bad))
    assert not views(selection(),spec)
    run.tables['t0']['local_only']=True
    assert not views(run,spec)
    run.tables['t0']['local_only']=False
    ws.submit(run,'planner',[Contribution(op='set',base=2,target='f0',path=['pair',0,'who'],content=870004)])
    assert not views(run,spec)


def test_an_unreviewed_object_guides_editorial_choices_but_cannot_insert_citations():
    from ballagent.domain import Contribution
    run=selection()
    ws=run.workspace
    ws.submit(run,'analytics',[Contribution(topic='Tactical choice',content={'idea':'Hold runners'},evidence=['t0'])])
    ws.projected(run,'composer',{'research_contributions':[ws.read(run,'composer','f0')]})
    async def choose(role,prompt,data,schema,r):
        return schema(answer='Independently checked observation [1].\n\nAn invalid shortcut {{finding:f0:1}}')
    answer=asyncio.run(product_composer.compose('What would you do?',run,choose))
    assert answer.startswith('Independently checked observation [1].')
    assert '{{finding:' not in answer
