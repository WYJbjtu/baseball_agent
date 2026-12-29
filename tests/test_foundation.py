"""End-to-end private data edition tests; every source observation here is invented."""
import asyncio
import csv
from datetime import UTC, date, datetime
import json
import os
from zipfile import ZipFile

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import (answer, archive, awareness, foundation, foundation_logs, foundation_store as raw,
                       lab, presentation, product, retrosheet, serving, sql_tools)
from ballagent.execution import Execution
from ballagent.foundation_catalog import PITCHES, RELATIONS
from test_presentation import request, views


DAY='2021-04-02'
STAMP=datetime(2021,4,4,tzinfo=UTC)


def observation(pa_number=1, number=1, **extra):
    return dict(game_date=DAY,game_pk=1,game_type='R',home_team='HOM',away_team='VIS',
                inning=1,inning_topbot='Top',pitcher=100,batter=200,player_name='Example, A',
                at_bat_number=pa_number,pitch_number=number,description='ball',events=None,
                on_1b=None,outs_when_up=0,plate_x=None,plate_z=None,pfx_x=None,release_speed=None,
                pitch_type=None,bb_type=None,bat_speed=None,des='do not serve',future_data='opaque') | extra


def observations():
    return [observation(1,2,pitcher=101,batter=201,description='hit_into_play',bb_type='ground_ball',
                        events='single',pitch_type='SI',pfx_x=-.6,on_1b='202.0'),
            observation(2,description='automatic_ball',events='intent_walk',pitcher=101,batter=202),
            observation(3,inning_topbot='Bot',pitcher=200,batter=100,events='strikeout_double_play',
                        description='swinging_strike',pitch_type='CH',plate_x=0.,plate_z=2.,release_speed=80.),
            observation(1,1,pitch_type='FF'),observation(4,inning_topbot='Bot',pitcher=200,events='truncated_pa'),
            observation(game_pk=2,events='catcher_interf',away_team='HOM',home_team='ELSE')]


def store_day(root, rows, stamp=STAMP):
    path=root/'input.csv'
    with path.open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
    return raw.retain(root/'raw',path,rows[0]['game_date'],stamp)


def desk(root):
    run=product.Limits().run()
    run.source_catalog={'archive':awareness.archive_inventory(root),'postgres':{'enabled':False}}
    return Execution(run,root,'',{},False)


def query(w,sql,years=(2021,)):
    return sql_tools.execute('parquet',sql,list(years),{},w)[0]


@pytest.fixture
def staged(tmp_path):
    store_day(tmp_path,observations())
    root=tmp_path/'edition'
    seal=foundation.build(tmp_path/'raw',root,[2021])
    assert seal==foundation.verify(root,tmp_path/'raw')
    return root


def test_private_serving_pair_and_operator_status(staged,tmp_path,monkeypatch):
    from ballagent import api, knowledge_build
    monkeypatch.setattr(os,'environ',dict(HOME=str(tmp_path),BASEBALL_CONFIRM_FAKE_IP='0',
        BASEBALL_FOUNDATION_NAMES='0',BASEBALL_WEB_ENABLED='0',_BASEBALL_ARCHIVE_FALLBACK='/legacy'))
    root=staged.rename(tmp_path/'edition-test')
    db=tmp_path/'knowledge-test.sqlite3'
    manifest=knowledge_build.build(db,root,with_logs=False)
    path=product.directory()/'serving.json'
    path.write_text(json.dumps(dict(BASEBALL_ARCHIVE=str(root),BASEBALL_KNOWLEDGE_DB=str(db),
        BASEBALL_PG_ENABLED='0',BASEBALL_DEEPSEEK_NATIVE_SEARCH='0',BASEBALL_FOUNDATION_NAMES='1',BASEBALL_FOUNDATION_LOGS='1')))
    path.chmod(0o600)
    product.configure_sources()
    assert archive.archive_root()==root and os.environ['BASEBALL_FOUNDATION_NAMES']=='0'
    assert os.environ['BASEBALL_WEB_ENABLED']=='0' and os.environ['BASEBALL_PG_ENABLED']=='0'
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.create_app()),base_url='http://'+api.HOST) as c:
            response=await c.get('/api/status',headers={'X-Baseball-Desk':'1'})
            info=response.json()['capabilities']['serving']
            assert str(tmp_path) not in response.text and info['knowledge_database']==db.name
            assert info['edition']==root.name and info['knowledge_fingerprint']==manifest['fingerprint']
            assert info['seal']==(root/'READY').read_text() and info['pitch_fields']==117
            assert set(info['relations'])=={'pitches',*foundation.DERIVED} and not info['native_search_enabled']
            assert info['statcast_dates']==[DAY,DAY] and info['decisions']==6 and info['games']==2
    asyncio.run(check())
    monkeypatch.setenv('BASEBALL_PG_ENABLED','1')
    with pytest.raises(product.Stop,match='overlapping'):product.configure_sources()
    monkeypatch.setenv('BASEBALL_PG_ENABLED','0')
    store_day(tmp_path,[observation(release_speed=99)],STAMP.replace(day=6))
    other=tmp_path/'other';foundation.build(tmp_path/'raw',other,[2021])
    monkeypatch.setenv('BASEBALL_ARCHIVE',str(other))
    with pytest.raises(product.Stop,match='does not match'):product.configure_sources()
    (other/'READY').unlink()
    with pytest.raises(product.Stop,match='Cannot verify'):product.configure_sources()


def test_recovery_grains_and_private_boundaries(staged,tmp_path):
    w=desk(staged)
    profile=json.loads((staged/'2021.json').read_bytes())
    assert profile['schema_days']['future_data']==1 and profile['non_null']['bat_speed']==0
    assert profile['coverage']['R']['unlocated']==5
    assert profile['checks']['completed']==4 and profile['checks']['multiple_pitchers']==1
    assert profile['checks']['multiple_batters']==1 and profile['checks']['games']==2
    assert set(sql_tools.schema('parquet',[2021],w))==set(PITCHES)
    info=lab.tool(lab.Action(tool='inspect_schema',source='parquet',years=[2021],columns=['bat_speed','spin_axis']),w,{})
    fields=info['coverage_not_evidence'][2021]['selected_fields']
    assert fields['bat_speed']==dict(schema_days=1,non_null=0)
    assert fields['spin_axis']==dict(schema_days=0,non_null=0)
    assert 'future_data' not in str(info) and 'do not serve' not in str(info)
    for relation in foundation.DERIVED:
        description=lab.tool(lab.Action(tool='inspect_schema',query=relation,years=[2021],source='parquet'),w,{})
        assert list(description[relation])==RELATIONS[relation] and description['grain']
        detail=query(w,f'SELECT game_type FROM {relation} LIMIT 2')
        assert not detail['local_only'] and detail['rows'] and all(r==['R'] for r in detail['rows'])
    for sql in ('select max(des) from pitches','select count(future_data) from pitches',
                'select count(*) from __ba_pitches_2021','select * from information_schema.tables',
                "select * from read_parquet('a.parquet')",'select count(*) from logs'):
        with pytest.raises(sql_tools.ToolError):query(w,sql)
    assert query(w,'select count(*),count(plate_x),sum(case when automatic then 1 else 0 end) from pitches')['rows']==[[6,1,1]]
    assert query(w,'select previous_pitch_type, count(*) from pitches where pitch_number=2 group by 1')['rows']==[['FF',1]]
    assert query(w,'''select first_pitcher,pitcher,first_batter,batter,first_on_1b,events,completed,sequence_ok
        from plate_appearances where game_pk=1 and at_bat_number=1''')['rows']==[[100,101,200,201,None,'single',True,True]]
    assert query(w,'select sum(at_bats),sum(walks),sum(strikeouts),sum(hits) from plate_appearances')['rows']==[[2,1,1,1]]
    assert query(w,"select observed_order,pitch_rows,completed_pa from appearances where team='HOM' and game_pk=1 and role='pitcher' order by 1")['rows']==[[1,1,0],[2,2,2]]
    assert query(w,"select role,sum(pitch_rows),sum(completed_pa) from team_seasons group by 1 order by 1")['rows']==[['batter',6,4],['pitcher',6,4]]
    raw_table=query(w,'select plate_x,previous_pitch_type from pitches')
    assert not raw_table['local_only'] and [0.,None] in raw_table['rows']
    sequence=lab.tool(lab.Action(tool='execute_sql',years=[2021],source='parquet',sql="""
        SELECT p.pitch_number, p.pitch_type, p.pfx_x, p.previous_pitch_type,
               LAG(p.pitch_type) OVER (PARTITION BY p.game_pk, p.at_bat_number ORDER BY p.pitch_number) AS prior,
               a.events, a.completed
        FROM pitches p JOIN plate_appearances a USING(game_pk,at_bat_number)
        WHERE p.game_pk=1 AND p.at_bat_number=1 ORDER BY p.pitch_number"""),desk(staged),{})
    assert sequence['complete'] and sequence['rows']==[
        [1,'FF',None,None,None,'single',True],[2,'SI',pytest.approx(-.6),'FF','FF','single',True]]
    received=lab.dispatch(lab.Action(tool='execute_sql',years=[2021],source='auto',
        sql='select a.pitching_team,count(*) as n from plate_appearances a join pitches p on p.game_pk=a.game_pk and p.at_bat_number=a.at_bat_number where a.completed group by 1'),w,{})
    assert sum(r[1] for r in received['rows'])==5
    assert w.run.tables['t0']['version']['relations']==['pitches','plate_appearances']
    assert w.run.tables['t0']['version']['edition_seal']==(staged/'READY').read_text()
    assert 'logs' not in lab.schema_views(w)['parquet']['relations']
    assert w.run.tables['t0']['version']['source_spans_not_census']=={'statcast_R':{2021:[DAY,DAY]}}
    w.run.tables['t0']['lineage']={'postgres':[2021]}
    with pytest.raises(sql_tools.ToolError,match='overlapping'):
        lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],
            sql='select count(*) from games join t0 on home_team=t0.pitching_team'),w,{})


def test_isolated_python_reads_pitch_artifact_and_cannot_touch_storage(staged,tmp_path,monkeypatch):
    from ballagent import processing, sandbox
    if sandbox.health()['state']!='verified isolated interpreter':
        pytest.skip('isolated interpreter unavailable')
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    store=tmp_path/'raw'
    seal=foundation.verify(staged,store)
    original=raw.path_for(store,raw.selection(store,[2021])[2021][0])
    paths=[str(p) for p in (original,staged/'mlb_statcast_2021.parquet',staged/'READY')]
    work=desk(staged)
    detail=lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],
                    sql='SELECT release_speed FROM pitches WHERE release_speed IS NOT NULL'),work,{})
    assert detail['rows']==[[80.]]
    code=f"""for path in {paths!r}:
    for mode in ('rb','r+b'):
        try:
            with open(path,mode):
                raise AssertionError('unexpected host access')
        except OSError:
            pass
result=t0['rows'][0][0] * 1.609344"""
    derived=lab.tool(lab.Action(tool='execute_python',input_artifacts=['t0'],code=code),work,{})
    assert derived['rows']==[[80.*1.609344]] and derived['inputs']==['t0']
    processing.authorize(work.run,dict(analysis_tables=[detail,derived]))
    assert foundation.verify(staged,store)==seal


def test_revision_asof_reuse_recovery_and_seal(tmp_path,monkeypatch):
    store=tmp_path/'raw';old=tmp_path/'old';new=tmp_path/'new'
    first=store_day(tmp_path,observations())
    assert raw.path_for(store,first).read_bytes()==(tmp_path/'input.csv').read_bytes()
    assert first==store_day(tmp_path,observations())
    store_day(tmp_path,[observation(game_date='2022-03-21',game_pk=3)],STAMP)
    original=foundation.build_year; built=[]
    def interrupt(store,dest,year,*args):
        if year==2022: raise InterruptedError
        return original(store,dest,year,*args)
    monkeypatch.setattr(foundation,'build_year',interrupt)
    with pytest.raises(InterruptedError): foundation.build(store,old,[2021,2022])
    assert not old.exists() and (tmp_path/'.old.building/2021.json').exists()
    def counted(store,dest,year,*args):
        built.append(year);return original(store,dest,year,*args)
    monkeypatch.setattr(foundation,'build_year',counted)
    old_seal=foundation.build(store,old,[2021,2022])
    assert built==[2022]
    store_day(tmp_path,[observation(1,2,events='walk')],STAMP.replace(day=6))
    assert raw.selection(store,[2021],STAMP)[2021]==[first]
    foundation.build(store,new,[2021,2022],reuse=old)
    assert built==[2022,2021] and foundation.verify(old)==old_seal
    assert query(desk(new),'select count(*) from pitches',[2021,2022])['rows']==[[2]]
    assert query(desk(new),'select sequence_ok,completed from plate_appearances')['rows']==[[False,True]]
    with pytest.raises(FileExistsError): foundation.build(store,new,[2021])
    (new/'games_2021.parquet').write_bytes((old/'games_2021.parquet').read_bytes())
    with pytest.raises(ValueError,match='checksum'): foundation.verify(new)
    with pytest.raises(sql_tools.ToolError): query(desk(new),'select count(*) from games')
    (new/'games_2021.parquet').unlink();(new/'games_2021.parquet').symlink_to(old/'games_2021.parquet')
    with pytest.raises(sql_tools.ToolError): query(desk(new),'select count(*) from games')
    raw.path_for(store,first).write_bytes(b'broken')
    with pytest.raises(ValueError,match='raw'): foundation.verify(old,store)


def test_daily_cache_query_gate_and_interrupted_copy(tmp_path,monkeypatch):
    store=tmp_path/'raw';cache=tmp_path/'cache';cache.mkdir()
    path=cache/(raw.CACHE+'1617300000.123.parquet')
    pq.write_table(pa.Table.from_pylist([observation()]),path)
    header=path.with_suffix('.cache_record.json')
    url=('/statcast_search/csv?all=true&hfGT=R%7CPO%7CS%7C=&player_type=pitcher&game_date_gt='+DAY+
         '&game_date_lt='+DAY+'&team=&min_pitches=0&min_results=0&group_by=name&sort_col=pitches&'+
         'player_event_sort=h_launch_speed&sort_order=desc&min_abs=0&type=details&')
    def source(s): header.write_text(json.dumps(dict(func=raw.CACHE,args=[s],kwargs={})))
    day=date.fromisoformat(DAY)
    source(url+'team=HOM')
    with pytest.raises(ValueError,match='no eligible'):raw.recover(store,cache,day,day)
    source(url)
    original=raw.write_atomic
    def fail(path,data):
        if 'receipts' in path.parts:raise InterruptedError
        original(path,data)
    monkeypatch.setattr(raw,'write_atomic',fail)
    with pytest.raises(InterruptedError):raw.recover(store,cache,day,day)
    with pytest.raises(ValueError,match='no inputs'):raw.selection(store,[2021])
    monkeypatch.setattr(raw,'write_atomic',original)
    assert raw.recover(store,cache,day,day)==raw.recover(store,cache,day,day)==1
    assert len(list((store/'objects').iterdir()))==1
    assert raw.load(store,raw.selection(store,[2021])[2021][0]).num_rows==1


def test_ambiguous_keys_and_unknown_endings_are_not_manufactured(tmp_path):
    root=tmp_path/'edition'
    store_day(tmp_path,[observation(events='single'),observation(events='single'),
                        observation(2,events='new_category'),observation(3)])
    foundation.build(tmp_path/'raw',root,[2021]);w=desk(root)
    assert query(w,'select count(*) from pitches')['rows']==[[4]]
    assert query(w,'select completed,sequence_ok,events from plate_appearances order by at_bat_number')['rows']==[
        [False,False,None],[False,True,'new_category'],[False,True,None]]
    assert json.loads((root/'2021.json').read_bytes())['unreviewed_events']==['new_category']
    assert query(w,'select count(observed_order) from appearances')['rows']==[[0]]
    assert raw.csv_table(b'pitcher,pitcher\n3,3\n').column_names==['pitcher']
    with pytest.raises(ValueError):raw.csv_table(b'pitcher,pitcher\n3,4\n')
    with pytest.raises(ValueError):store_day(tmp_path,[observation(),observation(game_date='2021-04-03')])
    with pytest.raises(ValueError):store_day(tmp_path,[observation()],STAMP.replace(tzinfo=None))


def test_null_key_remains_raw_but_cannot_be_bound(tmp_path):
    item=store_day(tmp_path,[observation(pitch_number=None)])
    with pytest.raises(ValueError,match='unbindable'):foundation.build(tmp_path/'raw',tmp_path/'bad',[2021])
    assert raw.path_for(tmp_path/'raw',item).exists() and not (tmp_path/'bad').exists()


def test_log_identity_projection_and_controls(staged,tmp_path,monkeypatch):
    register=tmp_path/'register.zip'
    with ZipFile(register,'w') as z:
        for i in '0123456789abcdef':
            z.writestr('release/data/people-'+i+'.csv','key_retro,key_mlbam,irrelevant\n'+
                       ('aaa,100,ignored\naaa,101,no\nbbb,201,x\n' if i=='0' else ''))
    assert foundation_logs._players(register)=={'bbb':201}
    logs=tmp_path/'logs';logs.mkdir()
    table=pa.Table.from_pylist([dict(gid='HOM202104020',team='HOM',player_id=101,retro_id='aaa',
              game_date=date.fromisoformat(DAY),game_pk=1,game_type='R',pitcher_order=2,outs=3)],schema=foundation_logs.LOG_SCHEMA)
    data=table.to_pydict()
    for field in table.schema:
        if data[field.name]==[None] and not field.nullable:
            data[field.name]=['text' if pa.types.is_string(field.type) else False if pa.types.is_boolean(field.type) else 0]
    table=pa.Table.from_pydict(data,schema=table.schema).replace_schema_metadata(dict(
        pitch_file_sha256=raw.digest(staged/'mlb_statcast_2021.parquet'),zip_sha256='a'*64,register_sha256='b'*64,credit=retrosheet.CREDIT))
    pq.write_table(table,logs/'logs_2021.parquet')
    root=tmp_path/'linked';foundation.build(tmp_path/'raw',root,[2021],logs=logs,reuse=staged)
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','1');monkeypatch.setenv('BASEBALL_RETROSHEET','1')
    monkeypatch.delenv('BASEBALL_FOUNDATION_LOGS',raising=False)
    w=desk(root);stmt='select count(*),sum(outs) from logs'
    with pytest.raises(sql_tools.ToolError):query(w,stmt)
    monkeypatch.setenv('BASEBALL_FOUNDATION_LOGS','1')
    assert 'logs' in lab.schema_views(w)['parquet']['relations']
    monkeypatch.setenv('BASEBALL_ARCHIVE',str(root))
    assert serving.describe(w.run)['retrosheet_dates']==[DAY,DAY]
    assert foundation.verify(root,logs=logs)
    with pytest.raises(ValueError,match='register mismatch'):foundation.verify(root,register=register)
    v=lab.tool(lab.Action(tool='execute_sql',years=[2021],source='parquet',sql=stmt),w,{})
    assert v['rows']==[[1,3]] and w.run.tables['t0']['version']['retrosheet']
    assert retrosheet.CREDIT in answer.finish(w.run,'A result','assessed','composer')
    assert query(w,'select player_id from logs')['rows']==[[101]]
    original=lab.Action(tool='execute_sql',years=[2021],source='parquet',
        sql='select gid,retro_id,COUNT(*) as n from logs group by gid,retro_id')
    assert lab.dispatch(original,w,{})['rows']==[['HOM202104020','aaa',1]]
    typo=original.model_copy(update={'sql':"select team,COUNT(*) as n from logs where team='NYA' group by team"})
    assert lab.dispatch(typo,w,{})['retro_team_to_team']['NYA']=='NYY'
    assert lab.schema_views(w)['parquet']['logs_retro_team_to_team']['ARI']=='AZ'
    w.run.context.publisher_scope=('example.org',)
    assert 'logs' not in lab.schema_views(w)['parquet']['relations']
    assert 'logs_retro_team_to_team' not in lab.schema_views(w)['parquet']
    status=serving.describe(w.run)
    assert 'logs' not in status['relations'] and 'retrosheet_dates' not in status
    with pytest.raises(sql_tools.ToolError):query(w,stmt)
    with pytest.raises(sql_tools.ToolError,match='permission'):
        lab.tool(lab.Action(tool='inspect_artifact',input_artifacts=['t0']),w,{})
    memo={'analytical_focus':{'request':'prior'},'native_tables':w.run.tables}
    w.run.tables={};lab.import_tables(w.run,memo);assert not w.run.tables


def test_bounded_observed_register_and_edition_gate(staged,tmp_path,monkeypatch):
    from ballagent.domain import Scope,Missing
    monkeypatch.setenv('BASEBALL_PG_ENABLED','0');monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','0')
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','1')
    source=tmp_path/'source.zip'
    with ZipFile(source,'w') as z:
        for i in '0123456789abcdef':
            z.writestr('edition/data/people-'+i+'.csv','key_mlbam,name_first,name_last,name_suffix\n'+(
                '200,Alex,Zed,\n201,Sam,Foo,\n101,Sam,Foo,\n100,A,Example,\n999,Other,Person,\n' if i=='1' else ''))
    root=tmp_path/'new';foundation.build(tmp_path/'raw',root,[2021],reuse=staged,names=source)
    w=desk(root);w.run.pg_inventory={'state':'disabled'}
    assert foundation.verify(root,register=source)
    assert len(lab.resolve('Sam Foo',w))==2 and not lab.resolve('Other Person',w)
    assert lab.resolve('Alex Zed',w)==[{'name':'Alex Zed','mlbam':200}]
    scope=Scope(player='Alex Zed',year=2021,competition='regular',role='batter',metric='pitch_rows')
    assert archive.lookup(root,scope,w.run).player_id==200
    assert isinstance(archive.lookup(root,scope.model_copy(update={'player':'Sam Foo'}),w.run),Missing)
    assert 'Chadwick' in answer.finish(w.run,'Result','assessed','composer')
    w.run.context.local_material_excluded=True
    assert not lab.resolve('Alex Zed',w)
    with pytest.raises(sql_tools.ToolError):query(w,'SELECT count(*) FROM directory')
    (root/'directory.json').write_bytes(b'{}')
    with pytest.raises(ValueError,match='catalog'):foundation.verify(root)
    with pytest.raises(ValueError,match='directory'):lab.local_names(desk(root))
    (root/'READY').unlink()
    with pytest.raises(ValueError,match='incomplete'):query(w,'select count(*) from pitches')


def test_population_trend_bound_to_physical_year_and_scale(staged,tmp_path):
    store_day(tmp_path,[observation(game_date='2022-03-21',game_pk=3,bb_type='fly_ball')])
    root=tmp_path/'both';foundation.build(tmp_path/'raw',root,[2021,2022],reuse=staged)
    w=desk(root);n="count(*) filter(where bb_type='ground_ball')"
    for num in ('cast('+n+' as double)',n):
        sql=f"select year(game_date) as season,{n} as gb,count(bb_type) as classified, {num}/nullif(count(bb_type),0) as share from pitches where game_type='R' group by 1"
        lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021,2022],sql=sql),w,{})
        run=request(list(w.run.tables.values())[-1]);assert presentation.selectors(run)
        spec=dict(kind='trend',ref='t0',metrics=[dict(column='share',unit='fraction')])
        card,=views(run,spec);points=sorted(card['records'].values(),key=lambda p:p['year'])
        assert [r['metrics']['m0']['value'] for r in points]==[100,0] and points[0]['player'] is None
        assert not views(run,spec|{'role':'batter'}) and not views(run,spec|{'kind':'players'})
        assert not views(run,spec|{'metrics':[dict(column='share',unit='%')]})
        assert not views(run,spec|{'metrics':['classified']})
    filtered=sql.replace("game_type='R'","game_type='R' AND pitch_type='FF'")
    for check in (filtered+' LIMIT 1',filtered.replace("pitch_type='FF'",'pitcher=100'),
                  filtered.replace("game_type='R'","game_type='S'"),sql.replace(n,"count(*) filter(where year(game_date)=2022)")):
        assert 'population_metrics' not in sql_tools.display_bindings(sql_tools.compile_query(check,'parquet',{'pitches'})[2])
    fair=sql.replace("game_type='R'","game_type='R' AND description='hit_into_play'")
    assert sql_tools.display_bindings(sql_tools.compile_query(fair,'parquet',{'pitches'})[2])['filters']['description']=='hit_into_play'


def test_new_native_columns_conflicting_vintages_and_nonfinite_values(tmp_path):
    source=tmp_path/'raw'
    first=store_day(tmp_path,[observation(release_speed=90)])
    store_day(tmp_path,[observation(release_speed=95)],STAMP)
    with pytest.raises(ValueError,match='conflicting'):raw.selection(source,[2021])
    assert raw.load(source,first)['release_speed'][0].as_py()==90
    for bad in (dict(release_speed='NaN'),dict(batter='101.5')):
        item=store_day(tmp_path,[observation(**bad)])
        with pytest.raises(ValueError):raw.load(source,item)
        assert raw.path_for(source,item).exists()
