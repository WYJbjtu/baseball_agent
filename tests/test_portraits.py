"""Offline checks of the published image pack and optional review workflow."""
import hashlib
import io
import re
from datetime import date

import pytest

from tools import prepare_portraits as portraits


def test_published_catalog_and_attribution():
    catalog = portraits.read(portraits.INDEX)
    players = catalog['players']
    wiki = portraits.read(portraits.WIKI)
    assert len(set(wiki) & set(players)) >= 40
    assert len(players) >= 100
    assert len({r['originalSha1'] for r in players.values()}) == len(players)
    assert {p.name for p in portraits.IMAGES.iterdir()} == {r['file'] for r in players.values()}
    for pid, row in players.items():
        assert re.fullmatch(r'\d{6}', pid) and row['name']
        if pid in wiki:
            assert [row['name'], *row['aliases']] == [wiki[pid][0], *wiki[pid][2:]]
        assert row['identity'].startswith('https://en.wikipedia.org/wiki/')
        assert row['source'].startswith('https://commons.wikimedia.org/wiki/File:')
        assert row['title'].startswith('File:') and row['credit']
        assert row['changes'] == portraits.CHANGES
        assert row['licenseUrl'] == portraits.license_url(row['license'])
        assert date.fromisoformat(row['reviewed']) <= date.fromisoformat(catalog['asOf'])
        assert re.fullmatch(r'[a-f0-9]{40}', row['originalSha1'])
        assert re.fullmatch(r'[a-f0-9]{64}', row['thumbnailSha256'])
        assert re.fullmatch(r'[a-f0-9]{64}\.webp', row['file'])
        image = (portraits.IMAGES / row['file']).read_bytes()
        assert image[8:12] == b'WEBP' and hashlib.sha256(image).hexdigest() + '.webp' == row['file']
    portraits.restore([])  # a complete library must result in no network requests


def test_unsupported_sources_do_not_fall_back_to_unlicensed_photos():
    for value in ['CC BY-NC 4.0', 'CC BY-ND 4.0', 'CC BY-SA', 'Fair use', '']:
        with pytest.raises(ValueError):
            portraits.license_url(value)


def test_discovery_rejects_conflicts_and_local_wikipedia_images(monkeypatch):
    pytest.importorskip('bs4')
    link = '<a href="https://www.mlb.com/player/657277">Stats</a>'
    photo = ('<div class="infobox-image"><img src="//upload.wikimedia.org/wikipedia/commons/a/a1/Webb.jpg" '
             'resource="./wiki/File:Webb.jpg"></div>')
    monkeypatch.setattr(portraits, 'get', lambda _: (link + photo).encode())
    assert portraits.discover('Logan Webb', '657277')[0] == '657277'
    with pytest.raises(ValueError):
        portraits.discover('Logan Webb', '605483')
    for page in [link + link.replace('657277', '605483') + photo, link + photo.replace('/commons/', '/en/')]:
        monkeypatch.setattr(portraits, 'get', lambda _: page.encode())
        with pytest.raises(ValueError):
            portraits.discover('Logan Webb', None)


def test_hash_bound_human_review_and_incremental_restore(tmp_path, monkeypatch):
    Image = pytest.importorskip('PIL.Image')
    buffer = io.BytesIO()
    Image.new('RGB', (140, 160), '#516675').save(buffer, 'PNG')
    png = buffer.getvalue()
    monkeypatch.setattr(portraits, 'INDEX', tmp_path / 'index.json')
    monkeypatch.setattr(portraits, 'IMAGES', tmp_path / 'images')
    row = dict(portraits.read(portraits.ROOT / 'ui/assets/players.json')['players']['657277'],
               mlbam='657277', thumbnailSha256=hashlib.sha256(png).hexdigest(), description='', categories='')
    portraits.save(tmp_path / '657277.json', row)
    approved = {'657277': [row['thumbnailSha256'], 0, 5, 140]}
    candidate = tmp_path / '657277.img'
    candidate.write_bytes(png + b'changed')
    with pytest.raises(ValueError, match='changed'):
        portraits.install(tmp_path, approved)
    assert not portraits.INDEX.exists()
    candidate.write_bytes(png)
    portraits.install(tmp_path, approved)
    portraits.install(tmp_path, approved)
    target, = portraits.IMAGES.iterdir()
    assert Image.open(target).size == (240, 240)
    target.unlink()
    monkeypatch.setattr(portraits, 'get', lambda _: png)
    portraits.restore(['657277'])
    assert hashlib.sha256(target.read_bytes()).hexdigest() + '.webp' == target.name
