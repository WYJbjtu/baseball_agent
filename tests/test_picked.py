"""Exercise the planner's reference on real, separate season files; no network."""
import asyncio
from scripted_roles import scripted
from datetime import date

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent.agent import ask
from ballagent.domain import Plan, Verdict
from ballagent.runtime import Run


def lookup(player,year,metric='pitch_speed'):
    return dict(player=player,year=year,metric=metric,competition='regular')


@pytest.mark.parametrize('case',['verified','candidate','scope veto','id changed','tie','missing','bad reference'])
def test_selected_observation_reaches_final(tmp_path, case):
    for year in (2011,2012):
        table=pa.Table.from_pylist([dict(player_name=name,pitcher=pid,game_date=date(year,8,8),game_type='R',
            release_speed=speed,release_spin_rate=spin) for name,pid,speed,spin in [
                ('Hull, May',18,93.,2205.),('Arco, Flo',23 if case!='id changed' or year==2011 else 41,
                 93. if case=='tie' else None if case=='missing' else 89.,1734.)]])
        pq.write_table(table,tmp_path/f'mlb_statcast_{year}.parquet')
    @scripted
    async def call(role,_,data,cls,run):
        if role=='judge':
            assert data['pick']['subject']==(None if case in ('tie','missing','bad reference') else 1)
            assert data['pick']['lookups']==([] if data['pick']['subject'] is None else [2])
            return Verdict(findings={'o0':[f'r{i}' for i in (range(len(data['results'])) if case!='scope veto' else [0,1])]},verified_pick=case!='candidate')
        if 'results' not in data:
            return Plan(lookups=[lookup('May Hull',2011),lookup('Flo Arco',2011)],revisit=True)
        return Plan(lookups=[lookup(None,2012,'pitch_spin')],pick={'operands':(0,8 if case=='bad reference' else 1),'direction':'lower'})
    run=Run(); answer=asyncio.run(ask('Between May Hull and Flo Arco, which was slower in 2011? Give her 2012 spin.',
                                     run=run,root=tmp_path,call=call))
    assert run.events[-1]['event']=='final' and '93.00 mph' in answer and '2,205.00' not in answer
    assert ('1,734.00 rpm' in answer)==(case=='verified')
    if case in ('verified','scope veto','id changed'):
        assert 'Lower observation: Flo Arco' in answer and {r['player_id'] for r in run.memory['observations']}=={23}
    else:
        assert 'selection is not verified' in answer and 'Lower observation:' not in answer and run.memory is None
    if case=='id changed': assert 'resolved ID differs' in answer and len(run.published)==2
    if case=='candidate': assert len(run.published)==2 and run.selection['rejected']
    if case=='verified':
        @scripted
        async def next_turn(role,_,data,cls,run):
            if role=='judge': return Verdict(findings={'o0':['r0']})
            if data['question'].startswith('What about his'):
                assert {r['player_id'] for r in data['earlier_turn']['observations']}=={23}
                return Plan(lookups=[lookup('Flo Arco',2012)])
            assert 'earlier_turn' not in data
            # Even a stale proposal alongside the explicit replacement is ungrounded.
            return Plan(lookups=[lookup('Flo Arco',2012),lookup('May Hull',2012)])
        for q,value in [('What about his 2012 speed?','89.00 mph'),('What about May Hull in 2012?','93.00 mph')]:
            fresh=Run(); text=asyncio.run(ask(q,run=fresh,root=tmp_path,call=next_turn,previous=run.memory))
            assert value in text and len(fresh.published)==1
