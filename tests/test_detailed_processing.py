"""Synthetic pitch evidence through ordinary role projections and both HTTP protocols."""
import asyncio
import json

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import (agent, continuity, interactive, knowledge_runtime, model, presentation,
                       product, responses, role_settings, semantic)
from ballagent.domain import TableReview
from ballagent.runtime import Stop
from ballagent.stores import ConversationStore
from test_interactive import configure
from test_research_desk import desk


QUESTION = 'What were the speed and spin of the fastest recorded regular season pitch in 2021?'
QUERY = ("SELECT game_pk, pitch_type, release_speed, release_spin_rate, plate_x FROM pitches "
         "WHERE game_type='R' AND release_speed IS NOT NULL ORDER BY release_speed ")
COLUMNS = ['game_pk','pitch_type','release_speed','release_spin_rate','plate_x']
FASTEST = [0,'FF',90.0,2000.0,1.0]


def decision(role, data, sql, offset):
    if role=='semantic_interpreter':
        return dict(intent=QUESTION,outcome='One pitch',depth='Brief',
                    requirements=[dict(quote=QUESTION,evidence='measurement')])
    if role=='orchestrator':
        return dict(action='plan') if data['phase']=='initialize' else dict(action='finalize',reason='sufficient_evidence')
    if role=='planner':
        return dict(analysis=True)
    if role=='analytics':
        if not data['recent_tools']:
            return dict(tool='execute_sql',source='parquet',years=[2021],sql=sql)
        if data['recent_tools'][-1]['tool']=='execute_sql':
            return dict(tool='inspect_artifact',input_artifacts=['t0'],offset=offset)
        return dict(tool='finish',input_artifacts=['t0'])
    if role=='judge':
        if not data.get('inspection_complete'):
            return dict(inspect={'t0':offset})
        return dict(findings={'o0':['t0']})
    assert role=='composer'
    if not data.get('inspection_complete'):
        return f'INSPECT t0:{offset}'
    return 'The fastest recorded regular season pitch was 90 mph with 2,000 rpm of spin [1].'


@pytest.mark.parametrize('profile',role_settings.PROFILES)
@pytest.mark.parametrize('paged',[False,True],ids=['singleton','last-page'])
def test_detailed_pitch_on_real_role_wires(desk, monkeypatch, profile, paged):
    if paged:
        # Put the target outside all three roles' automatic row windows.
        path=desk/'mlb_statcast_2021.parquet'
        top=pq.read_table(path).slice(0,1).to_pylist()[0]
        rows=[[i,'FF',80.125,2000.0,1.0] for i in range(1,120)]+[FASTEST]
        pq.write_table(pa.Table.from_pylist([top|dict(zip(COLUMNS,row)) for row in rows]),path)
        sql=QUERY+'ASC, game_pk'
    else:
        rows=[FASTEST]
        sql=QUERY+'DESC, game_pk LIMIT 1'
    offset=len(rows)-1
    configure(monkeypatch)
    run=product.Limits().run()
    interactive.prepare(run,profile)
    wires={role:[] for role in role_settings.DEFAULTS}
    current=run

    def intercept(request):
        role=next(e['role'] for e in reversed(current.events) if e['event']=='verified_wire')
        selected=current.product_meter.selection.view()
        body=json.loads(request.content)
        assert body['model']==selected['roles'][role]['model']
        assert 'fake-desk-credential' not in str(body)
        ai=str(request.url)==responses.URL
        assert ai==(selected['profile']=='Expert')
        data=json.loads(body['input' if ai else 'messages'][-1]['content'])
        wires[role].append(data)
        result=decision(role,data,sql,offset)
        output=result if isinstance(result,str) else json.dumps(result)
        if ai:
            reply=dict(model=body['model'],status='completed',
                output=[dict(type='message',role='assistant',content=[dict(type='output_text',text=output)])],
                usage=dict(input_tokens=160,output_tokens=80,total_tokens=240,
                           input_tokens_details={'cached_tokens':0,'cache_write_tokens':0}))
        else:
            reply=dict(model=body['model'],choices=[dict(finish_reason='stop',message=dict(content=output))],
                       usage=dict(prompt_tokens=160,completion_tokens=80,total_tokens=240,prompt_cache_hit_tokens=0))
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps(reply).encode()))

    client=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(intercept),**kw))

    async def turn():
        role_settings.activate(run.product_meter.selection)
        return await agent.ask(QUESTION,root=desk,run=run)

    text=asyncio.run(turn())
    assert '90 mph' in text and run.assessment.refs==['t0']
    table=run.workspace.tables['t0']
    assert table['version']['source_relations']==['pitches'] and not table.get('local_only')
    assert table['code']==sql and table['rows']==rows

    def check_preview(view):
        assert view['ref']=='t0' and view['columns']==COLUMNS and view['total_rows']==len(rows)
        assert view['rows'] and view['rows']==rows[:len(view['rows'])]
        if paged:
            assert not view['complete'] and view['next_offset']==len(view['rows'])<len(rows)
        else:
            assert view['complete']

    def check_page(page):
        assert page['ref']=='t0' and page['offset']==offset and page['rows']==[FASTEST]
        assert page['method']==sql and page['version']['source_relations']==['pitches']
        assert page['years']==[2021]

    _,feedback,inspection=wires['analytics']
    query=feedback['recent_tools'][-1]
    assert query['args']['sql']==sql
    check_preview(query['result'])
    page,=inspection['recent_tools'][-1]['result']
    check_page(page)
    for role in ('judge','composer'):
        first,second=wires[role]
        view,=first['analysis_tables']
        check_preview(view)
        assert 'recent_tools' not in first
        page,=second['requested_pages']
        check_page(page)

    # Individual pitches cannot establish a season trend.
    spec=dict(kind='chart',ref='t0',display='lines',metrics=['release_speed'])
    assert not presentation.compile_views(run,json.dumps(spec),QUESTION)['items']
    assert run.memory['native_tables']['t0']['rows']==rows
    state=product.status(run.limits,run.id)
    provider='openai' if profile=='Expert' else 'deepseek'
    count=sum(map(len,wires.values()))
    assert state['turn']==dict(sends=count,input_tokens=count*160,output_tokens=count*80,unsettled=0)
    assert state['interactive'][provider]['estimated_nano']>0
    assert not state['campaign'][provider]['sends']

    store=ConversationStore()
    store.commit('one',QUESTION,run)
    later=product.Limits().run()
    current=later
    interactive.prepare(later,'Light' if profile=='Expert' else 'Expert')
    semantic.candidates('Use that pitch.',store.get('one'),later)
    assert continuity.retrieve(later,'h0','planner')=='t0'
    assert later.tables['t0']['version']['retained_from']==run.id+':t0'
    assert not knowledge_runtime.inspect_task(later,'t0','composer')  # requires reassessment
    receipt=knowledge_runtime.inspection(later,'judge',{'t0':offset})

    async def review():
        role_settings.activate(later.product_meter.selection)
        return await model.complete('judge',agent.JUDGE,receipt,TableReview,later)

    assert asyncio.run(review()).findings=={'o0':['t0']}
    check_page(wires['judge'][-1]['requested_pages'][0])
    assert any(e['event']=='verified_wire' and e['history']==['t0'] for e in later.events)
    store.commit('two','Separate conversation',product.Limits().run())
    separate=product.Limits().run()
    semantic.candidates('Use that pitch.',store.get('two'),separate)
    assert not continuity.retrieve(separate,'h0','planner')

    # Narrowing the source after retrieval must block inspection and dispatch before reservation.
    later.context.local_source='logs'
    assert not continuity.retrieve(later,'h0','planner')
    assert not knowledge_runtime.inspect_task(later,'t0','judge')
    with pytest.raises(Stop,match='processing permission'):
        asyncio.run(review())
    assert product.status(later.limits,later.id)['turn']==dict(sends=1,input_tokens=160,output_tokens=80,unsettled=0)
