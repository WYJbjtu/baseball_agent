"""Structural fixture from the Wrigley failure, different place and synthetic prose."""
import asyncio
import httpx
import pytest
from ballagent import web
from ballagent.runtime import Run
from test_sources import wire


@pytest.mark.parametrize('case',['record','cms wrapper','missing','nested card','card ancestor','inset ancestor','card wrapper','inset wrapper','facts cms','linked headline','outer linked headline','two bodies','restricted','robots','outside places'])
def test_identified_place_record_only(case,wire):
    path='/places/pine-ground.htm' if case!='outside places' else '/subjects/pine-ground.htm'
    url='https://www.nps.gov'+path
    body='<div class="Place__Content"><p>Local clubs leased the grove.</p><aside><p>Inset.</p></aside><p data-nosnippet>Restricted.</p></div>'
    if case=='missing':body=''
    elif case=='nested card':body=body.replace('<p>Local','<article><p>Other').replace('grove.</p>','grove.</p></article>')
    elif case=='two bodies':body+=body
    elif case=='card ancestor':body='<article><h2><a href="/other">Other record</a></h2>'+body+'</article>'
    elif case=='inset ancestor':body='<div class="Place__Inset"><div class="Place__Facts">'+body+'</div></div>'
    name='<a href="/other">Other document</a>' if case=='linked headline' else 'Pine ground'
    html=f'<link rel="canonical" href="{url}"><meta property="og:type" content="website"><div id="main"><div class="Place container"><header class="Place__Header"><h1>{name}</h1></header><div class="clearfix"><div class="Place__Inset"><p>Inset.</p></div>{body}</div></div></div>'
    if case=='outer linked headline':html=html.replace('<h1>Pine ground</h1>','<a href="/other"><h1>Pine ground</h1></a>')
    if case=='card wrapper':html=html.replace('<div class="clearfix">','<article class="clearfix"><h2><a href="/secondary">Other</a></h2>').replace('</div></div></div></div>','</div></article></div></div>')
    if case=='inset wrapper':html=html.replace('class="clearfix"','class="Place__Inset clearfix"')
    if case=='facts cms':html=html.replace('<div class="clearfix">','<div class="cs_control Place__Facts"><div class="clearfix">')+'</div>'
    if case=='cms wrapper':html=html.replace('<div class="clearfix">','<div class="cs_control"><div class="clearfix">')+'</div>'
    if case=='restricted':html+='<meta name="robots" content="max-snippet:0">'
    def serve(req):
        if req.url.path=='/robots.txt':
            raw=b'User-agent: *\nDisallow: '+(b'/' if case=='robots' else b'/secret');mime='text/plain'
        else:
            assert req.url.path==path; raw=html.encode();mime='text/html'
        return httpx.Response(200,headers={'content-type':mime},stream=httpx.ByteStream(raw))
    sent=wire(serve);run=Run();web.remember(run,[('Pine ground',url)],{web.NPS})
    ps,gap=asyncio.run(web.read_document(0,run,'clubs',run.passages));assert len(sent)==(1 if case=='robots' else 2)
    if case in ('record','cms wrapper'):assert [p.text for p in ps]==run.documents[url].blocks==['Local clubs leased the grove.'] and not gap
    else:assert not ps and not run.passages and run.documents[url].failure==gap and gap
