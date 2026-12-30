"""Role selection and method review on invented, sealed observations."""
import asyncio
from contextlib import contextmanager

import pytest

from ballagent import answer, archive, artifacts, foundation, lab, lineups, planning, populations, sql_tools
from ballagent.domain import Understanding
from test_foundation import desk, observation, staged, store_day
from test_source_handoff import with_log_slots


def submit(work,sql):
    return lab.dispatch(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql=sql),work,{})


def test_repeated_game_scores_are_visible_and_lineup_binding_is_separate(with_log_slots):
    work=desk(with_log_slots)
    keys='gid,game_date,team,lineup_slot,player_id,is_dh'
    async def analyst(role,prompt,data,schema,run):
        assert 'gid, team' in data['logical_schema']['parquet']['game_score']
        if not run.tables:
            scores='runs,against'
            groups=keys+','+scores
        else:
            detail=data['recent_tools'][-1]['result']
            assert len(detail['rows'])==9
            assert len({tuple(r[-3:-1]) for r in detail['rows']})==1
            scores='MAX(runs) AS team_runs,MAX(against) AS opponent_runs'
            groups=keys
        return schema(tool='execute_sql',years=[2021],sql=f"""
            SELECT {keys},{scores},COUNT(*) AS n FROM logs
            WHERE lineup_order=1 GROUP BY {groups} ORDER BY lineup_slot""",complete_on_success=bool(run.tables))
    asyncio.run(lab.analyze('Recorded starters and game score',work,analyst))
    assert work.run.analysis_focus==('t1',)
    table=work.run.tables['t1']
    assert len(table['rows'])==9 and not table.get('local_only')
    assert list(lineups.proposals('t1',table,{}))==[dict(kind='lineup',mode='recorded',ref='t1')]


def test_repeated_scans_leave_validated_stream_cursor_unchanged(staged,monkeypatch):
    original=archive.relation_file
    scans=[]

    @contextmanager
    def checked(*args):
        with original(*args) as (table,stream):
            stream.seek(1)
            yield table,stream
            scans.append(stream.tell())

    monkeypatch.setattr(archive,'relation_file',checked)
    branches=[f"SELECT {i} AS branch,COUNT(DISTINCT game_pk) AS games,COUNT(fielder_{i}) AS seen FROM pitches"
              for i in range(2,10)]
    view=submit(desk(staged),' UNION ALL '.join(branches)+' ORDER BY branch')
    assert view['rows']==[[i,2,0] for i in range(2,10)]
    assert scans and set(scans)=={1}


def test_flexible_defensive_groups_before_selection(tmp_path):
    # 500 has two games at short, one at second (same game as short).
    # 502 hits safely in both trips but has no exposure at either position.
    observations=[]
    for game in (1,2):
        for i,(short,second) in enumerate(((500,501),(500,501),(501,500)),1):
            observations.append(observation(i,game_pk=game,fielder_6=short,fielder_4=second,
                                             release_speed=95))
        for i,pid in enumerate((500,501,502),4):
            observations.append(observation(i,game_pk=game,inning_topbot='Bot',pitcher=102,batter=pid,
                fielder_6=None,fielder_4=None,events='single' if pid==502 or pid==500 and game==1 else 'field_out'))
    observations[8]['fielder_4']=None
    store_day(tmp_path,observations)
    root=tmp_path/'edition'
    foundation.build(tmp_path/'raw',root,[2021])
    work=desk(root)
    work.run.task.understanding=Understanding(intent='An order with defense',outcome='Candidates',
        depth='Evaluate role fit',delegated='Choose hitters',deliverables=['batting_order'])
    keys=lab.schema_views(work)['parquet']['pitches_selection_keys']
    assert keys['defense']['pre_pitch_MLBAM']=={'fielder_4':'2B','fielder_6':'SS'}
    assert 'pitching_roles' not in keys
    positions="""SELECT fielder_6 AS player_id, 'SS' AS pos, COUNT(DISTINCT game_pk) AS seen
        FROM pitches WHERE game_type='R' AND pitching_team='HOM' GROUP BY 1
        UNION ALL SELECT fielder_4 AS player_id, '2B' AS pos, COUNT(DISTINCT game_pk) AS seen
        FROM pitches WHERE game_type='R' AND pitching_team='HOM' GROUP BY 1"""
    ranked=f"""WITH defense AS ({positions}),
        bats AS (SELECT player_id, SUM(hits) AS h, SUM(at_bats) AS ab
          FROM player_seasons WHERE game_type='R' AND role='batter' AND team='HOM'
          GROUP BY player_id HAVING SUM(completed_pa)>=2),
        eligible AS (SELECT b.player_id,p.pos,p.seen,b.h,b.ab,
          ROW_NUMBER() OVER (PARTITION BY p.pos ORDER BY b.h/NULLIF(b.ab,0) DESC,b.player_id) AS place
          FROM bats b JOIN defense p ON b.player_id=p.player_id WHERE p.seen>=2)
        SELECT * FROM eligible ORDER BY pos,place"""
    async def propose(role,prompt,data,schema,run):
        assert 'UNION ALL' in data['if_defensive_coverage_needed_not_evidence']
        return schema(tool='execute_sql',years=[2021],sql=ranked,complete_on_success=True)
    assert asyncio.run(lab.analyze('Find eligible hitters',work,propose)) is None
    tab=work.run.tables['t0']
    assert tab['rows']==[[501,'2B',2,0,2,1],[500,'SS',2,1,2,1],[501,'SS',2,0,2,2]]
    assert tab['version']['identity_columns']=={'player_id':'player_id'}
    assert any('overlap' in s for s in tab['version']['population_checks'])
    assert 'statistical' not in tab['version']
    assert submit(work,'SELECT fielder_4, fielder_6 FROM pitches')['rows']
    alias=submit(work,'SELECT release_speed AS fielder_6, COUNT(*) FROM pitches GROUP BY 1')
    assert alias['rows'] and not alias.get('native_bindings',{}).get('identity_columns')
    assert submit(work,'SELECT fielder_6 AS actor,COUNT(*) FROM pitches GROUP BY 1')['native_bindings']['identity_columns']=={'actor':'fielder_6'}


def cues(sql):
    tree=sql_tools.compile_query(sql,'parquet',sql_tools.BASES)[2]
    return ' '.join(populations.expression_checks(tree))


@pytest.mark.parametrize('stmt,reason',[
    ('SELECT COUNT(pa) FROM logs','including zeros'),
    ('SELECT COUNT(outs>0) FROM logs','false and zero'),
    ('SELECT COUNT(CASE WHEN is_starter THEN 1 ELSE 0 END) FROM logs','false and zero'),
    ('SELECT AVG(CASE WHEN completed THEN 1 END) FROM plate_appearances','skips all failures'),
    ('SELECT SUM(hits)/NULLIF(SUM(hits),0) AS rate FROM player_seasons','Identical'),
    ('SELECT SUM(woba_value)/NULLIF(SUM(woba_denom),0) AS rate FROM pitches','BOTH sums'),
    ('SELECT SUM(COALESCE(woba_value,0)) FROM pitches WHERE woba_denom IS NOT NULL','BOTH sums'),
    ('SELECT SUM(CAST(woba_value AS DOUBLE)) FROM pitches WHERE woba_denom>0 OR events IS NOT NULL','BOTH sums'),
    ('WITH x AS (SELECT SUM(iso_value) AS bases,COUNT(*) AS pa,SUM(strikeouts) AS k FROM plate_appearances) SELECT bases/NULLIF(pa-k,0) FROM x','Strikeouts count as AB'),
    ('SELECT player_id,SUM(outs) FROM logs WHERE NOT is_starter GROUP BY 1','non-pitchers'),
    ('SELECT MAX(player_id),SUM(outs) FROM logs GROUP BY retro_id','verified identity'),
    ('SELECT player_id,SUM(hits) FROM logs WHERE pitcher_order IS NULL GROUP BY player_id','batting credits'),
    ('SELECT player_id,SUM(outs) FROM logs WHERE is_starter=false GROUP BY 1','non-pitchers'),
    ('SELECT player_id,SUM(earned_runs) FROM logs GROUP BY 1 HAVING COUNT_IF(pitcher_order>1)>8','mixed pitching roles'),
    ('SELECT player_id,SUM(outs) FROM logs WHERE pitcher_order IS NOT NULL GROUP BY 1 HAVING COUNT_IF(is_starter)>2','mixed pitching roles'),
    ('SELECT player_id,COUNT_IF(is_starter),SUM(outs) FROM logs GROUP BY 1','mixed pitching roles'),
    ('SELECT SUM(t.strikeouts) FROM player_seasons t JOIN logs l ON t.player_id=l.player_id WHERE l.is_starter','Season totals'),
    ('SELECT AVG(release_speed) FROM pitches JOIN logs ON player_id=pitcher WHERE pitcher_order>1','match outings'),
])
def test_targeted_review_questions(stmt,reason):
    assert reason in cues(stmt)


@pytest.mark.parametrize('stmt',[
    'SELECT SUM(pa),COUNT(*) FROM logs',
    'SELECT SUM(outs) FROM logs WHERE pitcher_order>1',
    'SELECT SUM(outs) FROM logs WHERE pitcher_order IS NOT NULL',
    'SELECT SUM(strikeouts) FROM logs WHERE is_starter',
    'SELECT pitcher_order,SUM(earned_runs) FROM logs GROUP BY 1',
    'SELECT SUM(outs) FILTER (WHERE is_starter),SUM(outs) FILTER (WHERE pitcher_order>1) FROM logs',
    'SELECT SUM(CASE WHEN pitcher_order>1 THEN batters_faced ELSE 0 END) FROM logs',
    'SELECT AVG(CASE WHEN completed THEN 1 ELSE 0 END) FROM plate_appearances',
    'SELECT SUM(woba_value)/NULLIF(SUM(woba_denom),0) FROM plate_appearances WHERE completed AND woba_denom>0',
    'SELECT SUM(COALESCE(woba_value,0)) FILTER (WHERE completed AND woba_denom=1) FROM plate_appearances',
    'SELECT SUM(CASE WHEN woba_denom>0 THEN woba_value ELSE 0 END) FROM plate_appearances',
    'SELECT SUM(iso_value)/NULLIF(SUM(at_bats),0) FROM plate_appearances WHERE completed',
    'SELECT AVG(release_speed) FROM pitches p JOIN logs l ON l.player_id=p.pitcher AND l.game_pk=p.game_pk AND l.team=p.pitching_team WHERE l.pitcher_order>1',
])
def test_split_populations_and_explicit_denominators(stmt):
    assert not cues(stmt)


def test_constant_rate_gets_inspected_before_shortcut_and_unreviewed_fallback(staged):
    work=desk(staged)
    attempted=[]
    async def analyst(role,prompt,data,schema,run):
        attempted.append(data)
        if not run.tables:
            return schema(tool='execute_sql',years=[2021],sql="""
                SELECT batter,COUNT(hits)/NULLIF(COUNT(at_bats),0) AS rate
                FROM plate_appearances WHERE completed GROUP BY 1""",complete_on_success=True)
        assert len(attempted)==2
        old=data['recent_tools'][0]
        assert 'Before finishing' in old['feedback']
        assert any('No variation' in row for row in old['result']['population_checks'])
        assert not answer.native_material(run,provisional=True)
        return schema(tool='execute_sql',years=[2021],sql="""
            SELECT batter,SUM(hits),SUM(at_bats),SUM(hits)/NULLIF(SUM(at_bats),0) AS rate
            FROM plate_appearances WHERE completed GROUP BY 1 ORDER BY 1""",complete_on_success=True)
    asyncio.run(lab.analyze('Observed hits per at bat',work,analyst))
    assert len(attempted)==2 and work.run.analysis_focus==('t1',)
    assert work.run.tables['t1']['rows']==[[100,0,1,0.],[200,0,0,None],[201,1,1,1.],[202,0,0,None]]
    assert planning.table_index(work.run)['t0']['scope_checks']==artifacts.preview('t0',work.run.tables['t0'])['population_checks']
    assert not work.run.tables['t1']['version'].get('review_calculation')


def test_full_results_not_preview_and_source_coverage(staged):
    work=desk(staged)
    view=submit(work,"SELECT pitcher,AVG(release_speed) AS mean_mph FROM pitches GROUP BY 1")
    # All but one group unmeasured warrants inspection, not rejection.
    assert view['rows'] and any('2021-04-02' in msg for msg in view['population_checks'])
    tree=sql_tools.compile_query("SELECT pitcher,AVG(release_speed) FROM pitches GROUP BY 1",'parquet',{'pitches'})[2]
    result=dict(columns=['a','b'],rows=[[i,0] for i in range(100)]+[[100,4]])
    assert not populations.flat_rates(tree,result)


@pytest.mark.parametrize('label',['batting_order','training calendar'])
def test_deliverable_does_not_force_additional_analytics(staged,label):
    work=desk(staged)
    work.run.task.understanding=Understanding(intent='A lineup',outcome='Proposed order',
        depth='Compare',deliverables=[label])
    async def analyst(role,prompt,data,schema,run):
        assert not run.tables
        return schema(tool='execute_sql',years=[2021],complete_on_success=True,
                      sql="SELECT fielder_6, COUNT(DISTINCT game_pk) AS n FROM pitches GROUP BY 1")
    asyncio.run(lab.analyze('Observed position use',work,analyst))
    assert work.run.tables['t0']['rows']
