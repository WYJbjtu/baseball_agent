"""Rebuild the small, editorially selected aggregate examples (no pitch exports).

BASEBALL_ARCHIVE=/absolute/partitions python -m tools.prepare_visual_examples
Review the accompanying fixture prose if any measured cell changes.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.compute as pc

from ballagent import aggregate, archive
from ballagent.domain import Ranking, Scope
from ballagent.runtime import Run

OUTPUT = Path(__file__).resolve().parents[1] / 'ballagent/ui/assets/fixtures.json'


def season(name, pid, year, root):
    scope = Scope(player=name, year=year, pitch='FF', metric='pitch_speed', competition='regular')
    data = dict(player=pid, name=name, role='Pitcher', year=year, period='Regular season',
                filters='Four-seam', source=f'Statcast archive · {year}', metrics={})
    for key in ('pitch_speed', 'pitch_spin'):
        row = archive.lookup(root, scope.model_copy(update={'metric': key}), Run(), expected_id=pid)
        data['metrics'][key] = dict(value=round(row.value, 2), n=row.samples)
    return data


def repertoire(name, pid, root):
    work = SimpleNamespace(root=root, run=Run())
    error = aggregate.execute(aggregate.Aggregate(year=2022, means=()), work, [(name, pid, 'fixture', None)])
    if error:
        raise ValueError(error)
    result, = work.run.results
    return dict(player=pid, name=name, role='Pitcher', year=2022, period='Regular season',
                filters='All pitches', source='Statcast archive · 2022', breakdown=result.breakdown,
                metrics={'pitch_rows': dict(value=result.value)})


def locations(root, pid):
    # Fixed bounds, not the batter's personalized zone. Count ONLY in-window centers.
    cells = [0]*9
    with archive.season_file(root, 2022) as (table, _):
        scope = Scope(player='Blake Snell', year=2022, competition='regular', pitch='FF', metric='pitch_rows')
        for batch in table.iter_batches(columns=['game_date','game_type','pitcher','pitch_type','plate_x','plate_z']):
            mask = pc.and_(archive.scope_mask(batch.column, scope), pc.equal(batch.column('pitcher'), pid))
            pairs = pa.Table.from_batches([batch.filter(mask)]).select(['plate_x','plate_z'])
            for x, z in zip(*[c.to_pylist() for c in pairs.columns]):
                if x is not None and z is not None and -17/24 <= x < 17/24 and 1.5 <= z < 3.5:
                    cells[(2-int((z-1.5)*1.5))*3 + int(3*(x+17/24)*12/17)] += 1
    return dict(view='zone', source=f'2022 regular season · Statcast archive · {sum(cells)} in window',
                marks=[dict(type='heat', ink='brick', cells=cells)])


def build(root):
    examples = {}
    for key, name, pid in [('fried','Max Fried',608331), ('snell','Blake Snell',605483)]:
        detail = examples[key] = season(name, pid, 2022, root)
        pitches = examples[key+'Mix'] = repertoire(name, pid, root)
        fastball, = [c for c in pitches['breakdown'] if c['pitch']=='FF']
        detail['metrics']['usage_pct'] = dict(value=fastball['usage_pct'], n=pitches['metrics']['pitch_rows']['value'])
    examples['snellZone'] = locations(root,605483)
    for year in range(2019,2024):
        examples[f'cole{year}'] = season('Gerrit Cole',543037,year,root)
    ranking = Ranking(scope=dict(metric='pitch_speed', year=2022, pitch='FF', competition='regular',player=None),
                      direction='highest', minimum=1000, limit=3)
    rows, error = archive.rank(root, ranking, Run())
    if error or len(rows)!=3:
        raise ValueError(error or 'insufficient ranking population')
    for i,row in enumerate(rows):
        data = season(row.scope.player, row.player_id, 2022, root)
        data['rank'] = row.ranking['position']
        examples[f'rank{i}'] = data
    return examples


if __name__=='__main__':
    root=archive.archive_root()
    if not root:
        raise SystemExit('Set BASEBALL_ARCHIVE to a trusted directory with the 2019–2023 partitions.')
    OUTPUT.write_text(json.dumps(build(root), indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
