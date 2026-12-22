import asyncio
from scripted_roles import scripted
from datetime import date
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from ballagent import agent,archive
from ballagent.domain import Plan, Ranking, Verdict
from ballagent.runtime import Run


def spec(**opts):
    return Ranking(scope=dict(player=None,year=2010,metric='pitch_speed',pitch='CU',competition='regular',batter_side='L'),**(dict(minimum=2,direction='highest',limit=2)|opts))


def partition(root,tie=False):
    rows=[]
    for pid,name,values in [(5,'Ash, Lee',[80.,82.,None]),(6,'Oak, Flo',[80.,82.] if tie else [78.,82.]),(7,'Sun, Bo',[99.])]:
        for speed in values:rows.append(dict(player_name=name,pitcher=pid,release_speed=speed,game_date=date(2010,5,12),game_type='R',pitch_type='CU',stand='L'))
    for k,v in [('game_date',date(2009,5,12)),('game_type','W'),('stand','R'),('pitch_type','SL')]:rows.append(rows[0]|{k:v,'release_speed':110.})
    pq.write_table(pa.Table.from_pylist(rows),root/'mlb_statcast_2010.parquet',row_group_size=2)


@pytest.mark.parametrize('tie',[False,True])
def test_rank_keeps_population_and_qualification(tmp_path,tie):
    partition(tmp_path,tie);run=Run();text=agent.exact(spec(),root=tmp_path,run=run)
    assert [r['player_id'] for r in run.published]==[5,6] and [r['samples'] for r in run.published]==[2,2]
    assert 'Archive rank 1 of 2' in text and ('2 tied at this value' in text)==tie and '99.00' not in text and '≥2 measured records' in text
    assert [r['ranking']['position'] for r in run.published]==([1,1] if tie else [1,2])
    rows,gap=archive.rank(tmp_path,spec(minimum=4),Run());assert not rows and 'minimum' in gap
    assert not agent.rank_reference(run.published,'For the first-ranked pitcher') if tie else agent.rank_reference(run.published,'For the second-ranked pitcher')[0]['player_id']==6
    with pytest.raises(ValueError):spec(minimum=0)


def test_rank_followup_requires_unique_identity_and_new_data(tmp_path):
    partition(tmp_path)
    @scripted
    async def call(role,_,data,cls,run):
        if role=='judge':return Verdict(findings={data['question']:[f'r{i}' for i in range(len(run.results))]})
        if data['question']=='Rank the top two':return Plan(rank=spec())
        prior=data.get('earlier_turn');assert bool(prior)==('second-ranked' in data['question']);return Plan(lookups=[spec().scope.model_copy(update={'player':'Flo Oak','pitch':'SL'})])
    run=Run();asyncio.run(agent.ask('Rank the top two',root=tmp_path,run=run,call=call));assert len(run.memory['observations'])==2
    for q,expected in [('For the second-ranked pitcher, give his slider speed',False),('What was his speed?',True)]:
        turn=Run();text=asyncio.run(agent.ask(q,root=tmp_path,run=turn,previous=run.memory,call=call));assert ('did not obtain a matching observation' in text)==expected
        if not expected:assert 'Flo Oak' in text and 'no matching records' in text


def test_rank_ref_cannot_fall_back_to_other_player_or_recomputed_leader(tmp_path):
    partition(tmp_path);first=Run();agent.exact(spec(),root=tmp_path,run=first)
    @scripted
    async def wrong(role,_,data,cls,run):
        if role=='planner':return Plan(rank=spec(),lookups=[spec().scope.model_copy(update={'player':'Lee Ash'})])
        return Verdict(findings={'spin':['r0','r2']})
    for rows in (Run().next_turn()['observations'],first.published[:1],first.published):
        out=Run();text=asyncio.run(agent.ask('For the second-ranked pitcher what was his spin?',root=tmp_path,run=out,call=wrong,previous={'question':'top two','observations':rows}));assert not out.published and 'Lee Ash' not in text


def test_identical_fractional_values_remain_tied_at_different_denominators(tmp_path):
    rows=[dict(player_name=name,pitcher=pid,release_speed=85.1,pitch_type='CU',stand='L',game_type='R',game_date=date(2010,5,12)) for pid,name,n in [(3,'B, Lee',5),(4,'C, Flo',6)] for _ in range(n)]
    pq.write_table(pa.Table.from_pylist(rows),tmp_path/'mlb_statcast_2010.parquet',row_group_size=3)
    r=Run();agent.exact(spec(),root=tmp_path,run=r);assert [v['ranking']['tied'] for v in r.published]==[2,2] and not agent.rank_reference(r.published,'first-ranked')


def test_named_group_not_a_population_rank(tmp_path):
    partition(tmp_path)
    @scripted
    async def call(role,_,data,cls,run):
        if role=='planner':return Plan(lookups=[spec().scope.model_copy(update={'player':s}) for s in ('Lee Ash','Flo Oak','Bo Sun')])
        return Verdict(findings={'all three':['r0','r1','r2']})
    run=Run();text=asyncio.run(agent.ask('Give all three: Lee Ash, Flo Oak and Bo Sun.',root=tmp_path,run=run,call=call));assert len(run.published)==3 and 'Archive rank' not in text
