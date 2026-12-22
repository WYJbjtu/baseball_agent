"""Controlled wire and final-answer checks. No live provider or model."""
import asyncio
from scripted_roles import scripted
import json

import httpx
import pytest

from ballagent import agent, web
from ballagent.domain import Plan, Verdict
from ballagent.runtime import Run


def json_body(obj):
    return httpx.Response(200,headers={'Content-Type':'application/json'},stream=httpx.ByteStream(json.dumps(obj).encode()))


@pytest.fixture
def wire(monkeypatch):
    for k in ('BASEBALL_WEB_ENABLED','BASEBALL_WIKI_CONTACT','BASEBALL_WEB_CONTACT','BASEBALL_CROSSREF_ENABLED'):
        monkeypatch.delenv(k,raising=False)
    monkeypatch.setenv('BASEBALL_WEB_APP','BallTestBot/2.1')
    monkeypatch.setenv('BASEBALL_CROSSREF_IPV4','8.8.8.8')
    monkeypatch.setenv('BASEBALL_NPS_API_IPV4','1.1.1.1')
    monkeypatch.setenv('BASEBALL_NPS_PAGE_IPV4','8.8.4.4')
    monkeypatch.setenv('BASEBALL_NPS_API_KEY','private-test-nps')
    monkeypatch.setenv('HTTPS_PROXY','https://127.0.0.1:9999')
    client = httpx.AsyncClient
    def install(serve):
        # Simulate a permitted provider only behind the closed mock transport.
        from ballagent import access
        monkeypatch.setattr(access,'HELD_ORIGIN',None)
        requests=[]
        def send(r):
            host=r.headers['host']; requests.append((host,r.url.path))
            assert r.url.host=={web.CROSSREF:'8.8.8.8','developer.nps.gov':'1.1.1.1',web.NPS:'8.8.4.4'}[host]
            assert r.method=='GET' and r.url.scheme=='https' and r.extensions['sni_hostname']==host
            assert r.headers['user-agent']=='BallTestBot/2.1' and 'authorization' not in r.headers
            assert r.headers.get('X-Api-Key')==('private-test-nps' if host=='developer.nps.gov' else None)
            assert 'private-test-nps' not in str(r.url)
            return serve(r)
        def build(**kw):
            assert kw['trust_env'] is False and kw['follow_redirects'] is False and kw.get('verify',True) is True
            return client(transport=httpx.MockTransport(send),**kw)
        monkeypatch.setattr(httpx,'AsyncClient',build)
        return requests
    return install


DOI='10.1234/test.31'
PAGE='https://www.nps.gov/people/jay-finch.htm'


def serve(r):
    if r.url.path=='/works':
        assert r.url.params['select']=='DOI'
        return json_body({'status':'ok','message-type':'work-list','message':{'items':[{'DOI':DOI,'snippet':'UNVERIFIED'}]}})
    if r.url.path=='/works/'+DOI:
        return json_body({'status':'ok','message-type':'work','message':{'title':['Field notes'],'DOI':DOI,'abstract':'<jats:p>Jay Finch designed the park.</jats:p>'}})
    if r.url.path=='/api/v1/people': return json_body({'data':[{'title':'Jay Finch','url':PAGE,'listingDescription':'UNVERIFIED','bodyText':'UNVERIFIED'}]})
    if r.url.path=='/robots.txt': return httpx.Response(200,headers={'content-type':'text/plain'},stream=httpx.ByteStream(b'User-agent: *\nDisallow: /secret'))
    assert r.url.path=='/people/jay-finch.htm'
    html=f'<meta property="og:url" content="{PAGE}"><h1 class="page-title">Jay Finch</h1><div class="Person__Content"><p>The designer was born in Dover.</p></div><footer><p>UNVERIFIED</p></footer>'
    return httpx.Response(200,headers={'content-type':'text/html'},stream=httpx.ByteStream(html.encode()))


@pytest.mark.parametrize('case',['supported','conflict','irrelevant','partial','refusal','empty'])
def test_adaptive_independent_documents(case,wire):
    def endpoint(r):
        if r.url.path=='/works' and case=='refusal':return httpx.Response(403)
        if r.url.path=='/works' and case=='empty':return json_body({'status':'ok','message-type':'work-list','message':{'items':[]}})
        if r.url.path=='/people/jay-finch.htm' and case=='partial':return httpx.Response(401)
        if r.url.path=='/people/jay-finch.htm' and case=='conflict':
            return httpx.Response(200,headers={'content-type':'text/html'},stream=httpx.ByteStream(f'<meta property="og:url" content="{PAGE}"><h1 class="page-title">Park</h1><div class="Person__Content"><p>Arlo Finch, not Jay, designed the park.</p></div>'.encode()))
        return serve(r)
    requests=wire(endpoint); run=Run(); question='Who designed the park and where was the designer born?'
    @scripted
    async def call(role,prompt,data,cls,run):
        assert 'private-test' not in str(data) and 'UNVERIFIED' not in str(data)
        if role=='judge':
            assert 'candidates' not in data
            ps=data['passages']; assert ps
            return Verdict(findings=({'Who designed the park':[f'p{i}' for i in range(len(ps))]} if case not in ('irrelevant','conflict') else {}) | ({'where was the designer born':[]} if case=='partial' else {}),disputed=[0,1] if case=='conflict' else [])
        if 'passages' not in data:return Plan(search='park designers',source='crossref',revisit=True)
        if not any(d['source']=='nps' for d in data.get('searches',[])):
            if case=='refusal': assert 'crossref' not in data['available_sources'] and '403' in data['source_limitation']
            elif case=='empty': assert 'no matching' in data['source_limitation']
            else: assert 'Jay Finch' in data['passages'][0]['text']
            return Plan(lookups=[],search='Jay Finch' if data['passages'] else 'park designer',source='nps')
        return Plan(read=next(c['read'] for c in data['candidates'] if c['url']==PAGE))
    text=asyncio.run(agent.ask(question,root=None,run=run,call=call))
    assert 'UNVERIFIED' not in text and 'private-test' not in str(run.events)+text
    assert len(requests)==(4 if case in ('empty','refusal') else 5)
    if case=='irrelevant':assert 'did not establish' in text and 'http' not in text
    elif case=='partial':assert '401' in text and DOI in text and 'Not established' in text and PAGE not in text
    elif case=='conflict':assert 'single conclusion' in text and 'Arlo' in text and DOI in text and PAGE in text
    elif case in ('refusal','empty'): assert PAGE in text and DOI not in text and 'limitation' not in text
    else:assert DOI in text and PAGE in text and 'designed' in text and 'Dover' in text


@pytest.mark.parametrize(('case','reason','sends'),[('401','authentication',1),('402','billing',1),('429','rate limit',1),('500','HTTP failure',1),('malformed','invalid discovery',1),('wrong-id','unmatched',2),('transport','transport',1),('budget','budget',1),('empty-abstract','no usable passage',2)])
def test_discovery_not_evidence(case,reason,sends,wire):
    def endpoint(r):
        if case.isdigit():return httpx.Response(int(case))
        if case=='malformed':return json_body({'error':'not a list'})
        if case=='transport':raise httpx.ConnectError('hidden exception')
        if r.url.path.startswith('/works/'):
            return json_body({'status':'ok','message-type':'work','message':{'title':['test'],'DOI':'10.1234/other' if case=='wrong-id' else DOI,'abstract':''}})
        return serve(r)
    requests=wire(endpoint); run=Run(web_left=1 if case=='budget' else 6)
    passages,gap=asyncio.run(web.research('ballpark',run,'crossref'))
    assert not passages and not run.passages and reason in gap and len(requests)==sends
    if case in ('wrong-id','empty-abstract','budget'):
        assert run.discoveries[0].leads=={0:DOI} and web.candidates(run)[0]['state']=='unavailable'
        assert run.documents['https://'+web.CROSSREF+'/works/'+DOI].failure
    assert 'hidden exception' not in str(run.events)


@pytest.mark.parametrize(('case','sends'),[('robots',2),('rate',2),('delay',2),('window',2),('challenge',2),('redirect',3),('wrong-page',3),('foreign',1),('unsafe',1)])
def test_source_restrictions(case,sends,wire):
    def endpoint(r):
        if case in ('foreign','unsafe') and r.url.path=='/api/v1/people':return json_body({'data':[{'url':PAGE.replace('www.nps.gov','other.test') if case=='foreign' else PAGE.replace('jay-finch','%2e%2e/secret')}]})
        if r.url.path=='/robots.txt' and case in ('robots','rate','delay','window','challenge'):
            rule={'robots':'Disallow: /people/*finch.htm$','rate':'Request-rate: 1/5','delay':'Crawl-delay: 0.5','window':'Visit-time: 1300-1301','challenge':''}[case]
            return httpx.Response(200,headers={'content-type':'text/plain'},stream=httpx.ByteStream(('User-agent: *\n'+rule if case!='challenge' else '<html>challenge</html>').encode()))
        if r.url.path=='/people/jay-finch.htm':
            if case=='redirect':return httpx.Response(302,headers={'location':'http://127.0.0.1/private'})
            return httpx.Response(200,headers={'content-type':'text/html'},stream=httpx.ByteStream(b'<h1>Not an identified biography</h1>'))
        return serve(r)
    requests=wire(endpoint); run=Run(); ps,gap=asyncio.run(web.search_collection('Jay Finch',run,'nps'))
    assert ps==[]
    if run.documents: ps,gap=asyncio.run(web.read_document(0,run,'Jay Finch',[]))
    assert ps==[] and gap and len(requests)==sends


def test_short_work_keeps_nonmatching_finding_before_assessment(wire):
    def endpoint(r):
        if r.url.path=='/works':
            assert dict(r.url.params)=={'query.bibliographic':'field notes','filter':'has-abstract:true','rows':'1','select':'DOI'}
            return serve(r)
        assert not r.url.params  # no local focus added to the document request
        abstract='<p>Field notes: background.</p><p>Field notes: method.</p><p>Attendance doubled.</p>'
        return json_body({'status':'ok','message-type':'work','message':{'DOI':DOI,'title':['Field notes'],'abstract':abstract}})
    wire(endpoint)
    ps,gap=asyncio.run(web.research('field notes',Run(),'crossref',focus='What was the change? private qualifier'))
    assert gap is None and [p.paragraph for p in ps]==[0,1,2] and ps[2].text=='Attendance doubled.'
    long_docs=['Ballpark.']*8+['Only the transport to the park changed.']
    short=web.excerpts('Title','https://fixture.test',long_docs,'transport',abstract=True)
    assert len(short)==2 and short[0].paragraph==8


def test_refusal_blocks_changed_query_and_new_turn_is_separate(wire):
    requests=wire(lambda r:httpx.Response(403))
    @scripted
    async def call(role,prompt,data,cls,run):
        return Plan(lookups=[],source='crossref',search='parks' if 'passages' not in data else 'historic park')
    run=Run(); text=asyncio.run(agent.ask('Who designed the park?',root=None,run=run,call=call))
    assert len(requests)==1 and not run.published and 'HTTP 403' in text
    assert any(e.get('refused') for e in run.events if e['event']=='web_stop')
    assert 'crossref' not in web.available(run) and 'crossref' in web.available(Run())
