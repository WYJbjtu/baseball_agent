import asyncio
from scripted_roles import scripted

from ballagent import agent, web
from ballagent.domain import Observation, Plan, Scope, Verdict
from ballagent.runtime import Run


def scope(name, year=2020):
    return Scope(player=name,year=year,role='pitcher',competition='regular',metric='pitch_speed')


def test_learned_subject_needs_retrieved_relation(monkeypatch):
    async def research(query, run, source, *, focus):
        return run.retain([web.Passage('Cup','https://en.wikipedia.org/w/index.php?oldid=3',0,'Remy Fay pitched the final for the North club.')]),None
    monkeypatch.setattr(web,'research',research)
    def lookup(root,s,run,*,expected_id):
        assert expected_id is None
        assert s.player=='Remy Fay'; run.acquire(); return Observation(s,321,'fixture',84.3,31)
    monkeypatch.setattr(agent.archive,'lookup',lookup)
    for approve in (True,False):
        @scripted
        async def call(role,instr,data,cls,run):
            if role=='judge': return Verdict(findings={'o0':['r0','p0'] if approve else []},referent={'name':'Remy Fay','passage':0} if approve else None)
            if 'passages' in data:
                assert 'Remy Fay' in data['passages'][0]['text']; return Plan(lookups=[scope('Remy Fay')])
            return Plan(lookups=[],search='North club Cup final pitcher',revisit=True)
        run=Run(); ans=asyncio.run(agent.ask('How fast were the Cup final pitcher’s pitches in the 2020 regular season?',root=None,run=run,call=call))
        assert ('84.30 mph' in ans)==approve and ('oldid=3' in ans)==approve
        assert [e['origin'] for e in run.events if e['event']=='lookup']==(['retrieved passage'] if approve else [])
        assert (run.memory is not None)==approve


def test_no_progress_and_session_isolation(monkeypatch):
    s=scope('Noor Vale'); count=[]
    def lookup(root,s,run,*,expected_id):
        assert expected_id in (None,111)
        count.append(s); run.acquire(); return Observation(s,111,'fixture',91.,200)
    monkeypatch.setattr(agent.archive,'lookup',lookup)
    @scripted
    async def call(role,instr,data,cls,run):
        if role=='judge': return Verdict(findings={'o0':['r0']})
        return Plan(lookups=[s],revisit=True)
    run=Run(); asyncio.run(agent.ask('Show Noor Vale in 2020.',root=None,run=run,call=call)); assert len(count)==1 and run.memory
    assert '91.00' not in asyncio.run(agent.ask('What about him?',root=None,run=Run(),call=call))
    assert '91.00' in asyncio.run(agent.ask('What about him?',root=None,run=Run(),call=call,previous=run.memory))
