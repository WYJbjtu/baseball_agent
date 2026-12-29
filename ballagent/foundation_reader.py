"""Bounded, schema-only inventory and descriptor-backed analytical bindings."""
from datetime import date
from hashlib import sha256
import json
import mmap
import os
import re
import stat

import pyarrow as pa

from .providers import common
from . import archive, retrosheet, mart_schema
from .foundation_catalog import FIELDERS, GRAINS, LOG_FIELDS, NATIVE, PITCHES, PITCH_FLAGS, REALS, RELATIONS, TEXT


MART = frozenset(mart_schema.FIELDS)


def read_at(directory, name, limit):
    fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not 0<info.st_size<=limit:
            raise ValueError('invalid edition metadata')
        return stream.read(limit)


def catalog(directory):
    data=read_at(directory,'catalog.json',128_000)
    if sha256(data).hexdigest().encode()!=read_at(directory,'READY',64):
        raise ValueError('edition catalog seal mismatch')
    return json.loads(data)


def compatible(schema,name):
    """Closed physical contracts. A filename or arbitrary metadata is not schema review."""
    if name in MART:
        return schema.equals(mart_schema.schema(name),check_metadata=False)
    if name=='logs':
        from .foundation_logs import LOG_SCHEMA
        return schema.equals(LOG_SCHEMA,check_metadata=False)
    if name=='fielding':
        from .foundation_fielding import SCHEMA
        return schema.equals(SCHEMA,check_metadata=False)
    if name=='savant_defense':
        from .savant_defense import SAVANT_SCHEMA
        return schema.equals(SAVANT_SCHEMA,check_metadata=False)
    fields=NATIVE+PITCH_FLAGS if name=='pitches' else RELATIONS[name]
    if schema.names!=fields:return False
    def expected(k):
        if k=='game_date':return pa.date32()
        if k in ('automatic','sequence_ok','completed'):return pa.bool_()
        if k in TEXT or k in ('team','opponent','role','pitching_team','batting_team','previous_pitch_type','previous_description'):
            return pa.string()
        if k in REALS:return pa.float64()
        if name=='plate_appearances' and k in ('hits','strikeouts','walks','at_bats'):return pa.int32()
        return pa.int64()
    return all(f.type==expected(f.name) for f in schema)


DEFENSE_PINS={'fielding':b'fielding_input','savant_defense':b'savant_input'}


def validate(directory,table,year,name):
    meta=table.schema_arrow.metadata or {}
    if name=='pitches' and b'foundation' not in meta:
        try:os.stat('catalog.json',dir_fd=directory,follow_symlinks=False)
        except FileNotFoundError:return  # conventional legacy file
        if b'partition' in meta or b'relation' in meta:raise ValueError('incomplete foundation stamp')
        try:os.stat('READY',dir_fd=directory,follow_symlinks=False)
        except FileNotFoundError:return
        raise ValueError('unmarked file inside a sealed edition')
    stamp=partition(table,name)
    if not stamp or not compatible(table.schema_arrow,name):raise ValueError('incompatible foundation')
    index=catalog(directory)
    if index['partitions'].get(str(year))!=stamp:raise ValueError('unsealed partition')
    if name=='logs' and index['log_inputs'].get(str(year))!=meta[b'log_input'].decode():
        raise ValueError('unsealed log partition')
    if name in MART and index['mart']['inputs'][name][str(year)]!=meta[b'mart_input'].decode():
        raise ValueError('unsealed mart partition')
    if name in DEFENSE_PINS and index['defense'][name].get(str(year))!=meta[DEFENSE_PINS[name]].decode():
        raise ValueError('unsealed defense partition')


def logs_allowed(run):
    return (os.getenv('BASEBALL_FOUNDATION_LOGS')=='1' and retrosheet.available(
            run,fielding=run.context.local_source=='fielding',curated=run.context.local_source in MART)
            and (not run.context.local_material_excluded or
                 run.context.named_logs and run.context.publisher_scope is None))


def allowed(run):
    return analytical_sources(run) & RELATIONS.keys()


def analytical_sources(run):
    ctx=run.context
    if ctx.publisher_only or ctx.required_collection:return set()
    eligible={'logs'} if common() else {'pitches',*RELATIONS}
    if not logs_allowed(run):eligible.difference_update(('logs','fielding',*MART))
    if 'player_identities' in eligible:
        from .foundation_names import enabled
        if not enabled(run):eligible.discard('player_identities')
    if ctx.local_source=='statcast':eligible.difference_update(('logs','fielding','savant_defense',*MART))
    if ctx.local_source in (None,'archive','statcast'):return eligible
    return eligible & {ctx.local_source}


def partition(table, name):
    meta=table.schema_arrow.metadata or {}
    key=meta.get(b'partition', b'')
    if not (meta.get(b'foundation')==b'savant-1' and meta.get(b'relation')==name.encode()
            and re.fullmatch(rb'[0-9a-f]{64}',key)):
        return None
    if name=='logs' and (meta.get(b'credit')!=retrosheet.CREDIT.encode() or table.schema_arrow.names!=LOG_FIELDS
                         or not re.fullmatch(rb'[0-9a-f]{64}',meta.get(b'log_input',b''))):
        return None
    if name in DEFENSE_PINS and not re.fullmatch(rb'[0-9a-f]{64}',meta.get(DEFENSE_PINS[name],b'')):
        return None
    if name=='savant_defense' and (meta.get(b'savant_processors')!=b'existing+research'
                                   or meta.get(b'savant_version')!=b'1'):return None
    if name in MART and (meta.get(b'credit')!=retrosheet.CREDIT.encode()
                         or not re.fullmatch(rb'[0-9a-f]{64}',meta.get(b'mart_input',b''))):
        return None
    if name=='fielding' and meta.get(b'credit')!=retrosheet.CREDIT.encode():return None
    return key.decode()


def numeric(n, limit=1_500_000):
    if type(n) is not int or not 0<=n<=limit: raise ValueError('invalid coverage metadata')
    return n


def coverage(table, year):
    """Closed aggregate vocabulary only, never echo arbitrary Parquet key/value metadata."""
    meta=table.schema_arrow.metadata
    if not partition(table,'pitches'): return {}
    days=numeric(int(meta[b'days']),366)
    present=json.loads(meta[b'schema_days']); measured=json.loads(meta[b'non_null'])
    output={}
    for code,stats in json.loads(meta[b'coverage']).items():
        if not re.fullmatch('[A-Z]{1,2}',code): raise ValueError('invalid competition code')
        bounds=[date.fromisoformat(stats[k]) for k in ('first','last')]
        if any(d.year!=year for d in bounds) or bounds[0]>bounds[1]: raise ValueError('invalid year')
        output[code]=dict(first=str(bounds[0]),last=str(bounds[1]),
                          **{k:numeric(stats[k]) for k in ('rows','games','dates','unlocated','automatic')})
    if sum(s['rows'] for s in output.values())!=table.metadata.num_rows: raise ValueError('invalid coverage totals')
    return dict(observed=output,days=days,
                schema_days={k:numeric(present[k],days) for k in PITCHES if k in present},
                non_null={k:numeric(measured[k],table.metadata.num_rows) for k in PITCHES if k in measured})


def permitted_fields(name,restricted):
    if name=='logs' and restricted:
        # The linked edition adds identifiers from two independent sources.
        return [k for k in RELATIONS[name] if k not in ('game_pk','player_id')]
    return RELATIONS[name]


def inventory(work, years):
    result={}
    if not work.root: return result
    for year in years:
        key=('foundation',year,frozenset(allowed(work.run)))
        if key not in work.metadata:
            try:
                with archive.season_file(work.root,year) as (part,_):
                    stamp=partition(part,'pitches')
                    summary=coverage(part,year)
            except (KeyError, ValueError, OSError, TypeError, pa.ArrowException):
                stamp=None
            entries={}
            if stamp:
                for relation in sorted(allowed(work.run)):
                    try:
                        with archive.relation_file(work.root,year,relation) as (tab,_):
                            if partition(tab,relation)==stamp:
                                if relation in ('logs','fielding',*MART):
                                    dates=[date.fromisoformat(tab.schema_arrow.metadata[k].decode()) for k in (b'first',b'last')]
                                    if any(d.year!=year for d in dates): continue
                                    summary['logs_span']=list(map(str,dates))
                                if relation in DEFENSE_PINS or relation in MART:
                                    summary.setdefault('defensive_coverage',{})[relation]=dict(
                                        rows=numeric(tab.metadata.num_rows),
                                        non_null={k:tab.metadata.num_rows-sum(
                                            tab.metadata.row_group(i).column(j).statistics.null_count
                                            for i in range(tab.num_row_groups))
                                            for j,k in enumerate(RELATIONS[relation])
                                            if all((stats:=tab.metadata.row_group(i).column(j).statistics)
                                                   and stats.has_null_count for i in range(tab.num_row_groups))})
                                entries[relation]={k:str(tab.schema_arrow.field(k).type) for k in permitted_fields(relation,common())}
                    except (ValueError,KeyError,OSError,pa.ArrowException): continue
            work.metadata[key]=dict(**summary,relations=entries) if stamp else {}
        if item:=work.metadata[key]: result[year]=item
    return result


def overview(work,years):
    index=inventory(work,years)
    if not index: return {}
    relations={}
    for name,grain in GRAINS.items():
        subset=[y for y in index if name in index[y]['relations']]
        if subset: relations[name]=grain if len(subset)==len(years) else {'grain':grain,'only':subset}
    logs={y:v['logs_span'] for y,v in index.items() if 'logs_span' in v}
    if common():
        if not logs:return {}
        return {'relations':{'logs':'one participant per gid, retro_team and retro_id'},
                'relation_columns':{'logs':' '.join(permitted_fields('logs',True))},
                'logs_span_all_competitions':logs,'logs_retro_team_to_team':retrosheet.LOG_CLUBS}
    # Selection attributes live on the decision, not in the name directory or
    # season totals. Physical presence alone doesn't establish usable coverage.
    attrs=('age_pit','age_bat','age_pit_legacy','age_bat_legacy','p_throws','stand')
    missing={k:[y for y,v in index.items() if not v['non_null'].get(k)] for k in attrs}
    selection={'pitcher':'pitcher → age_pit, p_throws, pitching_team',
               'batter':'batter → age_bat, stand (side per decision), batting_team',
               'age':'Dec 31; *_legacy Jun 30. Check missingness by ID and season.'}
    if positions:={k:pos for k,pos in FIELDERS.items() if any(v['non_null'].get(k) for v in index.values())}:
        selection['defense']=dict(pre_pitch_MLBAM=positions,
            use='pitcher=P. COUNT(DISTINCT game_pk) per ID on pitching_team for games seen at position. Decisions measure exposure only. No verified start or grade.')
    if logs:
        selection['pitching_roles']='logs.pitcher_order=1 starts, >1 relief. Filter outings BEFORE summing credits. Join pitches on game_pk, pitching_team=team and pitcher=player_id for role-specific pitch stats.'
    if any(missing.values()):selection['no_observed_values']={k:v for k,v in missing.items() if v}
    # A verified field may be present in every schema and still have no
    # measured values over whole seasons. Coalesce identical gaps (including
    # disjoint years) without projecting metadata for any private field.
    empty={}
    for k in PITCHES:
        absent=tuple(y for y,v in index.items() if v['non_null'].get(k)==0)
        if absent:empty.setdefault(absent,[]).append(k)
    gaps=[dict(years=list(span),fields=' '.join(fields)) for span,fields in empty.items()]
    competition={code:[y for y,v in index.items() if code in v['observed']]
                 for code in sorted(set().union(*(v['observed'] for v in index.values())))}
    return {'relations':relations,'relation_columns':{k:' '.join(RELATIONS[k]) for k in relations if k not in MART},
            **({'materialized': 'Persistent Retrosheet credits and observed identities. inspect_schema(query=relation) for fields and joins. Pool operands before rates.',
                'curated_tables':sorted(MART.intersection(relations))} if MART.intersection(relations) else {}),
            'statcast_competition_years_not_census':competition,
            **({'pitches_all_null':gaps} if gaps else {}),
            'pitches_selection_keys':selection,**({'logs_span_all_competitions':logs,
                'logs_retro_team_to_team':retrosheet.LOG_CLUBS} if logs else {}),
            'regular_span_not_census':{y:[r['first'],r['last']] for y,v in index.items() if (r:=v['observed'].get('R'))},
            'population':'Decisions include automatic awards and missing tracking. inspect_schema for field coverage by year.'}


def bind(db, stack, root, years, relations, pitch_columns, *, logs_only=False):
    """Preserve per-file year checks even for joins, while letting Arrow prune columns/row groups."""
    import pyarrow.dataset as ds
    options=ds.ParquetFragmentScanOptions(thrift_string_size_limit=2_000_000,thrift_container_size_limit=50_000)
    fmt=ds.ParquetFileFormat(default_fragment_scan_options=options)
    if logs_only and relations!={'logs'}:raise ValueError('common source scope')
    statements={name:[] for name in relations}
    stamps={};spans={}
    for y in years:
        tab,stream=stack.enter_context(archive.relation_file(root,y,'pitches'))
        stamp=partition(tab,'pitches')
        if stamp:
            stamps[y]=stamp
            if (relations-{'logs','fielding','savant_defense',*MART} or 'player_identities' in relations) and (r:=coverage(tab,y)['observed'].get('R')):
                spans.setdefault('statcast_R',{})[y]=[r['first'],r['last']]
        for name in sorted(relations):
            if name=='pitches':
                part,handle,fields=tab,stream,pitch_columns
            else:
                part,handle=stack.enter_context(archive.relation_file(root,y,name))
                if not stamp or partition(part,name)!=stamp: raise ValueError('unbound derived relation')
                if name=='logs' or name in DEFENSE_PINS or name in MART:
                    meta=part.schema_arrow.metadata
                    if not isinstance(stamps[y],dict):stamps[y]={'partition':stamp}
                    stamps[y][name]=meta[b'mart_input' if name in MART else DEFENSE_PINS.get(name,b'log_input')].decode()
                if name in ('logs','fielding',*MART):
                    dates=[date.fromisoformat(meta[k].decode()) for k in (b'first',b'last')]
                    if any(d.year!=y for d in dates) or dates[0]>dates[1]:raise ValueError('invalid logs interval')
                    spans.setdefault('logs_all',{})[y]=list(map(str,dates))
                fields=permitted_fields(name,logs_only)
            # Construct a fresh, closed schema. No path, filenames, undeclared fields
            # (including des) or implicit hive partition columns are registered.
            schema=pa.schema([part.schema_arrow.field(k) for k in fields])
            if any(not (pa.types.is_integer(f.type) or pa.types.is_floating(f.type) or pa.types.is_boolean(f.type)
                        or pa.types.is_string(f.type) or pa.types.is_date(f.type) or pa.types.is_timestamp(f.type)
                        or pa.types.is_null(f.type)) for f in schema):
                raise ValueError('unsupported physical field type')
            # Repeated scans of a Python file share its mutable seek cursor.
            # Arrow readers can overlap even with one DuckDB thread. Bind a
            # read-only buffer on the same checked descriptor so each scanner
            # has independent offsets. The buffer owns the mapping until all
            # fragments release it, without reopening a path or loading a copy.
            buffer=pa.py_buffer(mmap.mmap(handle.fileno(),0,access=mmap.ACCESS_READ))
            data=ds.FileSystemDataset([fmt.make_fragment(buffer)],schema,fmt)
            token=f'__ba_{name}_{y}'
            db.register(token,data)
            bound=(f'season = {y}' if name in ('player_seasons','team_seasons','savant_defense',*MART) else
                   f"game_date >= DATE '{y}-01-01' AND game_date < DATE '{y+1}-01-01'")
            statements[name].append(f'SELECT * FROM {token} WHERE {bound}')
    for name,arms in statements.items():
        db.execute(f'CREATE TEMP VIEW {name} AS '+ ' UNION ALL '.join(arms))
    return stamps,spans
