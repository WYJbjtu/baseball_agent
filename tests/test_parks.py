"""Offline safeguards for dated club identity, wall geometry and reproducible packaging."""
import json
import math
import re

import pytest

from ballagent.teams import CLUBS
from tools.prepare_parks import OUTPUT, compare_venues, serialize


def test_rebuild_published_atlas_and_check_team_links():
    raw = OUTPUT.read_text(encoding='utf-8')
    assert raw == serialize()
    data = json.loads(raw)
    assert data['asOf'] == '2025-09-28'
    teams = data['teams']
    parks = {p['id']: p for p in data['parks']}
    assert len(teams) == len(data['parks']) == len(parks) == 30
    assert len({t['id'] for t in teams}) == len({t['franchise'] for t in teams}) == 30
    assert {t['code']: t['name'] for t in teams} == CLUBS
    assert len({str(p['wall']) for p in parks.values()}) == 30
    for team in teams:
        assert all(re.fullmatch('#[0-9A-F]{6}', team[c]) for c in ('color', 'accent'))
        p = parks[team['venue']]
        assert p['team'] == team['code'] and p['season'] == team['season'] == 2025
        assert p['accuracy'] == 'schematic' and p['source'].startswith('https://')
        assert f"/venues/{p['id']}?season=2025" in p['venueSource']
        assert 0 <= p['bearing'] < 360


def test_field_boundaries_enclose_home_once_with_reported_landmarks_on_wall():
    for p in json.loads(OUTPUT.read_text(encoding='utf-8'))['parks']:
        wall, foul = p['wall'], p['foul']
        assert wall[0][0] == -45 and wall[-1][0] == 45
        assert len(p['dimensions']) == 5
        for angle, depth in zip(p['landmarkAngles'], p['dimensions'], strict=True):
            if depth is None:
                assert angle is None
            else:
                assert [angle, depth] in wall
        # Strictly increasing bearings for the connected polyline rule out self-intersections.
        angles = [a for a, d in wall] + [math.degrees(math.atan2(x, y)) % 360 for x, y in foul] + [315]
        assert all(0 < b - a < 90 for a, b in zip(angles, angles[1:])), p['team']
        assert all(290 < d < 450 for a, d in wall)
        assert all(y < abs(x) for x, y in foul)


def test_landmarks_and_temporal_exceptions():
    data = json.loads(OUTPUT.read_text(encoding='utf-8'))
    parks = {p['team']: p for p in data['parks']}
    teams = {t['code']: t for t in data['teams']}
    assert parks['BOS']['dimensions'] == [310, 379, 390, 380, 302]
    assert [6, 420] in parks['BOS']['wall']  # Triangle, not straightaway center
    assert parks['SF']['dimensions'][3:] == [415, 309]
    assert parks['DET']['dimensions'][2] == 412
    assert parks['TOR']['dimensions'] == [328, 368, 400, 359, 328]
    assert parks['BAL']['dimensions'][1] == 376
    assert parks['TB']['dimensions'] == [318, None, 408, None, 314]
    assert sum(d is not None for p in parks.values() for d in p['dimensions']) == 148
    for code, then, now in [('ATH', 10, 2529), ('TB', 12, 2523)]:
        assert teams[code]['priorHome']['season'] == 2024
        assert teams[code]['priorHome']['id'] == then and teams[code]['venue'] == now


def test_compare_private_venue_reference_never_replaces_curated_facts():
    changed = {'id': 139, 'venue': {'id': 12}}
    stale = {'id': 116, 'venue': {'id': 2394, 'name': 'Comerica Park',
             'location': {'azimuthAngle': 150}, 'fieldInfo': {'center': 420}}}
    changes = list(compare_venues([changed, stale]))
    assert 'TB: venue 2523 -> 12; new geometry required' in changes
    assert any(s.startswith('DET: dimensions') and '420' in s for s in changes)
    with pytest.raises(ValueError):
        list(compare_venues([changed, changed]))
    assert OUTPUT.read_text(encoding='utf-8') == serialize()
