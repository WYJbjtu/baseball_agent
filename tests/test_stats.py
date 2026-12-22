from datetime import date
from unittest.mock import Mock, MagicMock

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from pydantic import ValidationError

from ballagent.agent import compose, exact
from ballagent.domain import Observation, Scope, Verdict
from ballagent.pg import reader, lookup_pg
from ballagent.runtime import Run, Stop


def spec(**kw):
    return Scope(**(dict(player='Rio Star',year=2020,competition='regular',metric='walks') | kw))


def test_events_and_scope(tmp_path):
    rows=[dict(player_name='Star, Rio',pitcher=4,game_date=date(2020,7,day),game_type='R',events=ev,p_throws='R',stand=side)
          for day,ev,side in [(1,'walk','L'),(1,'intent_walk','L'),(1,'single','R'),(2,None,'L')]]
    pq.write_table(pa.Table.from_pylist(rows),tmp_path/'mlb_statcast_2020.parquet')
    def answer(**kw): return exact(spec(**kw),root=tmp_path,run=Run())
    assert 'walks: 2 observed in 2' in answer(batter_side='L',end='2020-07-01')
    zero=answer(start='2020-07-02'); assert '0 observed in 1' in zero and 'not a verified official total' in zero
    assert 'no matching records' in answer(pitcher_hand='L')
    for bad in [dict(start='2019-12-31'),dict(start='2020-08-01',end='2020-07-01')]:
        with pytest.raises(ValidationError): spec(**bad)


def test_comparison_requires_selected_like_operands():
    a=Observation(spec(metric='pitch_speed',pitch='CH'),4,'archive',88.25,2)
    b=Observation(spec(metric='pitch_speed',pitch='FF'),4,'archive',90.,2)
    assert '+1.75 mph' in compose('Compare', [a,b], Verdict(findings={'Compare':['r0','r1']},difference=[1,0]),Run())
    partial=compose('Compare', [a,b], Verdict(findings={'Compare':['r1']},difference=[1,0]),Run())
    assert '90.00 mph' in partial and '1.75' not in partial and '88.25' not in partial


def test_pg_guard_before_data(monkeypatch):
    driver=pytest.importorskip('psycopg2'); conn=MagicMock(); connect=Mock(return_value=conn); monkeypatch.setattr(driver,'connect',connect)
    monkeypatch.setenv('POSTGRES_PASSWORD','test-only'); monkeypatch.setenv('BASEBALL_PG_ENABLED','1')
    monkeypatch.setenv('PGSERVICE','untrusted')
    with pytest.raises(Stop),reader(Run()): pass
    assert not connect.called
    monkeypatch.delenv('PGSERVICE'); cur=conn.cursor.return_value.__enter__.return_value; cur.fetchone.return_value=(False,)
    with pytest.raises(Stop),reader(Run()): pytest.fail('unguarded cursor')
    assert cur.execute.call_count==1 and connect.call_args.kwargs['user']=='baseball_readonly' and conn.close.called


def test_pg_aggregate_binds_parameters():
    cur=Mock(); cur.fetchone.return_value=(5,0)
    s=spec(role='batter',pitcher_hand='R',start='2020-05-02',pitch='CH'); result=lookup_pg(cur,s,819,Run())
    sql,values=cur.execute.call_args.args; assert 'batter_id=%s' in sql and 'count(*) FILTER' in sql and '2020' not in sql
    assert values==[['walk','intent_walk'],819,'2020-05-02','2020-12-31',['R'],'CH','R']
    assert result.scope is s and result.value==0
