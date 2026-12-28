"""Synthetic color swatches only. No real artwork or rights information."""
import asyncio
from hashlib import sha256
from io import BytesIO
import json

import httpx
from PIL import Image
import pytest

from ballagent.marks import Marks

pytest.importorskip('starlette')
from ballagent import api, product


def swatch(root):
    data = BytesIO()
    Image.new('RGBA', (24, 24), '#125521').save(data, 'PNG')
    digest = sha256(data.getvalue()).hexdigest()
    path = root / (digest+'.png')
    path.write_bytes(data.getvalue())
    path.chmod(0o600)
    return dict(club_id=111, variant='cap', surface='light', first=2023, last=2025,
                credit='Synthetic swatch', source='test generator', permission='test grant',
                scope='local_display', expires=None, sha256=digest)


def register(root, *rows):
    root.chmod(0o700)
    path = root / 'marks.json'
    path.write_text(json.dumps(rows))
    path.chmod(0o600)


def test_mark_catalog_private_permissions_and_bytes(tmp_path, monkeypatch):
    row = swatch(tmp_path)
    register(tmp_path, row, dict(row, variant='primary', first=None, last=None),
             dict(row, surface='dark'), dict(row, variant='uniform', expires='2001-12-31'))
    monkeypatch.setenv('BASEBALL_CLUB_MARKS', str(tmp_path))

    async def verify(preview):
        app = api.create_app(preview=preview, limits=product.Limits())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url='http://'+api.HOST) as client:
            catalog = (await client.get('/assets/marks.json')).json()
            path = '/assets/marks/'+row['sha256']+'.png'
            if preview:
                assert not catalog and (await client.get(path)).status_code == 404
                return
            assert len(catalog) == 3
            assert {r['surface'] for r in catalog} == {'light', 'dark'}
            assert all(set(r).isdisjoint({'source','permission','scope','expires'}) for r in catalog)
            image = await client.get(path)
            assert image.headers['content-type'] == 'image/png'
            assert image.headers['cache-control'] == 'no-store'
            assert sha256(image.content).hexdigest() == row['sha256']
            for url in (path, '/assets/marks.json'):
                assert (await client.get(url, headers={'Sec-Fetch-Site':'cross-site'})).status_code == 403
            for other in ('marks.json', 'x.svg', 'a'*64+'.png'):
                assert (await client.get('/assets/marks/'+other)).status_code == 404
    asyncio.run(verify(False))
    asyncio.run(verify(True))


@pytest.mark.parametrize('bad',[
    dict(permission=' '), dict(scope='unreviewed'), dict(source=''), dict(credit=''),
    dict(first=2026), dict(club_id=133, first=2024, last=2025), dict(club_id=999999),
    dict(sha256='../marks.json'), dict(variant='fake'), dict(surface='bad'),
    dict(expires='invalid'), dict(remote='https://example.org/art.png'),
])
def test_mark_metadata_fails_closed(tmp_path, bad):
    register(tmp_path, dict(swatch(tmp_path), **bad))
    with pytest.raises(ValueError):
        Marks(tmp_path)


def test_reject_ambiguous_unsafe_and_changed_art(tmp_path):
    row = swatch(tmp_path)
    register(tmp_path, row, dict(row, first=2024))
    with pytest.raises(ValueError):
        Marks(tmp_path)
    register(tmp_path, row)
    path = tmp_path / (row['sha256']+'.png')
    path.write_bytes(b'unexpected')
    with pytest.raises(ValueError):
        Marks(tmp_path)
    path.unlink()
    path.symlink_to(tmp_path / 'marks.json')
    with pytest.raises(ValueError):
        Marks(tmp_path)
    for body in (b'<svg/>', b'bad bytes\x00\x00\x00\x00IEND\xaeB`\x82'):
        digest = sha256(body).hexdigest()
        path = tmp_path / (digest+'.png')
        path.write_bytes(body)
        path.chmod(0o600)
        register(tmp_path, dict(row, sha256=digest))
        with pytest.raises(ValueError):
            Marks(tmp_path)
