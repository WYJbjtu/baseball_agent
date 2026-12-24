"""Synthetic native shortlists: ID labels, eligibility evidence and permissions are distinct."""
import asyncio
from zipfile import ZipFile

import pytest

from ballagent import artifacts, foundation, identity, lab, planning, sql_tools
from ballagent.domain import Understanding
from ballagent.sql_lineage import id_columns
from test_foundation import desk, observation, store_day
from test_presentation import request, views


@pytest.fixture
def candidates(tmp_path,monkeypatch):
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','0')
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','1')
    rows=[observation(i,batter=pid,events=event,age_bat=age,stand=side,p_throws='L',away_team='LAD')
          for i,(pid,event,age,side) in enumerate([(90000101,'single',22,'R'),(90000101,'strikeout',22,'L'),
                  (90000102,'field_out',25,'L'),(90000103,'single',None,'R')],1)]
    store_day(tmp_path,rows)
    source=tmp_path/'source.zip'
    with ZipFile(source,'w') as z:
        for i in '0123456789abcdef':
            z.writestr(f'example/data/people-{i}.csv','key_mlbam,name_first,name_last,name_suffix\n'+(
                '90000101,Pat,Fox,\n90000102,Pat,Fox,\n' if i=='0' else ''))
    root=tmp_path/'edition';foundation.build(tmp_path/'raw',root,[2021],names=source)
    w=desk(root);w.run.pg_inventory={'state':'disabled'}
    return w


COHORT="""SELECT player_id AS actor, team, SUM(completed_pa) AS observed
    FROM player_seasons WHERE game_type='R' AND role='batter'
    GROUP BY 1,2 ORDER BY observed DESC, actor"""


def sql(w,stmt):
    return lab.dispatch(lab.Action(tool='execute_sql',source='parquet',sql=stmt,years=[2021]),w,{})


def test_duplicate_names_and_missing_age_are_not_absent_candidates(candidates):
    w=candidates
    schema=lab.schema_views(w)['parquet']
    keys=schema['pitches_selection_keys']
    assert 'age_bat' in keys['batter'] and 'age_bat' not in keys['no_observed_values']
    assert keys['no_observed_values']['age_pit']==[2021]
    w.question='Pick a batter with multiple completed plate appearances. Compare recorded batting sides.'
    w.run.task.understanding=Understanding(intent=w.question,outcome='Observed cases',depth='Explain',delegated='Which batter')
    async def analyst(role,prompt,data,schema,run):
        assert role=='analytics'
        if not run.tables:return schema(tool='execute_sql',years=[2021],sql=COHORT)
        sample=data['selection_context']['t0']
        assert sample==planning.table_index(run)['t0']['sample_keys_not_eligibility']
        assert sample[0]['mlbam']==90000101 and sample[0]['label']==sample[1]['label']
        # Investigate a case by the actual membership key, not the shared label.
        return schema(tool='execute_sql',years=[2021],complete_on_success=True,sql="""
            SELECT p.batter, p.stand, MAX(p.age_bat) AS age, COUNT(*) AS decisions
            FROM pitches p JOIN t0 ON p.batter=t0.actor WHERE t0.observed>=2 AND p.game_type='R'
            GROUP BY 1,2 ORDER BY 2""")
    assert asyncio.run(lab.analyze(w.question,w,analyst)) is None
    cohort=artifacts.preview('t0',w.run.tables['t0'])
    assert cohort['rows']==[[90000101,'LAD',2],[90000102,'LAD',1],[90000103,'LAD',1]]
    assert cohort['directory_labels']=={'90000101':'Pat Fox','90000102':'Pat Fox'}
    t=w.run.tables['t0']
    assert t['version']['register_identity'] and not t['version'].get('role_columns')
    assert lab.candidate_sample(t)==[{'row':0,'column':'actor','mlbam':90000101,'label':'Pat Fox'},
                                    {'row':1,'column':'actor','mlbam':90000102,'label':'Pat Fox'},
                                    {'row':2,'column':'actor','mlbam':90000103}]
    run=request(t)
    assert identity.options(run)=={'player:90000101':'Pat Fox','player:90000102':'Pat Fox',
                                   'team:LAD':'Los Angeles Dodgers'}
    assert views(run,dict(kind='identity',refs=['player:90000101','team:LAD']))
    assert not views(run,dict(kind='players',ref='t0'))  # ID alone isn't a measured role
    case=artifacts.preview('t1',w.run.tables['t1'])
    assert case['rows']==[[90000101,'L',22,1],[90000101,'R',22,1]]
    assert case['directory_labels']=={'90000101':'Pat Fox'}
    assert w.run.tables['t1']['inputs']==['t0']
    w.run.context.local_material_excluded=True
    with pytest.raises(sql_tools.ToolError,match='permission'):
        lab.tool(lab.Action(tool='inspect_artifact',input_artifacts=['t0']),w,{})
    memo={'analytical_focus':{'request':'old'},'native_tables':w.run.tables}
    w.run.tables={};lab.import_tables(w.run,memo);assert not w.run.tables


def test_directory_failure_preserves_aggregate_and_private_rows_stay_private(candidates):
    w=candidates
    private=sql(w,'SELECT player_id FROM player_seasons')
    assert private['access'] and not lab.candidate_sample(w.run.tables['t0'])
    assert 'directory_labels' not in private and '90000101' not in str(private)
    (w.root/'directory.json').write_bytes(b'{}')
    result=sql(w,COHORT)
    assert result['rows'][0]==[90000101,'LAD',2] and 'directory_labels' not in result
    assert any(e['event']=='identity_labels_unavailable' for e in w.run.events)


def test_verified_key_survives_ranking_but_not_arbitrary_projection():
    def version(stmt):
        tree=sql_tools.compile_query(stmt,'parquet',{'pitches','player_seasons','appearances','team_seasons','logs'})[2]
        return sql_tools.display_bindings(tree)
    for projection in ('actor','*'):
        ranked=version(f'WITH candidates AS ({COHORT}) SELECT {projection}, RANK() OVER (ORDER BY observed DESC) AS pos FROM candidates')
        assert id_columns({'version':ranked})=={'actor'}
    neutral=version('SELECT batter AS player_id, COUNT(*) AS n FROM pitches GROUP BY 1')
    assert neutral['identity_columns']=={'player_id':'batter'}
    for source in ('appearances','player_seasons','logs'):
        assert version(f'SELECT player_id,COUNT(*) AS n FROM {source} GROUP BY 1')['identity_columns']=={'player_id':'player_id'}
    for stmt in ["SELECT 90000101 AS player_id, 'LAD' AS team, COUNT(*) AS n FROM appearances",
                 'SELECT SUM(completed_pa) AS player_id FROM player_seasons',
                 'SELECT 90000101 AS pitcher,pitcher,COUNT(*) AS n FROM pitches GROUP BY 2',
                 'SELECT SUM(player_id) AS player_id FROM appearances',
                 'SELECT team AS player_id, COUNT(*) FROM team_seasons GROUP BY team',
                 'WITH x AS (SELECT 90000101 AS player_id, COUNT(*) AS n FROM appearances) SELECT player_id FROM x',
                 'WITH x(player_id,n) AS (SELECT team,COUNT(*) FROM appearances GROUP BY 1) SELECT player_id FROM x',
                 'SELECT player_id FROM appearances UNION ALL SELECT 90000101 AS player_id FROM team_seasons']:
        meta=version(stmt)
        assert not id_columns({'version':meta}) and not meta.get('club_columns')


def test_admitted_case_not_hidden_behind_larger_candidate_table(candidates):
    w=candidates;sql(w,COHORT)
    case=w.run.tables['t0'];before=case['rows']
    population=[[90000200+i,'LAD',2] for i in range(80)]
    run=request({**case,'rows':population,'labels':{str(pid):f'Example {pid}' for pid,_,_ in population}})
    run.memory['native_tables']['t1']={**case,'rows':before[:1]}
    run.memory['analytical_focus']['tables'].append({'ref':'t1','citation':2})
    run.assessment.table_lines+=(('t1',2),)
    run.assessment.basis_lines+=(1,)
    run.analysis_focus=('t1',)
    assert 'player:90000101' not in identity.options(run)
    run.assessment.refs.append('t1')
    options=identity.options(run)
    assert len(options)==60 and options['player:90000101']=='Pat Fox'
