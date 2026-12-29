"""Offline release, source-scope and permission checks on the invented doubleheader."""
import json

import pytest

from ballagent import (foundation_store, knowledge_build, knowledge_runtime, lab, mart as maintenance,
                       mart_release, mart_schema, processing, product, serving, sql_tools)
from test_foundation import desk
from test_mart_sql import mart


def test_sealed_selection_and_writer_lock(mart,tmp_path,monkeypatch):
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    index=tmp_path/'knowledge-test.sqlite3'
    knowledge_build.build(index,mart,with_logs=False)
    private=product.directory()
    setup={k:'0' for k in serving.OFF} | {k:'1' for k in serving.SWITCHES}
    setup.update(BASEBALL_ARCHIVE=str(mart),BASEBALL_KNOWLEDGE_DB=str(index))
    foundation_store.write_atomic(private/'serving.json',json.dumps(setup).encode())
    inputs=(tmp_path/'raw',tmp_path,tmp_path/'register.zip')
    with maintenance.writer(private):
        with pytest.raises(BlockingIOError):
            mart_release.switch(mart,index,inputs)
    assert serving.local_defaults()==setup
    mart_release.switch(mart,index,inputs)
    selected=serving.local_defaults()
    assert selected['BASEBALL_KNOWLEDGE_SHA256']==foundation_store.digest(index)
    assert json.loads(index.with_suffix('.verified.json').read_bytes())['edition']==(mart/'READY').read_text()
    other=tmp_path/'other.sqlite3'
    knowledge_build.build(other,with_logs=False)
    with pytest.raises(ValueError,match='dictionary revision'):
        mart_release.switch(mart,other,inputs)
    assert serving.local_defaults()==selected
    with pytest.raises(ValueError,match='retained'):
        mart_release.switch(mart,other,inputs,rollback=True)


def test_mart_permissions_and_catalog(mart,monkeypatch):
    for flag in ('WEB_ENABLED','FOUNDATION_LOGS','FOUNDATION_NAMES','RETROSHEET'):
        monkeypatch.setenv('BASEBALL_'+flag,'1')
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    work=desk(mart)
    def select(source):
        return lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2018],
                                    sql='SELECT count(*) AS n FROM '+source),work,{})
    from ballagent import assignments
    from ballagent.domain import PlanningContext
    request=PlanningContext(dataset='parquet',years=[2018],fields=['player_pitching_seasons.era'])
    result=knowledge_runtime.planner_context(request,work,{})
    assert 'earned_runs' in result['definitions_not_availability']['player_pitching_seasons.era']
    fields=lab.tool(lab.Action(tool='list_datasets'),work,{})['possibilities_not_evidence']['parquet']
    assert 'innings' in fields['relation_columns']['player_pitching_seasons']
    grouped=lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2018],
                      sql='SELECT player_id,position,sum(fielding_outs) AS workload FROM player_fielding_seasons WHERE player_id IS NOT NULL GROUP BY player_id,position'),work,{})
    assert 451 in assignments.position_groups(work.run.tables[grouped['ref']])['SS']
    for name in mart_schema.FIELDS:
        view=select(name)
        assert processing.allowed_table(work.run,work.run.tables[view['ref']])
        assert work.run.tables[view['ref']]['version']['retrosheet']
    work.prior_ids['Example Player']=451
    raw=lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2018],
                            sql='SELECT player_id,display_name FROM player_identities WHERE player_id=451'),work,{})
    assert raw['rows']==[[451,'Example Player']]
    assert processing.allowed_table(work.run,work.run.tables[raw['ref']])
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','0')
    assert not processing.allowed_table(work.run,work.run.tables[raw['ref']])
    with pytest.raises(sql_tools.ToolError):
        select('player_identities')
    knowledge_runtime.constrain_request(work.run,'Use only the player_batting_seasons table.')
    assert set(lab.schema_views(work)['parquet']['relations'])=={'player_batting_seasons'}
    assert select('player_batting_seasons')['rows']
    with pytest.raises(sql_tools.ToolError):
        select('logs')
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','common')
    work=desk(mart)
    assert set(lab.schema_views(work)['parquet']['relations'])=={'logs'}
    with pytest.raises(sql_tools.ToolError):
        select('player_batting_seasons')
