"""Invented two-game series including a switch, zero outs and conflicting start credit."""
from zipfile import ZipFile

import pyarrow.parquet as pq
import pytest

from ballagent import (assignments, credits, foundation, foundation_fielding, foundation_logs,
                       knowledge_runtime, lab, planning, processing, sql_tools)
from test_foundation import desk, observation, store_day
from test_foundation_logs import _inputs, _stage
from test_savant_defense import example, stage


def records():
    data,pitches,pairs=_inputs()
    data.update(teamstats=[],fielding=[])
    for p in data['pitching']:
        context={k:p[k] for k in ('gid','team','date','number','site','gametype','opp','vishome','stattype')}
        field=dict(context,id=p['id'],d_seq=1,d_pos=1,d_ifouts=p['p_ipouts'],d_po=0,d_a=0,d_e=0,d_dp=0,
                   d_tp=0,d_pb='',d_wp='',d_sb='',d_cs='',d_gs=int(p['p_seq']==1))
        lines=data['fielding']
        lines.append(field)
        if not field['d_gs']:continue
        starters=dict(context,start_f1=p['id'])
        for i in range(2,10):
            player=f"bat{p['vishome']}a{i:03}"
            starters[f'start_f{i}']=player
            line=dict(field,d_pos=i,d_ifouts=15 if i in (4,6) else 18,id=player)
            if i==2:line.update(d_pb=1,d_wp=0,d_cs=1,d_sb=1,d_po=18)
            lines.append(line)
            if i in (4,6):
                lines.append(dict(line,d_seq=2,d_ifouts=3,d_pos=10-i,d_gs=int(i==4)))
        data['teamstats'].append(starters)
    pairs.append(('batha004',451))
    return data,pitches,pairs


@pytest.fixture
def linked(tmp_path,monkeypatch):
    for key in ('WEB_ENABLED','RETROSHEET','FOUNDATION_LOGS'):
        monkeypatch.setenv('BASEBALL_'+key,'1')
    data,pitches,pairs=records()
    _,archive,register,logs=_stage(tmp_path,data,pitches,pairs)
    rows=[observation(**dict(p,game_date=str(p['game_date']),fielder_4=451,fielder_6=455)) for p in pitches]
    store_day(tmp_path,rows)
    root=tmp_path/'pitch'
    foundation.build(tmp_path/'raw',root,[2018])
    foundation_logs.build_logs(2018,root/'mlb_statcast_2018.parquet',archive,register,logs)
    base=tmp_path/'base'
    foundation.build(tmp_path/'raw',base,[2018],reuse=root,logs=tmp_path)
    return base


def tool(w,sql):
    return lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2018],sql=sql),w,{})


def test_extension_and_recovery(linked,tmp_path,monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    seal=foundation.verify(linked)
    extended=tmp_path/'extended'
    assert foundation_fielding.extend(linked,tmp_path,extended)==foundation.verify(extended,archives=tmp_path)
    assert foundation.verify(linked)==seal
    w=desk(extended)
    info=lab.tool(lab.Action(tool='list_datasets'),w,{})['possibilities_not_evidence']['parquet']
    assert 'fielding' in info['relations'] and 'savant_defense' not in info['relations']
    assert 'fielding' in info['methods']['direct'] and 'verified starts' not in info['methods'].get('other_source','')
    inspected=lab.tool(lab.Action(tool='inspect_schema',source='parquet',years=[2018]),w,{})
    assert 'fielding' in inspected['possibilities_not_evidence']['direct']
    assert 'fielding_outs' in str(planning.capabilities(w.run,w)[0])
    assert 'unavailable' in lab.tool(lab.Action(tool='describe_field',query='savant_defense.value'),w,{})
    assert 'innings' in lab.tool(lab.Action(tool='describe_field',query='fielding.fielding_outs'),w,{})
    feedback=lab.feedback_schema(lab.schema_views(w),operands=True)['parquet']
    assert 'fielding' in feedback['relations'] and feedback['observed_defense']['pre_pitch_MLBAM']['fielder_6']=='SS'
    desc=lab.tool(lab.Action(tool='inspect_schema',query='fielding',source='parquet',years=[2018]),w,{})
    assert desc['coverage_not_evidence'][2018]['non_null']['passed_balls']==4
    assert 'teamstats' in desc['fields']['started'] and 'Catcher only' in desc['fields']['caught_stealing']
    w.prior_ids['Example Player']=451
    starts=tool(w,"""SELECT player_id, position, started, fielding_outs FROM fielding
                       WHERE player_id=451 ORDER BY gid, position""")
    assert starts['rows']==[[451,'2B',True,15],[451,'SS',False,3]]*2
    assert processing.allowed_table(w.run,w.run.tables[starts['ref']])
    view=tool(w,"""SELECT player_id, position, COUNT(DISTINCT gid) AS games, COUNT_IF(started) AS starts,
                   SUM(fielding_outs) AS workload, SUM(passed_balls) AS pb
                   FROM fielding WHERE player_id IS NOT NULL AND position IN ('2B','SS')
                   GROUP BY player_id,position ORDER BY position""")
    assert view['rows']==[[451,'2B',2,2,30,None],[451,'SS',2,0,6,None]]
    tab=w.run.tables[view['ref']]
    assert assignments.position_groups(tab)=={'2B':[451],'SS':[451]}
    assert set(credits.notices([tab]))=={'retrosheet','register'}
    assert processing.allowed_table(w.run,tab)
    assert tool(w,"""WITH d AS (SELECT gid,retro_team,retro_id,SUM(fielding_outs) AS outs_played
                     FROM fielding GROUP BY 1,2,3)
                     SELECT COUNT(DISTINCT l.gid) AS games,SUM(l.pa) AS pa,SUM(d.outs_played) AS outs_played
                     FROM logs l JOIN d USING (gid,retro_team,retro_id)
                     WHERE l.retro_id='batha004'""")['rows']==[[2,8,36]]
    assert tool(w,"SELECT COUNT_IF(started!=reported_start) AS n,COUNT_IF(fielding_outs=0) AS z FROM fielding")['rows']==[[4,4]]
    other=desk(extended)
    knowledge_runtime.constrain_request(other.run,'Use only the fielding table.')
    assert other.run.context.local_source=='fielding'
    assert tool(other,'SELECT COUNT(*) AS n FROM fielding')['rows']==[[48]]
    with pytest.raises(sql_tools.ToolError):tool(other,'SELECT COUNT(*) AS n FROM logs')
    monkeypatch.setenv('BASEBALL_RETROSHEET','0')
    assert not processing.allowed_table(w.run,tab)
    assert 'fielding' not in lab.schema_views(w)['parquet']['relations']
    with pytest.raises(sql_tools.ToolError):tool(w,'SELECT COUNT(*) AS n FROM fielding')
    assert not lab.reusable_tables(w.run,dict(native_tables=w.run.tables))
    part=extended/'fielding_2018.parquet'
    part.write_bytes(part.read_bytes()+b'!')
    with pytest.raises(ValueError,match='checksum'):foundation.verify(extended)


def test_matching_index_required_even_if_pitches_identical(linked,tmp_path,monkeypatch):
    from ballagent import knowledge_build, serving
    from ballagent.runtime import Stop
    extended=tmp_path/'extended'
    foundation_fielding.extend(linked,tmp_path,extended)
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    for root,other in [(linked,extended),(extended,linked)]:
        db=tmp_path/(root.name+'.sqlite3')
        knowledge_build.build(db,root,with_logs=False)
        monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(db))
        serving.verify_pair(root)
        with pytest.raises(Stop,match='does not match'):serving.verify_pair(other)


@pytest.mark.parametrize('authorized',[True,False])
def test_savant_attachment(linked,tmp_path,monkeypatch,authorized):
    bundle=stage(tmp_path,example(tmp_path,2018,authorized))
    output=tmp_path/'extended'
    if not authorized:
        with pytest.raises(ValueError):foundation_fielding.extend(linked,tmp_path,output,savant=bundle)
        assert not output.exists()
        return
    foundation_fielding.extend(linked,tmp_path,output,savant=bundle)
    w=desk(output)
    view=tool(w,"""SELECT player_id,position,metric,unit,MAX(value) AS oaa,MAX(opportunities) AS n
                   FROM savant_defense GROUP BY 1,2,3,4 ORDER BY player_id""")
    assert view['rows']==[[451,'CF','oaa','outs',-2,41],[455,'CF','oaa','outs',None,0]]
    assert not assignments.position_groups(w.run.tables[view['ref']])
    assert 'savant_defense' in lab.schema_views(w)['parquet']['relations']
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','common')
    assert set(lab.schema_views(desk(output))['parquet']['relations'])=={'logs'}


@pytest.mark.parametrize('defect',['outs','duplicate','unknown','start','catcher','negative','missing'])
def test_source_conflicts(tmp_path,defect):
    data,pitches,pairs=records()
    rows=data['fielding']
    if defect=='outs':rows[1]['d_ifouts']=''
    if defect=='duplicate':rows.append(rows[1])
    if defect=='unknown':rows[1]['id']='blank001'
    if defect=='start':data['teamstats'][0]['start_f3']=rows[1]['id']
    if defect=='catcher':rows[0]['d_pb']=1
    if defect=='negative':rows[1]['d_e']=-1
    if defect=='missing':del rows[1]
    paths=_stage(tmp_path,data,pitches,pairs)
    foundation_logs.build_logs(2018,*paths)
    with ZipFile(paths[1]) as archive,pytest.raises(ValueError):
        foundation_fielding.project(archive,2018,pq.read_table(paths[-1]))
