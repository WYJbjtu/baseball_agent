"""Propose dated display-only club spans for reviewed public biographies.

Run with python -m tools.prepare_affiliations /absolute/private/proposal.json.
Review against linked revisions before merging. No biography text is retained.
"""
import argparse
from datetime import date
from pathlib import Path
import re
import time
from urllib.parse import unquote, urlsplit

from ballagent.portraits import UA
from ballagent.teams import CLUBS
from .prepare_portraits import INDEX, ROOT, read, save

CODES = {name: code for code, name in CLUBS.items()}
CODES.update({'Texas Rangers (baseball)':'TEX', 'Oakland Athletics':'ATH',
              'Cleveland Indians':'CLE', 'Florida Marlins':'MIA', 'Los Angeles Angels of Anaheim':'LAA',
              'Anaheim Angels':'LAA', 'Tampa Bay Devil Rays':'TB'})


def spans(section, year):
    # Accept whole, literal playing-history lists only. Never carry a club
    # through an unparsed row, a coaching section or an open-ended future.
    match = re.search(r'(?ms)^\|[ \t]*teams[ \t]*=(.*?)(?=^\s*\||^\}\})', section)
    if not match:
        return []
    out = []
    for line in match[1].strip().splitlines():
        text = line.strip()
        if not text:
            continue
        if text.lower() == ';as player':
            continue
        if text.startswith(';'):
            break
        team = re.fullmatch(r'\*\s*\[\[([^\]|]+)(?:\|[^\]]+)?\]\]\s*\(([^()]+)\)', text)
        if not team:
            return []
        if team[1] not in CODES:
            if re.search(r'\{\{(?:npby|kboy)\|', team[2], re.I):
                continue
            return []
        for period in team[2].split(','):
            dates = re.fullmatch(r'\{\{mlby\|(\d{4})\}\}(?:\s*[–-]\s*(?:\{\{mlby\|(\d{4})\}\}|(present)))?', period.strip(), re.I)
            if not dates:
                return []
            start = int(dates[1])
            end = year if dates[3] else int(dates[2] or dates[1])
            if not 1876 <= start <= end <= year:
                return []
            out.append([CODES[team[1]], start, end])
    return out


def propose(players, year):
    import requests
    by_title = {unquote(urlsplit(who['identity']).path[6:]).replace('_', ' '):pid for pid, who in players.items()}
    if len(by_title) != len(players):
        raise ValueError('ambiguous biography')
    output = {}
    with requests.Session() as session:
        session.trust_env = False
        for i in range(0, len(players), 24):
            time.sleep(1)
            titles = '|'.join(list(by_title)[i:i+24])
            params = dict(action='query', format='json', formatversion=2, prop='revisions|extlinks',
                          titles=titles, rvprop='content|ids', rvslots='main', rvsection=0, maxlag=5,
                          elquery='www.mlb.com/player/', elprotocol='https', ellimit=500)
            res = session.get('https://en.wikipedia.org/w/api.php', params=params,
                              timeout=20, headers={'User-Agent':UA}, allow_redirects=False)
            if res.status_code != 200 or len(res.content) > 6_000_000:
                raise ValueError(f'HTTP {res.status_code} or oversized page; stopped')
            data = res.json()
            if {'error', 'continue', 'warnings'} & data.keys():
                raise ValueError('API unavailable or partial; stopped')
            for page in data['query']['pages']:
                pid = by_title.get(page['title'])
                ids = {m[1] for link in page.get('extlinks', []) if
                       (m := re.fullmatch(r'https://www\.mlb\.com/player/(\d{6})/?', link['url']))}
                if not pid or ids != {pid} or not page.get('revisions'):
                    continue
                rev = page['revisions'][0]
                if teams := spans(rev['slots']['main']['content'], year):
                    output[pid] = {'seasons':teams, 'url':f"https://en.wikipedia.org/w/index.php?oldid={rev['revid']}"}
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('proposal', type=Path)
    args = parser.parse_args()
    if not args.proposal.is_absolute() or args.proposal.resolve().is_relative_to(ROOT.parent):
        parser.error('keep proposals in a private directory outside the checkout')
    existing = read(ROOT / 'wiki_assets/affiliations.json')
    players = {k:v for k,v in read(INDEX)['players'].items() if k not in existing}
    result = propose(players, date.today().year)
    save(args.proposal, result)
    print('Reviewable spans:', len(result), '/', len(players))


if __name__ == '__main__':
    main()
