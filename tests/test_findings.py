import asyncio
from scripted_roles import scripted
from ballagent import agent,web
from ballagent.answer import compose
from ballagent.domain import Plan,Verdict
from ballagent.runtime import Run
from test_general import INDEX,SITE,response,route


def test_part_assignment_does_not_negate_citation_or_hide_different_missing_part():
    q='When did the grounds open, and what did the lease cost?'
    ps=[web.Passage('History','https://books.example/map',1,'The grounds opened in 1880.')]
    v=Verdict(findings={'When did the grounds open':['p0'],'what did the lease cost':['p99']})
    out=compose(q,[],v,Run(),ps)
    assert '1880' in out and out.split('Not established: ')[1]=='“what did the lease cost”.'
    equivalent=compose(q,[],Verdict(findings={'and what did the lease cost?':['p0'],'what did the lease cost':[]}),Run(),ps)
    assert 'Not established' not in equivalent
    complete=compose(q,[],Verdict(findings={'When did the grounds open':['p0']}),Run(),ps)
    assert '1880' in complete and 'Not established' not in complete


def test_cited_article_followup_reuses_only_the_previous_accepted_passage(monkeypatch):
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','1');p=web.Passage('Ledger','https://books.example/ledger',0,'The gate opened on Monday.')
    first=Run();compose('When?',[],Verdict(findings={'When?':['p0']}),first,[p]);prior=first.memory
    @scripted
    async def call(role,prompt,data,cls,run):
        if role=='planner':return Plan()
        return Verdict(findings={data['question']:['p0']})
    for q,closed,ok in [('What day does that article give?',False,True),('A different question?',False,False),('What day does that article give?',True,False)]:
        run=Run(web_closed={'books.example'} if closed else set());answer=asyncio.run(agent.ask(q,root=None,previous=prior,run=run,call=call));assert ('Monday' in answer)==ok and run.tools_left==Run().tools_left


def test_unanswered_assessment_drives_targeted_read(route):
    base='https://'+SITE
    def serve(r):
        path=r.url.path
        if r.headers['host']==INDEX:return response([{'url':base+p,'title':t} for p,t in [('/club','Foundry trophy history'),('/ledger','Makers ledger')]])
        if path=='/robots.txt':return response(b'User-agent: *\nDisallow: /private','text/plain')
        fact='The club met on Wednesdays.' if path=='/club' else 'Mara Lee made the trophy.'
        return response(f'<link rel="canonical" href="{base+path}"><article><h1>Archive</h1><p>{fact}</p></article>'.encode(),'text/html')
    wire=route(serve);roles=[];question='Who made the Foundry trophy?';run=Run()
    @scripted
    async def call(role,prompt,data,cls,run):
        roles.append(role)
        if role=='judge':return Verdict(findings={question:['p99'] if len(run.passages)==1 else ['p1']})
        if 'unresolved_after_read' in data:
            assert data['unresolved_after_read']==[question];return Plan(read=1)
        return Plan(search='Foundry trophy',source='web')
    final=asyncio.run(agent.ask(question,root=None,run=run,call=call));assert 'Mara Lee' in final and base+'/ledger' in final
    assert roles==['planner','judge','planner','judge'] and sum(h==INDEX for h,_ in wire)==1


def test_composer_may_not_use_a_gap_as_the_basis_for_a_new_statement():
    from ballagent import composer
    q='When was the club founded? Did it sell 900 memberships?';r=Run()
    ps=[web.Passage('Record','https://books.example/club',0,'The club was founded in June.')]
    agent.assess(q,[],Verdict(findings={'When was the club founded?':['p0'],'Did it sell 900 memberships?':[]}),r,ps)
    async def call(role,prompt,data,cls,run):
        if role=='composer':
            assert data['basis_lines']==(0,)
            return composer.Draft(lead=[{'text':'It sold 900 memberships.','basis':[0,1]},
                                        {'text':'The record dates the founding to June.','basis':[0]}])
        assert [s['sentence'] for s in data['sentences']]==['The record dates the founding to June.']
        return composer.Support(supported=[0])
    out=asyncio.run(composer.deliver_answer(q,r,call))
    assert out.startswith('The record dates the founding to June.') and 'It sold 900' not in out and 'Not established:' in out
