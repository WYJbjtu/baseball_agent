"""Joined game context never changes which table owns a starting slot."""
import pytest

from ballagent import sql_tools


ORDER="""SELECT l.game_pk,l.team,l.lineup_slot,l.player_id,l.is_dh,
    COUNT(*) AS rows_per_participant,SUM(l.hits) AS hits
    FROM logs AS l JOIN games AS g ON g.game_pk=l.game_pk
    WHERE l.lineup_order=1 AND l.game_date=DATE '2024-07-09'
    GROUP BY 1,2,3,4,5"""


def bind(sql):
    tree=sql_tools.compile_query(sql,'parquet',{'logs','games','pitches'})[2]
    return sql_tools.display_bindings(tree)


def test_slot_only_binding_and_verified_join_context():
    stmt="""WITH innings AS (SELECT game_pk,MAX(inning) AS last_inning FROM pitches GROUP BY 1)
        """+ORDER.replace('WHERE','JOIN innings AS i ON l.game_pk=i.game_pk WHERE')
    tree=sql_tools.compile_query(stmt,'parquet',{'logs','games','pitches'})[2]
    assert not sql_tools.private_result(tree,{})
    v=sql_tools.display_bindings(tree)
    b=v['recorded_order']
    assert b['grain']=='logs' and b['metrics']=={} and 'statistical' not in v
    assert b['scope']=={'game_date':'2024-07-09','lineup_order':1}
    assert b['groups']=={k:k for k in ('game_pk','team','lineup_slot','player_id','is_dh')}
    assert v['identity_columns']=={'player_id':'player_id'}
    assert 'recorded_order' not in sql_tools.display_bindings(tree,extract={'aggregate_input':[],'input_grain':'pitch'})


def test_multiplication_never_authorizes_totals_or_gives_game_columns_a_log_identity():
    stmt=ORDER.replace('games AS g','pitches AS g').replace('l.lineup_slot,','l.lineup_slot AS slot,')
    stmt=stmt.replace('1,2,3,4,5','l.game_pk,l.team,l.lineup_slot,l.player_id,l.is_dh')
    v=bind(stmt)
    assert v['recorded_order']['groups']['slot']=='lineup_slot'
    assert 'statistical' not in v and v['recorded_order']['metrics']=={}
    assert 'recorded_order' not in bind(stmt.replace('l.game_pk,','g.game_pk,'))


@pytest.mark.parametrize('original,substitute',[
    ('l.lineup_order=1','g.lineup_order=1'),('l.lineup_order=1','l.lineup_order=2'),
    ('l.lineup_order=1','(l.lineup_order=1 OR l.lineup_order=2)'),
    ('l.lineup_order=1','l.lineup_slot=1'),('l.lineup_order=1','lineup_order=1'),
    ('l.game_pk,','g.game_pk,'),('l.game_pk,','l.game_date,'),
    ('l.team,',"'HOM' AS team,"),('l.team,','g.home_team AS team,'),
    ('l.lineup_slot,','10-l.lineup_slot AS lineup_slot,'),
    ('l.player_id,','g.player_id AS player_id,'),
    ('l.player_id,','l.player_id AS pitcher,'),
    ('l.is_dh,','l.is_dh AS Player_ID,'),
    ('logs AS l','logs AS l(player_id,game_pk)'),
    ('g.game_pk=l.game_pk','g.game_pk=l.player_id'),
    ('g.game_pk=l.game_pk','g.game_pk=g.game_pk'),
    ('JOIN games','FULL JOIN games'),
    ('1,2,3,4,5','ROLLUP(1,2,3,4,5)'),
    ('l.team,l.lineup_slot','l.opponent,l.lineup_slot'),
])
def test_unproven_origins_are_ineligible(original,substitute):
    assert 'recorded_order' not in bind(ORDER.replace(original,substitute))


def test_substitute_rows_require_per_row_order_check():
    stmt=ORDER.replace('l.is_dh,','l.lineup_order,').replace('l.lineup_order=1 AND ','')
    b=bind(stmt)['recorded_order']
    assert b['groups']['lineup_order']=='lineup_order' and 'lineup_order' not in b['scope']
