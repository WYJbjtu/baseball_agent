"""Same deterministic ranking through the CLI and loopback ASGI worker."""
import asyncio
import os
import subprocess
import sys
import httpx
from ballagent.api import create_app
from test_ranking import partition,spec


def test_same_rank_in_cli_api(tmp_path,monkeypatch):
    partition(tmp_path);monkeypatch.setenv('BASEBALL_ARCHIVE',str(tmp_path));monkeypatch.setenv('BASEBALL_PG_ENABLED','0');monkeypatch.setenv('BASEBALL_WEB_ENABLED','0');monkeypatch.delenv('DEEPSEEK_API_KEY',raising=False)
    cli=subprocess.run([sys.executable,'-B','-m','ballagent','rank','2010','pitch_speed','--pitch','CU','--batter-side','L','--minimum','2','--direction','highest','--limit','2'],capture_output=True,text=True,check=True,timeout=10,env={k:v for k,v in os.environ.items() if k!='POSTGRES_PASSWORD'})
    async def api():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(),client=('127.0.0.1',321)),base_url='http://127.0.0.1:8765') as client:
            r=await client.post('/api/rank',headers={'X-Baseball-Desk':'1','Origin':'http://127.0.0.1:8765'},json=spec().model_dump());assert r.status_code==200;return r.json()
    body=asyncio.run(api());assert body['answer']==cli.stdout.strip() and 'Lee Ash' in body['answer'] and 'rank 2 of 2' in body['answer']
    assert [row['player_id'] for row in body['observations']]==[5,6] and body['thread'] is None
