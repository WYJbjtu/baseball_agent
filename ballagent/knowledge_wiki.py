"""Reviewed, offline inputs to the Shared Knowledge builder (not a second store).

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".
"""
from collections import Counter, defaultdict
from datetime import date
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from . import retrosheet, teams
from .knowledge_data import rec

DATA = Path(__file__).with_name('wiki_assets')
REVIEW = '2026-12-18'
BASEBALL_REVIEW = '2026-12-28'
BASEBALL_VERSION = 'baseball-1'
MLB = 'https://www.mlb.com/'
AWARDS = {
    'cy-young': ('Cy Young', 'cy-young', ['Cy Young Award', '赛扬奖', '賽揚獎', 'サイ・ヤング賞']),
    'mvp': ('Most Valuable Player', 'most-valuable-player', ['MVP', '最有价值球员', '最有價值球員']),
    'roy': ('Rookie of the Year', 'rookie-of-the-year', ['ROY', '新人王', '最佳新秀']),
    'manager': ('Manager of the Year', 'manager-of-the-year', ['MOY', '最佳教练', '最佳總教練']),
}
DIVISIONS = {
    'AL East': 'BAL BOS NYY TB TOR', 'AL Central': 'CLE CWS DET KC MIN', 'AL West': 'ATH HOU LAA SEA TEX',
    'NL East': 'ATL MIA NYM PHI WSH', 'NL Central': 'CHC CIN MIL PIT STL', 'NL West': 'ARI COL LAD SD SF',
}
ROUNDS = {'wildcard': 'Wild Card', 'divisionseries': 'Division Series', 'lcs': 'League Championship Series', 'worldseries': 'World Series'}


# Locators for short project-authored notes, NOT fetching permissions.
REFERENCES = {'www.mlb.com', 'baseballsavant.mlb.com', 'baseballhall.org',
              'library.fangraphs.com', 'www.fangraphs.com'}


def check_provenance(row):
    if row['source'] == 'retrosheet':
        year, = row['years']
        if (row['attributes'].get('credit') != retrosheet.CREDIT or
                row['url'] != f'https://{retrosheet.HOST}/downloads/{year}/{year}csvs.zip' or
                not all(re.fullmatch('[a-f0-9]{64}', v) for v in (row['version'], row['attributes']['projection_sha256']))):
            raise ValueError('invalid historical log provenance')
        return
    if row['source'] != 'editorial': raise ValueError('unapproved Wiki source')
    for ref in [row['url'], *row['attributes'].get('parents', [])]:
        if ref == 'dataset:ballagent/domain.py#MEASURES': continue
        if ref in ('https://mktg.mlbstatic.com/mlb/official-information/2026-official-baseball-rules.pdf',
                   'https://www.retrosheet.org/downloads/csvcontents.html',
                   'https://www.retrosheet.org/eventfile.htm'): continue
        parsed = urlsplit(ref)
        if parsed.scheme != 'https' or parsed.netloc not in REFERENCES or not parsed.path.strip('/'):
            raise ValueError('unreviewed Wiki reference')


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate Wiki key: ' + key)
        result[key] = value
    return result


def load(name):
    return json.loads((DATA / name).read_text(encoding='utf-8'), object_pairs_hook=unique)


def club(code, year):
    # Only used for the modern seasons in these inputs, not a lifetime crosswalk.
    if code == 'CLE' and year < 2022: return 'Cleveland Indians'
    if code == 'MIA' and year < 2012: return 'Florida Marlins'
    if code == 'ATH' and year < 2025: return 'Oakland Athletics'
    if code == 'LAA' and year < 2005: return 'Anaheim Angels'
    if code == 'LAA' and year < 2016: return 'Los Angeles Angels of Anaheim'
    return teams.CLUBS[code]


def club_codes(row):
    """Explicit tags, including the older edition's named World Series and award fields."""
    a = row['attributes']
    if 'clubs' in a: return a['clubs']
    if row['source'] != 'editorial' or not row['years']: return ()
    year = row['years'][0]
    if year < 1995: return ()  # the modern crosswalk is not valid for older clubs
    names = {a[k] for k in ('club','champion','opponent') if k in a}
    names.update(a.get('name_by_season', {}).values())
    return [k for k in teams.CLUBS if club(k, year) in names]


def labels(code, year):
    name = club(code, year)
    if name == 'Cleveland Indians': return [name, code, 'Indians', '印第安人']
    return [name, code, *(['OAK'] if name == 'Oakland Athletics' else []),
            *[a.replace('-', ' ') for a in teams.research_terms()['clubs'][code].split()
              if not a.isascii() or a.replace('-', ' ') in name]]


def profile(pid):
    return MLB + 'player/' + str(pid)


def identities(players):
    for key, (name, role, *aliases) in players.items():
        pid = int(key)
        yield rec(f'identity:mlbam:{pid}', 'player', name,
                  f'{name} (MLBAM {pid}) — career role: {role}. This identifies a player, not a current roster spot.',
                  [key, 'MLBAM ' + key, *aliases], 'editorial', profile(pid), people=[(pid, name)],
                  role=role, id_namespace='MLBAM', search_only_aliases=aliases)


def affiliations(players):
    for key, data in load('affiliations.json').items():
        pid = int(key)
        name, _, *aliases = players[key]
        for code, start, end in data['seasons']:
            years = range(start, end+1)
            if not years or end > int(REVIEW[:4]) or club(code,start) != club(code,end):
                raise ValueError('invalid or unversioned historical club span')
            team = club(code, start)
            period = str(start) if start == end else f'{start}–{end}'
            yield rec(f'stint:{pid}:{code}:{start}', 'membership', f'{name} — {team} ({period})',
                      f'{name} (MLBAM {pid}) appeared for the {team} in {period}. '
                      'Selected playing seasons only; not exclusive membership, a departure date or current status.',
                      [name, *aliases, *labels(code,start), 'team history', 'career teams', '效力球队'],
                      'editorial', data['url'], years=years, people=[(pid,name)], club=team, clubs=[code],
                      relation='appeared for club', first_season=start, last_season=end)


def sections(items, players, season=None):
    for item in items:
        attrs = item.get('attributes', {}).copy()
        years = item.get('years', [season] if season else [])
        if season and years != [season]: raise ValueError('section outside selected season')
        if 'date' in attrs and date.fromisoformat(attrs['date']).year not in years:
            raise ValueError('event date outside season scope')
        if 'effective' in attrs:
            start, end = attrs['effective']
            if years != list(range(start, end + 1)) or not years: raise ValueError('invalid effective seasons')
        people = [(pid, players[str(pid)][0]) for pid in item.get('people', [])]
        aliases = list(item['aliases'])
        for pid, name in people:
            aliases.extend([name, *players[str(pid)][2:]])
        row = rec(item['id'], item['collection'], item['title'], item['text'], aliases, 'editorial', item['url'],
                  item.get('version', 'wiki-1'), years, people, **attrs)
        if 'reviewed' in item: row['reviewed'] = item['reviewed']
        yield row


def baseball():
    """Source-linked editorial guidance in the existing reference pack."""
    for item in load('baseball.json'):
        item.update(collection='domain', reviewed=BASEBALL_REVIEW, version=BASEBALL_VERSION)
        yield from sections([item], {})


def metrics():
    for key, spec in load('metrics.json').items():
        grain, population, numerator, denominator, formula, unit, fields = spec['measure']
        limit = spec['caution']
        text = (f"{spec['title']}: {formula} ({unit}). Grain: {grain}. Population: {population}. "
                f'Denominator: {denominator}. {limit}')
        row = rec('metric:' + key, 'metric', spec['title'], text, [key, *spec['aliases']], 'editorial', spec['url'],
                  formula=formula, grain=grain, population=population, numerator=numerator, denominator=denominator,
                  unit=unit, fields=fields, limitation=limit, calculable=False,
                  definition='method, not a built-in lookup; check fields and scope for SQL or Python')
        if spec.get('defense'):
            row.update(reviewed=BASEBALL_REVIEW, version=BASEBALL_VERSION)
            row['attributes'].update(kind='metric definition', parents=spec.get('parents', []))
        yield row


def honors(year, spec, players):
    def subject(person):
        if isinstance(person, str) and person.strip(): return person, [], [], {}
        name, _, *aliases = players[str(person)]
        return name, [(person, name)], aliases, {'identity_reference': profile(person)}

    if 'world' in spec:
        winner, loser, losses, person = spec['world']
        if winner == loser or losses not in range(4): raise ValueError('invalid World Series')
        name, people, aliases, meta = subject(person)
        champion, opponent = club(winner, year), club(loser, year)
        result = f'4–{losses}'
        url = MLB + 'postseason/history/' + str(year)
        yield rec(f'series:world:{year}', 'history', f'{year} World Series championship and MVP',
                  f'{champion} beat {opponent} {result} in the {year} World Series. Series MVP: {name}.',
                  [f'{year} World Series', 'World Series', 'champions', 'World Series winner', 'Fall Classic', 'World Series MVP', 'WS', '世界大赛冠军', '世界大賽冠軍',
                   '世界大賽最有價值球員', 'Serie Mundial', name, *aliases, *labels(winner, year), *labels(loser, year)],
                  'editorial', url, years=[year], people=people, champion=champion, opponent=opponent,
                  series_result=result, mvp=name, clubs=[winner, loser], parents=[MLB+'postseason/history/world-series', MLB+'awards/postseason'], **meta)
    for key, (award, path, synonyms) in AWARDS.items():
        if key not in spec: continue
        for league, entry in zip(('AL', 'NL'), spec[key], strict=True):
            if entry is None: continue  # existing individually sourced KB section
            code, person, *position = entry
            expected = next(d[:2] for d,codes in DIVISIONS.items() if code in codes.split()) if code in teams.CLUBS else None
            if code == 'HOU' and year < 2013: expected = 'NL'
            if expected != league or len(position) != int(key != 'manager'):
                raise ValueError('award league or position inconsistent with season')
            name, people, aliases, meta = subject(person)
            team = club(code, year)
            role = 'manager' if key == 'manager' else position[0]
            league_name, zh = ('American League', '美联') if league == 'AL' else ('National League', '国联')
            yield rec(f'award:{key}:{league}:{year}', 'history', f'{year} {league} {award} Award',
                      f'{name} won the {year} {league_name} {award} award with the {team} ({role}). Award-season affiliation only.',
                      [name, *aliases, award, 'awards', *synonyms, *labels(code, year), league, league_name, zh,
                       *[league+' '+s for s in synonyms], *[zh+s for s in synonyms]], 'editorial', MLB+'awards/'+path,
                      years=[year], people=people, club=team, clubs=[code], league=league, award=award, winner=name,
                      position=role, relation='award-season affiliation', **meta)


def standings(year, records, *, logs=None):
    if year < 2013 or set(records) != set(DIVISIONS): raise ValueError('unsupported division alignment')
    totals = Counter()
    leaders = []
    for division, codes in DIVISIONS.items():
        rows = records[division]
        if sorted(rows) != sorted(codes.split()): raise ValueError('incorrect division membership')
        result, aliases, lines = [], [], []
        for code, (w, l) in rows.items():
            if not (w >= 0 and l >= 0 and w+l > 0): raise ValueError('invalid win-loss record')
            totals.update(w=w, l=l)
            team = club(code, year)
            result.append(dict(code=code, club=team, wins=w, losses=l))
            aliases.extend(labels(code, year))
            lines.append(f'{team} {w}–{l}')
        if not all(a['wins']*b['losses'] >= b['wins']*a['losses'] for a,b in zip(result, result[1:])):
            raise ValueError('division not sorted by winning percentage')
        top = result[0]
        tied = [line for row,line in zip(result,lines) if row['wins']*top['losses'] == top['wins']*row['losses']]
        leaders.append(division + ': ' + ' / '.join(tied))
        note = ' Observed games only; tied percentages have no tiebreak ordering.' if logs else ' Listed in MLB standings order.'
        source = logs or {'source':'editorial', 'url':MLB+'standings/'+str(year)+'/division'}
        yield rec(f'standings:{year}:{division.replace(" ", "-")}', 'team', f'{year} {division} regular season standings',
                  f'{year} {division} regular season wins–losses: '+ '; '.join(lines) + '.' + note,
                  [division, 'standings', 'league standing', 'win loss record', '战绩', '戰績', '分区排名', *aliases], years=[year],
                  division=division, clubs=list(rows), standings=result, **source)
    if totals['w'] != totals['l']: raise ValueError('unbalanced regular-season wins and losses')
    yield rec(f'season:{year}', 'league', f'{year} MLB season summary — division leaders',
              f'{year} regular season: {totals["w"]} decided games. Division leaders by win percentage: ' + '; '.join(leaders) + '.' + note,
              ['season summary', 'division winners', '分区冠军', '赛季总结'], years=[year], **source)


def logs(year):
    """Distinct games, not sums of repeated player rows. No Retro → MLBAM inference."""
    t = retrosheet.edition(year)
    source = dict(source='retrosheet', url=f'https://{retrosheet.HOST}/downloads/{year}/{year}csvs.zip',
                  version=t.schema.metadata[b'zip_sha256'].decode(), credit=retrosheet.CREDIT,
                  projection_sha256=retrosheet.EDITIONS[year])
    codes = {retrosheet.CODES.get(k, k):k for k in teams.CLUBS} | {'OAK':'ATH'}
    def grouped(keys, aggregates):
        return t.group_by(keys, use_threads=False).aggregate(aggregates).to_pylist()
    games = defaultdict(list)
    for row in grouped(['gid','date','competition','team','opponent','runs','against'], []):
        games[row['gid']].append(row)
    totals = defaultdict(Counter)
    series = defaultdict(list)
    for gid, sides in games.items():
        a,b = sides
        if (a['team'] != b['opponent'] or a['opponent'] != b['team'] or a['date'] != b['date'] or
            a['competition'] != b['competition'] or a['runs'] != b['against'] or a['against'] != b['runs'] or
            a['runs'] == b['runs'] or date.fromisoformat(a['date']).year != year):
            raise ValueError('inconsistent game ' + gid)
        if a['runs'] < b['runs']: a,b = b,a
        win, lose = codes[a['team']], codes[b['team']]
        if a['competition'] == 'regular':
            totals[win]['w'] += 1
            totals[lose]['l'] += 1
        else:
            stage = ROUNDS[a['competition']]
            series[stage, tuple(sorted([win, lose]))].append((a['date'], gid, win, lose, a['runs'], b['runs']))
    records = {}
    for division, members in DIVISIONS.items():
        wl = {k:(totals[k]['w'], totals[k]['l']) for k in members.split()}
        records[division] = dict(sorted(wl.items(), key=lambda pair:-pair[1][0]/sum(pair[1])))
    yield from standings(year, records, logs=source)
    for (stage, clubs), results in series.items():
        names = [club(k, year) for k in clubs]
        league = next(d[:2] for d,codes_in_division in DIVISIONS.items() if clubs[0] in codes_in_division.split())
        short = {'Wild Card':'WC', 'Division Series':'DS', 'League Championship Series':'CS', 'World Series':'WS'}[stage]
        label = short if short=='WS' else league+short
        aliases = [stage, label, *[s for k in clubs for s in labels(k, year)]]
        wins = Counter(r[2] for r in results)
        winner, loser = sorted(clubs, key=lambda k:-wins[k])
        if wins[winner] == wins[loser]: raise ValueError('undecided series')
        summary = f'{club(winner, year)} beat {club(loser, year)} {wins[winner]}–{wins[loser]}'
        games_in_order = sorted(results)
        scores = [f'{d}: {w} {rs}–{ra} {l}' for d,_,w,l,rs,ra in games_in_order]
        yield rec(f'round:{year}:{clubs[0]}:{clubs[1]}', 'history', f'{year} {stage}: '+ ' vs '.join(names),
                  f'{year} {stage}: {summary}. In game order, winner first: '+ '; '.join(scores) + '.',
                  [*aliases, f'{label} result'], years=[year], clubs=list(clubs), round=stage, winner=winner, games=games_in_order, **source)
        for n,(day,gid,w,l,rs,ra) in enumerate(games_in_order, 1):
            title = f'{year} {stage} Game {n}: {club(w, year)} vs {club(l, year)}'
            yield rec(f'game:retro:{gid}', 'history', title, f'{day} {stage} Game {n} final score: {club(w,year)} {rs}, {club(l,year)} {ra}.',
                      [*aliases, gid, day, f'Game {n}', f'{label} Game {n}', f'{stage} Game {n}'], years=[year], clubs=list(clubs), round=stage, date=day,
                      retro_game=gid, game_number=n, score=[rs,ra], winner=w, **source)
    # The packaged projection has one row per player, club and game. Retain
    # outs, not baseball's .1/.2 notation; a two-way player needn't pitch in
    # every game. For a season leader combine the same Retro ID across trades.
    import pyarrow.compute as pc
    t = t.append_column('started', pc.equal(t['pitcher_order'], 1))
    rows = grouped(['retro_id','player','team','competition'], [
        ('date','min'), ('date','max'), ('gid','count_distinct'), ('pitcher_order','count'),
        ('started','sum'), ('strikeouts','sum'), ('outs','sum'), ('earned_runs','sum')])
    leaders = {stat:Counter() for stat in ('strikeouts','outs','starts')}
    for r in rows:
        pid, name, code, comp = r['retro_id'], r['player'], codes[r['team']], r['competition']
        team = club(code, year)
        stage = 'regular season' if comp == 'regular' else ROUNDS[comp]
        first, last = r['date_min'], r['date_max']
        games_n, pitched = r['gid_count_distinct'], r['pitcher_order_count']
        line, pitching = '', {}
        if pitched:
            pitching = dict(starts=r['started_sum'], strikeouts=r['strikeouts_sum'], outs=r['outs_sum'], earned_runs=r['earned_runs_sum'])
            line = ('Pitching: {starts} starts, {outs} outs, {strikeouts} strikeouts, {earned_runs} earned runs. ').format(**pitching)
            if comp == 'regular':
                for stat, counts in leaders.items(): counts[pid,name] += pitching[stat]
        yield rec(f'affiliation:{year}:{pid}:{code}:{comp}', 'membership', f'{name} — {year} {team} {stage}',
                  f'{name} (Retro ID {pid}), {year} {team}, {stage}: {games_n} games, {pitched} pitching appearances. '
                  f'{line}First game {first}; last {last}. Not roster or transaction dates.',
                  [name, pid, *labels(code, year)], years=[year], retro_id=pid, club=team, clubs=[code], competition=comp,
                  first_game=first, last_game=last, games=games_n, pitched=pitched, relation='appeared for club', **pitching, **source)
    for stat,counts in leaders.items():
        high = max(counts.values())
        top = sorted((pid,name) for (pid,name),value in counts.items() if value==high)
        label = {'starts':'pitching starts','strikeouts':'strikeouts','outs':'pitching outs'}[stat]
        display = ', '.join(f'{name} ({pid})' for pid,name in top)
        yield rec(f'leader:{year}:{stat}', 'league', f'{year} MLB regular season {label} leaders',
                  f'{year} MLB regular season: {display} led the observed pitchers with {high} {label}. '
                  'Totals combine all teams by Retro ID; starts use pitcher order 1. Three outs equal one inning.',
                  [f'{label} leader',f'most {label}',*[name for _,name in top]], years=[year], leaders=top,
                  category=stat, value=high, competition='regular', **source)


def packs(select=None, *, with_logs=True):
    """An owned pack is a replacement unit; a missing requested pack is an error, not a deletion."""
    players = load('players.json')
    seasons = load('seasons.json')
    if select is None: select = ['reference', *sorted(seasons)]
    for key in dict.fromkeys(select):
        if key == 'reference':
            yield key, [*identities(players), *affiliations(players), *metrics(), *sections(load('sections.json'), players), *baseball()]
            continue
        if not re.fullmatch(r'(?:19|20)\d\d', key) or key not in seasons:
            raise ValueError('no reviewed Wiki pack: ' + key)
        year, spec = int(key), seasons[key]
        if set(spec) - {'world','notes','standings','reviewed',*AWARDS}: raise ValueError('unknown season property')
        rows = [*honors(year, spec, players), *sections(spec.get('notes', []), players, year)]
        if 'standings' in spec:
            records = {}
            for div, text in spec['standings'].items():
                pairs = iter(text.split())
                records[div] = unique((k, tuple(map(int, wl.split('-')))) for k,wl in zip(pairs, pairs, strict=True))
            rows.extend(standings(year, records))
        if with_logs and year in retrosheet.EDITIONS:
            if 'standings' in spec: raise ValueError('duplicate standings source')
            derived = list(logs(year))
            if 'world' in spec:
                winner, loser, losses, _ = spec['world']
                championship = [r['attributes'] for r in derived if r['id'].startswith('round:') and r['attributes']['round']=='World Series']
                if (len(championship)!=1 or championship[0]['winner']!=winner or loser not in championship[0]['clubs']
                        or len(championship[0]['games']) != 4+losses):
                    raise ValueError('World Series disagrees with game logs')
            rows.extend(derived)
        for r in rows:
            r.setdefault('reviewed', spec.get('reviewed', REVIEW))
        yield key, rows
