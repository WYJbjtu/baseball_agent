"""Library layouts share the ordinary evidence and decision boundaries."""
from ballagent import presentation
from test_lineups import recorded, player_names
from test_presentation import native, request, views


def test_player_file_uses_checked_statistic_and_citation():
    table=native('SELECT pitcher, AVG(release_speed) AS v FROM pitches GROUP BY pitcher',
                 'pitcher v',[[123456,93.25]])
    run=request(table)
    selection=dict(kind='players',ref='t0')
    ordinary,profile=views(run,selection,dict(selection,display='profile'))
    assert ordinary['records']==profile['records']
    assert profile['spec']['display']=='profile'
    assert 'display:"profile"' in presentation.suggestions(run)[0]
    table['local_only']=True
    assert not views(run,dict(selection,display='profile'))


def test_order_layout_cannot_change_game_or_supply_a_position():
    run=recorded()
    selection=dict(kind='lineup',mode='recorded',ref='t0')
    ordinary,compact=views(run,selection,dict(selection,display='compact'))
    assert compact['spec']['display']=='compact'
    assert compact['records']==ordinary['records'] and compact['spec']['game']==ordinary['spec']['game']
    assert not views(run,dict(selection,display='alignment',positions=['DH']*9))
    proposal=dict(kind='lineup',mode='hypothetical',order=player_names(),
                  display='alignment',positions=['DH','C','1B','2B','3B','SS','LF','CF','RF'])
    item,=views(request(),proposal)
    assert item['spec']['display']=='alignment'
    assert [item['records'][key]['position'] for key in item['spec']['refs']]==proposal['positions']
    assert not views(request(),dict(proposal,positions=['C']*9))


def test_movement_means_need_same_pitches_and_scope():
    sql="""SELECT pitch_type AS repertoire, AVG(pfx_x) AS horizontal, AVG(pfx_z) AS vertical,
              COUNT(*) AS population FROM pitches
              WHERE pfx_x IS NOT NULL AND pfx_z IS NOT NULL GROUP BY pitch_type"""
    columns='repertoire horizontal vertical population'
    rows=[['FF',-0.61,1.03,31],['SL',0.21,-0.13,26]]
    run=request(native(sql,columns,rows))
    choice=dict(kind='movement',ref='t0')
    assert choice in presentation.selectors(run)
    plot,=views(run,choice)
    assert plot['records']['t0']['mode']=='aggregate'
    assert plot['records']['t0']['pitches'][0]==dict(pitch_type='FF',pfx_x=-0.61,pfx_z=1.03,n=31)
    assert '[1] t0' in plot['records']['t0']['scope']
    assert not views(run,dict(choice,rows=[0]),dict(choice,pitches=rows))
    run.memory['native_tables']['t0']['local_only']=True
    assert not views(run,choice)
    for incompatible in (sql.replace('AND pfx_z IS NOT NULL',''),sql.replace('pfx_z','release_speed'),
                         sql.replace('AVG(pfx_z)','MAX(pfx_z)')):
        assert not views(request(native(incompatible,columns,rows)),choice)
    extra=sql.replace('COUNT(*)','COUNT(pfx_x) AS nx, COUNT(pfx_z) AS nz, COUNT(*)')
    values=[['SL',0.21,-0.13,26,26,26]]
    tab=native(extra,columns.replace('population','nx nz population'),values)
    assert views(request(tab),choice)
    values[0][3]=25
    assert not views(request(tab),choice)
    # Counts happen to be equal but can refer to disjoint non-null sets.
    unpaired="""SELECT pitch_type,AVG(pfx_x) AS x,AVG(pfx_z) AS z,COUNT(pfx_x) AS nx,
                COUNT(pfx_z) AS nz,COUNT(*) AS total FROM pitches GROUP BY pitch_type"""
    assert not views(request(native(unpaired,'pitch_type x z nx nz total',[['FF',0.2,1.05,3,3,6]])),choice)
