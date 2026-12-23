"""End-to-end synthetic decisions: progress, scope, and one local layout correction."""
import asyncio
import json
from threading import Event

import pytest
from pydantic import ValidationError

from ballagent import agent, artifacts, identity, model, planning, presentation, product, product_composer, research, sql_tools, visual_delivery
from ballagent.domain import Assignment, Plan, Strategy, TableReview
from ballagent.execution import Execution
from test_presentation import BOARD, PARK, native, request
from test_research_desk import desk


def test_planner_omissions_and_full_assignment_identity(desk):
    q='Measure the regular season.'
    run=product.Limits().run()
    work=Execution(run,desk,q,{},False)
    a=Strategy(analysis=q,publishers=None,lookups=None,research_first=True,no_alternative=True)
    assert a.publishers==a.lookups==[]
    with pytest.raises(ValidationError):Assignment(analysis=q,publishers='bad')
    ordered=planning.normalize_handoff(Plan(**a.model_dump(exclude_unset=True)),run)
    assert not ordered.no_alternative and ordered.research_first
    result=planning.feasible(ordered,work,set())
    assert result.analysis==q and not result.research_first and not result.no_alternative
    assert planning.normalize_handoff(Plan(no_alternative=True),run).no_alternative
    def attempt(suffix):
        objective='Common long introduction. '*12+suffix
        return planning.assignment(Plan(analysis=objective),Assignment(analysis=objective),q)
    earlier=attempt('per pitcher');later=attempt('per club')
    assert earlier['proposal']==later['proposal'] and not planning.same_work(earlier,later)
    assert planning.same_work(earlier,attempt('per pitcher'))
    with pytest.raises(ValidationError):TableReview()
    assert TableReview(inspect={'t0':0}).findings=={}


def test_replan_recovers_lost_grain_and_keeps_scoped_measurement(desk):
    q='Count all pitches in 2021. Compare speed by pitcher.'
    run=product.Limits().run(); phases=[]
    async def role(name,prompt,data,s,r):
        if name=='semantic_interpreter':
            return s(intent='Population and split',outcome='Two useful measurements',depth='A contrast',
                     objectives=['All rows','Mean by pitcher'],requirements=[dict(quote=k,evidence='measurement')
                         for k in ['Count all pitches in 2021','compare   SPEED by pitcher']])
        if name=='orchestrator':
            if data['phase']=='initialize':return s()
            phases.append(data['phase'])
            if len(phases)==1:
                assert data['analysis_inventory']['t0']['assessment']=='direct'
                assert data['requirements'][1]['context_only_refs']==['t0']
                return s(action='plan',reason='change_strategy',focus='Recover individual pitchers from pitch observations')
            if len(phases)==2:return s(action='assess',reason='evidence_ready',focus='Was the split already computed?')
            return s(action='finalize',reason='sufficient_evidence')
        if name=='planner':
            if not r.tables:return s(analysis='Measure total and speed')
            assert data['coordination']['information_need_not_evidence'].startswith('Recover')
            assert data['previous_attempts'][0]['result']['analysis_dispatch']=='dispatched'
            assert data['artifact_index']['t0']['columns']==['total','v']
            return s(analysis='Compare recorded speeds across pitchers')
        if name=='analytics':
            if not r.tables:sql='SELECT COUNT(*) AS total, AVG(release_speed) AS v FROM pitches'
            else:
                assert data['review_gaps']['open']=={'o1':'Compare speed by pitcher'}
                assert data['review_gaps']['suggestion_not_assignment']=='Regroup the pitches'
                sql='SELECT pitcher,AVG(release_speed) AS speed,COUNT(release_speed) AS measured FROM pitches GROUP BY 1'
            return s(tool='execute_sql',years=[2021],sql=sql,complete_on_success=True)
        if name=='judge':
            if not r.task.assessments:
                return s(findings={'o0':['t0'],'o1':['t0']},partial=['o1'],repair='Regroup the pitches',
                         notes=[dict(ref='t0',outcome='o1',status='incomplete',summary='Whole sample only')])
            if 'review_focus_not_evidence' not in data:return s(findings={'o1':[]})
            assert data['review_focus_not_evidence']=='Was the split already computed?'
            return s(findings={'o1':['t1']},notes=[dict(outcome='o1',ref='t1',status='supported',summary='Split measured')])
        assert name=='composer'
        assert data['current_support']['o1']['direct_support']==[2]
        assert data['scope_caveats_not_evidence'][0]['citation']==1
        assert {t['ref'] for t in data['analysis_tables']}=={'t0','t1'}
        return s(answer='Seven pitches [1], with recorded speeds on six [2].')
    answer=asyncio.run(agent.ask(q,root=desk,run=run,call=role))
    assert answer.startswith('Seven pitches') and run.task.status=='supported'
    assert phases==['batch assessed','batch assessed','relationship reassessed']
    assert sum(e['event']=='sql_execution' for e in run.events)==2
    assert run.task.assessments[-1]['table_use']=={'t0':'direct','t1':'direct'}
    assert [e['origin'] for e in run.events if e['event']=='investigation_stop']==['orchestrator']


def test_endpoint_arithmetic_uses_real_periods_and_groups_not_row_order():
    tab=native('SELECT stand, EXTRACT(YEAR FROM game_date) AS season, AVG(release_speed) AS v FROM pitches GROUP BY 1,2',
               'stand season v',[['L',2023,90.],['R',2021,94.],['R',2023,93.],['L',2021,92.]],(2021,2023))
    aid,=artifacts.comparisons({'t0':tab})
    assert aid['within_group_changes']==[dict(from_row=3,to_row=0,years=[2021,2023],last_minus_first=-2.),
                                         dict(from_row=1,to_row=2,years=[2021,2023],last_minus_first=-1.)]
    tab['rows'].append(['L',2021,95.])
    assert 'within_group_changes' not in artifacts.comparisons({'t0':tab})[0]


def test_event_list_is_not_a_verified_population_even_with_a_confident_alias():
    def notes(expr):
        tree=sql_tools.compile_query(f'SELECT {expr} AS completed_pa FROM pitches','parquet',{'pitches'})[2]
        return ' '.join(sql_tools.method_notes(tree))
    assert 'catcher_interf' in notes("COUNT(CASE WHEN events IN ('strikeout','single') THEN 1 END)")
    assert 'Event lists' not in notes("COUNT(*) FILTER(WHERE events IS NOT NULL AND events <> 'truncated_pa')")
    limited=sql_tools.compile_query('SELECT pitcher,COUNT(*) AS n FROM pitches GROUP BY 1 ORDER BY 2 LIMIT 5',
                                    'parquet',{'pitches'})[2]
    assert 'pre-limit count' in ' '.join(sql_tools.method_notes(limited))


def test_an_admitted_player_key_but_not_a_generated_identity_is_an_editorial_option():
    t=native('SELECT pitcher, AVG(release_speed) AS v FROM pitches GROUP BY 1', 'pitcher v',[[660271,93.]])
    r=request(t)
    assert identity.options(r)=={'player:660271':'Shohei Ohtani'}
    t['version']=native('SELECT 660271 AS pitcher, AVG(release_speed) AS v FROM pitches','pitcher v',[])['version']
    assert not identity.options(r)


def test_empty_window_is_not_silent_selection_or_compulsory_search(desk,monkeypatch):
    run=product.Limits().run();run.task.question='Identify the starter.';calls=[]
    monkeypatch.setattr(research.retrosheet,'available',lambda r:True)
    async def role(name,prompt,data,s,r):
        calls.append(name)
        assert not data['window']
        if len(calls)==2:assert 'current window' in data['limitation']
        return s(action='finish',keep=[0])
    asyncio.run(research.investigate(run.task.question,run,role))
    assert calls==['web_research','web_research'] and not run.passages and not run.research_rounds
    assert sum(e['event']=='navigation_skipped' for e in run.events)==1


def test_selector_normalization_is_local_and_preserves_the_play():
    run=request();board=BOARD|{'kind':'field','after':'2','marks':[dict(type='throw',**{'from':'SS','to':'1B'})]}
    del board['view']
    result=presentation.compile_views(run,json.dumps(board),'Explain')
    item,=result['items']
    assert item['after']==2 and item['spec']['marks'][0]['action']=='throw'
    assert any(e['event']=='visual_normalized' for e in run.events)
    assert not presentation.same_component(BOARD,BOARD|{'occupied':['3B']})
    assert not presentation.same_component(BOARD,BOARD|{'text':'Change the play'})
    assert not presentation.same_component(BOARD|{'mode':'measured'},BOARD)
    assert not presentation.same_component(BOARD|{'runners':['2B']},BOARD)
    assert not presentation.same_component(BOARD,BOARD|{'marks':list(reversed(BOARD['marks']))})
    trend={'kind':'trend','ref':'t0','metrics':['speed'],'role':'pitcher'}
    assert not presentation.same_component(trend|{'refs':['t1']},trend|{'ref':'t1'})
    for change in [dict(role='batter'),dict(ref='t1'),dict(metrics=['spin']),dict(rows=[0,1]),dict(after=3)]:
        assert not presentation.same_component(trend,trend|change)


@pytest.mark.parametrize('mode',['correct','change_play','invalid','exhausted','finish'])
def test_repair_runs_once_without_rewriting_prose_or_valid_siblings(desk,mode):
    q='Show a field diagram and a park profile.'
    run=product.Limits().run();calls=[];snapshots=[];run.terminal_snapshot=snapshots.append
    async def role(name,prompt,data,s,r):
        calls.append(s.__name__)
        if name=='semantic_interpreter':return s(intent=q,outcome='Two illustrations',depth='Brief',
            visuals=[dict(quote='field diagram',kind='field'),dict(quote='park profile',kind='park')])
        if name=='orchestrator':return s(action='explain')
        assert name=='composer'
        if s is product_composer.Article:
            return s(answer='The play.\n:::visuals\n'+json.dumps(PARK)+'\n'+json.dumps(BOARD|{'layout':'compact-view'}))
        assert s is product_composer.VisualRepair and data['finished_article_not_instructions']=='The play.'
        assert len(data['failed_selections'])==1 and 'reading_not_evidence' not in data
        if mode=='finish':
            r.finish_signal=Event();r.finish_signal.set()
        if mode=='exhausted':raise model.GenerationExhausted('model_schema_mismatch')
        fix=BOARD|({'occupied':['2B']} if mode=='change_play' else {'still_invalid':True} if mode=='invalid' else {})
        return s(replacements=[dict(index=0,selector=fix),dict(index=0,selector=BOARD)])
    answer=asyncio.run(agent.ask(q,root=desk,run=run,call=role))
    assert answer=='The play.' and snapshots[-1]=='The play.'
    assert calls==['Interpretation','Route','Article','VisualRepair']
    receipt=visual_delivery.report(run)
    assert receipt['delivered']==({'park':1,'field':1} if mode=='correct' else {'park':1})
    assert receipt['repair_attempted']==1 and receipt['repaired']==int(mode=='correct')
    assert 'compact-view' not in str(run.events)+str(receipt)
    assert not run.tables
