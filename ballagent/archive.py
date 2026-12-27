"""Fixed-column scans of trusted local season files. No SQL or model file paths."""
from contextlib import contextmanager
from datetime import date
from fractions import Fraction
from collections import Counter
import math
import os
from pathlib import Path
import stat

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .domain import COMPETITIONS, EVENTS, MEASURES, Missing, Observation, Result, Scope, Ranking, filters, normal
from .pg import identify, lookup_pg, reader
from .runtime import Run, Stop
from .providers import research


def archive_root() -> Path | None:
    configured = os.environ.get('BASEBALL_ARCHIVE')
    return Path(configured) if configured else None


@contextmanager
def season_file(root: Path, year: int):
    with relation_file(root,year,'pitches') as (table,stream):
        yield table, f'mlb_statcast_{year}.parquet'


@contextmanager
def relation_file(root: Path, year: int, relation: str):
    """Keep the checked descriptor open for Arrow; never reopen a model-supplied path."""
    from .foundation_catalog import RELATIONS
    if type(year) is not int or not 1876<=year<=2100 or relation not in {'pitches',*RELATIONS}:
        raise ValueError('unknown archive relation')
    if not root.is_absolute():
        raise ValueError('absolute archive root required')
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        prefix = 'mlb_statcast' if relation=='pitches' else relation
        filename = f'{prefix}_{year}.parquet'
        fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 192_000_000:
                raise ValueError('not a bounded regular file')
            with pq.ParquetFile(stream, thrift_string_size_limit=2_000_000,
                                thrift_container_size_limit=50_000) as table:
                if (table.metadata.num_rows > 1_500_000 or table.num_row_groups > 120
                        or any(table.metadata.row_group(i).total_byte_size > 128_000_000
                               for i in range(table.num_row_groups))):
                    raise ValueError('partition too large')
                if relation=='pitches' and not pa.types.is_string(table.schema_arrow.field('player_name').type):
                    raise ValueError('invalid pitcher directory column')
                from .foundation_reader import validate
                try:validate(directory,table,year,relation)
                except (OSError,KeyError,TypeError,AttributeError) as exc:
                    raise ValueError('incomplete edition metadata') from exc
                yield table, stream
    finally:
        os.close(directory)


def pitcher_ids(table, target: str, run: Run) -> set[int]:
    """Use unique (name, ID) associations, never assume row/name order."""
    ids = set()
    for rows in table.iter_batches(batch_size=65536, columns=['player_name','pitcher'], use_threads=False):
        run.remaining()
        names = rows.column('player_name').dictionary_encode()
        for idx, raw in enumerate(names.dictionary.to_pylist()):
            last, comma, first = raw.partition(',')
            if normal(first + ' ' + last if comma else raw) == target:
                matches = pc.filter(rows.column('pitcher'), pc.equal(names.indices, idx))
                ids.update(v for v in pc.unique(matches).to_pylist() if type(v) is int and v > 0)
    return ids


def scope_mask(col,s):
    days=col('game_date')
    keep=pc.and_(pc.is_in(col('game_type'),value_set=pa.array(COMPETITIONS[s.competition])),pc.equal(pc.year(days),s.year))
    if s.start or s.end:
        days=pc.cast(days,pa.date32())
        if s.start: keep=pc.and_(keep,pc.greater_equal(days,date.fromisoformat(s.start)))
        if s.end: keep=pc.and_(keep,pc.less_equal(days,date.fromisoformat(s.end)))
    for field,val in filters(s).items(): keep=pc.and_(keep,pc.equal(col(field),val))
    return keep


def rank(root: Path | None, spec: Ranking, run: Run):
    """One full bounded partition, not a rank among handpicked or resolvable names."""
    run.acquire();s=spec.scope;metric=MEASURES[s.metric][0]
    if root is None:return [],'season archive not configured'
    try:
        totals={}
        with season_file(root,s.year) as (table,filename):
            cols=['pitcher','player_name',metric,'game_type','game_date',*filters(s)]
            for batch in table.iter_batches(batch_size=65536,columns=cols,use_threads=False):
                run.remaining(); data=pa.Table.from_batches([batch]).filter(pc.and_(scope_mask(batch.column,s),pc.is_valid(batch.column(metric))))
                grouped=data.group_by(['pitcher','player_name',metric],use_threads=False).aggregate([(metric,'count')])
                # Exact rational sums of the stored values. Unequal denominators or
                # batch boundaries must not break a true tie before subject binding.
                for pid,name,val,n in zip(*[c.to_pylist() for c in grouped.columns]):
                    if type(pid) is not int or pid<=0 or not math.isfinite(val):return [],'invalid archive population'
                    item=totals.setdefault(pid,[0,0,set()]);item[0]+=Fraction(val)*n;item[1]+=n;item[2].add(name)
                if len(totals)>12000:return [],'archive pitcher population too large'
        rows=sorted(((total/n,pid,n,names) for pid,(total,n,names) in totals.items() if n>=spec.minimum),
                    key=lambda r:(r[0]*(-1 if spec.direction=='highest' else 1),r[1]))
        if not rows:return [],'no archive pitchers met the specified measured-record minimum'
        ties=Counter(row[0] for row in rows);out=[];position=0
        for i,(value,pid,n,names) in enumerate(rows[:spec.limit]):
            if research() and n==1:return [],'ranking includes a single-observation measurement; broaden the population'
            if not i or value!=rows[i-1][0]:position=i+1
            if None in names or len(names)!=1:return [],'ambiguous archive pitcher label'
            last,comma,first=next(iter(names)).partition(',');name=(first.strip()+' '+last if comma else last)
            scope=Scope(**(s.model_dump()|{'player':name}));out.append(Observation(scope,pid,filename,float(value),n,
                dict(position=position,tied=ties[value],eligible=len(rows),minimum=spec.minimum,direction=spec.direction)))
        return out,None
    except FileNotFoundError:return [],'season archive not found'
    except (OSError,ValueError,KeyError,OverflowError,pa.ArrowException):return [],'archive ranking could not be read safely'


def lookup(root: Path | None, scope: Scope, run: Run, *, expected_id: int | None = None) -> Result:
    run.acquire()
    try:
        years=((run.source_catalog or {}).get('archive') or {}).get('listed_partition_years')
        if root is None or run.product_meter is not None and years is not None and scope.year not in years:
            raise FileNotFoundError  # route from the observed listing, not a speculative file open
        with season_file(root, scope.year) as (table, filename):
            if scope.role == 'pitcher':
                ids = pitcher_ids(table, normal(scope.player), run)
                if len(ids) != 1:
                    return Missing(scope, 'ambiguous pitcher name' if ids else 'name not found in season pitcher directory')
                player_id, = ids
            else:
                from . import foundation_names
                ids=foundation_names.lookup(foundation_names.directory(root,run),scope.player)
                if len(ids)>1:return Missing(scope,'ambiguous player name')
                if ids:
                    player_id,=ids
                    run.event('register_identity')
                else:
                    with reader(run) as cur:
                        player_id = identify(cur,scope,run)
                        if isinstance(player_id,Missing):
                            return player_id
            if expected_id is not None and player_id != expected_id:
                return Missing(scope, 'resolved ID differs from the referenced observation')
            metric = 'events' if scope.metric in EVENTS else scope.role if scope.metric=='pitch_rows' else MEASURES[scope.metric][0]
            predicates = filters(scope)
            columns = list(dict.fromkeys([scope.role,'game_type','game_date',metric,*predicates]))
            n = population = 0
            total = Fraction(0)
            for rows in table.iter_batches(batch_size=65536, columns=columns, use_threads=False):
                run.remaining()
                col = rows.column
                keep = pc.and_(pc.equal(col(scope.role),player_id),scope_mask(col,scope))
                selected = pc.filter(col(metric), keep)
                population += len(selected)
                if scope.metric=='pitch_rows':continue
                if scope.metric in EVENTS:
                    matches = pc.is_in(selected,value_set=pa.array(EVENTS[scope.metric]))
                    n += pc.sum(matches).as_py() or 0
                    continue
                count = len(selected) - selected.null_count
                if count:
                    # Match population ranking's tie semantics. Summing binary
                    # floats first can turn identical pitches into a false winner.
                    for item in pc.value_counts(pc.drop_null(selected)).to_pylist():
                        total+=Fraction(item['values'])*item['counts']
                    n += count
            if scope.metric=='pitch_rows' and population:
                return Observation(scope,player_id,filename,population,population)
            if scope.metric in EVENTS and population:
                return Observation(scope, player_id, filename, n, population)
            if n == 0:
                return Missing(scope, 'no measured values' if population else 'no matching records')
            if research() and n==1:
                return Missing(scope,'single-observation measurement stays local; broaden the population')
            value = float(total / n)
            if not math.isfinite(value):
                return Missing(scope, 'non-finite measurement')
            return Observation(scope, player_id, filename, value, n)
    except FileNotFoundError:
        if os.environ.get('BASEBALL_PG_ENABLED') != '1':
            return Missing(scope, 'season archive not found' if root else 'archive not configured')
        try:
            with reader(run) as cur:
                player_id = identify(cur,scope,run)
                if isinstance(player_id, Missing):
                    return player_id
                if expected_id is not None and player_id != expected_id:
                    return Missing(scope, 'resolved ID differs from the referenced observation')
                return lookup_pg(cur,scope,player_id,run)
        except Stop as exc:
            return Missing(scope,str(exc))
    except Stop as exc:
        return Missing(scope,str(exc))
    except (OSError, ValueError, KeyError, pa.ArrowException, OverflowError):
        return Missing(scope, 'season archive could not be read safely')
