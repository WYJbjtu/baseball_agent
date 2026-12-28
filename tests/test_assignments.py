"""Fresh, offline checks for playable decisions. Synthetic choices do not measure model quality."""
import asyncio
import json

import pytest

from ballagent import (assignments, decisions, editorial, presentation, product_composer, prompts,
                       sql_tools, visual_delivery)
from ballagent.domain import Understanding
from test_decisions import PICKS, POSITIONS, selection
from test_lineups import player_names
from test_presentation import request, views
from test_research_desk import desk


def revise(run,**kwargs):
    run.task.understanding=run.task.understanding.model_copy(update=kwargs)


def proposed(rule='dh'):
    run=request()
    run.explanation=True
    run.task.understanding=Understanding(intent='Play',outcome='Starting nine',depth='Brief',
        deliverables=['batting_order'],fielding='alignment',batting_rule=rule)
    return run


def test_date_specific_rule_and_role_scope_are_semantic_not_question_keywords():
    run=proposed('no_dh')
    run.task.question='Any advice?'
    spec=dict(kind='lineup',mode='hypothetical',order=player_names(),positions=POSITIONS)
    pitcher=['P' if p=='DH' else p for p in POSITIONS]
    assert not views(run,spec)
    assert views(run,spec|dict(positions=pitcher))
    revise(run,batting_rule='dh')
    assert not views(run,spec|dict(positions=pitcher))
    assert views(run,spec)
    assert not views(run,spec|dict(positions=None))
    assert not views(run,spec|dict(positions=['P',*POSITIONS[1:]]))
    revise(run,fielding='specified')
    assert views(run,spec|dict(positions=['C']+[None]*8))
    revise(run,fielding=None)
    assert views(run,spec|dict(positions=None))
    revise(run,deliverables=['recommendation'])
    revise(run,fielding='experience')
    assert not assignments.playable(run)


def test_missing_does_not_create_a_text_only_order():
    run=proposed()
    names=player_names()
    table='\n'.join(f'| {i} | {name} | {pos} |' for i,(name,pos) in enumerate(zip(names,POSITIONS),1))
    assert decisions.markdown_order(run,table)
    assert not decisions.markdown_order(run,table.replace(' DH ','  '))
    assert not decisions.markdown_order(run,table.replace(' DH ',' P '))
    assert not decisions.markdown_order(run,table.replace(' DH ',' C '))


def groups(rows):
    return dict(source='parquet',version=dict(identity_columns={'id':'player_id'},dimensions=['id','position'],
                statistical=dict(grain='fielding',groups={'id':'player_id','position':'position'})),
                columns=['id','position'],rows=rows,inputs=[],code='synthetic',years=[2024])


def test_candidate_shortfalls_allow_reassignment_and_incremental_evidence():
    table=groups([[i,p] for i,p in enumerate(assignments.FIELD,1)]+[[1,'RF']])
    # Eight distinct positions, but both C and RF depend on one person.
    table['rows'].pop(7)
    run=selection()
    revise(run,fielding='experience')
    revise(run,batting_rule='dh')
    run.tables.update(t1=table,t2=groups([[0,'RF'],[None,'RF']]),t3=dict(groups([[22,'RF']]),local_only=True))
    run.tables['t4']=groups([[22,'RF']])
    run.tables['t4']['version']['identity_columns']={}
    data=assignments.research_context(run)
    assert data['max_distinct_defenders']==7 and data['missing_groups']==[]
    assert data['competing_for_too_few_players']==[['C','RF']] and data['position_refs']==['t1']
    # No additional subject is chosen by this diagnostic.
    run.tables['t5']=groups([[8,'C']])
    data=assignments.research_context(run)
    assert data['max_distinct_defenders']==8 and data['competing_for_too_few_players']==[]
    revise(run,batting_rule='no_dh')
    assert assignments.research_context(run)['missing_groups']==['P']
    single=request(groups([[8,'C']]))
    assert editorial.candidate_positions(single,dict(analysis_tables=[dict(ref='t0')]))=={'t0':{'C':[8]}}
    single.assessment.unreviewed=('t0',)
    assert not assignments.admitted_groups(single)


@pytest.mark.parametrize('role',['judge','planner','analytics','orchestrator'])
def test_diagnostic_reaches_research_role_before_composition(role):
    from types import SimpleNamespace
    run=selection()
    run.tables['t1']=groups([[7,'SS'],[7,'2B']])
    # A repeated hitter at two positions cannot satisfy both needs.
    data=prompts.Prompts(run,SimpleNamespace(root=None),{}).build(role,{},Understanding)
    check=data['lineup_coverage_not_evidence']
    assert check['competing_for_too_few_players']==[['2B','SS']]
    assert 'C' in check['missing_groups'] and check['position_refs']==['t1']


def test_direct_pitch_identity_groups_do_not_confuse_numbered_slots():
    for i,pos in enumerate(assignments.FIELD,2):
        sql=f'SELECT fielder_{i} AS id, COUNT(*) AS n FROM pitches GROUP BY 1'
        tree=sql_tools.compile_query(sql,'parquet',{'pitches'})[2]
        assert assignments.position_groups(dict(version=sql_tools.display_bindings(tree),
            columns=['id','n'],rows=[[453288,9],[None,2]]))=={pos:[453288]}
    assert not assignments.position_groups(groups([[4,6],[7,1]]))


def test_measured_experience_from_multiple_tables_supports_rare_role_and_no_dh():
    run=selection()
    revise(run,batting_rule='no_dh')
    revise(run,fielding='experience')
    positions=['P' if p=='DH' else p for p in POSITIONS]
    raw=dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS,positions=positions)
    ids=[870000+i for i in PICKS]
    rows=list(map(list,zip(ids,positions)))
    run.tables['t1']=groups(rows[:-1]+[[ids[1],positions[-1]]])
    run.tables['t2']=groups([rows[-1]])
    for i in (1,2):
        run.assessment.table_lines+=((f't{i}',i+1),)
        run.assessment.basis_lines+=(i,)
        run.memory['analytical_focus']['tables'].append(dict(ref=f't{i}',citation=i+1))
    run.assessment.refs.append('t1')
    assert not views(run,raw)
    with pytest.raises(assignments.IncompleteOrder,match='CF in slot 9'):
        editorial.bind_order(run,raw)
    run.assessment.refs.append('t2')
    assert views(run,raw)
    run.tables['t2']['local_only']=True
    assert not views(run,raw)


def test_sparse_assignment_repair_is_the_same_decision_in_text_card_and_retention():
    run=selection()
    revise(run,batting_rule='dh')
    wrong=['SS',*POSITIONS[1:]]
    calls=[]
    async def choose(role,prompt,data,schema,r):
        calls.append(schema)
        if len(calls)==1:
            return schema(selector=dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS,positions=wrong))
        if len(calls)==2:
            assert data['previous_selector_not_evidence']['rows']==PICKS
            assert 'Missing C' in data['binding_issue'] and 'Duplicate SS in slots 1, 2' in data['binding_issue']
            return schema(reassign={'1':'C'})
        slots=data['selected_order']['slots']
        assert [s['position'] for s in slots]==POSITIONS
        return schema(answer='I kept the batting sequence.\n:::visuals\n'+json.dumps(dict(
            kind='lineup',mode='proposed',ref='t0',rows=PICKS[::-1],positions=POSITIONS)))
    answer=asyncio.run(product_composer.compose(run.task.question,run,choose))
    item,=run.presentation['items']
    assert calls==[editorial.OrderChoice,editorial.OrderChoice,product_composer.Article]
    assert answer.startswith(editorial.order_text(item)+'\n\nI kept')
    retained=decisions.chosen_order(run,answer)['slots']
    assert [s['position'] for s in retained]==POSITIONS
    assert [s['operand']['row'] for s in retained]==PICKS


def test_duplicate_identity_reports_slots_and_accepts_an_authorized_substitution():
    run=selection()
    calls=[]
    async def choose(role,prompt,data,schema,r):
        calls.append(schema)
        if schema is editorial.OrderChoice:
            if len(calls)==2:
                assert 'Duplicate batter in slots 2, 9' in data['binding_issue']
            rows=PICKS[:-1]+[PICKS[1]] if len(calls)==1 else PICKS
            return schema(selector=dict(kind='lineup',mode='proposed',ref='t0',rows=rows,positions=POSITIONS))
        return schema(answer='The last hitter covers center.')
    answer=asyncio.run(product_composer.compose(run.task.question,run,choose))
    assert '⑨ Test Hitter 6 (CF)' in answer and len(calls)==3


def test_failed_repair_preserves_independent_proposals_never_a_disclaimed_nine():
    run=selection()
    wrong=POSITIONS[:-1]+[None]
    async def choose(role,prompt,data,schema,r):
        assert schema is editorial.OrderChoice
        return schema(selector=dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS,positions=wrong))
    answer=asyncio.run(product_composer.compose(run.task.question,run,choose))
    assert 'Missing CF' in answer and 'Unassigned slot 9' in answer
    assert 'Test Hitter 8 (C)' in answer and 'Test Hitter 6 (CF)' not in answer
    assert '⑨' not in answer and not run.presentation and not decisions.chosen_order(run,answer)
    assert visual_delivery.terminal(run)['status']=='partial'


@pytest.mark.parametrize('group,where,fields,row',[
    (', position AS at_position','',['at_position'],['SS']),
    (', position_number AS where_played','',['where_played'],[6]),
    (''," WHERE position='SS'",[],[]),
])
def test_released_single_position_results_retain_native_lineage(group,where,fields,row):
    sql=f'SELECT player_id{group}, SUM(fielding_outs) AS outs FROM fielding{where} GROUP BY 1'+(',2' if group else '')
    tree=sql_tools.compile_query(sql,'parquet',{'fielding'})[2]
    tab=dict(version=sql_tools.display_bindings(tree),columns=['player_id',*fields,'outs'],rows=[[509121,*row,0]])
    assert assignments.position_groups(tab)=={'SS':[509121]}
    # An offensive-only method can't establish a position by spelling a role in the result.
    other=groups([[509121,'SS']])
    for source in ('player_seasons','savant_defense'):
        other['version']['source_relations']=[source]
        assert not assignments.position_groups(other)


def test_article_only_fallback_and_plural_orders_must_also_bind(monkeypatch):
    monkeypatch.setattr(editorial,'can_edit',lambda run:False)
    run=selection()
    run.task.visuals=[dict(kind='lineup',count=2)]
    async def choose(role,prompt,data,schema,r):
        assert schema is product_composer.Article
        spec=dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS,positions=POSITIONS)
        return schema(answer='Two complete alignments!\n:::visuals\n'+json.dumps(spec)+'\n'+
                      json.dumps(spec|dict(positions=['SS',*POSITIONS[1:]])))
    article=asyncio.run(product_composer.compose(run.task.question,run,choose))
    assert 'Two complete' not in article
    item,=run.presentation['items']
    assert article.startswith(editorial.order_text(item)) and visual_delivery.terminal(run)['status']=='partial'
    run=selection()
    async def unbound(role,prompt,data,schema,r):
        return schema(answer='A complete lineup with no second baseman.\n'+'\n'.join(
            f'{n}. Hitter {n} (1B)' for n in range(1,10)))
    article=asyncio.run(product_composer.compose(run.task.question,run,unbound))
    assert 'A complete lineup' not in article and 'Hitter 9 (1B)' not in article
    assert 'Evidence:' in article and not run.presentation['items']


def test_swapped_position_label_cannot_override_union_lineage():
    query="""SELECT fielder_4 AS player_id, 'CF' AS pos, COUNT(*) AS observations FROM pitches GROUP BY 1
             UNION ALL SELECT fielder_5 AS player_id, '3B' AS pos, COUNT(*) AS observations FROM pitches GROUP BY 1"""
    tree=sql_tools.compile_query(query,'parquet',{'pitches'})[2]
    tab=dict(version=sql_tools.display_bindings(tree),columns=['player_id','pos','observations'],
             rows=[[799001,'CF',12],[799002,'3B',8]])
    tab['version'].update(method_fields=['fielder_4','fielder_5'],source_relations=['pitches'])
    assert assignments.position_groups(tab)=={'3B':[799002]}


def test_batting_only_projection_is_an_acquisition_gap():
    run=selection()
    revise(run,fielding='experience',batting_rule='dh')
    data=assignments.research_context(run)
    assert data['missing_groups']==list(assignments.FIELD)
    assert data['position_refs']==[] and data['max_distinct_defenders']==0
    async def never(*args):
        raise AssertionError('No ungrounded reassignment after a missing evidence check')
    article=asyncio.run(product_composer.compose(run.task.question,run,never))
    assert 'reviewed groups' in article and 'Evidence:' in article
    assert 'missing data' not in article.lower()


def test_short_selector_reports_missing_role_before_identity_resolution():
    run=selection()
    with pytest.raises(assignments.IncompleteOrder,match='8 rows, 8 positions. Missing CF') as failed:
        editorial.bind_order(run,dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS[:-1],
                                      positions=POSITIONS[:-1]))
    assert not failed.value.retained


def test_recovery_investigates_missing_positions_after_offensive_only_result(desk):
    """Actual workbench SQL and turn loop, with scripted model choices."""
    from ballagent import agent, foundation, product
    from test_foundation import observation, store_day
    ids=[810000+i for i in range(9)]
    rows=[]
    for i,player in enumerate(ids):
        for half,other,offset in (('Top',player,100),('Bot',player+100,0)):
            defense={f'fielder_{n}':ids[n-2]+offset for n in range(2,10)}
            rows.append(observation(i+1+(9 if half=='Bot' else 0),game_pk=1,inning_topbot=half,batter=other,
                                    events='single',**defense))
    store_day(desk,rows)
    root=desk/'test-edition'
    foundation.build(desk/'raw',root,[2021])
    run=product.Limits().run()
    question='Measure 2021 batter opportunities and observed positions. Use them to propose a playable starting nine under DH rules.'
    async def role(name,prompt,data,schema,r):
        if name=='semantic_interpreter':
            return schema(intent=question,outcome='Propose a starting lineup',depth='Explain fit',
                          deliverables=['batting_order'],fielding='experience',batting_rule='dh',
                          requirements=[dict(quote=k,evidence='measurement') for k in
                                        ('2021 batter opportunities','observed positions')])
        if name=='orchestrator':
            if data['phase']=='initialize':return schema()
            if len(r.tables)==1:
                assert data['lineup_coverage_not_evidence']['missing_groups']==list(assignments.FIELD)
                return schema(action='plan',reason='change_strategy',focus='Identify defensive assignments')
            return schema(action='finalize',reason='sufficient_evidence')
        if name=='planner':
            if r.tables:
                assert data['lineup_coverage_not_evidence']['max_distinct_defenders']==0
                return schema(analysis='Recover observed positions using the defensive participants')
            return schema(analysis='Count observed batter opportunities')
        if name=='analytics':
            if not r.tables:
                sql="SELECT batter, COUNT(*) AS n FROM pitches WHERE inning_topbot='Top' GROUP BY 1 ORDER BY 1"
            else:
                assert data['lineup_coverage_not_evidence']['missing_groups']==list(assignments.FIELD)
                sql=' UNION ALL '.join(
                    f"SELECT fielder_{n} AS player_id, '{pos}' AS pos, COUNT(*) AS n FROM pitches WHERE inning_topbot='Bot' GROUP BY 1"
                    for n,pos in enumerate(assignments.FIELD,2))
            return schema(tool='execute_sql',years=[2021],sql=sql,complete_on_success=True)
        if name=='judge':
            if not r.task.assessments:
                assert data['lineup_coverage_not_evidence']['max_distinct_defenders']==0
                return schema(findings={'o0':['t0']},context_only=[2],partial=['o1'],repair='Recover missing defensive groups')
            assert data['lineup_coverage_not_evidence']['max_distinct_defenders']==8
            return schema(findings={'o1':['t1']})
        assert name=='composer'
        if schema is editorial.OrderChoice:
            assert data['presentation_options_not_evidence']['position_groups_to_check']['t1']['CF']==[ids[6]]
            return schema(selector=dict(kind='lineup',mode='proposed',ref='t0',rows=list(range(9)),
                                        positions=[*assignments.FIELD,'DH']))
        return schema(answer='This uses observed positions [2] and the batting sample [1].')
    article=asyncio.run(agent.ask(question,root=root,run=run,call=role))
    assert len(run.task.assessments)==2 and run.task.status=='supported'
    card,=run.presentation['items']
    assert article.startswith(editorial.order_text(card))
    assert [card['records'][ref]['player'] for ref in card['spec']['refs']]==ids


@pytest.mark.parametrize('source,player,metric',[
    ('fielding','player_id','SUM(fielding_outs)'),
    ('pitches','batter','COUNT(fielder_2)'),
])
def test_literal_position_is_not_a_native_assignment(source,player,metric):
    sql=f"SELECT {player}, 'C' AS pos, {metric} AS n FROM {source} GROUP BY 1"
    tree=sql_tools.compile_query(sql,'parquet',{source})[2]
    tab=dict(version=sql_tools.display_bindings(tree),columns=[player,'pos','n'],rows=[[791111,'C',11]])
    assert not assignments.position_groups(tab)
    tab['version'].update(source_relations=[source],method_fields=['fielder_2'])
    assert not assignments.position_groups(tab)


@pytest.mark.parametrize('line',['- {name} (CF)','| {name} | CF |'])
def test_reversed_commentary_order_without_slot_numbers_is_withheld(line):
    run=selection()
    item=editorial.bind_order(run,dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS,positions=POSITIONS))
    lines=[line.format(name=record['name']) for record in reversed(item['records'].values())]
    assert editorial.repeats_order('\n'.join(lines),item)
    assert not editorial.repeats_order('\n'.join(lines[:3]),item)


def test_bad_recorded_order_cannot_supply_proposed_recovery_picks():
    from test_lineups import recorded
    run=recorded()
    run.memory['native_tables']['t0']['rows'][1][4]=run.memory['native_tables']['t0']['rows'][0][4]
    recovery={}
    selector=dict(kind='lineup',mode='recorded',ref='t0')
    assert not presentation.compile_views(run,json.dumps(selector),'',order_recovery=recovery)['items']
    assert recovery=={}
