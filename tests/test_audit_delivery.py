"""Reader-visible delivery under failed extensions, never live services."""
import asyncio
import json
import subprocess

import pytest

from ballagent import (agent, answer, duck_worker, lab, model, presentation, product,
                       product_composer, telemetry, visual_delivery)
from test_presentation import native, request
from test_research_desk import desk


def test_real_native_exit_cannot_take_down_assessment_or_synthesis(desk,monkeypatch):
    q='Count the pitches. Compare individual pitchers.'
    run=product.Limits().run()
    run.emit=lambda event:None  # Same lane as the delivery worker
    original=subprocess.Popen
    attempts=[]
    def launch(args,**options):
        if 'ballagent.duck_worker' in str(args):
            attempts.append(args)
            assert 'DEEPSEEK_API_KEY' not in options['env']
            if len(attempts)==2:
                args=[args[0],'-I','-c','import os; os._exit(19)']
        return original(args,**options)
    monkeypatch.setattr(subprocess,'Popen',launch)
    async def role(name,prompt,data,s,r):
        if name=='semantic_interpreter':
            return s(intent=q,outcome='Total and split',depth='Compare',requirements=[
                dict(quote=v,evidence='measurement') for v in ('Count the pitches','Compare individual pitchers')])
        if name=='orchestrator':
            if data['phase']=='initialize':return s()
            assert data['deliverable_now']['admitted_examples_check_scope']['t0']['rows']==[[7]]
            if len(attempts)==1:return s(action='plan',reason='dependent_work')
            return s(action='finalize',reason='no_feasible_path')
        if name=='planner':return s(analysis=r.task.gaps[0])
        if name=='analytics':
            if len(attempts)==2:
                assert 'without a result' in str(data['recent_tools'])
                return s(tool='finish')
            sql='SELECT COUNT(*) AS n FROM pitches' if not r.tables else 'SELECT pitcher,COUNT(*) AS n FROM pitches GROUP BY pitcher'
            return s(tool='execute_sql',years=[2021],sql=sql,complete_on_success=True)
        if name=='judge':return s(findings={'o0':['t0']})
        assert name=='composer' and data['analysis_tables'][0]['rows']==[[7]]
        return s(answer='Seven pitches [1]. The pitcher split is unknown.')
    result=asyncio.run(agent.ask(q,root=desk,run=run,call=role))
    assert result.startswith('Seven pitches') and len(attempts)==2
    stats=telemetry.summary(run)
    assert stats['composed'] and stats['sql_interruptions']==1 and stats['outcome']=='partial'
    assert stats['assessment_count']==1 and list(run.memory['native_tables'])==['t0']


@pytest.mark.parametrize('failed',[False,True])
def test_editor_recovers_interrupted_article_without_echoing_suffix(desk,failed):
    r=product.Limits().run();r.explanation=True
    r.assessment=answer.Assessed([],[],[],[])
    q='Describe a park.';r.task.question=q
    calls=[]
    async def compose(name,prompt,data,s,run):
        calls.append(name)
        if len(calls)==1:
            return s(answer='First paragraph.\n:::visuals\n{"kind":"park","park":"BOS@2025"}\n:::\nNever echo this.')
        assert data['article_only'] and 'Never echo' not in str(data)
        if failed:raise model.ResponseSchemaError('model_schema_mismatch')
        return s(answer='Complete explanation of geometry.')
    result=asyncio.run(product_composer.compose(q,r,compose))
    assert calls==['composer','composer']
    assert result==('First paragraph.' if failed else 'Complete explanation of geometry.')
    assert visual_delivery.delivered(r)=={'park':1}


def test_post_generation_loss_is_not_an_acknowledged_composition():
    r=product.Limits().run()
    r.event('composition',characters=50)
    r.event('objective_terminal',status='partial',reason='worker_unavailable')
    answer.finish(r,'Previously assessed result.','worker_unavailable','assessed fallback')
    summary=telemetry.summary(r)
    assert summary['composition_generated'] and not summary['composed']
    assert summary['delivery_method']=='assessed fallback'


def test_population_hand_is_not_player_identity():
    statement="""SELECT YEAR(game_date) AS season,p_throws,COUNT(*) AS n
        FROM pitches WHERE game_type='R' GROUP BY 1,2"""
    table=native(statement,'season p_throws n',[[2022,'R',7],[2023,'R',8],[2022,'L',4],[2023,'L',6]],(2022,2023))
    run=request(table);q='Chart both pitching hands.'
    need=visual_delivery.VisualNeed(kind='trend',quote=q,members=[dict(role='pitcher',p_throws=h,year=y)
        for h in ('R','L') for y in (2022,2023)])
    visual_delivery.record(run,q,[need])
    run.presentation=presentation.compile_views(run,json.dumps(dict(kind='chart',display='lines',ref='t0',metrics=['n'])),q)
    assert not visual_delivery.outstanding(run)
    run.task.visuals[0]['members'][0]['subject']='A Player'
    assert visual_delivery.outstanding(run)


def test_inline_control_goes_only_to_checked_compiler():
    card='{"kind":"park","park":"BOS@2025"}'
    prose='Early.\n\n'+card+'\n\nLate.'
    for i in range(len(prose)+1):
        assert '{' not in presentation.stream_text(prose[:i])
    for raw in (prose, prose.replace(card,'```json\n'+card+'\n```')):
        body,suffix=presentation.split(raw)
        assert body=='Early.\n\nLate.'
        assert presentation.compile_views(request(),suffix,'Explain')['items'][0]['spec']['team']==111
    assert presentation.split('Early.\n{"kind":"park","kind":')[0]=='Early.'
    assert presentation.split('Prose containing {a, b} and {c, d}.')[1]==''


def test_citation_relation_preserves_both_document_and_explicit_original_kinds():
    r=request();r.task.question='Link the source.'
    for evidence,expected in [('document',{'d'}),('original',{'p','d'})]:
        assert r.task.add(r.task.question,'planner',evidence,relation='citations')
        assert r.task.reading_for('the source')==expected


def test_unavailable_publisher_has_zero_inspected_documents():
    r=request();r.required_publishers=('example.org',)
    async def compose(name,prompt,data,s,run):
        activity=data['research_activity_not_evidence']
        assert not activity['inspected_by_representation'] and activity['searches']==0
        assert 'No external text was inspected' in prompt
        return s(answer='No verification from the requested source.')
    assert 'verification' in asyncio.run(product_composer.compose('Verify.',r,compose))


def test_oversized_optional_inspection_does_not_crowd_out_article():
    from ballagent.prompts import Prompts
    run=product.Limits().run()
    data={'basis_lines':[1],'evidence_lines':[dict(citation=1,evidence='Retained.')],
          'requested_pages':[dict(ref='t1',rows=[['x'*500000]])]}
    out=Prompts(run,None,None).project('composer',data,product_composer.Article)
    assert out['inspection_complete'] and out['requested_pages']==[] and out['basis_lines']==[1]
    assert out['evidence_lines']==data['evidence_lines'] and not run.finalizing_for_capacity


def test_derived_population_ratio_has_exact_operands_without_new_chart_rights():
    sql="""WITH p AS (SELECT game_pk, pitch_type, COUNT(*) OVER(PARTITION BY game_pk) AS n FROM pitches)
        SELECT COUNT(*) AS total, COUNT(pitch_type) AS classified, COUNT(DISTINCT game_pk) AS games,
        1.0 * COUNT(pitch_type)/NULLIF(COUNT(*),0) AS covered FROM p"""
    v=native(sql,'total classified games covered',[[9,6,4,2/3]])['version']
    assert v['projected_arithmetic']['covered']==dict(numerator='classified',denominator='total',multiplier=1)
    assert 'ratio_components' not in v and 'statistical' not in v


def test_named_native_source_survives_wiki_exclusion_without_widening_other_locks(monkeypatch):
    from ballagent import foundation_names, foundation_reader, knowledge_runtime as kr
    for key in ('WEB_ENABLED','RETROSHEET','FOUNDATION_LOGS','FOUNDATION_NAMES'):
        monkeypatch.setenv('BASEBALL_'+key,'1')
    def request_scope(question):
        run=product.Limits().run()
        kr.constrain_request(run,question)
        kr.constrain_request(run,question)
        assert run.context.local_material_excluded and not kr.planner_wiki_allowed(run)
        return run
    r=request_scope('Compare the batting totals from Retrosheet.')
    assert foundation_reader.logs_allowed(r) and foundation_names.enabled(r)
    kr.constrain_sources(r,True,None,None)
    kr.constrain_request(r,'Use Retrosheet.')
    assert not foundation_reader.logs_allowed(r) and not foundation_names.enabled(r)
    for q in ('Read the original Retrosheet website.', 'Use only example.org for Retrosheet totals.',
              'Use only Retrosheet.', 'Search the web and compare with Retrosheet.'):
        assert not foundation_reader.logs_allowed(request_scope(q))
    for key in ('RETROSHEET','WEB_ENABLED','FOUNDATION_LOGS'):
        with monkeypatch.context() as m:
            m.setenv('BASEBALL_'+key,'0')
            assert not foundation_reader.logs_allowed(request_scope('Use Retrosheet.'))
    from ballagent import retrosheet
    for text in ['Use another source, not Retrosheet.', 'Do not use Retrosheet.',
                 'Use Retrosheet without local material.', '不要用 Retrosheet。']:
        r=request_scope(text)
        assert not retrosheet.available(r) and not r.context.named_logs


def test_strike_class_contains_takes_even_without_explicit_rate():
    from ballagent.sql_tools import compile_query,method_notes
    tree=compile_query("SELECT COUNT_IF(type IN ('X','S')) AS n FROM pitches",'parquet',{'pitches'})[2]
    assert any('called strikes' in s for s in method_notes(tree))


def test_delivery_disposition_when_synthesis_fails():
    run=product.Limits().run()
    run.event('objective_terminal',status='supported',reason='requirements_supported')
    run.event('composition_limited',reason='model_schema_mismatch')
    answer.finish(run,'t0 saved.','assessed','native fallback')
    assert visual_delivery.terminal(run)['status']=='partial'
    assert telemetry.summary(run)['stop']=='composition_incomplete'
    assert not telemetry.summary(run)['composed']


def test_unanchored_dependency_cannot_turn_scoped_measurement_into_external_fact(desk):
    r=product.Limits().run()
    q='Count 2021 pitches. Explain the count.'
    async def roles(name,prompt,data,s,run):
        if name=='semantic_interpreter':
            return s(intent=q,outcome='Count',depth='Simple',requirements=[
                dict(quote='Count 2021 pitches',evidence='measurement',temporal='historical'),
                dict(quote='Explain the count',temporal='timeless')])
        if name=='orchestrator':
            if data['phase']=='initialize':return s(external_prerequisite='Check what the database contains')
            return s(action='finalize',reason='sufficient_evidence')
        if name=='planner':return s(analysis=q)
        if name=='analytics':
            return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
        if name=='judge':return s(findings={'o0':['t0'],'o1':['t0']})
        assert name=='composer' and data['analysis_tables']
        return s(answer='Seven recorded decisions [1].')
    assert 'Seven recorded' in asyncio.run(agent.ask(q,root=desk,run=r,call=roles))
    assert not r.external_prerequisite and any(e['event']=='prerequisite_unanchored' for e in r.events)


def test_literal_source_lock_filters_local_fallback_before_dispatch(desk):
    from ballagent import knowledge_runtime, planning
    from ballagent.domain import Plan
    r=product.Limits().run()
    q='Check the results using only record.example. No alternatives.'
    r.task.question=q
    knowledge_runtime.constrain_request(r,q)
    assert r.context.publisher_only
    action=planning.normalize_handoff(Plan(analysis=True),r)
    assert action.research and not action.analysis
    assert not lab.reusable_tables(r,{'native_tables':{'t0':{}}})
    r=product.Limits().run()
    knowledge_runtime.constrain_request(r,'According to record.example, who won? Compare the winner with our archive.')
    assert not r.context.publisher_only and planning.normalize_handoff(Plan(analysis=True),r).analysis


def test_dated_display_name_exception_requires_covered_editorial_identity():
    from ballagent import semantic
    q='What was the team name in Cleveland in 2012? Include its club card.'
    r=product.Limits().run();r.task.question=q
    opening=agent.Opening(action='explain',requirements=[dict(quote=q.split('?')[0],temporal='historical')],
                          visuals=[dict(kind='team',quote='club card')])
    assert semantic.dated_labels_only(r,opening)
    r.task.question=q+' Give a source.'
    assert not semantic.dated_labels_only(r,opening)
    r.task.question=q
    opening.requirements[0]=opening.requirements[0].model_copy(update={'evidence':'measurement'})
    assert not semantic.dated_labels_only(r,opening)


def test_order_identity_and_game_totals_do_not_create_per_batter_stat_debt():
    q='Give the starting lineup and the final score.'
    for scope,expected in [({},None),({'measure_quote':'each AVG'},None),({'measure_quote':'hits'},1)]:
        r=product.Limits().run()
        text=q+(' Include hits on the card.' if expected else '')
        visual_delivery.record(r,text,[visual_delivery.VisualNeed(
            kind='lineup',quote='starting lineup',measures_per_entry=1,**scope)])
        assert r.task.visuals[0].get('measures_per_entry')==expected


@pytest.mark.parametrize('scope',['只用本地逐球数据，对比两个赛季。','仅用本地投球追踪数据，计算均值。',
                                  'Use only the local Statcast pitch data. Compare the hitters.'])
def test_local_observation_lock_excludes_publishers_but_allows_analytics(scope):
    from ballagent import knowledge_runtime, planning, web
    from ballagent.domain import Plan
    r=product.Limits().run()
    knowledge_runtime.constrain_request(r,scope)
    assert not r.context.publisher_only and r.context.publisher_scope==()
    assert not web.available(r) and r.context.local_material_excluded
    assert planning.normalize_handoff(Plan(analysis=True),r).analysis
    knowledge_runtime.constrain_request(r,'Use only the North Shore Daily.')
    assert r.context.publisher_only


def test_unmarked_prose_after_decoded_selector_only_triggers_fresh_draft():
    check=product_composer.misplaced_prose
    obj='{"kind":"board","marks":[]}'
    assert check(obj+'\nAnother case has different strengths.')
    assert check(obj+'\n\n再看另外一个例子。')
    assert not check(obj+'\n'+obj+'\n:::')
    assert not check('{"kind":\nA broken value')


def test_edit_does_not_change_evidence_references_values_rows_or_add_links():
    edit=product_composer.WordingEdit
    apply=product_composer.edit_wording
    phrase='spanning 22 parks'
    original='A contrast '+phrase+' [1].'
    assert apply(original,[edit(before=phrase,after='across parks')],['22'])=='A contrast across parks [1].'
    for replacement in ['spanning 25 parks','[2]','http://example.org',':::visuals','an\nedit']:
        assert apply(original,[edit(before=phrase,after=replacement)],['22'])==original
    for source in [original+original,'| '+original+' |']:
        assert apply(source,[edit(before=phrase,after='across parks')],['22'])==source
    assert apply(original,[edit(before='22 parks',after='parks')],['2'])==original
    assert apply('122 parks',[edit(before='22 parks',after='parks')],['22'])=='122 parks'


def test_editor_preserves_ties_and_distinguishes_measured_sources():
    rows={str(i):dict(name='Batter '+str(i),measurement=dict(source='sample',years=[2020],
          metrics={'m0':dict(column='total',unit='',definition='SUM(hits)',value=n)}))
          for i,n in enumerate((4,9,9,5,4,3,2,1,0))}
    card=dict(spec=dict(kind='lineup',mode='proposed',refs=list(rows)),records=rows)
    metrics,=product_composer.lineup_comparisons([card])
    assert [r['rank'] for r in metrics[0]['descending']]==[1,1,3,4,4,6,7,8,9]
    rows['1']['measurement']['source']='unrelated'
    assert not product_composer.lineup_comparisons([card])


def test_quantity_check_is_optional_and_cannot_invalidate_finished_work():
    check=product_composer.editorial_packet
    data={'analysis_tables':[{'columns':['count'],'rows':[[21]]}]}
    assert not check('There were 21 games.',data,[])
    assert not check('Only 54.1% of pitches.',data,[])
    packet=check('Across 28 venues.',data,[])
    assert packet['counts_to_trace']==['28']
    async def failed(*args):
        raise model.ResponseSchemaError('model_schema_mismatch')
    r=product.Limits().run()
    assert asyncio.run(product_composer.proofread(r,'Original',packet,failed))=='Original'
    assert r.events[-1]['unavailable']


def test_population_only_memory_is_visible_to_interpreter_without_cells():
    from ballagent import semantic
    run=product.Limits().run()
    run.task.question='Compare the same rate with the previous population.'
    ctx={'earlier_turn':{'analytical_focus':{'tables':[dict(years=[2021],source='parquet',
           version={'subjects':[]},rows=[['private-cell']])]}}}
    view=semantic.focus(run,ctx)
    assert view['conversation']['available_prior_measurements']==[dict(years=[2021],source='parquet')]
    assert 'private-cell' not in str(view)


@pytest.mark.parametrize('projection',['v.*','*','tally','v.tally'])
def test_flipped_case_cannot_silently_change_a_window_denominator(projection):
    from ballagent import sql_tools
    stmt=f'''WITH v AS (SELECT stand,COUNT(*) AS tally FROM pitches GROUP BY stand),
             w AS (SELECT {projection}, SUM(tally) OVER () AS TALLY FROM v)
             SELECT tally / TALLY AS share FROM w'''
    with pytest.raises(sql_tools.ToolError,match='same column'):
        sql_tools.compile_query(stmt,'parquet',{'pitches'})
    repaired=stmt.replace('TALLY','population_tally')
    result,relations,_=sql_tools.compile_query(repaired,'parquet',{'pitches'})
    assert 'population_tally' in result and relations=={'pitches'}


def test_explicit_axes_and_order_typography_do_not_change_evidence_anchors():
    from ballagent import visual_delivery as v
    run=product.Limits().run()
    for q,kind,count,expected in [
            ('Give a pair of team badges','team',2,'team'),
            ('Give a 1–9 batting order','lineup',1,'lineup'),
            ('Scatter: average on horizontal and contact on vertical axis','scatter',1,'relationship'),
            ('Scatter: horizontal and vertical pitch locations','scatter',1,'scatter')]:
        v.record(run,q,[v.VisualNeed(kind=kind,quote=q.replace('–','-'))])
        assert run.task.visuals==[dict(kind=expected,quote=q,count=count)]
    v.record(run,'Only a 1–3 list',[v.VisualNeed(kind='lineup',quote='1-9')])
    assert not run.task.visuals


def test_article_citation_strips_mixed_handle_without_authorizing_more_sources():
    assert product_composer.render('Fact [3 t0] [6 p2] or [1]',{'1','3'})=='Fact [3]  or [1]'


def test_numerical_explanation_can_check_work_without_buying_a_second_pass(monkeypatch):
    from ballagent import role_settings
    r=product.Limits().run()
    r.explanation=True
    config=role_settings.settings('composer')
    def policy(q):
        return role_settings.invocation(config,'composer',r,{'question':q})
    assert policy('What is slugging?')['thinking']['type']=='disabled'
    assert policy('Compare 3/15 and 4/19')['reasoning_effort']=='low'
    r.finalizing_for_capacity=True
    assert policy('Compare 3/15 and 4/19')['thinking']['type']=='disabled'


def test_joined_game_key_and_equalities_never_inherit_other_club_or_counts():
    from ballagent import sql_lineage,sql_tools
    def order(condition):
        stmt=f"""WITH picked AS (SELECT game_pk, team, game_date FROM logs)
        SELECT l.game_pk, l.team, l.player_id, l.lineup_slot, COUNT(*) AS n
        FROM logs l JOIN picked p ON {condition}
        WHERE l.lineup_order=1 GROUP BY 1,2,3,4"""
        return sql_lineage.joined_order(sql_tools.compile_query(stmt,'parquet',{'logs'})[2])
    key='l.game_pk=p.game_pk'
    approved=order(key+' AND l.team=p.team AND p.game_date=l.game_date')
    assert approved['scope']=={'lineup_order':1} and approved['metrics']=={}
    for bad in ['l.team=p.team',key+' OR p.team=l.team',key+' AND l.team=p.game_date',
                key+' AND l.game_pk=l.game_pk']:
        assert not order(bad)


def test_readable_math_in_explanation_keeps_unknown_notation():
    render=product_composer.render
    assert render(r'\(5\frac{2}{3}\) IP and \[9\times \text{ER}\div IP\approx2.25\]',set())=='5 2/3 IP and 9× ER÷ IP≈2.25'
    assert render(r'\(\overline{x}\)',set())==r'\(\overline{x}\)'


def test_club_order_stats_cover_full_league_and_preserve_ties():
    from ballagent import artifacts
    rows=[[f'T{i}',i//2] for i in range(30)]
    t=dict(version={'club_columns':{'code':'team'}},columns=['code','v'],rows=rows)
    field='descending_rank_within_output_only'
    aid,=artifacts.comparisons({'t0':t})
    assert aid[field]['T28']==aid[field]['T29']==1 and aid[field]['T26']==3
    rows[-1][0]=rows[0][0]
    assert field not in artifacts.comparisons({'t0':t})[0]


def test_single_assignment_wrapping_preserves_source_scope():
    from ballagent.domain import Strategy
    assert Strategy(analysis=[{'goal':'find eligible candidates'}]).analysis=='find eligible candidates'
    for invalid in [[{'goal':'first'},{'goal':'second'}],{'task':'first','source':'other'},['x','y']]:
        with pytest.raises(ValueError):Strategy(analysis=invalid)


@pytest.mark.parametrize('token',['1.22','1,22','-22','+22','−22'])
def test_editorial_cut_must_respect_whole_number_tokens(token):
    text=token+' runs'
    change=product_composer.WordingEdit(before='22 runs',after='runs')
    assert product_composer.edit_wording(text,[change],['22'])==text


def test_direction_of_like_measures_is_explicit_with_signed_difference():
    from ballagent import artifacts
    names=['a','b']
    v=dict(statistical={'grain':'pitches'},measure_labels=dict.fromkeys(names,'mean speed'),
           units=dict.fromkeys(names,'mph'),measure_filters={'a':{'stand':'L'},'b':{'stand':'R'}})
    tab=dict(columns=names,rows=[[90.02,90],[92,92],[None,91],[89,90]],version=v)
    item,=artifacts.split_checks({'t0':tab})
    assert [(r['row'],r['larger']) for r in item['comparisons']]==[(0,'a'),(1,'equal'),(3,'b')]
    assert item['comparisons'][0]['left_minus_right']==pytest.approx(.02)
    assert not artifacts.split_checks({'t0':tab|{'local_only':True}})
    v['units']['b']='ft'
    assert not artifacts.split_checks({'t0':tab})
