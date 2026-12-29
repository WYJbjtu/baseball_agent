"""Request context for interpreting time, not evidence, route permission or a health probe."""
from contextlib import closing
from datetime import UTC, datetime
from itertools import islice
import json
import os
import re
import sqlite3
import stat

from . import knowledge, knowledge_runtime
from .domain import COMPETITIONS, Missing, Observation


def archive_inventory(root):
    """One bounded metadata-only listing. Its identity is not a digest of file contents."""
    view={'configured':root is not None,'state':'not configured','listed_partition_years':None}
    if root is None:return view
    if not root.is_absolute():return view|{'state':'unavailable'}
    try:
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            root_stat=os.fstat(fd);items=[]
            with os.scandir(fd) as entries:
                for i,e in enumerate(islice(entries,513)):
                    if i==512:return view|{'state':'inventory limit; unknown'}
                    match=re.fullmatch(r'mlb_statcast_(\d{4})\.parquet',e.name,re.ASCII)
                    if match:
                        info=e.stat(follow_symlinks=False)
                        if stat.S_ISREG(info.st_mode):items.append((int(match[1]),info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns))
            items.sort()
            # A sealed edition also has a stable content identity across restarts.
            # File authorization and stamp validation still occur at query time.
            from .foundation_reader import read_at
            try:seal=read_at(fd,'READY',64)
            except (OSError,ValueError):pass
            else:
                if re.fullmatch(rb'[0-9a-f]{64}',seal):view['edition_seal']=seal.decode('ascii')
            return view|{'state':'listed' if items else 'no partitions listed','listed_partition_years':[x[0] for x in items],
                         'inventory_ref':knowledge.checksum([root_stat.st_dev,root_stat.st_ino,items]),
                         'listed_utc':datetime.now(UTC).isoformat(timespec='seconds'),
                         'basis':'bounded listing; ref covers file identity, size and mtime, not contents or date coverage'}
        finally:os.close(fd)
    except OSError:return view|{'state':'unavailable'}


def affordances(columns,relations=()):
    """Possibilities on the indicated logical schema, not claims of usable values."""
    fields=set(columns)
    direct=[];derived=[];proxy=[];external=[]
    def has(*names):return fields.issuperset(names)
    if has('description'):
        direct.append('pitch outcomes');derived.append('swing/contact rates')
    if has('automatic'):direct.append('automatic decisions')
    if has('events'):
        direct.append('terminal labels');derived.append('observed PA/BF & batting components')
    if has('pitcher','batter'):direct.append('opponent IDs')
    if has('game_pk','pitcher'):derived.append('pitcher-games')
    if has('game_pk','batter'):derived.append('batting games')
    if has('game_date') and fields & {'pitcher','batter'}:derived.append('player-season panels')
    if has('description','launch_speed'):derived.append('fair-contact EV')
    if has('bb_type'):direct.append('batted-ball types')
    elif has('description','launch_angle'):proxy.append('angle-based contact types')
    if has('description','launch_speed_angle'):derived.append('classified fair-contact barrels')
    if has('description','events','estimated_ba_using_speedangle'):derived.append('matched expected hits')
    if has('woba_value','woba_denom'):derived.append('weighted outcomes')
    if has('hc_x','hc_y'):direct.append('hit-chart coordinates')
    if has('plate_x','plate_z'):derived.append('plate maps')
    if has('pfx_x','pfx_z'):direct.append('catcher-view movement (ft)')
    elif fields & {'pfx_x','pfx_z','api_break_x_arm','api_break_x_batter_in','api_break_z_with_gravity'}:
        direct.append('movement components')
    else:external.append('movement')
    if has('spin_axis'):direct.append('spin axis (circular)')
    if has('release_pos_x','release_pos_z'):direct.append('release points')
    if has('release_extension'):direct.append('extension')
    if has('arm_angle'):direct.append('arm angle')
    if has('bat_speed'):direct.append('bat speed')
    else:external.append('bat speed')
    if has('swing_length'):direct.append('swing length')
    if fields & {'attack_angle','attack_direction','swing_path_tilt'}:direct.append('swing geometry')
    from .foundation_catalog import FIELDERS
    if has('fielder_2'):direct.append('catcher IDs')
    if observed:=[p for k,p in FIELDERS.items() if has(k)]:
        direct.append('defensive IDs ('+' '.join(observed)+')')
        if has('game_pk'):derived.append('distinct games seen per position')
    from .mart_schema import FIELDS
    if curated:=sorted(set(relations).intersection(FIELDS)):
        direct.append('persistent materializations (inspect_schema): '+', '.join(curated))
    if 'fielding' in relations:direct.append('fielding: defensive starts, outs by position and scoring credits')
    if 'logs' in relations:direct.append('logs: pitching starts and credited outs, batting slots')
    if fields & {'if_fielding_alignment','of_fielding_alignment'}:direct.append('defensive alignment')
    if has('bat_score','fld_score') or has('home_score','away_score') or fields & {'bat_score_diff','home_score_diff'}:
        direct.append('pre-pitch score context')
    else:external.append('score context')
    if has('on_2b','on_3b'):derived.append('RISP')
    if has('on_1b','on_2b','on_3b','outs_when_up'):derived.append('base-out state')
    else:external.append('base-out state')
    if has('delta_run_exp'):direct.append('pitch run expectancy change')
    if has('delta_home_win_exp'):direct.append('PA home win expectancy change')
    if has('n_thruorder_pitcher'):direct.append('lineup passes')
    if fields & {'pitcher_days_since_prev_game','batter_days_since_prev_game'}:direct.append('days since previous game')
    if has('outs'):direct.append('credited outs (validate scope)')
    elif 'logs' not in relations and 'fielding' not in relations:external.append('credited outs')
    pa=has('game_pk','at_bat_number')
    if pa:derived.append('PA groups if key valid')
    if pa and has('pitcher','batter','events'):derived.append('PA-ordered repeat matchups')
    elif has('inning','game_pk','pitcher','batter','events'):proxy.append('inning-ordered repeat matchups')
    if pa and has('pitch_number'):
        derived.append('sequences (check sequence_ok)' if has('sequence_ok') else 'sequences if order keys valid')
        if has('sequence_ok','previous_pitch_type'):direct.append('previous pitch type on ordered PAs')
    else:
        external.append('exact pitch order')
        if has('balls','strikes'):proxy.append('count-conditioned tactics')
    sides=has('pitching_team') or has('batting_team') or has('inning_topbot','home_team','away_team')
    if sides:derived.append('game sides')
    else:external.append('club binding')
    if has('is_starter'):direct.append('starter flag (validate)')
    else:
        if 'logs' not in relations and 'fielding' not in relations:external.append('verified starts')
        if sides and pa and has('pitcher','pitch_number'):derived.append('first observed pitcher per side if order valid')
        elif has('game_pk','pitcher','inning'):proxy.append('role from entry inning/workload')
    return {k:', '.join(v) for k,v in [('direct',direct),('derive',derived),('proxy',proxy),('other_source',external)] if v}


def coverage_checks(source,years,columns):
    """Only flag era boundaries touched by this inventory; no census assumption."""
    notes=[];fields=set(columns)
    if source=='parquet':
        if {'automatic','sequence_ok'}<=fields:notes.append('Compare schema_days and non_null by field and year; check date gaps.')
        else:notes.append('Check coordinate retention and non-null n by partition; PG names may miss historical IDs.')
    else:notes.append('players maps IDs to names, not clubs. Date extrema can hide gaps or partial seasons.')
    if 'sequence_ok' in fields:notes.append('Audit sequence_ok failures separately from completed outcomes.')
    if 'automatic' in fields:notes.append('Rows include decisions, not just throws.')
    if fields & {'api_break_x_arm','api_break_x_batter_in','api_break_z_with_gravity'}:
        notes.append('Verify api_break scales before conversion.')
    if fields & {'bat_speed','swing_length','attack_angle','swing_path_tilt','attack_direction'}:
        notes.append('Check bat tracking coverage by year and swing outcome; NULL is not a take.')
    if years:
        if min(years)<=2016 and 'release_speed' in fields:notes.append('Velocity method changes in 2017.')
        if min(years)<2020<=max(years):notes.append('2020: tracking change and short season.')
        if max(years)>=2026 and fields & {'plate_x','plate_z','sz_top','sz_bot','zone'}:notes.append('Check 2026 plate-plane and zone change.')
    return ' '.join(notes)


def processor_coverage(run=None):
    if knowledge.available():
        try:
            sources=knowledge_runtime.sources(run) if run and not run.knowledge_local else ('editorial','contract')
            with closing(knowledge.connect(knowledge.database().absolute())) as c:
                counts=dict(c.execute('select source,count(*) from active group by source'))
                m=json.loads(c.execute('select manifest from build').fetchone()[0])
            result={'state':'readable','records':sum(counts.values()),'processor_records':sum(counts.get(s,0) for s in sources),
                    'scope':'selected historical notes and definitions; not live coverage'}
            if m.get('wiki'):
                coverage=knowledge.Knowledge().coverage(allow_sources=sources)
                result.update(scope='Baseball Wiki: MLB seasons, awards, historical affiliations, selected moves and events, rules, terminology, methods and source guidance. No current status.',
                              seasons_present=coverage['seasons_present'],oldest_pack_review=min(coverage['reviewed'].values(),default=None),
                              annual_review_due=len(coverage['annual_review_due']))
            return result
        except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):pass
    return {'state':'unavailable'}


def catalog(run,root,*,accounting=None,operator_pg=None):
    archive=archive_inventory(root);enabled=os.getenv('BASEBALL_PG_ENABLED')=='1' and run.db_left>0 and run.rag_campaign is None
    view={'version':'request-catalog-2','archive':archive,
          'postgres':{'enabled':enabled,'state':'configured, health unknown' if enabled else 'disabled','date_coverage':'unknown'},
          'operation_contract':{'competition':list(COMPETITIONS),'archive_pitcher':['lookup','rank','grouped measured means'],
                                'archive_batter':'lookup needs guarded PG identity','postgres':'pitcher/batter scoped lookup'},
          'health':'not probed; supported operations and listed files do not establish data availability or freshness'}
    from . import foundation_names
    if foundation_names.enabled(run):
        view['operation_contract']['archive_batter']='lookup requires sealed directory match or guarded PG identity'
    if run.product_meter is not None:
        from . import access, aggregate, archive as files, product, web
        year=(archive['listed_partition_years'] or [None])[-1]
        if year:
            try:
                with files.season_file(root,year) as (partition,_):
                    names=partition.schema_arrow.names
                    view['example_partition']={'year':year,'means':[k for k,v in aggregate.MEANS.items() if v in names],
                                               'break_fields_present':all(k in names for k in ('pfx_x','pfx_z'))}
            except (ValueError,OSError,KeyError):pass
        view['operation_contract']['archive_pitcher']+=['batched subjects: counts, within-pitcher usage %, means + non-null n; group by pitch, month, batter side or throwing hand']
        state=accounting or product.status(run.product_meter.limits)
        view['operation_contract']['postgres']='verified reader: scoped lookups + analytical SELECT on logical pitches/players, grouped, joined, ranked and windowed queries'
        from . import role_settings
        roles=role_settings.catalog();models={r['model'] for r in roles.values()}
        view['llm']={'model':next(iter(models)) if len(models)==1 else 'per-role','roles':roles,
                     'configured':product.configured(), 'last_send':state['last_send'],'access_paused':any(
                         state.get(v['provider']+'_paused',state['provider_pause']) for v in roles.values())}
        routes=web.available(run);index=web.search.index()
        hosts=list(web.publishers())+([web.search.ENDPOINTS[index]] if index else [])
        blocked={h:why for h in hosts if (why:=web.host_limitation(h,run))}
        readable=web.readers(run)
        for h in web.publishers():
            if h not in readable:blocked.setdefault(h,'reader or processing unavailable')
        view['web']={'enabled':os.getenv('BASEBALL_WEB_ENABLED')=='1','routes':routes,'index':index,'publisher_origins':readable,
                     'origin_limitations':blocked,'robots_reader':'installed' if web.find_spec('protego') else 'missing protego','nps_api':'configured' if 'nps' in routes else 'not enabled',
                     'exa':'held after MCP tool error; no recovery probe','channels':web.channels(run),
                     'discovery':web.channels(run).get('index','index not available'),
                     'last_http':{h:r for h in hosts if (r:=access.receipt(h))},'crossref':'held','wiki':'contact/permission required' if 'wiki' not in routes else 'configured'}
        if index=='deepseek':
            view['web']['tool_status']={op:access.receipt(web.deepseek_web.DEEPSEEK,op) for op in ('search','fetch')}
        view['shared_knowledge']=processor_coverage(run)
        if enabled and run.last_pg:view['postgres'].update(state='last '+run.last_pg['state'],observed_at=run.last_pg['utc'])
        from . import sandbox
        from importlib.util import find_spec
        view['version']='request-catalog-3-workbench'
        view['workbench']={'python':sandbox.health(),'sql_parser_installed':find_spec('sqlglot') is not None,'duckdb_installed':find_spec('duckdb') is not None}
        view['operation_contract']['analytics']='Read-only detail and summary SQL on pitches (both sources), players (PG) and listed edition relations (Parquet); on-demand logical schema and definitions, entity resolution, cross-result SQL, isolated Python if Linux sandbox is available.'
        if enabled and run.pg_inventory:
            view['postgres'].update({k:run.pg_inventory[k] for k in ('state','observed_at','date_coverage')})
        if enabled and not os.getenv('POSTGRES_PASSWORD'):view['postgres']['state']='reader password not configured'
    from .providers import common
    if common():
        view.pop('example_partition',None)
        view['operation_contract']={'analytics':'Authorized Retrosheet Daily Logs and scoped artifacts only'}
        if 'shared_knowledge' in view:view['shared_knowledge'].pop('records',None)
    if operator_pg is not None:
        # Only the same-origin operator view supplies this snapshot. The prompt
        # catalog receives reader health/operation contract, not private PG metadata.
        view['postgres']=operator_pg | {'last_operation':run.last_pg}
        view['health']='PostgreSQL inventory as of observed_at; listed files and observed dates do not establish completeness'
    if run.knowledge_local and knowledge_runtime.ready(run):
        try:
            build=knowledge.Knowledge().archive_summary();years=archive['listed_partition_years']
            build['relation_to_archive']=('unknown; inventory unavailable' if years is None else
                'different season inventory; build may be stale or from a different root' if years!=build['partition_years'] else
                'same listed years; current partition contents not checked')
            view['local_knowledge_build']=build
        except (OSError,sqlite3.Error,ValueError,AttributeError,KeyError,TypeError,IndexError):
            view['local_knowledge_build']={'metadata':'unavailable'}
    return view


def directory_season(run,passage):
    """Latest represented *pitcher* season for one ID in the request's indexed edition."""
    build=(run.source_catalog or {}).get('local_knowledge_build',{});m=passage.knowledge
    if (not m or m['source']!='archive' or m['collection']!='player' or m['version']!=build.get('directory_version') or not m['years']
        or not set(m['years'])<=set(build.get('partition_years',[]))):return None
    ids={pid for pid,_ in m['people']}
    if len(ids)!=1:return None
    pid=ids.pop()
    if not m['ref'].startswith(f'player:mlbam:{pid}@') or not knowledge_runtime.intact(passage.native(),active=True):return None
    return pid,max(m['years'])


def eligible(run,part,artifact,directories=()):
    """Enforce established temporal constraints, without interpreting the user's words."""
    bases=run.task.temporal_for(part)
    local=getattr(artifact,'knowledge',None)
    is_row=isinstance(artifact,(Observation,Missing))
    if run.product_meter and not local and not is_row:
        from .temporal import for_part
        period=for_part(run,part)
        if period and period.stale(artifact):return False
    day=local.get('scope',{}).get('date') if local else None
    bound=(knowledge.day_bound(part) or knowledge.day_bound(run.task.anchored_clause(part))) if local else None
    if bound and not knowledge.within_bound(day,bound):return False
    if not bases:
        # Dated notes/appearances are particularly easy to pass off as present
        # affiliations. A scoped interpretation is required to admit them.
        if not (local and local['years']):return True
        # An exact day on this outcome already supplies a checkable scope;
        # no model-written 'historical' label is needed to bind that day.
        return bool(bound or day and knowledge.date_hints(part,binding='=')==knowledge.date_hints(part)=={day} and int(day[:4]) in local['years'])
    for basis in bases:
        if basis=='unresolved':return False
        if basis=='current_state':
            from .retrosheet import SOURCE
            if is_row or local or artifact.fetched_from==SOURCE:return False
            if not any(doc.contains(artifact) for doc in run.documents.values()):return False
        if basis=='timeless' and local and local['years'] and local['collection'] not in ('schema','metric'):return False
        if basis=='latest_entity_season':
            if local:
                if not directory_season(run,artifact):return False
            elif (not isinstance(artifact,Observation) or artifact.scope.role!='pitcher' or artifact.source!=f'mlb_statcast_{artifact.scope.year}.parquet'
                  or not any(directory_season(run,p)==(artifact.player_id,artifact.scope.year) for p in directories)):return False
        # Older retained projections used 'request_year' for current UTC year.
        if basis in ('current_utc_year','request_year','previous_year','latest_archive'):
            if basis=='latest_archive':
                years=(run.source_catalog or {}).get('archive',{}).get('listed_partition_years')
                if not years:return False
                year=years[-1]
                if local:
                    if not directory_season(run,artifact) or year not in local['years']:return False
                elif not isinstance(artifact,Observation) or artifact.source!=f'mlb_statcast_{year}.parquet':return False
            else:year=run.requested_at.year-(basis=='previous_year')
            if is_row and artifact.scope.year!=year or local and year not in local['years']:return False
            if not is_row and not local and not re.search(rf'(?<!\d){year}(?!\d)',artifact.text):
                # Web passages have no verified effective-period metadata.
                # A recent fetch of an undated/old passage is not a year binding.
                return False
    return True
