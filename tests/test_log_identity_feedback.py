"""Mixed IDs can group rows but cannot establish an MLBAM directory label."""
import pytest

from ballagent import sql_tools
from ballagent.foundation_catalog import LOG_NOTES
from test_presentation import request, views


def parse(stmt):
    return sql_tools.compile_query(stmt,'parquet',{'logs'})[2]


@pytest.mark.parametrize('key',[
    'CAST(player_id AS VARCHAR)',
    'COALESCE(CAST(player_id AS TEXT),retro_id)',
    'CASE WHEN player_id IS NULL THEN retro_id ELSE CAST(player_id AS VARCHAR) END',
])
def test_mixed_keys_get_scope_feedback_without_a_new_grant_or_refusal(key):
    tree=parse(f'''WITH p AS (SELECT {key} AS pid FROM logs)
                   SELECT pid, COUNT(*) AS count_rows FROM p GROUP BY pid''')
    assert not sql_tools.private_result(tree,{})
    result=sql_tools.display_bindings(tree)
    assert not result.get('identity_columns') and not result.get('statistical')
    note=' '.join(sql_tools.method_notes(tree))
    assert 'GROUP BY player_id, retro_id' in note and 'DENSE_RANK' in note
    assert 'directory labels' in LOG_NOTES['player_id']


def test_direct_ranking_retains_native_keys_and_allows_ties():
    tree=parse("""WITH totals AS (SELECT player_id, retro_id, COUNT_IF(hits>=2) AS games,
        COUNT(*) AS appearances FROM logs WHERE game_type='R' AND pa>0 GROUP BY player_id,retro_id)
        SELECT *, DENSE_RANK() OVER (ORDER BY games DESC) AS pos FROM totals""")
    assert not sql_tools.private_result(tree,{})
    result=sql_tools.display_bindings(tree)
    assert result['identity_columns']=={'player_id':'player_id'}
    assert 'mixed player key' not in str(sql_tools.method_notes(tree))
    run=request(dict(source='parquet',years=[2024],version=result,
        columns=['player_id','retro_id','games','appearances','pos'],
        rows=[[101,'example1',12,54,1],[102,'example2',12,61,1],[103,'example3',8,29,2]]))
    chart,=views(run,dict(kind='chart',ref='t0',display='bars',metrics=['games']))
    assert [r['rank'] for r in chart['records'].values()]==[1,1,2]
