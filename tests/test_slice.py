import asyncio
from scripted_roles import scripted
import os
from datetime import datetime

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from pydantic import ValidationError

from ballagent.agent import ask, exact
from ballagent.domain import Plan, Scope, Verdict
from ballagent.runtime import Run, Stop


@pytest.fixture
def data(tmp_path):
    rows = [('Vale, Marco',100,'R',2020,'SL',77.), ('Vale, Marco',100,'R',2020,'SL',81.),
            ('Vale, Marco',100,'R',2020,'FF',94.), ('Vale, Marco',100,'W',2020,'SL',88.),
            ('Vale, Marco',100,'R',2019,'SL',42.), ('North, Ray',200,'R',2020,'SL',None)]
    table = pa.Table.from_pylist([dict(player_name=n,pitcher=i,game_type=g,game_date=datetime(y,7,1),pitch_type=p,release_speed=v,release_spin_rate=None) for n,i,g,y,p,v in rows])
    pq.write_table(table,tmp_path/'mlb_statcast_2020.parquet'); return tmp_path


def scope(**changes):
    return Scope(**(dict(player='Marco Vale',year=2020,metric='pitch_speed',competition='regular',pitch='SL') | changes))


def test_exact(data):
    text=exact(scope(),root=data,run=Run()); assert '79.00 mph' in text and '2 measured records' in text and '100' in text
    assert 'no measured values' in exact(scope(player='Ray North'),root=data,run=Run())
    assert 'no matching records' in exact(scope(pitch='CH'),root=data,run=Run())
    assert 'not found' in exact(scope(year=2017),root=data,run=Run())


def test_file_and_identity(data):
    f=data/'mlb_statcast_2020.parquet'; table=pq.read_table(f).to_pylist(); table[1]['pitcher']=113
    pq.write_table(pa.Table.from_pylist(table),f); assert 'ambiguous' in exact(scope(),root=data,run=Run())
    os.symlink(f, data/'mlb_statcast_2021.parquet'); assert 'safely' in exact(scope(year=2021),root=data,run=Run())
    for invalid in [dict(year=True),dict(player='/etc/passwd'),dict(pitch='???'),dict(sql='SELECT')]:
        with pytest.raises(ValidationError): scope(**invalid)


def test_answer_and_partial(data):
    question='Compare Marco Vale and Ray North on recorded 2020 regular season slider speeds.'
    @scripted
    async def call(role,instructions,payload,cls,run):
        if role=='planner': return Plan(lookups=[scope(),scope(player='Ray North')])
        assert payload['results'][0]['value']==79 and payload['question']==question
        return Verdict(findings={'o0':['r0','r1']})
    run=Run(); text=asyncio.run(ask(question,root=data,call=call,run=run)); assert '79.00 mph' in text and 'Ray North' in text and 'no measured values' in text
    assert run.events[-1]['event']=='final'


def test_semantic_veto(data):
    @scripted
    async def call(role,_,payload,cls,run):
        return Plan(lookups=[scope()]) if role=='planner' else Verdict(findings={'July 1 only':[]})
    assert '79.00' not in asyncio.run(ask('Marco Vale on July 1 only',root=data,run=Run(),call=call))


def test_budgets(data,monkeypatch):
    monkeypatch.delenv('DEEPSEEK_API_KEY',raising=False)
    run=Run(); assert asyncio.run(ask('baseball?',root=data,run=run)); assert run.events[-1]['reason']=='model_not_configured'
    assert 'stopped' in exact(scope(),root=data,run=Run(tools_left=0))
    run=Run(tokens_left=1162); run.reserve_send(0,650)
    with pytest.raises(Stop): run.reserve_send(1,1)
