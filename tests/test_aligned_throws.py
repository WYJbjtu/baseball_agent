"""Explicit schematic alignment preserves role choice and game chronology."""
import pytest

from ballagent import presentation
from test_presentation import request, views, BOARD, PARK


RELAY = dict(type='relay', points=['F7','H'], via='F6',fraction=.6)


@pytest.mark.parametrize('kind,legs',[('relay',2),('cutoff',1)])
@pytest.mark.parametrize('source,via,target',[('LF','SS','3B'),('CF','F4','2B'),('RF','F3','H')])
def test_aligned_options_use_choice_and_actual_origin(kind,legs,source,via,target):
    board=dict(BOARD,marks=[dict(type='move',points=[source,[85,245]]),
                            dict(type=kind,points=[source,target],via=via,fraction=.38),
                            dict(type='move',points=[via,'1B'])])
    spec=views(request(),board)[0]['spec']
    move,approach,*others=[m for m in spec['marks'] if m.get('action')]
    *throws,later=others
    assert len(throws)==legs
    start=throws[0]['points'][0]
    end=throws[-1]['points'][1]
    pivot=approach['points'][1]
    assert start==move['points'][1]==[85,245]
    assert end=={'H':[0,0],'3B':[-63.64,63.64],'2B':[0,127.28]}[target]
    assert pivot==pytest.approx([a+.38*(b-a) for a,b in zip(start,end)])
    assert later['points'][0]==pivot
    if legs==2:
        assert throws[0]['points'][1]==throws[1]['points'][0]==pivot
    assert spec['mode']=='illustrative' and spec['legend']
    assert all('via' not in m and 'fraction' not in m for m in spec['marks'])


@pytest.mark.parametrize('bad',[
    dict(via='LF'),dict(via='H'),dict(via='BR'),dict(via=None),dict(fraction=0),dict(fraction=1),
    dict(points=['F7','F4']), dict(points=['F7',[15,90],'H']), dict(points=[[20,50],'H']),
    dict(type='throw'),dict(type='route'),dict(action='move'),dict(dashed=True),
    dict(depth=1.0),dict(at=[80,50]),dict(recorded=True),
])
def test_bad_pivot_rejects_board_preserves_siblings(bad):
    item,=views(request(),dict(BOARD,marks=[RELAY|bad]),PARK)
    assert item['spec']['kind']=='park'


def test_alignment_never_rewrites_coordinates_or_repairs_into_different_play():
    r=request()
    point=[-80,75]
    move=dict(type='move',points=['SS',point])
    ordinary=dict(BOARD,marks=[move,dict(type='throw',points=['LF','SS']),dict(type='throw',points=['SS','H'])])
    item,=views(r,ordinary,dict(BOARD,marks=[move,RELAY]),dict(BOARD,view='zone',marks=[RELAY]))
    a,b,c=item['spec']['marks'][:3]
    assert point==a['points'][1]==b['points'][1]==c['points'][0]
    authored=dict(BOARD,marks=[RELAY])
    assert not presentation.same_component(ordinary,authored)
    assert not presentation.same_component(authored,dict(BOARD,marks=[RELAY|dict(type='cutoff')]))


def test_play_key_uses_normalized_action_colors_and_keeps_bound_captions():
    board=dict(BOARD,marks=[
        dict(type='route',points=['1B','2B']),
        dict(type='move',points=['SS','2B']),
        dict(type='throw',points=['F4','2B'],label='Feed'),
        dict(type='throw',points=['SS','1B'],label='Turn')],
        legend=[dict(ink='blue',label='All movement'),dict(ink='navy',label='All throws')])
    item,=views(request(),board)
    spec=item['spec']
    assert spec['legend']==[
        dict(ink='gold',label='Runner'),dict(ink='blue',label='Fielder movement'),
        dict(ink='brick',label='Throw'),dict(ink='brick',label='Feed'),dict(ink='brick',label='Turn')]
    assert [m['ink'] for m in spec['marks'] if m.get('action')]==['gold','blue','brick','brick']


def test_custom_shared_ink_and_relay_expand_before_generating_keys():
    board=dict(BOARD,marks=[dict(type='route',points=['3B','H'],ink='navy'),
                           RELAY|dict(ink='navy',label='Relay home')])
    spec=views(request(),board)[0]['spec']
    assert spec['legend']==[dict(ink='navy',label='Runner / Throw'),
                            dict(ink='blue',label='Fielder movement'),
                            dict(ink='navy',label='Relay home')]


def test_static_keys_and_dense_arrow_annotations_survive():
    legend=[dict(ink='gold',label='Decision area')]
    static=dict(BOARD,marks=[dict(type='marker',at='F3',label='3')],legend=legend)
    assert views(request(),static)[0]['spec']['legend']==legend
    labels=[dict(ink='brick',label=f'Path {i}') for i in range(10)]
    play=dict(BOARD,marks=[dict(type='throw',points=['SS','1B'],**label) for label in labels])
    assert views(request(),play)[0]['spec']['legend']==labels
