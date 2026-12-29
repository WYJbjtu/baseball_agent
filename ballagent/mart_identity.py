"""Observed identity dimension. The private register stays outside SQL."""
from collections import defaultdict
import csv
import io
import json
from zipfile import ZipFile

NAME = 'player_identities'
GRAINS = {NAME: 'Observed identities by season + identity_key across competitions. Names, bats/throws and edition spans. No official career dates.'}
JOINS = {NAME: 'From logs and Statcast player_seasons, Chadwick bridge/directory and Retrosheet allplayers. Join on season plus non-null player_id or retro_id. Never join by name. Spans use the entire edition including later years.'}
ORDER = {NAME: 'season,identity_key'}
FIELDS = {NAME: {
    'season': ('BIGINT', 'Year observed in logs or player_seasons, all competitions including spring.', 'year', 'group'),
    'identity_key': ('VARCHAR', 'm:MLBAM ID if available, else r:Retrosheet ID. Unresolved identities remain separate.', 'key', 'distinct within edition'),
    'player_id': ('BIGINT', 'MLBAM ID from observed role or unique Chadwick pair. Null for missing or ambiguous links.', 'ID', 'join by ID'),
    'retro_id': ('VARCHAR', 'Retrosheet participant or unique register counterpart. Null without unique mapping for MLBAM.', 'ID', 'join by ID'),
    'display_name': ('VARCHAR', 'Reviewed directory label from a unique Chadwick entry. Null without an unambiguous label. Names may be shared.', 'name', 'label only'),
    'alternate_names': ('VARCHAR', 'Distinct other Retrosheet allplayers first + last spellings this season, pipe separated. Null if none.', 'names', 'label only'),
    'bats': ('VARCHAR', 'Annual allplayers batting side R right, L left, B both. Null if missing or conflicting. Not stance on a pitch.', 'code', 'group'),
    'throws': ('VARCHAR', 'Annual allplayers throwing hand R right, L left, B both. Null if missing or conflicting.', 'code', 'group'),
    'first_observed_season': ('BIGINT', 'Minimum observed year in edition for this identity across roles and competitions.', 'year', 'minimum'),
    'last_observed_season': ('BIGINT', 'Maximum observed year in edition for this identity across roles and competitions.', 'year', 'maximum'),
}}


def attributes(path, year):
    result = defaultdict(lambda: (set(), set(), set()))
    with ZipFile(path) as z, z.open(f'{year}allplayers.csv') as f:
        for row in csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig', newline=''), strict=True):
            labels, bats, throws = result[row['id']]
            name = row['first'] + ' ' + row['last']
            if row['first'] and row['last'] and name.isprintable() and len(name) <= 80:
                labels.add(name)
            bats.add(row['bat'])
            throws.add(row['throw'])
    return result


def hand(codes):
    return next(iter(codes)) if len(codes) == 1 and codes <= {'R', 'L', 'B'} else None


def project(root, years, archives, register):
    import pyarrow.parquet as pq
    from .foundation_logs import _players
    bridge = _players(register)
    inverse = {p: r for r, p in bridge.items()}
    directory = dict(json.loads((root/'directory.json').read_bytes())['players'])
    observed = defaultdict(set)
    for y in years:
        year = int(y)
        participants = pq.read_table(root/f'logs_{y}.parquet', columns=['retro_id','player_id'])
        for r, p in set(zip(*participants.to_pydict().values(), strict=True)):
            if bridge.get(r) != p:
                raise ValueError('inconsistent identity link')
            observed[p, r].add(year)
        roles = pq.read_table(root/f'player_seasons_{y}.parquet', columns=['player_id'])
        for p in set(roles['player_id'].to_pylist()):
            observed[p, inverse.get(p)].add(year)
    for y in years:
        year = int(y)
        attrs = attributes(archives/f'{y}csvs.zip', year)
        records = []
        for (p, r), span in observed.items():
            if year not in span:
                continue
            labels, bats, throws = attrs[r]
            name = directory.get(p)
            records.append(dict(season=year, identity_key=f'm:{p}' if p else f'r:{r}',
                                player_id=p, retro_id=r, display_name=name,
                                alternate_names=' | '.join(sorted(labels - {name})) or None,
                                bats=hand(bats), throws=hand(throws),
                                first_observed_season=min(span), last_observed_season=max(span)))
        yield str(year), sorted(records, key=lambda row: row['identity_key'])
