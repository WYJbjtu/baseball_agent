"""Action-level gate: scripted Planner and Judge, real application tools over a fake wire."""
import asyncio

import pytest

from ballagent import agent
from ballagent.domain import Plan,Verdict
from ballagent.runtime import Run
from test_general import INDEX, SITE, response, route


@pytest.mark.parametrize('case',['direct','indirect','wrong time','denied','follow link','exhausted','duplicate'])
def test_search_to_original(case,route):
    question='Who paid for floodlights at the Seabrook baseball ground in 1938?'
    base='https://'+SITE
    stale='/1968/seabrook'; target='/1938/records'; minutes='/1938/minutes'
    fact='The wharf union paid for the new floodlights in 1938.'
    def serve(r):
        path=r.url.path
        if r.headers['host']==INDEX:
            rows=[('Seabrook baseball modernization, 1968',stale)]
            if case=='exhausted': return response([{'title':'Preview','url':'https://unapproved.example/answer'}])
            if case!='wrong time' or '1938 ledger' in r.url.params['s']:
                rows.append(('Dock district accounts' if case=='indirect' else 'Lighting the Seabrook field',target))
            return response([{'url':base+u,'title':t,'extract':'A bank paid in 1938.'} for t,u in rows])
        if path=='/robots.txt': return response(b'User-agent: *\nDisallow: '+(b'/1938/' if case=='denied' else b'/private'),'text/plain')
        assert path in (target,minutes)
        text=f'Payment is recorded in the <a href="{minutes}">May meeting minutes</a>.' if case=='follow link' and path==target else fact
        return response(f'<link rel="canonical" href="{base+path}"><article><h1>Ground improvements</h1><p>{text}</p></article>'.encode(),'text/html')
    sends=route(serve);run=Run();assessed=[]
    from scripted_roles import scripted
    @scripted
    async def call(role,prompt,data,cls,run):
        assert 'A bank' not in str(data)
        if role=='judge':
            assert 'searches' not in data and 'candidates' not in data
            assessed.extend(data['passages']);return Verdict(findings={question:[f'p{i}' for i,p in enumerate(data['passages']) if p['text']==fact]})
        if 'searches' not in data:return Plan(search='Seabrook ground lights',source='web')
        if case=='duplicate' and data['planning_actions_left']==2: return Plan(search='lights ground Seabrook',source='web')
        if not data['candidates']:return Plan()
        if case=='wrong time' and len(data['searches'])==1: return Plan(search='Seabrook 1938 ledger',source='web')
        if data['passages'] and case=='follow link':
            return Plan(read=next(c['read'] for c in data['candidates'] if 'linked_from' in c))
        # Reference comes from this search artifact, not a URL supplied to the tool.
        for ref in data['searches'][-1]['refs']:
            c=data['candidates'][ref]
            if '/1938/' in c['url'] and c['state']=='unopened': return Plan(read=c['read'],revisit=(case=='follow link'))
        return Plan()
    final=asyncio.run(agent.ask(question,root=None,run=run,call=call))
    assert 'A bank' not in final and not Run().discoveries and not Run().documents
    assert sum(h==INDEX for h,p in sends)==len(run.discoveries)==(2 if case=='wrong time' else 1)
    selected=[e['url'] for e in run.events if e['event']=='document_selected']
    assert selected==([] if case=='exhausted' else [base+target]+([base+minutes] if case=='follow link' else []))
    assert [p for h,p in sends if h==SITE and p!='/robots.txt']==([] if case in ('exhausted','denied') else [target]+([minutes] if case=='follow link' else []))
    if case in ('exhausted','denied'): assert not assessed and fact not in final
    else:
        assert assessed[-1]['text']==fact and fact in final and assessed[-1]['url'] in final
        assert run.documents[assessed[-1]['url']].blocks[assessed[-1]['paragraph']]==fact
    if case=='duplicate': assert any(e['event']=='search_skipped' and e['search']==0 for e in run.events)
    print(case,repr(final))
