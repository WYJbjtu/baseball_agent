import asyncio
import json

import httpx
from ballagent import model
from ballagent.agent import ask, compose
from ballagent.domain import Observation, Scope, Verdict
from ballagent.runtime import Run


def test_one_schema_correction_does_not_log_untrusted_key(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','test-placeholder'); seen=[]
    def respond(req):
        body=json.loads(req.content); seen.append(body); assert 'additionalProperties' in body['messages'][0]['content']
        content={'lookups':[],'SENSITIVE-FIELD-TEST':'x'} if len(seen)==2 else {'lookups':[]}
        if 'phase' in json.loads(body['messages'][1]['content']):content={'action':'finalize','reason':'no_feasible_path'}
        if 'evidence_lines' in json.loads(body['messages'][1]['content']):content={'order':[0]}
        payload={'choices': [{'finish_reason':'stop','message':{'content':json.dumps(content)}}],'usage':{'prompt_tokens':99,'completion_tokens':22}}
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps(payload).encode()))
    client=httpx.AsyncClient
    monkeypatch.setattr(model.httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(respond),**kw))
    run=Run(); assert 'matching observation' in asyncio.run(ask('Baseball question?',root=None,run=run))
    assert len(seen)==5 and 'format_errors' in seen[2]['messages'][1]['content']
    assert 'SENSITIVE-FIELD-TEST' not in str(run.events) and 'SENSITIVE-FIELD-TEST' not in str(seen)


def test_selected_id_only_in_memory():
    def obs(name,id,value):
        return Observation(Scope(player=name,year=2018,metric='pitch_spin',competition='regular'),id,'fixture',value,30)
    rows=[obs('Cora Moss',12,2300),obs('Ira Bay',31,2800)]
    for direction,expected in [('higher',31),('lower',12)]:
        run=Run(); ans=compose('Who?',rows,Verdict(findings={'Who?':['r1','r0']},difference=[1,0],select=direction),run)
        assert '500.00 rpm' in ans and [r['player_id'] for r in run.memory['observations']]==[expected]
    # Later conditional measurements on the losing subject must not appear as the winner's answer.
    wrong=Observation(Scope(player='Ira Bay',year=2019,metric='pitch_speed',competition='regular'),31,'fixture',88.,30)
    for pair in ([1,0],[2300.4,2800.5]):
        run=Run(); verdict=Verdict.model_validate(dict(findings={'Who?':['r0','r1','r2']},difference=pair,select='lower'))
        text=compose('Who?',rows+[wrong],verdict,run,followups={2}); assert '88.00 mph' not in text and '2,300.00 rpm' in text and '2,800.00 rpm' in text
        assert [r['player_id'] for r in run.published]==[12,31]
    for later, direction, pair in [(set(),'lower',[0,1]),({2},None,[0,1]),({2},'lower',[0,2])]:
        run=Run(); verdict=Verdict(findings={'Who?':['r0','r1','r2']},difference=pair,select=direction)
        text=compose('Who?',rows+[wrong],verdict,run,followups=later)
        assert '88.00 mph' not in text and [r['scope']['metric'] for r in run.published]==['pitch_spin','pitch_spin']
    direct=Verdict(findings={'Compare spin':['r0','r1'],'separately':['r2']},difference=[0,1],select='lower',independent_extras=[2])
    assert '88.00 mph' in compose('Compare spin; separately report Ira Bay’s speed.',rows+[wrong],direct,Run())
