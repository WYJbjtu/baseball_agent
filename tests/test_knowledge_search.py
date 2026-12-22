"""Offline invariants for the parallel text field and scope-only leads."""
import hashlib

from ballagent import knowledge_build as build, knowledge_runtime as bridge, model
from ballagent.domain import KnowledgeQuery
from ballagent.knowledge import Knowledge
from ballagent.knowledge_data import rec
from ballagent.knowledge_query import chinese_rank, search_glosses
from ballagent.runtime import Run


def test_translation_is_bound_to_body_and_returns_only_native_id():
    rows=list(build.authored());eligible=[r for r in rows if r['source'] in ('editorial','contract')]
    assert all(hashlib.sha256(r['text'].encode()).hexdigest() in search_glosses() for r in eligible)
    r=next(r for r in rows if r['id']=='pitch:FS');phrase=search_glosses()[hashlib.sha256(r['text'].encode()).hexdigest()]
    stub=dict(r, aliases=[])
    assert chinese_rank(phrase,[stub])==[r['id']]
    assert chinese_rank(phrase,[dict(stub,text='Changed edition')])==[]


def test_scope_only_is_inspectable_and_can_still_reach_judge(tmp_path,monkeypatch):
    original=build.authored
    def local():
        yield from original()
        yield rec('appearance:123450:321456','history','Pitching appearance','An archive game records Edda Pavin pitching.',
                  ['123450'],'archive','dataset:fixture','test',[2021],[(321456,'Edda Pavin')],
                  relation='pitched in game',date='2021-01-01',game_pk=123450,game_type='D')
    monkeypatch.setattr(build,'authored',local);path=tmp_path/'local.sqlite3';build.build(path)
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(path));monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    k=Knowledge(path);d={};q='What color were the banners in game 123450?'
    assert not k.search(q,diagnostics=d) and d['decision']=='no_match' and k.inspect(d['leads'][0]['ref'])
    r=Run(knowledge_local=True);assert bridge.gather(KnowledgeQuery(query=q),r,q) is None
    assert r.passages and not r.assessment and not r.memory  # still a candidate until assessment
    assert not k.search(q,allow_sources=('editorial',),diagnostics=(d:={})) and not d['leads']
    assert k.search('What date was game 123450?')[0]['attributes']['date']=='2021-01-01'
    from ballagent.answer import assess
    from ballagent.domain import Verdict
    for user in ('Which date for game number 123451?', 'Which date for player number 321457?',
                 '投手編號 321457 的登板日期是什么？'):
        run=Run(knowledge_local=True);run.task.question=user;run.task.add(user,'test')
        assert bridge.gather(KnowledgeQuery(query='game 123450'),run,user) and not run.passages
        run.retain([bridge.snapshot(k.inspect('appearance:123450:321456'))])
        result=assess(user,[],Verdict(findings={'o0':['p0']}),run,run.passages)
        assert not result.refs and not run.memory


def test_revision_room_observes_wire_cost_without_reserving_or_calling():
    r=Run(tokens_left=20000);r.role_calls['planner']=1;r.event('model_send',role='planner',bytes=12000)
    assert not model.revision_room(r) and r.tokens_left==20000 and r.sends_left==11
    assert model.has_room(r,'composer',4000)
