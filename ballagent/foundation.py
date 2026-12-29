"""Build a private edition, offline. Run `python -m ballagent.foundation --help`."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import date, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from . import foundation_store as raw
from .foundation_catalog import DERIVED, END, LOG_FIELDS, NATIVE, PITCH_FLAGS, START, TOTALS

FORMAT = 'savant-1'
PROCESS = {'format':FORMAT, 'schema_revision':2, 'duckdb':duckdb.__version__, 'arrow':pa.__version__}
# No implicit 'other = AB'. Unrecognized labels remain on the event and in the audit.
HITS = ('single','double','triple','home_run')
KS = ('strikeout','strikeout_double_play')
WALKS = ('walk','intent_walk')
AB = (*HITS,*KS,'field_out','field_error','fielders_choice','fielders_choice_out','force_out',
      'double_play','grounded_into_double_play','triple_play')
COMPLETED = (*AB,*WALKS,'hit_by_pitch','sac_fly','sac_fly_double_play','sac_bunt',
             'sac_bunt_double_play','catcher_interf')


def make_pitches(db):
    # The candidate key is a source claim, not a reason to drop rows. All rows are
    # retained in raw. Refuse unbindable IDs/context rather than fabricate joins.
    bad = db.execute('''SELECT count(*) FROM observed WHERE game_pk IS NULL OR at_bat_number IS NULL
        OR pitch_number IS NULL OR pitcher IS NULL OR batter IS NULL OR inning IS NULL
        OR game_pk<=0 OR pitcher<=0 OR batter<=0 OR at_bat_number<=0 OR pitch_number<=0
        OR inning_topbot IS NULL OR inning_topbot NOT IN ('Top','Bot') OR game_type IS NULL
        OR home_team IS NULL OR away_team IS NULL OR home_team=away_team''').fetchone()[0]
    if bad: raise ValueError(f'{bad} unbindable identities or sides; retained in raw, review before serving')
    if db.execute('''SELECT 1 FROM observed GROUP BY game_pk
        HAVING count(DISTINCT (game_type,game_date,home_team,away_team))<>1 LIMIT 1''').fetchone():
        raise ValueError('inconsistent game identity')
    # Window only narrow columns, not the prose/trajectory payload. Rowid here is
    # solely an internal join-back key within one immutable table, never an order.
    db.execute('''CREATE TEMP TABLE ordering AS
        SELECT rowid AS handle,
          min(pitch_number) OVER g=1 AND count(*) OVER g=max(pitch_number) OVER g
            AND count(DISTINCT pitch_number) OVER g=count(*) OVER g AS sequence_ok,
          lag(pitch_type) OVER seq AS previous_pitch_type, lag(description) OVER seq AS previous_description,
          lag(pitcher) OVER seq AS previous_pitcher
        FROM observed WINDOW g AS (PARTITION BY game_pk,at_bat_number),
            seq AS (PARTITION BY game_pk,at_bat_number ORDER BY pitch_number)''')
    db.execute('''CREATE TEMP VIEW pitches AS SELECT o.*,
        CASE WHEN inning_topbot='Top' THEN home_team ELSE away_team END AS pitching_team,
        CASE WHEN inning_topbot='Top' THEN away_team ELSE home_team END AS batting_team,
        description IN ('automatic_ball','automatic_strike') AS automatic,
        sequence_ok, IF(sequence_ok,previous_pitch_type,NULL) AS previous_pitch_type,
        IF(sequence_ok,previous_description,NULL) AS previous_description,
        IF(sequence_ok,previous_pitcher,NULL) AS previous_pitcher
        FROM observed o JOIN ordering s ON o.rowid=s.handle''')


def make_pas(db):
    # FIRST/LAST retain meaningful nulls (e.g. empty bases); arg_max would skip them.
    edges = [f'IF(unambiguous,first({k} ORDER BY pitch_number),NULL) AS first_{k}' for k in START]
    edges += [f'IF(unambiguous,last({k} ORDER BY pitch_number),NULL) AS {k}' for k in END]
    db.execute(f'''CREATE TEMP TABLE plate_appearances AS WITH grouped AS (
        SELECT game_pk,at_bat_number,min(game_date) AS game_date,min(game_type) AS game_type,
          min(batting_team) AS batting_team,min(pitching_team) AS pitching_team,
          min(inning) AS inning,min(inning_topbot) AS inning_topbot,
          count(DISTINCT (inning,inning_topbot))=1 AS same_half,
          count(*)=count(DISTINCT pitch_number) AS unambiguous,
          bool_and(sequence_ok) AS sequence_ok,count(*) AS pitch_rows,countif(automatic)::BIGINT AS automatic_rows,
          count(DISTINCT pitcher) AS pitcher_count,count(DISTINCT batter) AS batter_count,
          count(events) AS event_rows,{','.join(edges)}
        FROM pitches GROUP BY game_pk,at_bat_number),
        status AS (SELECT *,coalesce(unambiguous AND event_rows=1 AND events IN {COMPLETED},false) AS completed FROM grouped)
        SELECT *,IF(completed,(events IN {HITS})::INT,NULL) AS hits,
          IF(completed,(events IN {KS})::INT,NULL) AS strikeouts,
          IF(completed,(events IN {WALKS})::INT,NULL) AS walks,
          IF(completed,(events IN {AB})::INT,NULL) AS at_bats FROM status''')
    if db.execute('SELECT 1 FROM plate_appearances WHERE NOT same_half LIMIT 1').fetchone():
        raise ValueError('inconsistent PA half')


def make_appearances(db):
    # Keep participation even when the participant had no terminal event. Never
    # assign the starting player's credit to a substitute or infer official outs.
    arms=[]
    for role,team,opp in [('pitcher','pitching_team','batting_team'),('batter','batting_team','pitching_team')]:
        arms.append(f'''SELECT game_pk,{team} AS team,{opp} AS opponent,'{role}' AS role,{role} AS player_id,
          min(game_date) AS game_date,min(game_type) AS game_type,
          count(*) AS pitch_rows,countif(automatic)::BIGINT AS automatic_rows,
          min(at_bat_number) AS first_pa,max(at_bat_number) AS last_pa,
          first(pitch_number ORDER BY at_bat_number,pitch_number) AS first_number,
          last(pitch_number ORDER BY at_bat_number,pitch_number) AS last_number,
          first(inning ORDER BY at_bat_number,pitch_number) AS entry_inning,
          last(inning ORDER BY at_bat_number,pitch_number) AS exit_inning,
          bool_and(sequence_ok) AS ordered
          FROM pitches GROUP BY 1,2,3,4,5''')
    db.execute(f'''CREATE TEMP TABLE appearances AS WITH visits AS ({' UNION ALL '.join(arms)}),
        ends AS (SELECT game_pk,pitching_team AS team,'pitcher' AS role,pitcher AS player_id,hits,strikeouts,walks,at_bats
                 FROM plate_appearances WHERE completed
                 UNION ALL SELECT game_pk,batting_team,'batter',batter,hits,strikeouts,walks,at_bats
                 FROM plate_appearances WHERE completed),
        credit AS (SELECT game_pk,team,role,player_id,count(*) AS completed_pa,
                   sum(hits) AS hits,sum(strikeouts) AS strikeouts,sum(walks) AS walks,sum(at_bats) AS at_bats
                   FROM ends GROUP BY 1,2,3,4)
        SELECT v.* EXCLUDE (ordered),
          IF(role='pitcher' AND bool_and(ordered) OVER (PARTITION BY game_pk,team,role),
             row_number() OVER (PARTITION BY game_pk,team,role ORDER BY first_pa,first_number),NULL) AS observed_order,
          {','.join(f'coalesce(c.{k},0)::BIGINT AS {k}' for k in TOTALS.split()[2:])}
        FROM visits v LEFT JOIN credit c USING (game_pk,team,role,player_id)''')
    totals=','.join(f'sum({k})::BIGINT AS {k}' for k in TOTALS.split())
    for name,keys in [('player_seasons','player_id'),('team_seasons','count(DISTINCT player_id) AS participants')]:
        db.execute(f'''CREATE TEMP TABLE {name} AS SELECT year(game_date) AS season,game_type,team,role,
           {keys},count(DISTINCT game_pk) AS games_played,{totals} FROM appearances GROUP BY ALL''')
    db.execute('''CREATE TEMP TABLE games AS WITH context AS (
        SELECT game_pk,min(game_date) AS game_date,min(game_type) AS game_type,
         min(home_team) AS home_team,min(away_team) AS away_team,
         IF(bool_and(sequence_ok),last(post_home_score ORDER BY at_bat_number,pitch_number),NULL) AS last_home_score,
         IF(bool_and(sequence_ok),last(post_away_score ORDER BY at_bat_number,pitch_number),NULL) AS last_away_score
        FROM pitches GROUP BY game_pk),
        totals AS (SELECT game_pk,sum(pitch_rows)::BIGINT AS pitch_rows,sum(automatic_rows)::BIGINT AS automatic_rows,
          count(*) AS pa_groups,max(at_bat_number)-count(*) AS missing_pa_numbers,countif(completed)::BIGINT AS completed_pa
          FROM plate_appearances GROUP BY game_pk)
        SELECT * FROM context JOIN totals USING (game_pk)''')


def checks(db, rows):
    counts = {}
    for name in ['plate_appearances','games','appearances','player_seasons','team_seasons']:
        by_role = name not in ('games','plate_appearances')
        groups = 'role' if by_role else "'all'"
        field = 'countif(completed)' if name=='plate_appearances' else 'sum(completed_pa)'
        totals = db.execute(f'SELECT {groups},sum(pitch_rows),{field},count(*) FROM {name} GROUP BY 1').fetchall()
        if name=='plate_appearances': completed=totals[0][2]
        if len(totals)!=(2 if by_role else 1) or any(n!=rows or paid!=completed for _,n,paid,_ in totals):
            raise ValueError(f'unreconciled {name}')
        counts[name]=sum(t[-1] for t in totals)
    stats = db.execute('''SELECT countif(completed),countif(NOT sequence_ok),countif(NOT unambiguous),
        countif(pitcher_count>1),countif(batter_count>1),countif(event_rows=0),countif(event_rows>1)
        FROM plate_appearances''').fetchone()
    return counts | dict(zip(('completed','noncontinuous','ambiguous','multiple_pitchers','multiple_batters',
                              'no_event','multiple_events'),stats))


def profile(db, store, receipts):
    names=NATIVE+PITCH_FLAGS
    n=db.execute('SELECT '+','.join(f'count("{k}")' for k in names)+' FROM pitches').fetchone()
    layouts = Counter(r['schema'] for r in receipts)
    present = Counter()
    for sid,days in layouts.items():
        for k,_ in json.loads((store/'schemas'/(sid+'.json')).read_bytes()): present[k]+=days
    codes={k:dict(db.execute(f'SELECT "{k}",count(*) FROM pitches WHERE "{k}" IS NOT NULL GROUP BY 1').fetchall())
           for k in ['pitch_type','events','description','bb_type','inning_topbot','if_fielding_alignment','of_fielding_alignment']}
    coverage=db.execute('''SELECT game_type,min(game_date)::VARCHAR,max(game_date)::VARCHAR,
        count(DISTINCT game_date),count(DISTINCT game_pk),count(*),countif(plate_x IS NULL OR plate_z IS NULL),
        countif(automatic) FROM pitches GROUP BY game_type ORDER BY 1''').fetchall()
    return dict(non_null=dict(zip(names,n)),schema_days=dict(present),layouts=dict(layouts),codes=codes,
                unreviewed_events=sorted(set(codes['events'])-set(COMPLETED)-{'truncated_pa','game_advisory'}),
                coverage={k:dict(zip(('first','last','dates','games','rows','unlocated','automatic'),v)) for k,*v in coverage})


def filename(name, year):
    return f'{"mlb_statcast" if name=="pitches" else name}_{year}.parquet'


def build_year(store, dest, year, receipts, part_id):
    def batches():
        for receipt in receipts: yield from raw.load(store,receipt).to_batches()
    with closing(duckdb.connect(config={'threads':3,'memory_limit':'2500MB','temp_directory':str(dest/'spill')})) as db:
        db.register('incoming',pa.RecordBatchReader.from_batches(raw.SCHEMA,batches()))
        db.execute('CREATE TEMP TABLE observed AS SELECT * FROM incoming')
        db.unregister('incoming')
        make_pitches(db)
        make_pas(db)
        make_appearances(db)
        rows=sum(r['rows'] for r in receipts)
        report=profile(db,store,receipts)
        report['checks']=checks(db,rows)
        report['checks']['pitches']=rows
        db.execute('SET threads=1')  # stable row group writer, including incomplete last group
        for name,keys in [('pitches','game_date,game_pk,at_bat_number,pitch_number'),
                          ('plate_appearances','game_date,game_pk,at_bat_number'),('appearances','game_date,game_pk,team,role,player_id'),
                          ('games','game_date,game_pk'),('player_seasons','game_type,role,team,player_id'),('team_seasons','game_type,role,team')]:
            cols=DERIVED.get(name,NATIVE+PITCH_FLAGS)
            fields=','.join(f'"{k}"' for k in cols)
            path=dest/filename(name,year)
            # Save aggregate metadata only. No source paths, queries or operator details in serving files.
            meta={'foundation':FORMAT,'partition':part_id,'relation':name}
            if name=='pitches':
                meta.update(coverage=raw.encode(report['coverage']).decode(),
                            schema_days=raw.encode({k:report['schema_days'].get(k,0) for k in NATIVE}).decode(),
                            days=str(len(receipts)),non_null=raw.encode(report['non_null']).decode())
            kv=','.join(f"{k}:'{v.replace(chr(39),chr(39)*2)}'" for k,v in meta.items())
            db.execute(f'''COPY (SELECT {fields} FROM {name} ORDER BY {keys}) TO ?
                (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 32768, KV_METADATA {{{kv}}})''',[str(path)])
            if pq.read_metadata(path).num_rows!=report['checks'][name]: raise ValueError('output row mismatch')
        return report


def file_manifest(dest,year,logs=False,extra=()):
    names=['pitches',*DERIVED,*extra]+(['logs'] if logs else [])
    return {filename(k,year):raw.digest(dest/filename(k,year)) for k in names}


def checked_catalog(root,store=None):
    from .foundation_reader import compatible, partition
    plan=json.loads((root/'selection.json').read_bytes())
    games=set(); manifests={}; partitions={}
    if (not plan['selection'] or plan['process']['format']!=FORMAT
            or set(plan['log_inputs'])!=(set(plan['selection']) if plan['logs'] else set())):
        raise ValueError('invalid edition plan')
    from . import mart_schema
    mart=plan.get('mart')
    if mart is not None and (mart.get('version')!=mart_schema.VERSION or mart.get('schema')!=mart_schema.SCHEMA
            or not plan.get('defense') or not plan.get('register')
            or mart['inputs'].keys()!=mart_schema.FIELDS.keys()
            or any(pins.keys()!=plan['selection'].keys() for pins in mart['inputs'].values())):
        raise ValueError('invalid mart contract')
    extension=plan.get('defense')
    inputs={}
    expected_files=set()
    if extension is not None:
        from .foundation_fielding import VERSION,fielding_input
        inputs=extension['inputs']
        if (not plan['logs'] or extension['version']!=VERSION
                or set(inputs)-{'fielding','savant_defense'}
                or inputs['fielding'].keys()!=plan['selection'].keys()
                or not inputs.get('savant_defense',{}).keys()<=plan['selection'].keys()):
            raise ValueError('invalid defense extension')
    for y,receipts in plan['selection'].items():
        year=int(y)
        if y!=str(year) or not 1876<=year<=2100: raise ValueError('invalid season')
        manifest=json.loads((root/f'{year}.json').read_bytes())
        days=[date.fromisoformat(r['day']) for r in receipts]
        if not days or sorted(set(days))!=days or any(d.year!=year for d in days):
            raise ValueError('misfiled or duplicated raw day')
        if store is not None:
            for receipt in receipts:
                key=sha256(raw.encode(receipt)).hexdigest()
                path=store/'receipts'/receipt['day']/(key+'.json')
                if (raw.digest(path)!=key or raw.digest(raw.path_for(store,receipt))!=receipt['sha256']
                        or raw.digest(store/'schemas'/(receipt['schema']+'.json'))!=receipt['schema']):
                    raise ValueError('raw snapshot mismatch')
        part_id=sha256(raw.encode([plan['process'],receipts])).hexdigest()
        extra=[name for name,pins in inputs.items() if y in pins]
        if mart:extra.extend(mart_schema.FIELDS)
        expected_files.update(manifest['files'])
        if (manifest['partition']!=part_id or manifest['files']!=file_manifest(root,year,plan['logs'],extra)):
            raise ValueError('edition checksum mismatch')
        for name in ['pitches',*DERIVED,*extra]+(['logs'] if plan['logs'] else []):
            path=root/filename(name,year); meta=pq.read_metadata(path)
            expected=manifest[name]['rows'] if name in ('logs',*extra) else manifest['checks'][name]
            if name in mart_schema.FIELDS:
                pin=mart_schema.pin(manifest,name)
                if (not expected or mart['inputs'][name][y]!=pin
                        or meta.metadata[b'mart_input'].decode()!=pin):
                    raise ValueError('unbound mart partition')
            elif name in extra:
                pin=inputs[name][y]
                if name=='fielding' and (pin!=fielding_input(manifest)
                        or meta.metadata[b'zip_sha256'].decode()!=manifest['logs']['zip_sha256']
                        or meta.metadata[b'register_sha256'].decode()!=manifest['logs']['register_sha256']):
                    raise ValueError('unbound fielding source')
                key=b'fielding_input' if name=='fielding' else b'savant_input'
                if not expected or meta.metadata[key].decode()!=pin:
                    raise ValueError('invalid defensive partition')
            with pq.ParquetFile(path) as table:
                if partition(table,name)!=part_id or not compatible(table.schema_arrow,name):
                    raise ValueError(f'unbound partition: {name} {year}')
            if name=='logs' and (meta.metadata[b'log_input'].decode()!=plan['log_inputs'][y]
                    or manifest['logs']['pitch_file_sha256']!=manifest['files'][filename('pitches',year)]
                    or (plan.get('register') and manifest['logs']['register_sha256']!=plan['register'])):
                raise ValueError('unbound log inputs')
            if (meta.num_rows!=expected
                    or meta.num_rows>1_500_000 or meta.num_row_groups>120 or path.stat().st_size>192_000_000
                    or any(meta.row_group(i).total_byte_size>128_000_000 for i in range(meta.num_row_groups))):
                raise ValueError(f'partition outside serving bounds: {name} {year}')
        keys=pq.read_table(root/filename('games',year),columns=['game_pk'])['game_pk'].to_pylist()
        if games.intersection(keys) or len(keys)!=len(set(keys)): raise ValueError('repeated game across partitions')
        games.update(keys)
        manifests[y]=raw.digest(root/f'{year}.json')
        partitions[y]=part_id
    if {p.name for p in root.glob('*.parquet')}!=expected_files:
        raise ValueError('unexpected serving partitions')
    return raw.encode(dict(inputs=sha256(raw.encode([plan,manifests])).hexdigest(),partitions=partitions,
                           log_inputs=plan['log_inputs'],**({'mart':mart} if mart else {}),**({'defense':inputs} if inputs else {}),directory=raw.digest(root/'directory.json') if plan.get('register') else None))


def verify(root,store=None,*,archives=None,register=None,logs=None):
    if root.is_symlink() or any(p.is_symlink() for p in root.iterdir()):raise ValueError('symlinks not supported')
    data=checked_catalog(root,store)
    if data!=(root/'catalog.json').read_bytes():raise ValueError('edition catalog mismatch')
    seal=sha256(data).hexdigest()
    if (root/'READY').read_text()!=seal: raise ValueError('edition seal mismatch')
    if archives or register or logs:
        plan=json.loads((root/'selection.json').read_bytes())
        if (archives or logs) and not plan['logs']:raise ValueError('no log inputs')
        pins={plan['register']} if plan.get('register') else set()
        for y,expected in plan['log_inputs'].items():
            sources=json.loads((root/f'{y}.json').read_bytes())['logs']
            pins.add(sources['register_sha256'])
            if archives and raw.digest(archives/f'{y}csvs.zip')!=sources['zip_sha256']:
                raise ValueError('Daily Logs archive mismatch')
            if logs and raw.digest(logs/filename('logs',y))!=expected:raise ValueError('log input mismatch')
        if register and pins!={raw.digest(register)}:raise ValueError('register mismatch')
    return seal


def attach_logs(path,temp,year,part_id,pin):
    meta=pq.read_metadata(path)
    if meta.metadata[b'pitch_file_sha256'].decode()!=raw.digest(temp/filename('pitches',year)):
        raise ValueError('crosswalk built against a different pitch edition')
    from .retrosheet import CREDIT
    with pq.ParquetFile(path) as source: table=source.read()
    if raw.digest(path)!=pin or table.column_names!=LOG_FIELDS or meta.metadata.get(b'credit')!=CREDIT.encode():
        raise ValueError('unreviewed log layout or missing credit')
    dates=table['game_date'].to_pylist()
    if not dates or min(dates).year!=year or max(dates).year!=year: raise ValueError('misfiled logs')
    binding={b'partition':part_id.encode(),b'foundation':FORMAT.encode(),b'relation':b'logs',
             b'log_input':pin.encode(),b'first':str(min(dates)).encode(),b'last':str(max(dates)).encode()}
    pq.write_table(table.replace_schema_metadata(table.schema.metadata | binding),temp/path.name,compression='zstd')
    return {'rows':meta.num_rows,**{k:meta.metadata[k.encode()].decode() for k in ('zip_sha256','register_sha256','pitch_file_sha256')}}


def build(store, out, years, *, as_of=None, reuse=None, logs=None, names=None):
    if out.exists(): raise FileExistsError('choose a new immutable output directory')
    temp=out.with_name('.'+out.name+'.building')
    temp.mkdir(mode=0o700, parents=True, exist_ok=True)
    selection=raw.selection(store,years,as_of)
    pins={year:raw.digest(logs/filename('logs',year)) for year in selection} if logs else {}
    register=raw.digest(names) if names else None
    plan=raw.encode(dict(selection=selection,process=PROCESS,logs=bool(logs),log_inputs=pins,register=register))
    marker=temp/'selection.json'
    if marker.exists() and marker.read_bytes()!=plan: raise ValueError('inputs changed; use a fresh edition name')
    raw.write_atomic(marker,plan)
    if reuse: verify(reuse)
    for year,receipts in selection.items():
        part_id=sha256(raw.encode([PROCESS,receipts])).hexdigest()
        checkpoint=temp/f'{year}.json'
        for src in (temp,reuse):
            if not src or not (src/checkpoint.name).is_file(): continue
            previous=json.loads((src/checkpoint.name).read_bytes())
            if previous['partition']!=part_id: continue
            try: files=file_manifest(src,year)
            except FileNotFoundError: continue
            if any(previous['files'].get(k)!=v for k,v in files.items()): continue
            if src!=temp:
                for name in files: shutil.copyfile(src/name,temp/name)
            report={k:v for k,v in previous.items() if k not in ('files','partition','logs','fielding','savant_defense')}
            break
        else:
            report=build_year(store,temp,year,receipts,part_id)
        if logs:
            report['logs']=attach_logs(logs/filename('logs',year),temp,year,part_id,pins[year])
        report.update(partition=part_id,files=file_manifest(temp,year,bool(logs)))
        raw.write_atomic(checkpoint,raw.encode(report))
        print(year,report['checks'],flush=True)
    if names:
        from .foundation_names import project
        print('observed IDs, directory matches:',project(names,register,temp,selection),flush=True)
    data=checked_catalog(temp)
    raw.write_atomic(temp/'catalog.json',data)
    edition_id=sha256(data).hexdigest()
    raw.write_atomic(temp/'READY',edition_id.encode())
    temp.rename(out)
    return edition_id


def seasons(text):
    bounds=list(map(int,text.split(':')))
    if len(bounds)>2 or not 1876<=bounds[0]<=bounds[-1]<=2100: raise ValueError('expected YYYY or YYYY:YYYY')
    return range(bounds[0],bounds[-1]+1)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    recover=commands.add_parser('recover',help='recover all daily revisions of the original league cache')
    recover.add_argument('--cache',type=Path,required=True)
    for key in ('start','end'): recover.add_argument('--'+key,type=date.fromisoformat,required=True)
    day=commands.add_parser('import-day',help='authorized full daily detail CSV; replaces this day in later selections')
    day.add_argument('--day',required=True)
    day.add_argument('--csv',type=Path,required=True)
    day.add_argument('--acquired',type=datetime.fromisoformat,required=True)
    make=commands.add_parser('build',help='new isolated edition; resume an interrupted build with the same arguments')
    make.add_argument('--out',type=Path,required=True)
    make.add_argument('--years',type=seasons,required=True)
    make.add_argument('--as-of',type=datetime.fromisoformat)
    make.add_argument('--reuse',type=Path,help='verified earlier edition; copy unchanged years')
    make.add_argument('--logs',type=Path,help='directory of matching, separately prepared Retrosheet partitions')
    for cmd in (recover,day,make): cmd.add_argument('--store',type=Path,required=True)
    make.add_argument('--names',type=Path,help='pinned Chadwick release ZIP for local identity lookup')
    check=commands.add_parser('verify')
    check.add_argument('root',type=Path)
    check.add_argument('--store',type=Path,help='also check all selected raw objects, receipts and layouts')
    check.add_argument('--archives',type=Path,help='also check original YYYYcsvs.zip daily archives')
    check.add_argument('--register',type=Path,help='also check the shared local register')
    check.add_argument('--logs',type=Path,help='also check input log partitions')
    args=parser.parse_args()
    os.umask(0o077)
    if args.command=='recover': print(raw.recover(args.store,args.cache,args.start,args.end),'daily snapshots')
    elif args.command=='import-day': print(raw.retain(args.store,args.csv,args.day,args.acquired)['sha256'])
    elif args.command=='build': print(build(args.store,args.out,args.years,as_of=args.as_of,reuse=args.reuse,logs=args.logs,names=args.names))
    else: print('verified',verify(args.root,args.store,archives=args.archives,register=args.register,logs=args.logs))


if __name__=='__main__': main()
