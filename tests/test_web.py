import asyncio
import json
import socket

import httpx
import pytest

from ballagent import web
from ballagent.agent import ask
from ballagent.domain import Plan, Verdict
from ballagent.runtime import Run


@pytest.mark.parametrize('case', ['supported','empty','conflict','blocked','redirect','wrong_page','quota','public_pin','bad_pin','reserved_pin','mixed_dns','denied','bad_contact'])
def test_source_to_final(case,monkeypatch):
    wire=[]; dns=[]
    monkeypatch.setenv('BASEBALL_CROSSREF_ENABLED','0')
    pins={'public_pin':'208.80.154.224','bad_pin':'en.wikipedia.org','reserved_pin':'198.18.0.102'}
    monkeypatch.delenv('BASEBALL_WIKI_IPV4',raising=False)
    if case in pins: monkeypatch.setenv('BASEBALL_WIKI_IPV4',pins[case])
    monkeypatch.setenv('BASEBALL_WIKI_CONTACT','operator@example.invalid' if case!='bad_contact' else 'unsafe\r\nvalue')
    async def resolve(self,host,port,**opts):
        assert case not in pins
        dns.append(host)
        if case=='mixed_dns': return [(socket.AF_INET,socket.SOCK_STREAM,6,'',(ip,443)) for ip in ('208.80.154.224','127.0.0.1')]
        return [(socket.AF_INET,socket.SOCK_STREAM,6,'',('198.18.1.1' if case=='blocked' else '208.80.154.224',443))]
    monkeypatch.setattr(asyncio.BaseEventLoop,'getaddrinfo',resolve)
    def respond(req):
        wire.append(req)
        assert req.url.host=='208.80.154.224' and req.headers['host']=='en.wikipedia.org' and req.extensions['sni_hostname']=='en.wikipedia.org'
        assert 'authorization' not in req.headers and req.url.path=='/w/api.php'
        assert req.headers['user-agent']=='BaseballAgentBot/0.2 (operator@example.invalid)'
        if case=='denied': return httpx.Response(403)
        if case=='redirect': return httpx.Response(302,headers={'Location':'http://localhost/private'})
        if 'list' in req.url.params:
            payload={'search':[{'ns':0,'pageid':17,'title':'Tern Cup','snippet':'Unofficial preview says Red won.'},
                               {'ns':0,'pageid':22,'title':'Tern final'}]}
        else:
            assert req.url.params['pageids']=='17|22'
            payload={'pages':[{'ns':0,'pageid':18 if case=='wrong_page' else 17,'title':'Tern Cup','lastrevid':99,
                               'extract':'' if case=='empty' else 'The Blue team won the Tern Cup.'}]}
            if case=='conflict': payload['pages'].append({'ns':0,'pageid':22,'title':'Tern final','lastrevid':101,'extract':'The Green team won the Tern Cup.'})
        return httpx.Response(200,headers={'Content-Type':'application/json'},stream=httpx.ByteStream(json.dumps({'query':payload}).encode()))
    client=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(respond),**kw))
    from scripted_roles import scripted
    @scripted
    async def call(role,prompt,data,cls,run):
        if role=='planner': return Plan(lookups=[],search='Tern Cup baseball final')
        assert 'operator@example.invalid' not in str(data)
        assert 'preview' not in str(data) and len(data['passages'])>0
        return Verdict(findings={data['question']:['p0']},disputed=[0,1] if case=='conflict' else [])
    run=Run(web_left=1 if case=='quota' else 2)
    final=asyncio.run(ask('Who won the baseball Tern Cup?',root=None,run=run,call=call))
    assert 'preview' not in final and 'Red won' not in final
    assert 'operator@example.invalid' not in str(run.events)+final
    if case=='denied': assert 'HTTP 403' in final
    assert len(wire)==(0 if case in ('blocked','mixed_dns','reserved_pin','bad_pin','bad_contact') else 1 if case in ('redirect','quota','denied') else 2)
    if case in ('supported','public_pin'): assert 'Blue team won' in final and 'oldid=99' in final
    elif case=='conflict': assert 'single conclusion' in final and 'Blue team' in final and 'Green team' in final and 'oldid=101' in final
    else: assert 'could not verify' in final and 'Blue team' not in final
