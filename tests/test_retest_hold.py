"""Boundary regressions from independent review of the unrun 2464bec candidate."""
import asyncio
from ballagent import agent,composer,web
from ballagent.domain import BranchCheck,Observation,Plan,Scope,Verdict
from ballagent.runtime import Run
from test_cognitive import file,measure
from test_general import INDEX,SITE,response,route


def test_rejected_consumed_branch_invalidates_earlier_delivery_and_memory(tmp_path):
    file(tmp_path);r=Run();q='Compare Ana Bray with Ella Cruz. Give the slower pitcher’s spin and club.';judges=[];plans=[]
    async def call(role,p,d,s,r):
        if s is BranchCheck:return BranchCheck(direction='lower')
        if role=='planner':
            plans.append(1)
            if len(plans)==1:return Plan(outcomes=['Compare Ana Bray with Ella Cruz','spin','club'],lookups=[measure('Ana Bray',key='a'),measure('Ella Cruz',key='b'),measure(None,metric='pitch_spin')],pick={'operands':('a','b'),'direction':'higher'})
            return Plan(after_pick=True,research='Find the selected club')
        if role=='judge':
            judges.append(bool(d['pick'].get('rejected')));return Verdict(verified_pick=True,findings={'o0':['r0','r1'],'o1':['r2'],'o2':[]})
        if role=='orchestrator':return agent.Decision(action='plan' if len(plans)==1 else 'finalize',reason='dependent_work' if len(plans)==1 else 'no_feasible_path')
        assert role=='composer';return composer.Draft()
    ans=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert judges==[False,True] and not r.memory and len(r.published)==2
    assert '90.00 mph' in ans and '2,400.00 rpm' not in ans and 'Higher observation:' not in ans
    assert not any(e['event']=='web_resolve' for e in r.events)


def test_explicit_comparison_among_other_rows_not_displaced_by_group():
    r=Run();q='Show both splits; separately compare the two full scopes.'
    for name,side,v in [('Ada Grove','L',88.),('Ada Grove','R',85.),('Bo Vale',None,92.),('Cal Wood',None,83.)]:
        r.results.append(Observation(Scope(**(measure(name)|{'batter_side':side})),len(r.results)+20,'fixture',v,7))
    r.group_refs=[[0,1]];v=Verdict(findings={q:['r0','r1','r2','r3']},difference=[2,3],select='higher')
    ans=agent.compose(q,r.results,v,r);assert '+9.00 mph' in ans and 'Higher observation: Bo Vale' in ans and len(r.published)==4


def test_search_only_domain_constraint_restricts_fetch_and_final(route):
    url='https://'+SITE+'/meeting';other='https://archive.example/meeting';q='When did the river club meet?'
    def server(req):
        if req.headers['host']==INDEX:return response([{'title':'River Club meeting minutes','url':other},{'title':'River club minutes','url':url}])
        if req.url.path=='/robots.txt':return response(b'User-agent: *\nDisallow: /private','text/plain')
        return response(f'<link rel="canonical" href="{url}"><article><h1>Minutes</h1><p>The club met on Tuesday.</p></article>'.encode(),'text/html')
    wire=route(server);r=Run()
    async def call(role,p,d,s,r):
        if role=='orchestrator':return agent.Decision(action='plan',reason='dependent_work')
        if role=='planner':return Plan(search='river club meeting minutes',source='web',publishers=[SITE])
        if role=='judge':return Verdict(findings={'o0':['p0']})
        return composer.Draft()
    ans=asyncio.run(agent.ask(q,root=None,run=r,call=call));assert 'Tuesday' in ans and url in ans and other not in ans
    assert all(h in (INDEX,SITE) for h,_ in wire) and list(r.documents)==[url] and r.discoveries[0].domains==(SITE,)
    # Same fetched evidence and adverse proposal: an approved route is not
    # the requested publisher. A bare URL cannot stand in for acquisition.
    from dataclasses import replace
    from ballagent.answer import assess
    p=r.passages[0];assert r.memory['citations'][0]['fetched_from']==url
    for target,body,ok in [(SITE,p,True),('Other Quarterly',p,False),('archive.example',p,False),
                           (SITE,replace(p,fetched_from=None),False),(SITE,replace(p,text='changed body'),False)]:
        req=q+' Only cite '+target+'.';run=Run(documents=r.documents,required_publishers=(SITE,));run.task.question=req
        run.task.add(q,'planner','original');run.retain([body]);out=assess(req,[],Verdict(findings={'o0':['p0']}),run,run.passages)
        assert bool(out.refs)==bool(run.memory)==ok
    from ballagent import knowledge_runtime
    from ballagent.runtime import Document
    # A fresh plan/read that omits its optional domain filter can't widen a
    # recognized user restriction. No network read needed for the rejection.
    run=Run(documents={**r.documents,other:Document('lead',other)})
    knowledge_runtime.constrain_request(run,'Restrict your sources to '+SITE+' or another.example.')
    assert run.context.publisher_scope==('another.example',SITE)
    assert web.in_publishers(run,0,()) and not web.in_publishers(run,1,())
    assert asyncio.run(web.read_document(1,run,q,[]))[0]==[] and run.tools_left==6 and not run.events
