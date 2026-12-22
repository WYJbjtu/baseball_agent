"""Local research decisions (not global replans), over mock HTTP, unchanged production tools."""
import asyncio
from ballagent import research
from ballagent.runtime import Run
from test_general import INDEX,SITE,response,route


def test_refined_search_retains_old_leads_and_inspects_original_window(route):
    base='https://'+SITE
    def server(req):
        if req.headers['host']==INDEX:
            refined=req.url.params['s']=='ledger date';return response([{'title':'Ledger' if refined else 'Bulletin', 'url':base+('/ledger' if refined else '/old'),'extract':'Not original content'}])
        if req.url.path=='/robots.txt':return response(b'User-agent: *\nDisallow: /private','text/plain')
        assert req.url.path=='/ledger'
        return response(f'<link rel="canonical" href="{base}/ledger"><article><h1>Ledger</h1><p>A short unrelated preface.</p><p>The entry records a donation of bats.</p><p>Opening day was in April.</p></article>'.encode(),'text/html')
    sent=route(server);r=Run();roles=[]
    async def choose(role,p,d,s,r):
        assert 'Not original content' not in str(d);roles.append(role)
        if not d['documents']:return research.Navigate(action='search',source='web',query='bulletin date')
        if len(d['documents'])==1:return research.Navigate(action='search',source='web',query='ledger date')
        assert d['documents'][0]['state']=='unopened'
        if not d['window']:return research.Navigate(action='open',document=d['documents'][1]['read'])
        return research.Navigate(action='finish',keep=[next(e['id'] for e in d['window'] if 'donation' in e['text'])])
    gap=asyncio.run(research.investigate('What does the bulletin establish about opening day?',r,choose))
    assert not gap and roles==['web_research']*4 and r.discoveries[0].leads=={0:'Bulletin'} and r.discoveries[1].leads=={1:'Ledger'}
    assert any(p.text=='The entry records a donation of bats.' and p.paragraph==1 and p.url==base+'/ledger' for p in r.passages)
    assert sent==[(INDEX,'/api/v1/search/'),(INDEX,'/api/v1/search/'),(SITE,'/robots.txt'),(SITE,'/ledger')]
