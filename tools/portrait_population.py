"""Audit local portrait coverage against dated, operator-held MLB rosters.

Offline by default. With permission, --collect YYYY-MM-DD saves only projected
roster facts and source receipts to a new private directory outside the checkout.
Do not redistribute that directory. This is not a serving or research provider.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import time

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'ballagent/ui/assets'
API = 'https://statsapi.mlb.com/api/v1/teams'
KINDS = ('40Man', 'active')


def read(path):
    return json.loads(path.read_text('utf-8'))


def roster_url(team, kind, day):
    return f'{API}/{team}/roster/{kind}?date={day}'


def collect(folder, clubs, day):
    import requests

    if folder.resolve().is_relative_to(ROOT):
        raise ValueError('keep roster data outside the project')
    folder.mkdir(mode=0o700)
    with requests.Session() as session:
        session.headers.update({'User-Agent': 'BaseballAgentV2/1.0 (https://github.com/WYJbjtu/baseball_agent)'})

        def get(url):
            time.sleep(.4)
            response = session.get(url, timeout=20, allow_redirects=False)
            if response.status_code != 200:
                raise RuntimeError(f'HTTP {response.status_code}; collection stopped')
            return response

        season = get(f'{API}?sportId=1&season={day.year}').json()['teams']
        if len(season) != len(clubs) or {t['id'] for t in season} != set(clubs.values()):
            raise ValueError('unverified club set for that season')
        for kind in KINDS:
            sources, players = {}, []
            for code, team in clubs.items():
                url = roster_url(team, kind, day)
                response = get(url)
                data = response.json()
                if data['teamId'] != team or data['rosterType'] != kind:
                    raise ValueError('unexpected club or roster type')
                sources[code] = dict(url=url, date=response.headers['Date'],
                                     sha256=hashlib.sha256(response.content).hexdigest())
                for entry in data['roster']:
                    if entry['parentTeamId'] != team:
                        raise ValueError('conflicting roster membership')
                    players.append(dict(mlbam=str(entry['person']['id']), name=entry['person']['fullName'],
                                        team=code, team_id=team, status=entry['status']['code'],
                                        status_text=entry['status']['description']))
            snapshot = dict(date=day.isoformat(), sources=sources, players=players)
            with (folder / f'{kind}.json').open('x', encoding='utf-8') as f:
                json.dump(snapshot, f, ensure_ascii=False, indent=2)


def memberships(snapshot, clubs, day, kind):
    if snapshot['date'] != day or set(snapshot['sources']) != set(clubs):
        raise ValueError('partial census or date mismatch')
    for code, source in snapshot['sources'].items():
        if source['url'] != roster_url(clubs[code], kind, day) or not re.fullmatch('[a-f0-9]{64}', source['sha256']):
            raise ValueError('unexpected roster source')
    rows = {}
    for row in snapshot['players']:
        pid = row['mlbam']
        if (not re.fullmatch('[0-9]{6}', pid) or pid in rows or not row['name'] or not row['status']
                or row['team'] not in clubs or clubs[row['team']] != row['team_id']):
            raise ValueError('invalid, duplicate or unresolved player; inspect the snapshot')
        rows[pid] = row
    if {r['team'] for r in rows.values()} != set(clubs):
        raise ValueError('empty club roster')
    return rows


def audit(folder, catalog, clubs, missing=False):
    forty, active = (read(folder / f'{kind}.json') for kind in KINDS)
    day = date.fromisoformat(forty['date']).isoformat()
    target = memberships(forty, clubs, day, '40Man')
    current = memberships(active, clubs, day, 'active')
    if any(target[k]['team'] != current[k]['team'] for k in target.keys() & current.keys()):
        raise ValueError('disagreement between club lists; inspect before combining')
    print(day, '40Man:', len(target), 'active:', len(current), 'active only:', len(current.keys() - target.keys()))
    print('40Man status codes:', dict(Counter(row['status'] for row in target.values())))
    print('active status codes:', dict(Counter(row['status'] for row in current.values())))
    totals = Counter()
    teams = {code: Counter() for code in clubs}
    for pid, row in (current | target).items():
        code = row['team']
        who = catalog['players'].get(pid, {})
        photos = [catalog['assets'][key] for key in who.get('assets', [])]
        if any(p['mlbam'] != pid for p in photos):
            raise ValueError('portrait identity mismatch')
        matched = [p for p in photos if p['team'] == code]
        record = dict(population=1, pictured=int(bool(photos)), identified_mlb=int(any(p['team'] for p in photos)),
                      roster_club=int(bool(matched)), club_and_year=int(any((p['capture'] or '')[:4] == day[:4]
                                                                          for p in matched)))
        totals.update(record)
        teams[code].update(record)
        if missing and not photos:
            print('missing:', code, pid, row['name'])
    print('Union · identities, not photo counts')
    print('club', *totals)
    for code, counts in sorted(teams.items()):
        print(code, *counts.values())
    print('ALL', *totals.values())
    return totals


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('folder', type=Path, help='private directory holding 40Man.json and active.json')
    cli.add_argument('--collect', type=date.fromisoformat, metavar='YYYY-MM-DD', help='create a new dated snapshot')
    cli.add_argument('--missing', action='store_true', help='also list missing identities locally')
    args = cli.parse_args()
    clubs = {t['code']: t['id'] for t in read(ASSETS / 'parks.json')['teams']}
    if args.collect:
        collect(args.folder, clubs, args.collect)
    audit(args.folder, read(ASSETS / 'players.json'), clubs, args.missing)


if __name__ == '__main__':
    main()
