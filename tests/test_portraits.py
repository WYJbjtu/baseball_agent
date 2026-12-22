"""Offline checks of the published image pack and optional review workflow."""
import hashlib
import io
import re
from datetime import date

import pytest

from ballagent import portraits as assets
from tools import prepare_portraits as portraits
from tools.prepare_affiliations import spans
from tools.portrait_population import memberships, roster_url


def test_published_catalog_and_attribution():
    catalog = portraits.read(portraits.INDEX)
    players = catalog['players']
    wiki = portraits.read(portraits.WIKI)
    photos = catalog['assets']
    assert catalog['schema'] == 2 and len(set(wiki) & set(players)) >= 42
    assert len(players) >= 760 and len(photos) >= 890
    assert len({r['originalSha1'] for r in photos.values()}) == len(photos)
    assert len({r['thumbnailSha256'] for r in photos.values()}) == len(photos)
    assert {p.name for p in portraits.IMAGES.iterdir()} == {r['file'] for r in photos.values()}
    assert sorted(photos) == sorted(k for who in players.values() for k in who['assets'])
    for pid, who in players.items():
        assert re.fullmatch(r'\d{6}', pid) and who['name'] and who['assets']
        if pid in wiki:
            assert [who['name'], *who['aliases']] == [wiki[pid][0], *wiki[pid][2:]]
        assert who['identity'].startswith('https://en.wikipedia.org/wiki/')
        assert all(p['mlbam'] == pid and p['identity'] == who['identity'] for p in portraits.variants(catalog, pid))
    for key, row in photos.items():
        assert row['assetId'] == key and row['file'] == key + '.webp'
        assets.check_origin(row)
        evidence = assets.metadata({k:row[k] for k in ('team','neutral','capture','context')})
        assert evidence['precision'] == row['precision']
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
    catalog = portraits.read(portraits.ROOT / 'ui/assets/players.json')
    row = dict(portraits.variants(catalog, '657277')[0], name='Logan Webb', aliases=[],
               thumbnailSha256=hashlib.sha256(png).hexdigest(), description='', categories='')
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
    # Install a different, operator-approved pin into the private lazy overlay.
    row.update(originalSha1='2' * 40)
    portraits.save(tmp_path / '657277.json', row)
    cache = tmp_path / 'reviewed'
    approved['657277'].append(dict(team='SF', capture='2021-09', context='Reviewed uniform and month'))
    portraits.install(tmp_path, approved, cache=cache, lazy=True)
    register = portraits.read(cache / 'players.json')
    key, = register['assets']
    register['assets'][key]['private_notes'] = 'must not be served'
    register['players']['657277']['private_notes'] = 'must not be served'
    portraits.save(cache / 'players.json', register)
    assert not any((cache / 'portraits').iterdir())
    calls = []
    monkeypatch.setattr(assets, 'get', lambda url: calls.append(url) or png)
    assert assets.Overlay(cache).image(target.name) is None and not calls
    overlay = assets.Overlay(cache, recover=True)
    assert 'private_notes' not in str(overlay.catalog)
    assert overlay.catalog['assets'][key]['team'] == 'SF'
    assert overlay.image('../' + target.name) is None
    assert overlay.image('f' * 64 + '.webp') is None and not calls
    assert overlay.image(target.name) == overlay.image(target.name) == target.read_bytes()
    assert calls == [row['thumbnail']]
    local = cache / 'portraits' / target.name
    local.write_bytes(b'invalid')
    assert overlay.image(target.name) is None
    local.unlink()
    monkeypatch.setattr(assets, 'get', lambda _: calls.append('changed') or png+b'changed')
    overlay = assets.Overlay(cache, recover=True)
    assert overlay.image(target.name) is overlay.image(target.name) is None
    assert not local.exists() and calls.count('changed') == 1
    register['assets'][key]['thumbnail'] = 'https://other.example/photo.jpg'
    portraits.save(cache / 'players.json', register)
    with pytest.raises(ValueError, match='unapproved'):
        assets.Overlay(cache)


def test_variant_history_and_separate_date_semantics():
    catalog = portraits.read(portraits.INDEX)
    for pid, expected in [('660271', {'LAA','LAD'}), ('543037', {'PIT','HOU','NYY'}),
                          ('665742', {'WSH','SD','NYY','NYM'}), ('605141', {'BOS','LAD'})]:
        assert expected <= {p['team'] for p in portraits.variants(catalog, pid)}
    assert assets.metadata({}) == dict(team=None, neutral=False, capture=None, precision='unknown', context='')
    for info in [dict(team='BAD'), dict(capture='2024-02-31'), dict(team='BOS', neutral=True),
                 dict(capture='20220101'), dict(capture='2022', version='2022-05-01')]:
        with pytest.raises(ValueError):
            assets.metadata(dict(context='test', **info))
    assert assets.license_url('CC0').endswith('/zero/1.0/')
    with pytest.raises(ValueError):
        assets.cache_root(portraits.ROOT)


def test_season_spans_retain_shared_years_but_not_coaches_or_unparsed_history():
    raw = '''| teams =
* [[Boston Red Sox]] ({{mlby|2019}}–{{mlby|2021}})
* [[Los Angeles Dodgers]] ({{mlby|2021}}–present)
;As coach
* [[Seattle Mariners]] ({{mlby|2022}})
| awards ='''
    assert spans(raw, 2023) == [['BOS',2019,2021], ['LAD',2021,2023]]
    assert not spans(raw.replace('Boston Red Sox', 'Unknown club'), 2023)
    assert not spans(raw, 2020)


def test_census_refuses_wrong_day_missing_clubs_and_duplicate_identity():
    day = '2026-12-22'
    snapshot = dict(date=day, sources={'BOS':dict(url=roster_url(111,'active',day), sha256='1'*64)},
                    players=[dict(team='BOS', team_id=111, mlbam='123456', name='Test Person', status='A')])
    assert list(memberships(snapshot, {'BOS':111}, day, 'active')) == ['123456']
    for changed in [dict(date='2026-12-21'), dict(sources={}), dict(players=snapshot['players']*2)]:
        with pytest.raises(ValueError):
            memberships(snapshot | changed, {'BOS':111}, day, 'active')
