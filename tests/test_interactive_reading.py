"""Normal local product policy, isolated state and fake HTTPS. No publisher registration."""
import asyncio
import json
import os
import socket

import httpx
import pytest

from ballagent import (access, addresses, answer, api, deepseek_web, knowledge_runtime,
                       product, research, source_http, web)
from ballagent.domain import Verdict
from ballagent.runtime import Stop
from test_native_deepseek import BODY, SECRET, reply, wire
from test_research_desk import desk


HOST='league.example'
URL='https://league.example/Game/News?gamePk=123'


def response(text,mime='text/plain'):
    return httpx.Response(200,stream=httpx.ByteStream(text.encode()),headers={'Content-Type':mime})


@pytest.fixture
def standalone(desk,monkeypatch):
    monkeypatch.setattr(os,'environ',{'HOME':str(desk),'DEEPSEEK_API_KEY':SECRET,'BASEBALL_DEEPSEEK_IPV4':'1.1.1.1'})
    policy=product.directory()/'deepseek-tools.json'
    policy.write_text('{"standalone_tools":true}');policy.chmod(0o600)
    product.local_research();product.configure_research()
    r=product.Limits().run()
    assert HOST not in web.readers(r) and not deepseek_web.content_hosts()
    assert {'search_pages','fetch'}<=web.channels(r).keys() and 'native_search' not in web.channels(r)
    return r


def assert_temporary(run,ref,kind):
    q='What was announced?';run.task.question=q;run.task.add(q,'coordinator','document')
    p,=research.window(run,ref,0)
    assert p.text==BODY and p.url==URL and p.fetched_from==kind
    run.retain([p]);v=Verdict(findings={'o0':['p0']})
    assessed=answer.assess(q,[],v,run,run.passages)
    assert assessed.refs==['p0'] and assessed.private_lines=={0:BODY} and not run.memory
    assert URL in assessed.lines[0] and BODY not in str(assessed.lines)+str(api.activity(run))
    assert not product.Limits().run().documents
    if kind in source_http.PROVIDERS:
        run.task.add(q,'coordinator','original')
        assert not answer.assess(q,[],v,run,run.passages).refs


def test_search_inline_public_text_without_host_policy_or_target_traffic(standalone,monkeypatch):
    r=standalone
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS','{}')  # disable the distinct HTML reader
    def server(req):
        assert req.url.path=='/v1/tools/search' and req.headers['host']==source_http.DEEPSEEK
        assert json.loads(req.content)==dict(query='team news',count=6,need_content=True)
        return reply({'results':[dict(title='Signing',url=URL,content=BODY),
            dict(title='Held',url='https://blogs.loc.gov/news',content='do not read'),
            dict(title='Article',url='https://www.mlb.com/news',content='do not read'),
            dict(title='Login',url='https://pay.example/news',content='Subscribe to read'),
            dict(title='Unsafe',url='https://127.0.0.1/news',content='do not read')]})
    wire(monkeypatch,server);r.web_closed.add('blogs.loc.gov')
    assert not asyncio.run(web.search_collection('team news',r,'web'))[1]
    assert list(r.documents)==[URL] and not r.passages and not (access.directory()/HOST).exists()
    assert web.candidates(r)[0]['actions']==['inspect','fetch']
    assert_temporary(r,0,source_http.DS_FACT_PAGE)
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{"league.example":{"process":false}}')
    assert not research.window(r,0,0) and not knowledge_runtime.source_allowed(r,r.passages[0])


def dns(monkeypatch,*answers):
    monkeypatch.setattr(socket,'getaddrinfo',lambda h,*a,**kw:[(0,0,0,'',(ip,443)) for ip in answers])


@pytest.mark.parametrize('case',['body','disallow','redirect','mismatch','denied','private','mixed','fake-opt-out'])
def test_selected_fetch_requires_exact_public_preflight(standalone,monkeypatch,case):
    r=standalone;calls=[];confirmed=[]
    addresses_for={'private':['127.0.0.1'],'mixed':['8.8.8.8','127.0.0.1'],'fake-opt-out':['198.18.0.4']}
    dns(monkeypatch,*addresses_for.get(case,['198.18.0.4']))
    if case=='fake-opt-out':monkeypatch.setenv('BASEBALL_CONFIRM_FAKE_IP','0')
    monkeypatch.setattr(addresses,'confirm_name',lambda h:confirmed.append(h) or '8.8.8.8')
    def server(req):
        calls.append(req.url.path)
        if req.url.path=='/v1/tools/search':
            assert not json.loads(req.content)['need_content']
            return reply({'results':[dict(title='Release',url=URL,summary='The club posted a transaction report today.')]})
        if req.url.path=='/robots.txt':
            assert req.method=='GET' and req.url.host=='8.8.8.8' and req.headers['host']==req.extensions['sni_hostname']==HOST
            assert 'authorization' not in req.headers and 'x-api-key' not in req.headers
            if case=='redirect':return httpx.Response(302,headers={'location':'https://other.example/robots.txt'})
            if case=='denied':return httpx.Response(403)
            return response('User-agent: *\n'+('Disallow: /Game/News?gamePk=123$' if case=='disallow' else 'Allow: /'))
        assert req.url.path=='/v1/tools/fetch' and json.loads(req.content)=={'url':URL}
        assert req.headers['host']==source_http.DEEPSEEK and req.headers['authorization']=='Bearer '+SECRET
        return reply({'title':'Transaction','content':BODY,**({'final_url':'https://elsewhere.example/page'} if case=='mismatch' else {})})
    wire(monkeypatch,server)
    with pytest.raises(Stop):asyncio.run(deepseek_web.fetch(r,URL))
    assert not asyncio.run(web.search_collection('transactions',r,'web',need_content=False))[1]
    with pytest.raises(Stop):asyncio.run(source_http.get(HOST,'/Game/News','gamePk=123','article',r,('text/html',),target=URL))
    assert calls==['/v1/tools/search'] and not confirmed
    _,gap=asyncio.run(web.read_document(0,r,'news',[],fetch=True))
    assert confirmed==([] if case in addresses_for else [HOST])
    assert not (product.directory()/'verified-addresses.json').exists()
    billed=case in ('body','mismatch')
    assert calls==['/v1/tools/search']+([] if case in addresses_for else ['/robots.txt'])+(['/v1/tools/fetch'] if billed else [])
    assert len(product.status(r.limits,r.id)['research_tools'])==1+int(billed)
    with pytest.raises(Stop):asyncio.run(deepseek_web.fetch(r,URL))
    if case=='body':
        assert not gap and api.activity(r)['research_inspector']['counts']['fetch_bodies']==1
        assert_temporary(r,1,source_http.DS_FETCH)
    else:
        assert gap and not r.passages and len(r.documents)==1
        if case=='denied':assert access.receipt(HOST)['held']


@pytest.mark.parametrize('route',['mwmbl','required','user','process'])
def test_unregistered_original_is_still_an_independent_checked_read(standalone,monkeypatch,route):
    r=standalone;calls=[]
    address='2606:4700:4700::1111' if route=='user' else '8.8.8.8'
    dns(monkeypatch,address)
    if route=='process':monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{"league.example":{"process":true}}')
    if route=='mwmbl':
        monkeypatch.setenv('BASEBALL_SEARCH_INDEX','mwmbl');monkeypatch.setenv('BASEBALL_MWMBL_IPV4','1.1.1.1')
    if route=='required':r.context.publisher_scope=(HOST,)
    def server(req):
        if req.headers['host']!=HOST:
            rows=[dict(title='News',url=URL,content='not the original')]
            if route=='mwmbl':return reply(rows)
            if route=='process':return reply({'results':rows})
            assert json.loads(req.content)==dict(query='news site:league.example',count=6,need_content=False)
            return reply({'results':rows+[dict(title='Wrong site',url='https://another.example/news',content=BODY)]})
        assert 'authorization' not in req.headers and req.url.host==address
        calls.append(req.url.raw_path)
        if req.url.path=='/robots.txt':
            dns(monkeypatch,'127.0.0.1')  # the actual article must use the previously checked address
            return response('User-agent: *\nAllow: /')
        return response(f'<link rel="canonical" href="{URL}"><article><h1>Deal</h1><p>{BODY}</p></article>','text/html')
    wire(monkeypatch,server)
    if route=='user':web.user_links(r,'Read '+URL)
    elif route=='required':
        assert asyncio.run(web.search_collection('news -site:league.example',r,'web'))[1]
        assert not asyncio.run(web.search_collection('news site:league.example',r,'web'))[1]
    else:assert not asyncio.run(web.search_collection('news',r,'web'))[1]
    assert list(r.documents)==[URL] and not calls and web.candidates(r)[0]['actions']==['open']
    assert not asyncio.run(web.read_document(0,r,'news',[]))[1]
    assert calls==[b'/robots.txt',b'/Game/News?gamePk=123']
    assert r.context.source_addresses=={HOST:address} and not product.Limits().run().context.source_addresses
    assert_temporary(r,0,URL)


@pytest.mark.parametrize('case',['redirect','canonical','noai','paywall','byline'])
def test_selected_html_stops_on_redirect_identity_and_page_restrictions(standalone,monkeypatch,case):
    r=standalone;web.user_links(r,URL);dns(monkeypatch,'8.8.8.8');calls=[]
    def server(req):
        calls.append(req.url.path)
        if req.url.path=='/robots.txt':return response('User-agent: *\nAllow: /')
        if case=='redirect':return httpx.Response(301,headers={'Location':'https://elsewhere.example/story'})
        target=URL if case!='canonical' else 'https://elsewhere.example/story'
        notice={'noai':'<meta name="robots" content="noai">','byline':'(AP)',
                'paywall':'<meta itemprop="isAccessibleForFree" content="false">'}.get(case,'')
        return response(f'<link rel="canonical" href="{target}"><article><h1>Deal</h1>{notice}<p>{BODY}</p></article>','text/html')
    wire(monkeypatch,server)
    for _ in range(2):assert asyncio.run(web.read_document(0,r,'deal',[]))[1]
    assert calls==['/robots.txt','/Game/News'] and not r.passages and not research.window(r,0,0)
    if case in ('noai','paywall','byline'):assert not deepseek_web.allowed(r,URL)


def test_explicit_scopes_stay_closed(standalone,monkeypatch):
    r=standalone
    for bad in ('https://www.mlb.com/story','https://api.deepseek.com/story','https://api.crossref.org/story',
                'https://www.retrosheet.org/gamelogs/x','https://user@league.example/x','https://x.localhost/x',
                'https://a.example/../x','https://league.example/recap?next=bad'):
        assert not web.original_allowed(r,bad) and not deepseek_web.allowed(r,bad)
    cloud=product.Limits(profile='cloud').run()
    assert not web.original_allowed(cloud,URL) and not deepseek_web.allowed(cloud,URL)
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS','{"other.example":null}')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS','["elsewhere.example"]')
    assert not web.original_allowed(r,URL) and not deepseek_web.allowed(r,URL)
    monkeypatch.delenv('BASEBALL_WEB_PUBLISHERS');monkeypatch.delenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS')
    for bad in ('{','{"league.example":{"process":false}}','{"league.example":{"process":1}}'):
        monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS',bad)
        assert not web.original_allowed(r,URL) and not deepseek_web.allowed(r,URL)
        assert not deepseek_web.content_request(r,'news site:'+HOST,(),True)
    monkeypatch.delenv('BASEBALL_WEB_DOCUMENT_RIGHTS');monkeypatch.setenv('BASEBALL_DISCOVERY_ONLY','1')
    assert not web.original_allowed(r,URL) and not deepseek_web.allowed(r,URL)
    assert not deepseek_web.content_request(r,'news',(),True)
