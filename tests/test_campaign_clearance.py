"""Regressions for the independent pre-campaign HOLD. No live requests."""
import asyncio
from datetime import date
from unittest.mock import Mock

import httpx
import json
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import agent, composer, delivery, web
from ballagent.domain import Plan,Verdict
from ballagent.runtime import Passage,Run,Stop
from test_general import response,route
from tools.evaluate_local import restriction


@pytest.mark.parametrize('status',[200,202])
def test_unexpected_exa_ack_stops_before_tool_list(route,monkeypatch,status):
    monkeypatch.setenv('BASEBALL_SEARCH_INDEX','exa')
    def server(req):
        request=json.loads(req.content)
        if request['method']=='initialize':return response({'jsonrpc':'2.0','id':request['id'],'result':{'protocolVersion':'2025-03-26'}},**{'mcp-session-id':'fixture'})
        assert request['method']=='notifications/initialized'
        return httpx.Response(status,stream=httpx.ByteStream(b'{"jsonrpc":"2.0","error":{"message":"denied"}}'))
    wire=route(server);r=Run(strict_campaign=True);ps,why=asyncio.run(web.search_collection('public game history',r,'web'))
    assert len(wire)==2 and not ps and 'acknowledgement' in why and any(map(restriction,r.events))
    with pytest.raises(Stop):r.outbound()


def test_missing_terminal_or_deadline_receipt_halts_strict_campaign(monkeypatch):
    ctx=Mock();reader=Mock();ctx.Pipe.return_value=(reader,Mock());ctx.Process.return_value.pid=None
    monkeypatch.setattr(delivery,'get_context',lambda _:ctx)
    reader.recv.return_value=('event',{'event':'http_status','role':'planner','status':429});r=Run()
    monkeypatch.setattr(r,'remaining',Mock(side_effect=[1.,Stop('deadline')]))
    assert delivery.deliver('fixture',r) and [e['event'] for e in r.events]==['http_status','objective_terminal','final']
    for reason in ('deadline','worker_error','worker_unavailable','evaluation_restriction'):assert restriction({'event':'final','reason':reason})


def test_dispute_cannot_license_one_sided_lead():
    q='Who organized the game?';r=Run();ps=[Passage(n,'https://example.com/'+n,3,text) for n,text in [('one','Ana Bray organized the game.'),('two','The organizer was Ella Cruz, not Ana Bray.')]];r.retain(ps)
    agent.assess(q,[],Verdict(findings={q:[]},disputed=[0,1]),r,ps)
    async def call(role,p,d,s,r):
        assert role=='composer' and d['conflict_lines']==(0,1,2)
        return composer.Draft(lead=[{'text':'Ana Bray organized the game.','basis':[1]}],order=[1,2,0])
    out=asyncio.run(composer.deliver_answer(q,r,call));assert not out.startswith('Ana Bray') and out.index('single conclusion')<out.index('Ana Bray') and 'Ella Cruz' in out


def test_scalar_tie_does_not_launch_conditional_lookup(tmp_path):
    rows=[dict(player_name=name,pitcher=pid,release_speed=85.1,game_type='R',game_date=date(2018,5,12)) for pid,name,n in [(3,'B, Lee',5),(4,'C, Flo',6)] for _ in range(n)]
    pq.write_table(pa.Table.from_pylist(rows),tmp_path/'mlb_statcast_2018.parquet',row_group_size=3)
    q='Who was faster, Lee B or Flo C?';r=Run()
    async def call(role,p,d,s,r):
        if role=='planner':return Plan(pick={'operands':('a','b'),'direction':'higher'},lookups=[{'key':key,'player':name,'year':2018,'competition':'regular','metric':metric} for key,name,metric in [('a','Lee B','pitch_speed'),('b','Flo C','pitch_speed'),('extra',None,'pitch_spin')]])
        if role=='judge':return Verdict(findings={q:['r0','r1']},verified_pick=True)
        if role=='orchestrator':return agent.Decision(action='finalize',reason='no_feasible_path')
        return composer.Draft()
    out=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert len(r.results)==2 and r.results[0].value==r.results[1].value and r.selection['subject'] is None
    assert r.memory is None and 'Higher observation:' not in out
