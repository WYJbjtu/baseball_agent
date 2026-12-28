"""Offline fixtures for archive and role projections of authorized data."""
from types import SimpleNamespace

from ballagent import artifacts, continuity, planning


def test_project_requested_pages_at_the_requested_offsets():
    data=dict(columns=['key','value'],source='python',years=[2020],inputs=[],
              rows=[[i,'x'*90] for i in range(70)],code='program '*600,
              version={'measure_labels':{'value':'recorded label'}})
    page=artifacts.inspect_page('t8',data,offset=30,limit=40,budget=5000)
    details=planning.fit_details({'dataset':{'fields':'y'*950},
                                  'artifacts_untrusted':{'h1':page}},1100)
    reduced=details['artifacts_untrusted']['h1']
    assert reduced['ref']=='t8' and reduced['offset']==30
    assert reduced['rows']==data['rows'][30:reduced['next_offset']]
    assert reduced['projection_limited'] and not reduced['complete']
    assert reduced['version']==data['version'] and reduced['method_omitted']
    assert 'method' not in reduced and artifacts.size(details)<=1100
    events=[]
    run=SimpleNamespace(tables={'t8':data},event=lambda name,**kw:events.append(kw))
    continuity.trace_projection(run,'planner',{'requested_context':details})
    assert events[0]['tables']=={'t8':'values'} and not events[0]['methods']
    assert page['method']==data['code'] and len(page['rows'])==40


def test_nested_values_can_be_reduced_and_resumed_without_truncation():
    data=dict(columns=['sequence'],source='python',years=[],inputs=[],
              rows=[[{'a':list(range(500))}]],code='a measured sequence')
    page=artifacts.inspect_page('t1',data,nested_offset=19,limit=1,budget=1600)
    limited=artifacts.reduce_page(page,650)
    assert limited['rows']==[] and artifacts.size(limited)<=650
    sample=limited['structured_sample']
    assert sample['path_values']==page['structured_sample']['path_values'][:len(sample['path_values'])]
    end=sample['next_value_offset']
    assert end==19+len(sample['path_values'])
    resumed=artifacts.inspect_page('t1',data,nested_offset=end,limit=1,budget=1600)
    assert resumed['structured_sample']['path_values'][0]==(['sequence','a',end],end)
    assert artifacts.reduce_page(page,64) is None


def test_projection_never_exposes_local_or_withdrawn_cells():
    data=dict(columns=['a','b'],source='python',years=[],inputs=[],rows=[[1,'private']],code='program')
    for restrictions in ({'local_only':True},{'version':{'withdrawn_outputs':[1]}}):
        page=artifacts.inspect_page('t0',{**data,**restrictions})
        assert 'access' in page and 'private' not in str(page)
        assert artifacts.reduce_page(page,2048)==page
        assert artifacts.reduce_page(page,16) is None


def test_closure_budget_never_keeps_a_partial_chain_or_a_private_parent():
    tables={'t0':dict(inputs=[],rows=['測'*1600]),'t1':dict(inputs=['t0'],rows=[1]),
            't2':dict(inputs=[],rows=['private'],local_only=True),'t3':dict(inputs=['t2'],rows=[8])}
    small=artifacts.fit_closures(tables,['t1','t2','t3'],500)
    assert small=={'t3':tables['t3']}
    bigger=artifacts.fit_closures(tables,['t1','t0','t3'],5200)
    assert set(bigger)=={'t0','t1','t3'} and artifacts.size(bigger)<=5200
    assert artifacts.fit_closures(tables,['t1','t3'],5200,automatic=True)==small
