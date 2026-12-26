"""One Wiki request contract and distinct, user-anchored historical scopes."""
import asyncio

import pytest
from pydantic import ValidationError

from ballagent import agent, answer, knowledge_runtime as bridge, product, research
from ballagent.domain import Assignment, KnowledgeQuery, PlanningContext, Strategy, Verdict
from test_baseball_wiki import edition, published
from test_research_desk import desk


def test_all_knowledge_entry_points_apply_identical_search_preferences():
    spec={'query':'regular season award','collection':'awards','year':2019,'entity':417,'club':'TOR'}
    expected=KnowledgeQuery(query=spec['query'],year=2019,entity=417,club='TOR')
    assert agent.Route(direct_knowledge=spec).direct_knowledge==expected
    assert PlanningContext(wiki=spec).wiki==expected
    assert Strategy(knowledge=[spec]).knowledge==expected
    assert research.Navigate(action='knowledge',knowledge=spec).knowledge==expected
    assert Assignment(knowledge='regular season award').knowledge==KnowledgeQuery(query=spec['query'])
    assert agent.Route(direct_knowledge=spec|{'collection':'history'}).direct_knowledge.collection=='history'


@pytest.mark.parametrize('invalid',[
    {'query':'title','collection':'awards','collection_quote':'only awards'},
    [{'query':'title','collection':'awards','collection_quote':'only awards'}],
    [{'query':'title','publisher':'news.example'}],
    [{'query':'title','year':'2014'}],
    [{'query':'one'},{'query':'two'}],['one','two'],[],True,321*'x','{"query":"title"}'
])
def test_ambiguous_or_restricted_knowledge_shapes_raise(invalid):
    for role,field in [(agent.Route,'direct_knowledge'),(Strategy,'knowledge'),(PlanningContext,'wiki')]:
        with pytest.raises(ValidationError):role.model_validate({field:invalid})


def test_direct_knowledge_then_dependent_research_does_not_repeat_or_skip_assessment(desk,edition):
    opening='Who won the 2014 AL MVP?'
    extension='Which AL MVP awards did he win later?'
    q=opening+' '+extension
    r=product.Limits().run()
    calls=[]
    async def roles(role,prompt,data,schema,run):
        calls.append(role)
        if role=='semantic_interpreter':
            return schema(intent=q,outcome='Award winner and later seasons',depth='Brief',
                          requirements=[dict(quote=clause,temporal='historical') for clause in (opening,extension)])
        if role=='orchestrator':
            if data['phase']=='initialize':
                return schema(direct_knowledge={'query':opening,'collection':'awards'})
            if data['objective_status']=='supported':
                return schema(action='finalize',reason='sufficient_evidence')
            return schema(action='plan',reason='dependent_work')
        if role=='planner':
            assert r.passages[0].knowledge['years']==[2014]
            return schema(knowledge=[{'query':'Mike Trout AL MVP'}])
        if role=='judge':
            by_year={p.knowledge['years'][0]:f'p{i}' for i,p in enumerate(run.passages)}
            later=[ref for year,ref in by_year.items() if year>2014]
            return schema(findings={'o0':[by_year[2014]],'o1':later})
        assert role=='composer'
        lines=str(data['evidence_lines'])
        assert 'Mike Trout' in lines and all(y in lines for y in ('2014','2016','2019'))
        return schema(answer='Mike Trout won in 2014, then again in 2016 and 2019.')
    asyncio.run(agent.ask(q,root=desk,run=r,call=roles))
    assert calls.count('planner')==1 and calls.count('judge')==2 and calls.count('composer')==1
    assert [e['caller'] for e in r.events if e['event']=='knowledge_retrieval']==['orchestrator','planner']
    assert r.task.status=='supported'


def test_later_record_cannot_pay_the_first_question_or_bypass_source_requirements(edition):
    first='Who won the 2017 NL MVP?'
    second='Who earned that award in a later year?'
    q=first+' '+second
    r=product.Limits().run()
    r.task.question=q
    for part in (first,second):r.task.add(part,'semantic',temporal='historical')
    spec=KnowledgeQuery(query='NL MVP',year=2021)
    assert not bridge.gather(spec,r,q)
    assert len(r.passages)==1
    a=answer.assess(q,[],Verdict(findings={'o0':['p0'],'o1':['p0']}),r,r.passages)
    assert a.refs==['p0'] and not r.task.requirements[0].refs and r.task.requirements[1].refs==('p0',)
    denied=product.Limits().run()
    denied.task.question=q
    denied.task.add(second,'semantic',temporal='historical')
    denied.context.required_collection='park'
    assert bridge.gather(spec,denied,q) and not denied.passages
    denied.retain(r.passages)
    assert not answer.assess(q,[],Verdict(findings={'o0':['p0']}),denied,denied.passages).refs


@pytest.mark.parametrize('question,part,expected',[
    ('Who won in 2018? Who won earlier?','Who won earlier?',True),
    ('Who won in 2018? Who won later?','Who won later?',False),
    ('Who won in 2018? What happened next?','What happened next?',False),
    ('Who won in 2018? Who won earlier that season?','Who won earlier',False),
    ('2018 only. Who won earlier?','Who won earlier?',False),
    ('Who won earlier in 2018?','Who won earlier',False),
    ('Who won on 2018-05-01? Who won earlier?','Who won earlier?',False),
    ('2012年冠军？后来谁夺冠？','后来谁夺冠',True),
    ('2012年冠军？后来谁夺冠？','2012年冠军',False),
    ('2012年冠军？后来谁夺冠？','后来获得冠军',False),
    ('2012年冠军？后来谁夺冠？后来谁夺冠？','后来谁夺冠',False),
    ('Who won in 2012? Who won later in 2013?','Who won later',False),
    ('Who won in 2012? Who won later?','Who won later?',True),
    ('Who won in 2012? Did MLBAM:123456 win later?','Did MLBAM:123456 win later?',False),
])
def test_shift_requires_unambiguous_user_scope_and_correct_direction(question,part,expected):
    assert bridge.outcome_scope(question,part,{'years':[2016],'people':[],'scope':{}}) is expected
