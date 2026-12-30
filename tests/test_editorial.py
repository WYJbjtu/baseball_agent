"""Delivery checks exercise the existing Composer, product meter and real wire parser."""
import asyncio
import json
import pytest

from ballagent import agent, editorial, model, presentation, product, product_composer, telemetry
from ballagent.domain import Understanding
from test_lineups import player_names
from test_native_deepseek import reply, wire
from test_research_desk import desk
from test_responsive import streamed


def test_order_chosen_once_before_writing_and_preserved_through_revision(desk):
    r=product.Limits().run()
    order=player_names()[::-1]
    q='Design a fantasy batting order.'
    previews=[];r.live=previews.append
    checkpoints=[];r.terminal_snapshot=checkpoints.append
    calls=[]
    async def role(name,prompt,data,schema,run):
        calls.append(schema.__name__)
        if name=='semantic_interpreter':
            return schema(intent=q,outcome='Nine hitters',depth='Brief rationale',deliverables=['batting_order'],
                          visuals=[dict(kind='lineup',quote='batting order')])
        if name=='orchestrator':
            assert data['reading_not_evidence']['deliverables']==['batting_order']
            assert not data['user_outcomes']
            return schema(action='explain')
        assert name=='composer'
        if schema is editorial.NameOrder:
            return schema(names=order)
        if schema is product_composer.Proofread:
            assert 'undecided' in data['draft_to_check']
            return schema(redraft='unresolved')
        assert [x['name'] for x in data['selected_order']['slots']]==order
        assert 'requested_graphics' not in data and 'undecided' not in str(data)
        if not data.get('editorial_retry'):return schema(answer='Still undecided.')
        return schema(answer='My first choice sets the table.\n:::visuals\n'+json.dumps(
            dict(kind='lineup',mode='hypothetical',order=order[::-1])))
    text=asyncio.run(agent.ask(q,run=r,call=role,root=desk))
    item,=r.presentation['items']
    assert text==editorial.order_text(item)+'\n\nMy first choice sets the table.'
    assert [item['records'][ref]['name'] for ref in item['spec']['refs']]==order
    assert 'undecided' not in str(checkpoints)
    assert previews==[dict(type='draft',text=text)]
    assert calls==['Interpretation','Route','NameOrder','Article','Proofread','Article']
    assert telemetry.summary(r)['editorial_redrafts']==1


@pytest.mark.parametrize('succeeds',[True,False])
def test_settled_article_exhaustion_starts_clean_and_never_streams_abandoned_choice(desk,monkeypatch,succeeds):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    r=product.Limits().run()
    previews=[];sent=[]
    r.live=previews.append
    def provider(req):
        body=json.loads(req.content);sent.append(body)
        if len(sent)<=2:
            choice=(dict(intent='Decide',outcome='One choice',depth='Tradeoff',deliverables=['recommendation'])
                    if len(sent)==1 else dict(action='explain'))
            return reply({'choices':[dict(finish_reason='stop',message=dict(content=json.dumps(choice)))],
                          'usage':dict(prompt_tokens=200,completion_tokens=60)})
        if len(sent)==3:return streamed('Abandoned private choice. ',reason='length')
        assert len(sent)==4 and body['thinking']=={'type':'enabled'}
        assert body['reasoning_effort']==sent[2]['reasoning_effort']=='high' and 'temperature' not in body
        assert 'Abandoned' not in str(body) and 'presentation_options_not_evidence' not in str(body)
        return streamed('Pick the contact hitter. ',reason='stop' if succeeds else 'length')
    wire(monkeypatch,provider)
    text=asyncio.run(agent.ask('Pick between two hypothetical hitters.',run=r,root=desk))
    assert 'Abandoned' not in str((previews,text,r.events))
    assert ('Pick the contact hitter.' in text)==succeeds
    assert all(not v['text'] or v['text']==text for v in previews)
    stats=telemetry.summary(r)
    assert stats['generation_recoveries']==1 and stats['composed']==succeeds
    assert product.status(r.limits,r.id)['turn']['unsettled']==0


def test_inline_selector_does_not_make_a_truncated_article_complete(desk,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    wire(monkeypatch,lambda req:streamed('Lead.\n{"kind":"park","park":"BOS@2025"}\nThe most ',
                                          reason='length'))
    r=product.Limits().run();r.live=lambda _:None
    with pytest.raises(model.GenerationExhausted):
        asyncio.run(model.complete('composer','Write.',{},product_composer.Article,r))


def test_recovery_preserves_constraints_and_requested_graphics():
    data=dict(question='Compare and illustrate.',requested_graphics=[{'kind':'field'}],
              basis_lines=[1],scope_caveats_not_evidence=['Partial period.'])
    prompt,packet=editorial.recovery('No copied words.'+presentation.GUIDE,data)
    assert packet==data and 'No copied words.' in prompt and ':::visuals' in prompt
    assert ':::visuals' not in editorial.recovery('Write.'+presentation.GUIDE,dict(data,article_only=True))[0]


def test_restricted_or_finishing_turn_cannot_buy_an_editorial_selection():
    r=product.Limits().run()
    r.task.understanding=Understanding(intent='Choose',outcome='Order',depth='Brief',deliverables=['batting_order'])
    r.task.visuals=[dict(kind='lineup',count=1)]
    r.explanation=True
    r.restricted=True
    assert not asyncio.run(editorial.select_order(r,{},None))


def test_shared_mode_moves_into_member_only_without_a_conflict():
    from ballagent.visual_delivery import VisualNeed
    base=dict(kind='lineup',quote='order',mode='proposed',vs='R')
    item,=VisualNeed(**base).members
    assert item.mode=='proposed' and item.vs=='R'
    with pytest.raises(ValueError):
        VisualNeed(**base,members=[dict(mode='recorded')])
    with pytest.raises(ValueError):
        VisualNeed(**base,members=[dict(vs='L')])
    with pytest.raises(ValueError):
        VisualNeed(**{**base,'kind':'team'})


def test_position_group_check_requires_admitted_ids_and_respects_proposed_use():
    from test_presentation import request
    slots='C 1B 2B 3B SS LF CF RF DH'.split()
    rows=[[i+100000,pos] for i,pos in enumerate(slots)]
    table=dict(source='parquet',version=dict(identity_columns={'id':'batter'},dimensions=['id']),
               columns=['id','pos'],rows=rows)
    r=request(table)
    data=dict(analysis_tables=[dict(ref='t0')])
    positions=editorial.candidate_positions(r,data)
    assert positions['t0']['RF']==[100007]
    order=dict(spec=dict(mode='proposed'),records={i:dict(player=pid,position=pos) for i,(pid,pos) in enumerate(rows)})
    assert editorial.consistent(order,positions,'experience')
    order['records'][3]['player']=990000
    assert not editorial.consistent(order,positions,'experience')
    assert editorial.consistent(order,positions,'alignment')
    del order['records'][0]['position']
    assert not editorial.consistent(order,positions,'alignment')
    assert editorial.consistent(order,positions,None)
    table['version']['identity_columns']={}
    assert not editorial.candidate_positions(r,data)
    table['version']['identity_columns']={'id':'batter'}
    r.assessment.refs=[]
    assert not editorial.candidate_positions(r,data)


@pytest.mark.parametrize('values,winner', [([1.25,1.12],0),([2,3],1),([3,3],'tie')])
def test_comparison_direction_names_only_bound_distinct_subjects(values,winner):
    from ballagent.artifacts import comparisons
    table=dict(columns=['pid','rate'],rows=[[400001,values[0]],[400002,values[1]]],
               labels={'400001':'First','400002':'Second'},
               version=dict(dimensions=['pid'],identity_columns={'pid':'pitcher'}))
    check=comparisons({'t0':table})[0]
    assert check['higher_value_row']==winner
    assert check['row1_minus_row0']==pytest.approx(values[1]-values[0])
    assert check.get('higher_value_subject')=={0:'First',1:'Second'}.get(winner)
    del table['version']['identity_columns']
    assert 'higher_value_subject' not in comparisons({'t0':table})[0]


@pytest.mark.parametrize('offered',[True,False])
def test_editorial_identity_requires_an_offered_key_and_normal_compilation(monkeypatch,offered):
    from test_presentation import request
    r=request()
    r.presentation=dict(v=1,request=r.id,items=[])
    keys={'player:400001':'Test Hitter'}
    monkeypatch.setattr(presentation.identity,'options',lambda _:keys)
    data=dict(question='Compare two cases',presentation_options_not_evidence=dict(identity_options=keys))
    packet=product_composer.editorial_packet('A measured difference.',data,[],focus=True)
    async def reply_role(name,prompt,payload,schema,run):
        return schema(feature=['player:400001' if offered else 'player:400002'])
    asyncio.run(product_composer.proofread(r,'A measured difference.',packet,reply_role))
    assert [item['spec']['kind'] for item in r.presentation['items']]==(['identity'] if offered else [])


def test_id_pick_requires_one_actual_row_per_hitter():
    index={'t2':dict(rows=[[i,800000+i,None] for i in range(10)])}
    choice=dict(ref='t2',mode='proposed',player_ids=[800009-i for i in range(9)])
    assert editorial.indexed_choice(choice,index)==dict(ref='t2',mode='proposed',rows=list(range(9,0,-1)))
    for change in [dict(ref='t1'),dict(mode='recorded'),dict(rows=list(range(9))),
                   dict(player_ids=[None]*9),dict(player_ids=[777777]*9)]:
        with pytest.raises(presentation.Rejected):
            editorial.indexed_choice(choice|change,index)
    index['t2']['rows'].append([10,800001,'Also here'])
    with pytest.raises(presentation.Rejected):
        editorial.indexed_choice(choice,index)


def test_prior_edit_requires_a_permutation_then_maps_previous_slots(desk):
    from ballagent import lineups
    from test_presentation import request,views
    names=player_names()
    old=request()
    old.presentation=dict(v=1,request=old.id,items=views(old,dict(kind='lineup',mode='proposed',order=names)))
    r=product.Limits().run()
    r.context.prior_lineup=lineups.proposal_context(old)
    r.context.focus_question='Choose nine.'
    r.explanation=True
    r.task.understanding=Understanding(intent='Reorder',outcome='A swap',depth='Brief',deliverables=['batting_order'])
    catalog=presentation.suggestions(r)[1]
    calls=[]
    async def choose(name,prompt,data,schema,run):
        calls.append(name)
        assert 'prior_proposal' in data['presentation_options_not_evidence']
        if len(calls)==1:return schema(slots=[1]*9)
        assert 'binding_issue' in data
        return schema(slots=list(range(9,0,-1)))
    item,order=asyncio.run(editorial.select_order(r,dict(question='Reverse it.',
        presentation_options_not_evidence=catalog),choose))
    assert calls==['composer']*2
    assert [v['previous_slot'] for v in order['slots']]==list(range(9,0,-1))
    assert [v['name'] for v in order['slots']]==names[::-1]
    assert len(item['records'])==9


def test_ordinal_identity_survives_neutral_alias_with_checked_arms():
    from ballagent import sql_tools
    def lineage(value):
        sql=f"""WITH defense AS (
            SELECT fielder_6 AS member, 'SS' AS pos, COUNT(*) AS n FROM pitches GROUP BY 1
            UNION ALL SELECT {value} AS member,'LF' AS pos, COUNT(*) AS n FROM pitches GROUP BY 1
        ), batting AS (SELECT batter AS member, COUNT(*) AS seen FROM pitches GROUP BY 1),
        candidates AS (SELECT f.member, f.pos, b.seen FROM defense f JOIN batting b ON b.member=f.member)
        SELECT member, pos, seen FROM candidates"""
        return sql_tools.display_bindings(sql_tools.compile_query(sql,'parquet',{'pitches'})[2])
    assert lineage('fielder_7')['identity_columns']=={'member':'player_id'}
    assert not lineage('123456').get('identity_columns')
    assert not lineage('fielder_7 + 1').get('identity_columns')


def test_competition_identifies_clubs_but_only_measured_cards_have_game_scope():
    from ballagent import visual_delivery
    from test_presentation import request
    r=request()
    q='Show the club badge from the World Series in 2021.'
    args=dict(kind='team',quote=q,members=[dict(game_type='W',year=2021)])
    visual_delivery.record(r,q,[visual_delivery.VisualNeed(**args)])
    assert r.task.visuals[0]['members']==[dict(year=2021)]
    q+=' Show hits on each club card.'
    visual_delivery.record(r,q,[visual_delivery.VisualNeed(**args,measures_per_entry=1,measure_quote='Show hits on each club card.')])
    assert r.task.visuals[0]['members'][0]['game_type']=='W'


def test_consolidate_only_unrequested_duplicate_portraits():
    from test_presentation import request
    r=request()
    comparison=dict(spec=dict(kind='players'),records={'t0:1':dict(player=600001)})
    group=dict(spec=dict(kind='identity'),records={'player:600001':dict(player=600001)})
    distinct=dict(spec=dict(kind='identity'),records={'player:600002':dict(player=600002)})
    items=[group,comparison,distinct]
    presentation.consolidate_identities(r,items)
    assert items==[comparison,distinct]
    r.task.visuals=[dict(kind='identity')]
    items.append(group)
    presentation.consolidate_identities(r,items)
    assert items[-1]==group


def test_parenthesized_per_nine_keeps_same_verified_components():
    from test_lineups import measured
    from test_presentation import views
    sql="""SELECT player_id,SUM(outs) AS outs,SUM(strikeouts) AS k,
           (SUM(strikeouts)*27.0)/NULLIF(SUM(outs),0) AS rate
           FROM logs WHERE pitcher_order=1 AND game_type='R' GROUP BY 1"""
    run=measured(sql,'player_id outs k rate',[[812345,54,18,9.]])
    item,=views(run,dict(kind='players',ref='t0',metrics=['rate']))
    assert item['records']['t0:0']['metrics']['m0']['value']==9


def test_positions_are_out_of_scope_for_a_pure_batting_sequence():
    assert editorial.sequence_only(dict(positions=['C'],order=[
        dict(player='Full Name',position='SS'),dict(row=5,ref='t2',position='1B'),'Another Name'
    ]))==dict(order=[dict(player='Full Name'),dict(row=5,ref='t2'),'Another Name'])


def test_failed_transport_keeps_authenticated_starters_with_visible_partial_notice(monkeypatch):
    from ballagent import visual_delivery
    from ballagent.runtime import Stop
    from test_lineups import recorded
    # The isolated synthetic game must have a live Logs grant at composition.
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','1')
    monkeypatch.setenv('BASEBALL_FOUNDATION_LOGS','1')
    sample=recorded()
    r=product.Limits().run()
    r.memory,r.assessment=sample.memory,sample.assessment
    r.task.understanding=Understanding(intent='Starting order',outcome='Record',depth='Brief',deliverables=['recorded_order'])
    r.task.visuals=[dict(kind='lineup',count=1)]
    r.event('objective_terminal',status='supported',reason='sufficient_evidence')
    monkeypatch.setattr(product_composer,'context',lambda q,*_:dict(question=q,basis_lines=[1],visual_refs=[]))
    calls=[]
    async def role(name,prompt,data,schema,run):
        calls.append(schema.__name__)
        if schema is editorial.OrderChoice:
            return schema(selector=dict(kind='lineup',mode='recorded',ref='t0',rows=list(range(8,-1,-1))))
        raise Stop('model_transport_failure')
    text=asyncio.run(product_composer.compose('Actual starting order',r,role))
    assert calls==['OrderChoice','Article']
    assert 'No automatic transport retry' in text.split('Evidence:')[0]
    assert text.startswith(editorial.order_text(r.presentation['items'][0]))
    assert visual_delivery.terminal(r)['reason']=='composition_incomplete'
    assert not telemetry.summary(r)['composed']


def test_wide_split_maximum_is_bound_by_column_and_player():
    from ballagent.artifacts import comparisons
    t=dict(columns=['pid','a','b'],rows=[[10001,3,1],[10002,2,2],[10003,3,0]],
           labels={'10001':'First','10002':'Second','10003':'Third'},
           version=dict(dimensions=['pid'],identity_columns={'pid':'player_id'}))
    a,b=comparisons({'t1':t})
    assert set(a['max_in_returned_rows']['subjects'])=={'First','Third'}
    assert b['max_in_returned_rows']==dict(value=2,subjects=['Second'])


def test_large_variant_groups_check_every_arm_before_offering_positions():
    from test_presentation import request
    from ballagent import sql_tools
    positions=['C','1B','2B','3B','SS','LF','CF','RF']
    query=' UNION ALL '.join(f"SELECT fielder_{j} AS id, '{pos}' AS pos, COUNT(DISTINCT game_pk) AS seen FROM pitches GROUP BY 1"
                              for j,pos in enumerate(positions,2))
    tree=sql_tools.compile_query(query,'parquet',{'pitches'})[2]
    v=sql_tools.display_bindings(tree)
    t=dict(version=v,source='parquet',columns=['id','pos','seen'],
           rows=[[500000+200*j+i,pos,20] for j,pos in enumerate(positions) for i in range(180)])
    data=dict(analysis_tables=[dict(ref='t0')])
    r=request(t)
    assert editorial.candidate_positions(r,data)['t0']['RF'][-1]==501579
    v['variants'][-1]['identity_columns']={}
    assert not editorial.candidate_positions(r,data)


def test_native_batting_credits_are_non_nullable_but_pitching_lines_are_nullable():
    from test_lineups import measured
    run=measured("""SELECT player_id,SUM(COALESCE(hits,0)) AS h,SUM(COALESCE(home_runs,0)) AS hr,
        SUM(COALESCE(outs,0)) AS o,SUM(COALESCE(ab,1)) AS bad FROM logs GROUP BY 1""",
        'player_id h hr o bad',[[500001,100,25,0,400]])
    m=run.memory['native_tables']['t0']['version']['statistical']['metrics']
    assert m.keys()=={'h','hr'}
    assert all(item['batting_credit'] for item in m.values())


def test_review_keeps_effort_after_length_and_with_small_operator_cap():
    from dataclasses import replace
    from ballagent import role_settings
    r=product.Limits().run()
    config=role_settings.resolve('composer','Standard','High')
    packet=dict(counts_to_trace=[],within_card_only=[],check_decision=True)
    def review(profile):
        return role_settings.invocation(profile,'composer',r,packet)
    expected={'thinking':{'type':'enabled'},'reasoning_effort':'max'}
    assert review(config)==review(replace(config,output=512))==expected
    r.event('generation_recovery',role='composer')
    assert review(config)==expected


def test_unknown_optional_category_preserves_literal_requirements_and_valid_roles():
    from ballagent.semantic import Interpretation
    data=dict(intent='Nine',outcome='Propose a batting order',depth='Brief',
              deliverables=['batting_order','other'],fielding='experience',
              requirements=[dict(quote='positions played',evidence='measurement')])
    reading=Interpretation(**data)
    assert reading.deliverables==['batting_order'] and reading.fielding=='experience'
    assert reading.requirements[0].quote=='positions played'
    for bad in [dict(deliverables=['batting_order',9]),dict(requirements=[dict(quote='X',evidence='unknown')]),
                dict(deliverables=['defense']*9),dict(fielding='unknown')]:
        with pytest.raises(ValueError):Interpretation(**(data|bad))


def test_edit_does_not_commission_a_fresh_selection_if_previous_order_was_unavailable():
    r=product.Limits().run()
    r.context.focus_question='An exhibition order'
    r.context.prior=dict(visuals=[dict(kind='lineup')])
    r.explanation=True
    r.task.understanding=Understanding(intent='Edit',outcome='Swap two',depth='brief',deliverables=['batting_order'])
    assert not asyncio.run(editorial.select_order(r,{},None))
    assert r.events[-1]['reason']=='prior order unavailable'


@pytest.mark.parametrize('still_repeated',[False,True])
def test_commentary_cannot_issue_an_independent_second_order(desk,still_repeated):
    r=product.Limits().run()
    names=player_names()
    previews=[]
    r.terminal_snapshot=previews.append
    r.live=previews.append
    async def role(name,prompt,data,schema,run):
        if name=='semantic_interpreter':
            return schema(intent='Order',outcome='Nine',depth='Concise',deliverables=['batting_order'])
        if name=='orchestrator':return schema(action='explain')
        if schema is editorial.NameOrder:
            return schema(names=names)
        assert schema is product_composer.Article
        if not data.get('editorial_retry'):
            return schema(answer='\n'.join(f'{i}. {s}' for i,s in enumerate(reversed(names),1)))
        if still_repeated:
            return schema(answer='\n'.join(f'| {i} | {s} |' for i,s in enumerate(reversed(names),1)))
        return schema(answer='Give the leadoff hitter an extra opportunity.')
    answer=asyncio.run(agent.ask('Choose a fantasy batting order.',run=r,call=role,root=desk))
    item,=r.presentation['items']
    assert answer.startswith(editorial.order_text(item))
    assert ('could not be reconciled' in answer)==still_repeated
    assert ('extra opportunity' in answer)!=still_repeated
    assert '1. '+names[-1] not in str((previews,answer))
    assert not editorial.repeats_order('1. A reason\n2. A tradeoff\n3. The alternative')


def test_ambiguous_name_feedback_identifies_only_the_slot():
    from test_presentation import request
    r=request()
    names=player_names()
    names[5]='Unmatched Name'
    spec=dict(kind='lineup',mode='hypothetical',order=names)
    assert not presentation.compile_views(r,json.dumps(spec),'')['items']
    assert 'slot 6' in r.events[-1]['reason'] and names[5] not in str(r.events)


def test_team_alias_preserves_direct_club_for_identity_but_never_interchanges_sides():
    from ballagent import sql_tools
    for name in ('batting_team','pitching_team'):
        stmt=f'SELECT {name} AS team,COUNT(*) AS n FROM pitches GROUP BY 1'
        def keys(sql):
            return presentation.identity.native_keys(sql_tools.compile_query(sql,'parquet',{'pitches'})[2])
        assert keys(stmt)['club_columns']==dict(team=name)
        assert 'club_columns' not in keys(stmt.replace(' AS team',' AS opponent'))
        assert 'club_columns' not in keys(stmt.replace(name,"'SEA'"))


def test_rank_cutoff_on_same_population_preserves_only_checked_credits():
    from ballagent import sql_tools
    from test_lineups import measured
    from test_presentation import views
    sql="""WITH total AS (
       SELECT player_id, SUM(hits) AS h,SUM(home_runs) AS homers FROM logs WHERE game_type='R' GROUP BY 1
    ), ordered AS (
       SELECT total.*,RANK() OVER (ORDER BY h DESC) AS place,
       ROW_NUMBER() OVER (ORDER BY h DESC,player_id) AS seq FROM total
    ) SELECT place,player_id,h,homers FROM ordered
    WHERE place <= (SELECT MAX(place) FROM ordered WHERE seq=9)"""
    r=measured(sql,'place player_id h homers',[[i,800000+i,105-i,12-i] for i in range(1,10)])
    selector=dict(kind='lineup',ref='t0',mode='proposed',rows=list(range(9)))
    item,=views(r,selector)
    assert len(item['records'])==9
    assert not views(r,selector|dict(metrics=['place']))
    for bad in [sql.replace('seq=9','h=50'),sql.replace('MAX(place)','MAX(seq)'),
                sql.replace('ordered WHERE seq','total WHERE seq'),sql.replace('seq=9','seq=h'),
                sql.replace('SELECT place,player_id,h','SELECT place,player_id,homers AS h')]:
        tree=sql_tools.compile_query(bad,'parquet',{'logs'})[2]
        assert 'statistical' not in sql_tools.display_bindings(tree)


def test_delegated_name_repair_can_only_replace_unresolved_slots(desk):
    names=player_names()
    proposed=names[:]
    proposed[4]='Name Not In Directory'
    r=product.Limits().run()
    r.task.question='Pick an exhibition batting order'
    r.task.understanding=Understanding(intent='Pick',outcome='Order',depth='Brief',
                                     deliverables=['batting_order'],delegated='All hitters')
    r.explanation=True
    r.task.visuals=[dict(kind='lineup',members=[dict(mode='proposed',vs='R')])]
    raw=dict(kind='lineup',mode='hypothetical',order=proposed)
    assert editorial.fantasy_names(r,raw)==['5']
    assert not editorial.fantasy_names(r,raw,{'1':[names[4]]})
    assert not editorial.fantasy_names(r,raw,{'5':[names[0]]})
    calls=[]
    async def role(name,prompt,data,schema,run):
        calls.append(schema)
        if schema is editorial.NameOrder:return schema(names=proposed)
        assert schema is editorial.NameRepairs and data['unresolved_slots']==['5']
        return schema(replacements={'5':['Also Unavailable',names[4]]})
    item,_=asyncio.run(editorial.select_order(r,dict(question=r.task.question),role))
    assert calls==[editorial.NameOrder,editorial.NameRepairs]
    assert [item['records'][k]['name'] for k in item['spec']['refs']]==names
    assert item['spec']['vs']=='R'
    assert proposed[4]=='Name Not In Directory'
    r.task.question='Use Name Not In Directory in the order.'
    assert not editorial.fantasy_names(r,raw,{'5':[names[4]]})


def test_name_correction_preserves_assignments_and_drops_superseded_role_note():
    names=player_names()
    order=[*names[:-1],dict(player='Unresolved Nominee',position='CF',slot=9,role='Pinch runner')]
    raw=dict(kind='lineup',mode='hypothetical',order=order)
    r=product.Limits().run()
    r.task.question='Design an exhibition order with positions.'
    assert editorial.fantasy_names(r,raw)==['9']
    fixed=editorial.fantasy_names(r,raw,{'9':[names[-1]]})
    assert fixed['order'][-1]==dict(player=names[-1],position='CF',slot=9)
    assert not editorial.fantasy_names(r,dict(raw,ref='t0'),{'9':[names[-1]]})


def test_a_carried_unbound_order_and_edit_cannot_be_reinvented_together():
    r=product.Limits().run()
    r.context.focus_question='Choose my nine.'
    r.context.prior=dict(visuals=[dict(kind='lineup')])
    r.task.visuals=[dict(kind='lineup',count=2)]
    assert not asyncio.run(editorial.select_order(r,{},None))
    assert r.events[-1]['reason']=='prior order unavailable'


def test_only_shape_failure_uses_the_existing_order_correction():
    from ballagent.stores import ConversationStore
    from ballagent import visual_delivery
    r=product.Limits().run()
    r.task.question='Choose nine batters.'
    r.task.understanding=Understanding(intent='Pick',outcome='Order',depth='Brief',deliverables=['batting_order'])
    r.explanation=True
    calls=[]
    async def role(name,prompt,data,schema,run):
        calls.append(schema)
        if len(calls)==1:raise model.ResponseSchemaError('model_schema_mismatch')
        return schema(names=player_names())
    item,_=asyncio.run(editorial.select_order(r,dict(question=r.task.question),role))
    assert calls==[editorial.NameOrder]*2
    r.presentation=dict(v=1,request=r.id,items=[item])
    r.task.visuals=[dict(kind='lineup',quote='nine batters',count=1,members=[dict(vs='L')])]
    r.event('objective_terminal',status='explained',reason='explanation')
    r.event('final',method='composer guidance')
    assert visual_delivery.terminal(r)['reason']=='presentation_incomplete'
    store=ConversationStore()
    store.commit('a',r.task.question,r)
    ctx=store.get('a')['conversation_context']
    assert len(ctx['editorial_order']['picks'])==9 and ctx['missing_visuals']==[0]
    assert store.get('b') is None


def test_unavailable_prior_edit_after_missing_visual_interpretation():
    r=product.Limits().run()
    r.context.focus_question='My exhibition team'
    r.context.prior=dict(visuals=[])
    r.task.understanding=Understanding(intent='Edit',outcome='Swap two',depth='brief',
                                     deliverables=['batting_order'],change_hitters=False)
    r.explanation=True
    assert not asyncio.run(editorial.select_order(r,{},None))
    assert r.events[-1]['reason']=='prior order unavailable'


def test_settled_wrong_nested_shape_can_recover_without_replaying_the_input(desk,monkeypatch):
    from ballagent import semantic
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    r=product.Limits().run()
    r.task.question='Select an exhibition order'
    sent=[]
    def server(req):
        sent.append(json.loads(req.content))
        data=dict(intent='Pick',outcome='Sequence',depth='Brief',deliverables=['batting_order'])
        if len(sent)==1:data['visuals']=['private response']
        else:data['visuals']=[dict(kind='lineup',quote='exhibition order')]
        return reply({'choices':[dict(finish_reason='stop',message=dict(content=json.dumps(data)))],
                      'usage':dict(prompt_tokens=200,completion_tokens=60)})
    wire(monkeypatch,server)
    reading=asyncio.run(semantic.interpret(r,{},model.complete))
    assert reading.visuals[0].kind=='lineup' and reading.deliverables==['batting_order']
    assert len(sent)==2 and 'private response' not in str((sent[1],r.events))
    assert product.status(r.limits,r.id)['turn']['unsettled']==0


def test_inline_alternative_order_is_detected_without_blocking_comparisons():
    names=player_names()
    card=dict(records={str(i):{'name':name} for i,name in enumerate(names)})
    other=names[:3]+['Another Hitter','Next Hitter']+names[5:]
    assert editorial.repeats_order('My picks are '+', '.join(other)+'.',card)
    assert editorial.repeats_order('、'.join(reversed(names)),card)
    assert not editorial.repeats_order(', '.join(names[:3])+' are the strongest choices.',card)
    assert not editorial.repeats_order(', '.join(map(str,range(12))),card)
