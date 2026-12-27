"""Final bindings under editorial and presentation errors, without live model calls."""
import asyncio
import json
from fractions import Fraction

import pytest

from ballagent import answer, artifacts, presentation, product_composer, visual_delivery
from ballagent.domain import ProductVerdict
from test_presentation import native, request, views, PARK
from test_research_desk import desk
from test_workbench_lineage import workbench, sql


@pytest.mark.parametrize('sort,ranked',[
    ('speed DESC',True),('speed DESC, pitcher',False),('spin DESC',False)
])
def test_badge_stays_on_the_ranked_measure_only(sort,ranked):
    query=f"""WITH a AS (SELECT pitcher,AVG(release_speed) AS speed, COUNT(release_speed) AS n,
        AVG(release_spin_rate) AS spin,COUNT(release_spin_rate) AS m FROM pitches GROUP BY pitcher)
        SELECT *, DENSE_RANK() OVER (ORDER BY {sort}) AS pos FROM a"""
    tab=native(query,'pitcher speed n spin m pos',
               [[123456,98.,10,2300.,10,1 if 'speed' in sort else 2],
                [654321,96.,15,2400.,15,2 if 'speed' in sort else 1]])
    run=request(tab)
    for view in (dict(kind='players'),dict(kind='chart',display='bars')):
        item,=views(run,dict(view,ref='t0',metrics=['speed']))
        assert ('rank' in item['records']['t0:0'])==ranked
    if ranked:
        assert 'dense rank on speed (high first)' in artifacts.display('t0',dict(tab,inputs=[]),1200)


def test_card_uses_checked_scale_and_rejects_inconsistent_operands():
    table=native("""SELECT pitcher,COUNT_IF(stand='L') AS left_n,COUNT(*) AS n,
                   COUNT_IF(stand='L')/NULLIF(COUNT(*),0) AS rate FROM pitches GROUP BY pitcher""",
                 'pitcher left_n n rate',[[123456,3,8,.375]])
    card=dict(kind='players',ref='t0',metrics=[dict(column='rate',unit='fraction')])
    run=request(table)
    item,=views(run,card)
    metric=item['records']['t0:0']['metrics']['m0']
    assert (metric['value'],metric['unit'])==(37.5,'%')
    table['rows'][0][1]=4
    assert not views(run,card)


def test_scoped_receipts_match_separate_bar_panels_without_splitting_one_panel_in_two():
    table=native("""SELECT pitch_type, stand, COUNT(*) AS n FROM pitches GROUP BY 1,2""",
                 'pitch_type stand n',[['SI','L',10],['SI','R',16],['CH','L',13],['CH','R',21]])
    run=request(table)
    run.task.visuals=[dict(kind='bars',count=2,members=[dict(pitch_type='SI'),dict(pitch_type='CH')])]
    selector=dict(kind='chart',ref='t0',display='bars',metrics=['n'])
    def deliver(*charts):
        run.presentation=presentation.compile_views(run,'\n'.join(json.dumps(obj) for obj in charts),'')
        return visual_delivery.report(run)
    assert not deliver(dict(selector,rows=[0,1]),dict(selector,rows=[2,3]))['missing']
    assert deliver(selector)['missing']=={'bars':1}
    assert deliver(dict(selector,rows=[0,1]),dict(selector,rows=[0,1]))['missing']=={'bars':1}


def test_bound_native_renderer_repairs_one_component_without_buying_a_call_or_losing_siblings():
    table=native("""SELECT game_year,pitch_type,AVG(release_speed) AS v,COUNT(release_speed) AS n
                   FROM pitches WHERE game_type='R' GROUP BY 1,2""",
                 'game_year pitch_type v n',[[y,k,93.,10] for y in (2021,2022) for k in ('FF','SI')],(2021,2022))
    run=request(table)
    failures=[]
    selector=dict(kind='trend',ref='t0',metrics=['v'],after=1)
    run.presentation=presentation.compile_views(run,json.dumps(PARK)+'\n'+json.dumps(selector),'',failures=failures)
    assert len(run.presentation['items'])==1 and failures[0]['checked_alternative']['display']=='lines'
    async def no_send(*args):
        pytest.fail('no model needed to repeat a checked equivalent selector')
    asyncio.run(product_composer.repair_views(run,'','',failures,{},no_send,0))
    receipt=visual_delivery.report(run)
    assert receipt['repaired']==receipt['repair_attempted']==1
    assert receipt['delivered']=={'park':1,'trend':1}


def test_bad_secondary_selector_omits_its_paragraph_not_the_article_or_chart(desk):
    work=workbench(desk)
    run=work.run
    sql(work,'SELECT pitcher,AVG(release_speed) AS mph,COUNT(release_speed) AS n FROM pitches '
             "WHERE game_type='R' GROUP BY 1 ORDER BY pitcher")
    answer.assess(work.question,[],ProductVerdict(findings={'o0':['t0']}),run)
    run.event('objective_terminal',status='supported',reason='requirements_supported')
    async def compose(role,prompt,data,schema,r):
        assert schema is product_composer.Article
        return schema(answer='The two means are 80 and 83 mph [1].\n\nUnsupported {{pair:t9:0}}.\n\n'
                            'The higher group has two readings [1].\n:::visuals\n'+
                            json.dumps(dict(kind='chart',display='bars',ref='t0',metrics=['mph'])))
    article=asyncio.run(product_composer.compose(work.question,run,compose))
    assert 'Unsupported' not in article and '{{pair' not in article
    assert run.delivered_summary==article.split('\n\nEvidence:')[0]
    assert 'The two means are 80 and 83 mph [1].' in article and 'two readings' in article
    assert visual_delivery.delivered(run)=={'bars':1}
    assert visual_delivery.terminal(run)['reason']=='comparison_incomplete'


def test_targeted_gap_review_uses_native_measurement_and_selected_chart_rows():
    tab=native("""SELECT game_year,COUNT_IF(stand='L') AS l,COUNT(*) AS n,
                   COUNT_IF(stand='L')/NULLIF(COUNT(*),0) AS r FROM pitches GROUP BY game_year""",
               'game_year l n r',[[2021,4,11,4/11],[2022,1,9,1/9]],(2021,2022))
    run=request(tab)
    tab['inputs']=[]
    run.tables={'t0':tab}
    run.event('visual_context',role='composer',tables=['t0'],catalog=True)
    data=dict(question='Quantify the gap.',analysis_tables=[artifacts.preview('t0',tab)])
    item,=views(run,dict(kind='chart',display='bars',ref='t0',metrics=['r']))
    expected=float(100*(Fraction(4,11)-Fraction(1,9)))
    assert not product_composer.point_gap_checks(f'Down {expected:.2f} pp.',data,run)
    packet=product_composer.editorial_packet('Down 2.53 percentage points.',data,[item],run=run)
    assert packet['point_gaps_to_trace']==['2.53']
    assert packet['visual_bindings']==[dict(component='chart',selected_rows_and_columns={'t0:0':['r'],'t0:1':['r']})]
    run.assessment.refs.clear()
    assert not product_composer.point_gap_checks('Down 2.53 pp.',data,run)


@pytest.mark.parametrize('rewrite',['prose','duplicate','failed','mixed'])
def test_real_composer_projection_passes_checked_gap_to_existing_editor_and_delivers_repair(rewrite):
    from ballagent import product, prompts
    query="""SELECT game_year,COUNT_IF(stand='L') AS l,COUNT(*) AS n,
             COUNT_IF(stand='L')/NULLIF(COUNT(*),0) AS r FROM pitches GROUP BY game_year"""
    tab=dict(native(query,'game_year l n r',[[2021,4,11,4/11],[2022,1,9,1/9]],(2021,2022)),
             inputs=[],code=query)
    subject=request(tab)
    run=product.Limits().run()
    run.memory=subject.memory
    run.assessment=subject.assessment
    run.tables={'t0':tab}
    run.terminal_snapshot=lambda _:None
    calls=[]
    chart=dict(kind='chart',display='bars',ref='t0',metrics=['r'])
    async def edit(role,prompt,data,schema,r):
        packet=prompts.Prompts(run,None,{}).project(role,data,schema)
        calls.append(schema.__name__)
        if schema is product_composer.Proofread:
            assert packet['point_gaps_to_trace']==['2.53']
            assert packet['visual_bindings'][0]['selected_rows_and_columns']=={'t0:0':['r'],'t0:1':['r']}
            group=packet['analysis_tables'][0]['checked_comparisons'][0]['groups'][0]
            assert group['second_minus_first']==float(100*(Fraction(1,9)-Fraction(4,11)))
            return schema(redraft='contradiction')
        if packet.get('editorial_retry'):
            if rewrite=='mixed':
                return schema(answer='Down 25.25 percentage points [1].\n:::visuals\n'+json.dumps(PARK))
            assert packet['article_only']
            assert packet['visual_bindings'][0]['selected_rows_and_columns']=={'t0:0':['r'],'t0:1':['r']}
            if rewrite=='failed':
                from ballagent.runtime import Stop
                raise Stop('model_transport_failure')
            return schema(answer='Down 25.25 percentage points [1].'+
                          ('\n:::visuals\n'+json.dumps(chart) if rewrite=='duplicate' else ''))
        return schema(answer='Down 2.53 percentage points [1].\n:::visuals\n'+json.dumps(chart)+
                      ('\n'+json.dumps(PARK) if rewrite=='mixed' else ''))
    article=asyncio.run(product_composer.compose('Quantify the gap.',run,edit))
    assert calls==['Article','Proofread','Article']
    if rewrite=='failed':
        assert 'Down 2.53' not in article and 'admitted' in article
    else:
        assert article.startswith('Down 25.25 percentage points [1].')
    expected={'bars':1,'park':1} if rewrite=='mixed' else {'bars':1}
    assert visual_delivery.delivered(run)==expected
    assert len(run.presentation['items'])==len(expected)


def test_measured_team_and_lineup_report_only_native_row_and_metric_handles():
    from test_lineups import measured, recorded
    run=measured("""SELECT team, SUM(hits) AS h, SUM(at_bats) AS ab FROM team_seasons
                    WHERE game_type='R' AND role='batter' GROUP BY team""",
                 'team h ab',[['CWS',32,99],['BOS',20,96]])
    card=views(run,dict(kind='team',team='BOS',year=2024,ref='t0',row=1,metrics=['h','ab']))
    assert product_composer.checked_components(card)==[
        dict(component='team',selected_rows_and_columns={'t0:1':['h','ab']})]
    order=views(recorded(),dict(kind='lineup',mode='recorded',ref='t0',metrics=['h']))
    assert product_composer.checked_components(order)==[
        dict(component='lineup',selected_rows_and_columns={f't0:{i}':['h'] for i in range(9)})]


def test_elapsed_optional_edit_cannot_discard_finished_prose():
    from ballagent import product
    run=product.Limits().run()
    run.assessment=request().assessment
    run.explanation=True
    run.terminal_snapshot=lambda _:None
    async def edit(role,prompt,data,schema,r):
        assert schema is product_composer.Article
        run.seconds=-1
        return schema(answer='Recommendation. '+('Evidence. '*140)+'Final choice.')
    text=asyncio.run(product_composer.compose('Discuss.',run,edit))
    assert text.endswith('Final choice.') and len(text)>1200
    assert len(run.delivered_summary)<=1200
    assert run.delivered_summary.startswith('Recommendation.') and run.delivered_summary.endswith('Final choice.')


def test_filtered_denominators_agree_from_source_rows_through_chart_and_prose(desk):
    import pyarrow.parquet as pq
    from ballagent import prompts
    rows=pq.read_table(desk/'mlb_statcast_2021.parquet').to_pylist()
    run_work=workbench(desk)
    run=run_work.run
    query="""SELECT pitcher, COUNT_IF(pitch_type='FF') AS selected, COUNT(*) AS total,
             COUNT_IF(pitch_type='FF')/NULLIF(COUNT(*),0) AS rate
             FROM pitches WHERE game_type='R' {} GROUP BY pitcher ORDER BY pitcher"""
    expected=[]
    for i,clause in enumerate(('', 'AND pitch_type IS NOT NULL')):
        sql(run_work,query.format(clause))
        # Synthetic directory fixture. Never derive production labels by parsing prose.
        run.tables[f't{i}']['labels']={str(r['pitcher']):r['player_name'] for r in rows}
        values=[]
        for pitcher in sorted({r['pitcher'] for r in rows}):
            chosen=[r for r in rows if r['pitcher']==pitcher and r['game_type']=='R'
                    and (not clause or r['pitch_type'] is not None)]
            values.append(Fraction(sum(r['pitch_type']=='FF' for r in chosen),len(chosen)))
        expected.append(100*(values[1]-values[0]))
    assert expected==[0,Fraction(-50,3)]
    answer.assess(run_work.question,[],ProductVerdict(findings={'o0':['t0','t1']}),run)
    run.terminal_snapshot=None
    async def edit(role,prompt,data,schema,r):
        packet=prompts.Prompts(run,None,{}).project(role,data,schema)
        blocks=[]
        selectors=[]
        for i,view in enumerate(packet['analysis_tables']):
            series,=view['checked_comparisons']
            group,=series['groups']
            assert group['second_minus_first']==float(expected[i])
            assert group['higher']==('tie' if i==0 else 'first')
            blocks.append(('All decisions' if i==0 else 'Classified only')+' '+group['insert'])
            selectors.append(json.dumps(dict(kind='chart',ref=view['ref'],metrics=['rate'],display='bars')))
        return schema(answer='\n\n'.join(blocks)+'\n:::visuals\n'+'\n'.join(selectors))
    article=asyncio.run(product_composer.compose(run_work.question,run,edit))
    assert 'Δ 0 pp) [1]' in article and 'Δ -16.6667 pp) [2]' in article
    first,second=run.presentation['items']
    assert first['records']['t0:0']['values'][0]['counts']['denominator']==4
    assert second['records']['t1:0']['values'][0]['counts']['denominator']==3
