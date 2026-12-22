"""Wire-level discovery, admission and bounded document inspection; no external services."""
import asyncio
from scripted_roles import scripted
import json

import httpx
import pytest

from ballagent import agent, web
from ballagent.domain import Plan,Verdict
from ballagent.runtime import Run

INDEX='api.mwmbl.org'
SITE='books.example'
URL='https://books.example/history/amber'
SITES={SITE:'1.1.1.1','archive.example':'8.8.4.4'}


def response(data,mime='application/json',**headers):
    if not isinstance(data,bytes): data=json.dumps(data).encode()
    return httpx.Response(200,headers={'content-type':mime,**headers},stream=httpx.ByteStream(data))


@pytest.fixture
def route(monkeypatch):
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS',json.dumps(SITES));monkeypatch.setenv('BASEBALL_MWMBL_IPV4','8.8.8.8')
    monkeypatch.setenv('BASEBALL_EXA_IPV4','9.9.9.9');monkeypatch.setenv('BASEBALL_SEARCH_INDEX','mwmbl')
    monkeypatch.setenv('BASEBALL_WIKI_CONTACT','keep-private@example.invalid');monkeypatch.setenv('BASEBALL_NPS_API_KEY','never-send')
    original=httpx.AsyncClient
    def install(fn):
        sent=[]
        def check(req):
            h=req.headers['host']; sent.append((h,req.url.path)); assert req.url.host=={**SITES,INDEX:'8.8.8.8','mcp.exa.ai':'9.9.9.9'}[h]
            assert req.extensions['sni_hostname']==h and req.url.scheme=='https'
            assert 'x-api-key' not in req.headers and 'authorization' not in req.headers and 'example.invalid' not in str(req.headers)
            if h!='mcp.exa.ai': assert req.method=='GET' and not req.content and 'Mcp-Session-Id' not in req.headers
            return fn(req)
        def new(**kw):
            assert not kw['trust_env'] and not kw['follow_redirects'] and kw.get('verify',True) is True
            return original(transport=httpx.MockTransport(check),**kw)
        monkeypatch.setattr(httpx,'AsyncClient',new)
        # Historical protocol fixtures only, after replacing every HTTP transport.
        from ballagent import access
        monkeypatch.setattr(access,'EXA_HELD','held-index.invalid')
        return sent
    return install


def body():
    return response(f'''<html><head><link rel="canonical" href="{URL}"></head><body><main>
    <article><h1>Amber Park</h1><p>The park was inaugurated in June.</p><p>The Amber grounds opened in 1910.</p>
    <p>At first the concession sold lemonade.</p><p>A <a href="/history/map">map of the grounds</a> survives.</p>
    <p hidden>UNVERIFIED</p><aside><p>UNVERIFIED</p></aside></article></main></body></html>'''.encode(),'text/html')


def test_choose_candidate_then_inspect_another_paragraph_locally(route):
    def serve(req):
        if req.headers['host']==INDEX:
            assert dict(req.url.params)=={'s':'Amber grounds'}
            return response([{'url':u,'title':[{'value':t}],'extract':[{'value':'UNVERIFIED preview!'}]} for u,t in [
                (URL.replace('/amber','/wrong'),'Amber the singer'),(URL,'History of Amber Park')]])
        if req.url.path=='/robots.txt':return response(b'User-agent: *\nDisallow: /private','text/plain')
        assert req.url.path=='/history/amber';return body()
    sent=route(serve); run=Run(); question='When did the Amber grounds open?'
    @scripted
    async def call(role,prompt,data,cls,run):
        assert 'UNVERIFIED' not in str(data)
        if role=='judge':
            assert 'candidates' not in data and 'Amber the singer' not in str(data)
            return Verdict(findings={question:[f'p{next(i for i,p in enumerate(data["passages"]) if "1910" in p["text"])}']})
        if 'candidates' not in data:return Plan(source='web',search='Amber grounds',revisit=True)
        assert data['searches']==[{'source':'web','query':'Amber grounds','refs':[0,1]}]
        lead = next(c for c in data['candidates'] if c['url']==URL)
        assert data['candidates'][0]['state']=='unopened'
        if not data['passages']:
            assert lead['state']=='unopened'
            return Plan(read=lead['read'],revisit=True)
        assert lead['state']=='opened'
        assert any(c['title']=='map of the grounds' for c in data['candidates'])
        return Plan(read=lead['read'],focus='concession beverage')
    final=asyncio.run(agent.ask(question,root=None,run=run,call=call));assert '1910' in final and URL in final
    assert any(p['paragraph']==2 for p in [e for e in run.events if e['event']=='passages'][-1]['sources'])
    assert sent==[(INDEX,'/api/v1/search/'),(SITE,'/robots.txt'),(SITE,'/history/amber')]
    assert run.discoveries[0].leads=={0:'Amber the singer',1:'History of Amber Park'}
    assert run.documents[URL].blocks[2]=='At first the concession sold lemonade.'
    assert run.documents['https://books.example/history/map'].linked_from==1


@pytest.mark.parametrize('case',['success','over-budget','redirect','wrong-id','unsupported','bad-session','rpc-error','rpc-denial'])
def test_only_fixed_exa_search_handshake_and_no_session_leak(case,route,monkeypatch):
    monkeypatch.setenv('BASEBALL_SEARCH_INDEX','exa');run=Run(web_left=3 if case=='over-budget' else 8)
    methods=[]
    def serve(r):
        if r.headers['host']!= 'mcp.exa.ai':
            return response(b'User-agent: *\nDisallow: /private','text/plain') if r.url.path=='/robots.txt' else body()
        req=json.loads(r.content); method=req['method']; methods.append(method)
        assert r.method=='POST' and r.url.path=='/mcp' and dict(r.url.params)=={'tools':'web_search_advanced_exa'}
        hdr={}
        if method=='initialize':
            assert 'mcp-session-id' not in r.headers
            if case=='redirect':return httpx.Response(302,headers={'Location':URL})
            data={'protocolVersion':'2025-03-26'};hdr['mcp-session-id']='bad session' if case=='bad-session' else 'session-only'
        else:
            assert r.headers['mcp-session-id']=='session-only'
            if method=='notifications/initialized':return httpx.Response(202)
            if method=='tools/list':data={'tools':[] if case=='unsupported' else [{'name':'web_search_advanced_exa'}]}
            else:
                assert method=='tools/call';p=req['params'];a=p['arguments'];assert p['name']=='web_search_advanced_exa'
                assert a['query']=='amber park' and 'includeDomains' not in a and a['textMaxCharacters']==1
                data={'isError':case=='rpc-error','content':[{'type':'text','text':json.dumps({'results':[{'title':'Amber','url':URL,'text':'UNVERIFIED'}]})}]}
        envelope={'jsonrpc':'2.0','id':9 if case=='wrong-id' else req['id'],'result':data}
        if case=='rpc-denial': envelope={'jsonrpc':'2.0','id':req['id'],'error':{'code':-32000,'message':'provider details'}}
        return response(('event: message\ndata: '+json.dumps(envelope)+'\n\n').encode(),'text/event-stream',**hdr)
    sent=route(serve);ps,gap=asyncio.run(web.search_collection('amber park',run,'web',focus='private local question'))
    assert not ps and 'session-only' not in str(run.events) and 'UNVERIFIED' not in str(run.documents)
    if case=='success':
        assert list(run.documents)==[URL];ps,gap=asyncio.run(web.read_document(0,run,'park',[]));assert ps and not gap
        assert methods==['initialize','notifications/initialized','tools/list','tools/call'] and len(sent)==6
    else: assert not run.documents and gap and len(sent)<=4
    if case=='rpc-denial': assert any(e.get('refused') for e in run.events) and 'provider details' not in str(run.events)
    if case=='over-budget':assert methods==['initialize','notifications/initialized','tools/list']


@pytest.mark.parametrize('case',['unique','ambiguous','weak','other-question','budget','blocked','no-read'])
def test_low_level_discovery_then_explicit_selection(case,route,monkeypatch):
    # Exercise the underlying primitives independently of research() prioritization.
    monkeypatch.setattr(web,'research',web.search_collection)
    def serve(r):
        if r.headers['host']==INDEX:
            rows=[{'title':[{'value':'Gazette' if case=='weak' else 'Ballpark Gazette | Collection'}],'url':URL,'extract':'1940 preview'}]
            if case=='ambiguous':rows.append({**rows[0],'url':URL+'-other'})
            return response(rows)
        if r.url.path=='/robots.txt':return response(b'User-agent: *\nDisallow: '+(b'/' if case=='blocked' else b'/private'),'text/plain')
        return response(f'<link rel="canonical" href="{URL}"><article><h1>Ballpark Gazette</h1><p>The first issue appeared in 1920.</p></article>'.encode(),'text/html')
    sent=route(serve);run=Run(web_left=2 if case=='budget' else 8)
    @scripted
    async def call(role,prompt,data,cls,run):
        if role=='judge':
            assert 'candidates' not in data and '1940 preview' not in str(data)
            return Verdict(findings={question:['p0']})
        if 'searches' not in data: return Plan(source='web',search='Ballpark Gazette first issue')
        if not data['passages'] and case in ('unique','blocked') and data['candidates'][0]['state']=='unopened':
            return Plan(read=data['searches'][0]['refs'][0])
        return Plan()
    question='What happened to the other journal?' if case=='other-question' else 'When did the Ballpark Gazette first appear?'
    final=asyncio.run(agent.ask(question,root=None,run=run,call=call))
    if case=='unique':assert '1920' in final and URL in final and len(sent)==3
    else:assert URL not in final and '1920' not in final and len(sent)==(2 if case=='blocked' else 1)
    assert '1940' not in final


@pytest.mark.parametrize('case',['stale','sixth','duplicate-url'])
def test_search_artifact_keeps_current_labels_and_stable_refs(case,route):
    run=Run();name='Harbor Scorebook'
    if case=='stale':web.remember(run,[(name,URL)],SITES)
    def respond(r):
        if r.headers['host']!=INDEX:
            return response(b'User-agent: *\nDisallow: /private','text/plain') if r.url.path=='/robots.txt' else body()
        pairs=[('Collection index' if case=='stale' else name,URL)]
        if case=='sixth':pairs += [('Other',URL+str(i)) for i in range(4)]+[(name,URL+'-other')]
        if case=='duplicate-url':pairs*=2
        return response([{'title':[{'value':t}],'url':u} for t,u in pairs])
    sends=route(respond);ps,_=asyncio.run(web.search_collection('Harbor Scorebook',run,'web',focus='Who created the Harbor Scorebook?'))
    assert not ps and len(sends)==1
    leads=run.discoveries[0].leads
    assert leads[0]==('Collection index' if case=='stale' else name)
    assert len(leads)==(6 if case=='sixth' else 1)


def test_only_exact_approved_plain_https_articles_can_become_references(route):
    run=Run(); invalid=['http://books.example/x','https://books.example:443/x','https://books.example@elsewhere.org/x',
        URL+'?token=secret',URL+'#frag',URL+'/%2e',URL+'/../private',URL+'.pdf','https://other.books.example/x',URL+'//p',
        'https://developer.nps.gov/api/v1/people','https://127.0.0.1/test','https://books.example\\@localhost/private']
    assert not web.remember(run,[('preview',u) for u in invalid],SITES)
    assert asyncio.run(web.read_document(0,run,'claim',[]))[0]==[]


@pytest.mark.parametrize('case',['robots','403','canonical','listing','paywall','oversize','missing-id','teaser','snippet-meta','snippet-header','microdata','451'])
def test_unverified_body_does_not_reach_evidence(case,route):
    run=Run();web.remember(run,[('Label',URL),('Other',URL+'-other')],SITES)
    def respond(r):
        if r.url.path=='/robots.txt':return response(b'User-agent: *\nDisallow: /history' if case=='robots' else b'User-agent: *\nDisallow: /private','text/plain')
        if case in ('403','451'):return httpx.Response(int(case))
        if case=='oversize':return response(b'x'*250001,'text/html')
        html=('<link rel="canonical" href="'+(URL+'/wrong' if case=='canonical' else '' if case=='missing-id' else URL)+'"><main><h1>Listing</h1>'
              +('<article><h1>Actual</h1>' if case!='listing' else '<article><a href="other">Only a preview</a>')
              +'<p>About Amber.</p></article></main>'+('<script>{"isAccessibleForFree":false}</script>' if case=='paywall' else ''))
        if case=='teaser': html=html.replace('<h1>Listing</h1>','').replace('<h1>Actual</h1>','<h1><a href="/other">Another document</a></h1>')
        if case=='microdata':html='<meta itemprop="isAccessibleForFree" content="False">'+html
        if case=='snippet-meta':html='<meta name="robots" content="max-snippet:0">'+html
        return response(html.encode(),'text/html',**({'X-Robots-Tag':'max-snippet: 50'} if case=='snippet-header' else {}))
    sent=route(respond)
    ps,gap=asyncio.run(web.read_document(0,run,'park',[]));assert not ps and gap
    count=len(sent);ps,gap=asyncio.run(web.read_document(0,run,'different',[]));assert not ps and len(sent)==count
    if case in ('403','451'):
        ps,gap=asyncio.run(web.read_document(1,run,'different',[]));assert not ps and len(sent)==count and SITE in run.web_closed
