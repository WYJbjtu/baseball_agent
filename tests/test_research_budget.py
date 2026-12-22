"""Post-retest controls: assignments are not wire parameters; titles are not findings."""
import asyncio
import json

import pytest
from pydantic import ValidationError
from ballagent import agent, composer, research, web
from ballagent.domain import BranchCheck, Plan, Verdict
from ballagent.runtime import Run, Stop
from test_cognitive import file, measure
from test_general import INDEX, SITE, response, route
from tools.cognitive_campaign import check_capture


def test_delegate_original_without_relaxing_wire_or_lookup(monkeypatch):
    q='Explain a long request. '+('Use original records. '*27).rstrip();r=Run();tasks=[]
    async def inspect(task,run,call,**kw):tasks.append(task);return 'no verified passage'
    monkeypatch.setattr(research,'investigate',inspect)
    assert Plan(research=q,outcomes=[q]).research==q
    assert Plan(research='z'*2500).research is True
    with pytest.raises(ValidationError):Plan(search=q)
    with pytest.raises(ValidationError):Plan(research={'url':'https://unknown.example'})
    async def call(role,p,d,s,r):
        if role=='orchestrator':return agent.Decision(action='plan' if d['phase']=='initialize' else 'finalize',reason='no_feasible_path')
        if role=='composer':return composer.Draft()
        return Plan(research=True,outcomes=[q])
    ans=asyncio.run(agent.ask(q,root=None,run=r,call=call));assert tasks==[q] and 'no verified passage' in ans and not r.published


@pytest.mark.parametrize('read',[0,None])
def test_final_research_choice_inspects_original_or_stops_without_widening(route,read):
    url='https://'+SITE+'/meeting';r=Run(web_left=2)
    def server(req):
        assert req.headers['host']==SITE
        if req.url.path=='/robots.txt':return response(b'User-agent: *\nDisallow: /private','text/plain')
        assert req.url.path=='/meeting';return response(f'<link rel="canonical" href="{url}"><article><h1>Meeting</h1><p>After rain the meeting was held on Tuesday.</p></article>'.encode(),'text/html')
    wire=route(server);web.store(r,[('Meeting',url),('Other','https://archive.example/other')])
    async def call(role,p,d,s,r):
        if s is research.SelectOriginal:
            assert d['eligible_originals']==[0];return s(document=read)
        assert d['window'] and read==0;return s(action='finish',keep=[0])
    gap=asyncio.run(research.investigate('When did they meet?',r,call,domains=(SITE,)))
    if read==0:assert not gap and 'Tuesday' in r.passages[0].text and len(wire)==2
    else:assert gap and not r.passages and not wire


def test_after_pick_alone_schedules_actual_branch_and_judge_may_repair_once(tmp_path,monkeypatch):
    file(tmp_path);q='Who was faster, Ana Bray or Ella Cruz? Find her club in an original.';r=Run();subjects=[];checks=0
    async def investigate(task,r,call,*,subject,**kw):subjects.append((task,subject['player_id']));return 'no supporting original'
    monkeypatch.setattr(research,'investigate',investigate)
    async def call(role,p,d,s,r):
        nonlocal checks
        if role=='planner':return Plan(outcome_ids=[0,1],after_pick=True,pick={'direction':'higher','operands':('a','b')},lookups=[measure('Ana Bray',key='a'),measure('Ella Cruz',key='b')])
        if s is BranchCheck:return s(direction='higher')
        if s is Verdict:
            checks+=1
            if checks==1:raise Stop('model_schema_mismatch')
            assert 'format_errors' in d;return s(verified_pick=True,findings={'o0':['r0','r1'],'o1':[]})
        if role=='orchestrator':return s(action='finalize',reason='no_feasible_path')
        assert role=='composer';return composer.Draft()
    ans=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert subjects==[(q,42)] and checks==2 and len(r.published)==2 and '90.00 mph' in ans and 'original' in ans


def test_launcher_requires_complete_nonrestricted_receipt(tmp_path):
    p=tmp_path/'cognitive-test';a=tmp_path/'cognitive-test-answers.jsonl';e=tmp_path/'cognitive-test-events.jsonl'
    a.write_text(json.dumps(dict(status=200,request='one',answer='done'))+'\n');e.write_text(json.dumps(dict(event='final',reason='assessed',request='one'))+'\n')
    check_capture(p,1)
    with pytest.raises(SystemExit,match='incomplete'):check_capture(p,9)
    e.write_text(e.read_text()+json.dumps(dict(event='http_status',status=429,request='one'))+'\n')
    with pytest.raises(SystemExit,match='restriction'):check_capture(p,1)
