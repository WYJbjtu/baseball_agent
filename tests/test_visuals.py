"""Offline presentation boundaries. Browser integration: python -m tools.visual_smoke."""
import asyncio
import json
from pathlib import Path

import httpx
import pytest

pytest.importorskip('starlette')
from ballagent import api, product
from ballagent.domain import MEASURES

ASSETS=Path(__file__).resolve().parents[1]/'ballagent/ui/assets'


def test_gallery_does_not_open_api_ledger_or_private_storage(monkeypatch):
    def unexpected(*args,**kwargs):raise AssertionError('provider or product state in preview')
    for f in ('credentials','configure_sources','status','directory'):
        monkeypatch.setattr(product,f,unexpected)
    async def check():
        app=api.create_app(preview=True,limits=product.Limits())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://'+api.HOST) as c:
            for path in ('/','/gallery'):
                r=await c.get(path)
                assert r.status_code==200 and 'data-page="gallery"' in r.text
                assert 'src="/gallery.js"' in r.text and 'src="/desk.js"' not in r.text
                assert 'id="send" disabled' in r.text and not r.cookies
                policy=r.headers['content-security-policy']
                assert "img-src 'self' blob:" in policy and "script-src 'self'" in policy
                assert 'unsafe-' not in policy and 'https:' not in policy
            assert (await c.get('/api/status',headers={'X-Baseball-Desk':'1'})).status_code==404
            assert (await c.post('/api/ask')).status_code==404
            for path in ('/assets/portraits/.env','/assets/fonts/missing','/assets/../api.py','/assets/unknown.json'):
                assert (await c.get(path)).status_code==404
            for path in ('/visuals.js','/assets/club-eras.json',
                         *('/'+stem+suffix for stem in ('field','pitch','scorecards')
                           for suffix in ('.js','.css','-examples.js')),
                         '/assets/templates.json','/assets/parks.json','/assets/identities.json',
                         '/assets/affiliations.json','/assets/season-clubs.json','/assets/fixtures.json','/assets/ball.svg'):
                assert (await c.get(path)).status_code==200
                assert (await c.get(path,headers={'Host':'other.example'})).status_code==403
            catalog=(await c.get('/assets/players.json')).json()
            key=catalog['players']['657277']['assets'][0]
            image='/assets/portraits/'+catalog['assets'][key]['file']
            assert (await c.get(image)).headers['content-type']=='image/webp'
            assert (await c.get(image,headers={'Sec-Fetch-Site':'cross-site'})).status_code==403
    asyncio.run(check())


def test_malformed_private_overlay_cannot_prevent_serving_the_bundled_catalog(monkeypatch,tmp_path):
    tmp_path.chmod(0o700)
    (tmp_path/'players.json').write_text('{"schema":2,"assets":[],"private":"internal"}')
    monkeypatch.setenv('BASEBALL_PORTRAIT_CACHE',str(tmp_path))
    monkeypatch.setenv('BASEBALL_PORTRAIT_RESTORE','1')
    async def check():
        app=api.create_app(limits=product.Limits(),archive_only=True)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://'+api.HOST) as c:
            result=await c.get('/assets/players.json')
            assert result.status_code==200 and result.json()==json.loads((ASSETS/'players.json').read_bytes())
            missing=await c.get('/assets/portraits/'+'1'*64+'.webp')
            assert missing.status_code==404
    asyncio.run(check())


def test_measured_examples_keep_scope_and_denominators():
    data=json.loads((ASSETS/'fixtures.json').read_text())
    for who in ('fried','snell'):
        player,mix=data[who],data[who+'Mix']
        assert player['year']==mix['year']==2022 and player['player']==mix['player']
        total=sum(r['rows'] for r in mix['breakdown'])
        assert total==mix['metrics']['pitch_rows']['value']==player['metrics']['usage_pct']['n']
        for r in mix['breakdown']:
            assert r['usage_pct']==round(100*r['rows']/total,2)
        fastball,=[r for r in mix['breakdown'] if r['pitch']=='FF']
        assert fastball['usage_pct']==player['metrics']['usage_pct']['value']
        assert all(player['metrics'][k]['n']<=fastball['rows'] for k in ('pitch_speed','pitch_spin'))
    assert data['fried']['metrics']['pitch_spin']['n']!=data['fried']['metrics']['pitch_speed']['n']
    heat=data['snellZone']['marks'][0]['cells']
    assert len(heat)==9 and sum(heat)==598 and min(heat)>=0
    assert all(set(data[f'cole{y}']['metrics'])<=MEASURES.keys() for y in range(2019,2024))
    assert [data[f'rank{i}']['rank'] for i in range(3)]==[1,2,3]


def test_template_frames_and_club_links():
    t=json.loads((ASSETS/'templates.json').read_text())
    assert t['zone']['divisions']==3 and len(t['field']['positions'])==9
    assert t['field']['bases']['H']==[0,0] and t['field']['bases']['1B'][0]>0
    assert t['field']['positions']['P']==[0,60.5]
    teams=json.loads((ASSETS/'parks.json').read_text())['teams']
    extra=json.loads((ASSETS/'season-clubs.json').read_text())['players']
    assert extra.keys().isdisjoint(json.loads((ASSETS.parents[1]/'wiki_assets/affiliations.json').read_text()))
    for pid,entry in extra.items():
        url=entry['url']
        assert (url.startswith('https://www.mlb.com/player/') and url.endswith(pid) or
                url.startswith('https://en.wikipedia.org/w/index.php?oldid=') and url.split('=')[-1].isdecimal())
        assert all(code in {c['code'] for c in teams} and start<=end for code,start,end in entry['seasons'])


def test_gallery_directory_matches_every_supported_season_and_mark_contrast():
    from tools.prepare_clubs import periods
    eras = json.loads((ASSETS / 'club-eras.json').read_text())
    atlas = json.loads((ASSETS / 'parks.json').read_text())['teams']
    assert eras == periods()
    assert len(eras) == len({t['id'] for t in atlas}) == 30
    for team in atlas:
        assert eras[team['code']][-1][2:] == [team['code'], team['name']]
        # White text on primary, and primary as text on the off-white card.
        def luminance(rgb):
            values = [v/255 for v in bytes.fromhex(rgb[1:])]
            return sum(w * (v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4)
                       for v, w in zip(values, (.2126, .7152, .0722)))
        assert (luminance('#fffefa')+.05)/(luminance(team['color'])+.05) >= 4.5
