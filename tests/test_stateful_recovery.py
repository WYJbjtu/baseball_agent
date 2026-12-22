import asyncio
import json

import pytest

from ballagent import access
from ballagent.runtime import Run, Stop
from tools import stateful_recovery as recovery


def test_no_review_no_dns_or_claim(monkeypatch):
    monkeypatch.setattr(recovery,'git',lambda *args:'')
    monkeypatch.setattr(recovery,'public_pin',lambda *_:pytest.fail('unexpected DNS'))
    with pytest.raises((Stop,FileNotFoundError)):asyncio.run(recovery.probe(Run()))
    assert not access.directory().exists()


@pytest.mark.parametrize('result',['valid','429','403','retry','rate unknown','dns','bad body'])
def test_recovery_exactly_once_across_failures(monkeypatch,result):
    dns=[];sent=[];r=Run(web_left=1)
    monkeypatch.setattr(recovery,'clearance',lambda:'fixture')
    def resolve(h):
        dns.append(h)
        if result=='dns':raise OSError
        return '1.1.1.1'
    monkeypatch.setattr(recovery,'public_pin',resolve)
    async def wire(host,path,params,stage,run,types,cap,rpc,sites,ua,observe):
        assert (host,path,params,stage,rpc)==('api.crossref.org','/works',{'rows':'0'},'discovery',None)
        sent.append(host);code=int(result) if result in ('429','403') else 200
        observe(code,{'retry-after':'120'} if result=='retry' else {'x-rate-limit-limit':'1'} if result=='rate unknown' else {'x-rate-limit-limit':'1','x-rate-limit-interval':'4s'})
        if code!=200:raise Stop('restriction')
        return b'{}' if result=='bad body' else b'{"status":"ok","message-type":"work-list","message":{"items":[]}}'
    monkeypatch.setattr(recovery.source_http,'_get',wire)
    if result=='valid':asyncio.run(recovery.probe(r))
    else:
        with pytest.raises(Stop):asyncio.run(recovery.probe(r))
    assert (access.directory()/'stateful-01-recovery.used').is_file()
    if result=='valid':assert json.loads((access.directory()/recovery.HOST).read_text())['interval']==4
    with pytest.raises(Stop):asyncio.run(recovery.probe(Run(web_left=1)))
    async def ordinary():
        async with access.allocation(recovery.HOST,Run()):pytest.fail('ordinary traffic')
    with pytest.raises(Stop):asyncio.run(ordinary())
    assert len(dns)==1 and len(sent)==int(result!='dns')
