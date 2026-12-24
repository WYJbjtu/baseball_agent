import asyncio

import httpx
import pytest

pytest.importorskip('starlette')
from ballagent.api import create_app
from ballagent import delivery

DESK={'X-Baseball-Desk':'1','Origin':'http://127.0.0.1:8765'}


def test_api_boundary_and_memory(monkeypatch,tmp_path):
    monkeypatch.setenv('HOME', str(tmp_path))
    seen=[]
    def deliver(q,run,*,previous=None,cancel=None):
        seen.append(previous); run.memory={'question':q,'observations':[]}; return 'bounded test answer'
    monkeypatch.delenv('DEEPSEEK_API_KEY',raising=False)
    monkeypatch.delenv('BASEBALL_LOCAL_TOKEN',raising=False); monkeypatch.setattr(delivery,'deliver',deliver)
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),base_url='http://127.0.0.1:8765') as c:
            page=await c.get('/'); assert page.status_code==200 and 'frame-ancestors' in page.headers['content-security-policy']
            assert (await c.get('/client.js')).status_code==200 and (await c.get('/.env')).status_code==404
            examples=await c.get('/examples');assert examples.status_code==200 and 'Recorded model-backed sessions' in examples.text
            assert (await c.get('/examples',headers={'Host':'untrusted.test'})).status_code==403
            assert 'type="password"' not in page.text
            preflight=await c.options('/api/ask',headers={'Origin':'https://untrusted.test','Access-Control-Request-Headers':'x-baseball-desk'})
            assert 'access-control-allow-origin' not in preflight.headers
            for headers in [{},{'X-Baseball-Desk':'1'},{'Origin':DESK['Origin']},DESK|{'Origin':'null'},
                            DESK|{'Origin':'https://untrusted.test'},DESK|{'Host':'untrusted.test'},DESK|{'Sec-Fetch-Site':'same-site'}]:
                assert (await c.post('/api/ask',json={'question':'A'},headers=headers)).status_code==403
            assert (await c.post('/api/ask',content='No',headers=DESK)).status_code==415
            assert (await c.post('/api/ask',json={'question':'A'*5000},headers=DESK)).status_code==413
            assert (await c.post('/api/ask',json={'question':'A','history':[]},headers=DESK)).status_code==422
            assert 'Live questions unavailable' in page.text and 'id="send" disabled' in page.text
            assert (await c.post('/api/ask',json={'question':'A'},headers=DESK)).status_code==503
            assert not seen
            assert (await c.get('/api/status')).status_code==403
            assert not (await c.get('/api/status',headers=DESK)).json()['model_configured']
            monkeypatch.setenv('DEEPSEEK_API_KEY','mocked-worker-only')
            assert 'Live model configured' in (await c.get('/')).text
            status=await c.get('/api/status',headers=DESK)
            assert status.json()['accounting']['last_send'] is None and 'mocked-worker-only' not in status.text
            a=(await c.post('/api/ask',json={'question':'A'},headers=DESK)).json(); assert a['answer']=='bounded test answer' and a['observations']==[]
            assert a['usage']['turn']['sends']==0 and not a['citations']
            assert a['activity']=={'completed_model_calls':{},'observed_rows':0,'acquired_passages':0,'assessments':0}
            b=(await c.post('/api/ask',json={'question':'B'},headers=DESK)).json(); assert a['thread']!=b['thread']
            assert (await c.post('/api/ask',json={'question':'Again','thread':a['thread']},headers=DESK)).status_code==200
            assert seen[:2]==[None,None] and seen[2]['observations']==[] and seen[2]['question']=='A'
            assert seen[2]['conversation_context']['request']==a['request']
            c.cookies.clear()  # A different browser cannot use even a known thread ID.
            assert (await c.post('/api/ask',json={'question':'Hi','thread':a['thread']},headers=DESK)).status_code==404
    asyncio.run(check())


def test_demo_admission_and_peer_boundary(monkeypatch):
    from threading import Event
    from ballagent import product
    start,release=Event(),Event()
    def worker(*a,**kw):
        start.set();assert release.wait(3);return 'done'
    monkeypatch.setenv('BASEBALL_PRODUCT_PROFILE','cloud')
    monkeypatch.setenv('BASEBALL_PRODUCT_STARTS_PER_HOUR','2')
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture');monkeypatch.setattr(delivery,'deliver',worker)
    app=create_app(limits=product.Limits.configured(),pg_inventory={'state':'reader verified','tables':{'private-schema':{}}});url=DESK['Origin']
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=('192.0.2.1',4500)),base_url=url,headers=DESK) as foreign:
            assert (await foreign.post('/api/ask',json={'question':'hello'})).status_code==403
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url=url,headers=DESK) as c:
            status=(await c.get('/api/status')).json()
            assert status['accounting']=={'turn':None} and 'llm' not in status['capabilities']
            assert 'serving' not in status['capabilities']
            assert status['capabilities']['postgres']=={'state':'available'}
            def ask():return c.post('/api/ask',json={'question':'hello'})
            first=asyncio.create_task(ask())
            try:
                assert await asyncio.to_thread(start.wait,2)
                assert (await ask()).status_code==429  # active worker
            finally:release.set()
            assert (await first).status_code==200 and (await ask()).status_code==200
            assert (await ask()).status_code==429  # rolling launch window, no active worker
    asyncio.run(check())
