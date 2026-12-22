import asyncio,json
import pytest
from ballagent import access
from ballagent.runtime import Run,Stop
from tools import stateful_registration as reg


def test_registration_no_recovery_no_dns(tmp_path,monkeypatch):
    monkeypatch.setattr(reg,'public_pin',lambda *a:pytest.fail('no clearance'))
    with (tmp_path/'state').open('w+') as f,pytest.raises(Stop):asyncio.run(reg.window(0,['fixture'],Run(),f))
    reg.signal.alarm(0)


@pytest.mark.parametrize('refused',[True,False])
def test_registrar_through_shared_origin(tmp_path,monkeypatch,refused):
    monkeypatch.setattr(reg,'PRIVATE',tmp_path);monkeypatch.setattr(reg.signal,'alarm',lambda s:0)
    dns=[];sent=[];monkeypatch.setattr(reg,'public_pin',lambda h:dns.append(h) or '1.1.1.1')
    root=access.directory();root.mkdir(mode=0o700);ledger=root/reg.HOST;ledger.write_text('{"status":200,"next":0,"interval":3}');ledger.chmod(0o600)
    async def wire(h,path,params,stage,r,types,cap,rpc,sites,ua,record):
        sent.append(path);record(429 if refused else 200,{})
        if refused:raise Stop('source rate limit')
        if path=='/works':return json.dumps({'status':'ok','message-type':'work-list','message':{'items':[{'DOI':'10.1234/a'},{'DOI':'10.1234/b'}]}}).encode()
        return json.dumps({'status':'ok','message-type':'work','message':{'DOI':path[7:]}}).encode()
    monkeypatch.setattr(reg.source_http,'_get',wire)
    def invoke():
        with (tmp_path/'state').open('r+' if (tmp_path/'state').exists() else 'w+') as f:return asyncio.run(reg.window(0,['fixture'],Run(),f))
    if refused:
        with pytest.raises(Stop):invoke()
        with pytest.raises(Stop):invoke()
        assert len(dns)==len(sent)==1 and json.loads(ledger.read_text())['held']
    else:
        invoke();invoke();assert sent==['/works','/works/10.1234/a','/works/10.1234/b'] and len(dns)==2
        state=json.loads((tmp_path/'state').read_text());assert state['attempts']==3 and not state['pending'] and json.loads(ledger.read_text())['interval']==3
        for field,value in [('start',0),('windows',5),('attempts',10)]:
            (tmp_path/'state').write_text(json.dumps({**state,field:value}))
            with pytest.raises(Stop):invoke()
        assert len(sent)==3
