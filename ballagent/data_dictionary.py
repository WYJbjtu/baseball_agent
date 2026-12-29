"""Reviewed logical contracts for field inspection, Shared Knowledge and Markdown.

Names and types must match the same closed physical contracts as the SQL reader.
Only authored definitions and aggregate coverage may enter the schema collection.
"""
from contextlib import closing
from datetime import date
import argparse
import json
import os
from pathlib import Path

from . import archive, foundation_catalog as fc, foundation_reader, knowledge as kb, sql_tools
from .knowledge_data import rec

VERSION = 'dictionary-1'
REVIEW = '2026-12-29'

# Provenance belongs to the relation unless a field overrides it.
SOURCES = {
    'pitches': 'Statcast decisions',
    'plate_appearances': 'pitches by observed PA key',
    'appearances': 'pitches and completed plate_appearances',
    'games': 'pitches and plate_appearances',
    'player_seasons': 'appearances by player and role',
    'team_seasons': 'appearances by club and role',
    'logs': 'Retrosheet gameinfo, batting and pitching with Chadwick and pitches linkage',
    'fielding': 'Retrosheet fielding, teamstats and logs',
    'player_identities': 'player_seasons, logs, Chadwick and Retrosheet allplayers',
    'player_season_profiles': 'Retrosheet logs, fielding and original assignments',
    'player_batting_seasons': 'Retrosheet batting and logs',
    'player_pitching_seasons': 'Retrosheet pitching and logs',
    'player_fielding_seasons': 'Retrosheet fielding and teamstats via fielding',
    'club_seasons': 'Retrosheet teamstats and game results',
    'game_summaries': 'Retrosheet gameinfo and linked participants',
    'game_starting_lineups': 'Retrosheet teamstats, logs and fielding',
    'savant_defense': 'authorized Savant leaderboard exports',
}
PITCH_GRAIN = ('Observed decision per game_pk + at_bat_number + pitch_number (candidate key). '
               'Includes automatic awards and untracked pitches. Check sequence_ok.')
JOINS = {
    'pitches': 'Many to games on game_pk, many to plate_appearances adding at_bat_number. '
               'Aggregate before joining credits. Locations and tracking can be missing.',
    'plate_appearances': 'Many to games via game_pk. Collapse pitches by this PA key before joining. '
                         'Observed endings can disagree with scored credits.',
    'appearances': 'Join logs on non-null game_pk, team and player_id after selecting one role. '
                   'Two roles can describe the same game.',
    'games': 'Use non-null game_pk to match game_summaries. Count the game once across both clubs.',
    'player_seasons': 'Many to team_seasons via season, game_type, team and role. '
                      'Never add both roles. Compare to credits only for corresponding periods.',
    'team_seasons': 'Match club_seasons via season, team and game_type for one role. '
                    'Observed decisions do not certify a result or complete schedule.',
    'logs': 'Reduce fielding by gid, retro_team and retro_id before joining. Use gid for game_summaries. '
            'A missing game_pk need not mean absent credits.',
    'fielding': 'Many to logs via gid, retro_team and retro_id. One team out can appear at nine positions. '
                'Usage does not measure range or value.',
    'savant_defense': 'Collapse to one metric and position before matching player and season across clubs.',
}

# Reviewed units for the previous eight relations. Group names are display units,
# not heuristics over the SQL spelling or the physical type.
UNITS = {
    'date': 'game_date through_date',
    'year': 'game_year season',
    'years': 'age_bat age_bat_legacy age_pit age_pit_legacy',
    'days': 'pitcher_days_since_prev_game pitcher_days_until_next_game batter_days_since_prev_game batter_days_until_next_game',
    'ID': 'player_id pitcher batter previous_pitcher on_1b on_2b on_3b game_pk retro_id gid ' + ' '.join(fc.FIELDERS),
    'label': 'player_name pitch_name',
    'code': '''pitch_type events description game_type stand p_throws home_team away_team type bb_type
               inning_topbot if_fielding_alignment of_fielding_alignment zone hit_location launch_speed_angle
               pitching_team batting_team previous_pitch_type previous_description team role opponent park_code
               retro_team retro_opponent position board metric qualifier unit opportunity_unit''',
    'flag': '''sequence_ok automatic completed is_home is_pinch_hitter is_pinch_runner is_dh
               is_starter started reported_start''',
    'ordinal': '''inning at_bat_number pitch_number entry_inning exit_inning observed_order first_pa last_pa
                  first_number last_number lineup_slot lineup_order pitcher_order position_number position_order
                  n_thruorder_pitcher game_number''',
    'balls': 'balls',
    'strikes': 'strikes',
    'outs': 'outs_when_up outs fielding_outs',
    'runs': '''home_score away_score bat_score fld_score post_away_score post_home_score post_bat_score
               post_fld_score home_score_diff bat_score_diff delta_pitcher_run_exp delta_run_exp
               last_home_score last_away_score runs against rbi earned_runs''',
    'PA': 'n_priorpa_thisgame_player_at_bat pa_groups completed_pa pa',
    'batters': 'batters_faced',
    'PA numbers': 'missing_pa_numbers',
    'players': 'pitcher_count batter_count participants',
    'decisions': 'pitch_rows automatic_rows event_rows',
    'games': 'games_played',
    'count': 'at_bats hits strikeouts walks ab home_runs batting_strikeouts ' + ' '.join(set(fc.FIELDING_TOTALS) - {'fielding_outs'}),
    'mph': 'release_speed launch_speed effective_speed bat_speed hyper_speed',
    'rpm': 'release_spin_rate',
    'feet': '''release_pos_x release_pos_y release_pos_z pfx_x pfx_z plate_x plate_z sz_top sz_bot
               hit_distance_sc release_extension swing_length''',
    'inches': 'intercept_ball_minus_batter_pos_x_inches intercept_ball_minus_batter_pos_y_inches',
    'ft/s': 'vx0 vy0 vz0',
    'ft/s²': 'ax ay az',
    'chart units': 'hc_x hc_y',
    'degrees': 'launch_angle spin_axis arm_angle attack_angle attack_direction swing_path_tilt',
    'scale uncertain': 'miss_distance api_break_z_with_gravity api_break_x_arm api_break_x_batter_in',
    'probability': 'estimated_ba_using_speedangle home_win_exp bat_win_exp',
    'probability change': 'delta_home_win_exp',
    'weight': 'woba_value woba_denom estimated_woba_using_speedangle',
    'component': 'iso_value babip_value estimated_slg_using_speedangle',
    'see unit': 'value',
    'see opportunity_unit': 'opportunities',
}
UNIT = {f: u for u, names in UNITS.items() for f in names.split()}
LABEL = {
    'pa': 'Plate appearances', 'ab': 'At bats', 'rbi': 'Runs batted in', 'gid': 'Retrosheet game ID',
    'game_pk': 'MLB game ID', 'p_throws': 'Pitching hand', 'stand': 'Batting side',
    'if_fielding_alignment': 'Infield alignment', 'of_fielding_alignment': 'Outfield alignment',
    'bb_type': 'Batted ball type', 'pfx_x': 'Horizontal movement', 'pfx_z': 'Vertical movement',
    'hc_x': 'Chart x', 'hc_y': 'Chart y', 'sz_top': 'Strike zone top', 'sz_bot': 'Strike zone bottom',
    'avg': 'Batting average', 'obp': 'On-base percentage', 'slg': 'Slugging percentage',
    'ops': 'On-base plus slugging', 'era': 'Earned run average', 'whip': 'Walks and hits per inning pitched',
    'ibb': 'Intentional walks', 'hbp': 'Hit by pitch', 'sf': 'Sacrifice flies', 'sh': 'Sacrifice hits',
    'sb': 'Stolen bases', 'cs': 'Caught stealing', 'bb': 'Walks', 'so': 'Strikeouts',
    'hr': 'Home runs', 'tb': 'Total bases', 'ip': 'Innings pitched',
    'woba_value': 'Weighted on-base value', 'woba_denom': 'Weighted on-base denominator',
    'babip_value': 'Batting average on balls in play component', 'iso_value': 'Isolated power component',
    'last_home_score': 'Home club runs at last decision', 'last_away_score': 'Away club runs at last decision',
    'home_runs': 'Home runs', 'is_dh': 'Designated hitter indicator',
    'dh_starts': 'Designated hitter starts', 'dh_games': 'Designated hitter appearances',
    'bb_per_9': 'Walks per nine innings', 'hr_per_9': 'Home runs per nine innings',
    'k_per_9': 'Strikeouts per nine innings', 'pbp_available': 'Play-by-play availability',
    'age_pit': 'Pitcher age', 'age_pit_legacy': 'Legacy pitcher age',
    'age_bat': 'Batter age', 'age_bat_legacy': 'Legacy batter age',
    'delta_home_win_exp': 'Home win expectancy change', 'delta_run_exp': 'Run expectancy change',
    'delta_pitcher_run_exp': 'Pitcher run expectancy change', 'bat_win_exp': 'Batting win expectancy',
    'home_win_exp': 'Home win expectancy', 'inning_topbot': 'Half inning',
    'estimated_woba_using_speedangle': 'Estimated weighted on-base value',
    'estimated_ba_using_speedangle': 'Estimated batting average on contact',
    'estimated_slg_using_speedangle': 'Estimated slugging on contact',
    **{'v'+axis+'0':'Velocity '+axis for axis in 'xyz'},
    **{'a'+axis:'Acceleration '+axis for axis in 'xyz'},
    'n_thruorder_pitcher': 'Pitcher lineup pass', 'n_priorpa_thisgame_player_at_bat': 'Prior PA in game',
    **{f:'Observed '+pos+' ID' for f,pos in fc.FIELDERS.items()},
}
DIMS = {'date','year','years','days','ID','label','code','ordinal','balls','strikes'}
ADDITIVE = set(fc.TOTALS.split()) | fc.FIELDING_TOTALS.keys() | set('''
    pa_groups missing_pa_numbers event_rows pa ab home_runs rbi batting_strikeouts
    outs earned_runs batters_faced'''.split())
NULL = 'unrecorded or inapplicable, never assume zero'


def _details(table, field):
    unit = UNIT[field.removeprefix('first_') if field in {'first_'+f for f in fc.START} else field]
    meaning = fc.RELATION_NOTES[table][field] if field in fc.RELATION_NOTES.get(table, {}) else sql_tools.DEFINITIONS[field]
    source = SOURCES[table]
    null = NULL
    aggregation = 'dimension, no sum' if unit in DIMS else 'nonadditive'
    if field in ADDITIVE:
        aggregation = 'sum disjoint records within role'
    elif unit == 'flag':
        aggregation = 'count true in scope'
    elif unit in ('mph','rpm','feet','inches','ft/s','ft/s²','degrees','chart units','scale uncertain'):
        aggregation = 'circular statistic' if field=='spin_axis' else 'summarize measured sample with n'
    elif field in ('runs','against'):
        aggregation = 'one per gid and team'
    elif field == 'games_played':
        aggregation = 'distinct games, overlapping participants'
    elif field in ('woba_value','woba_denom'):
        aggregation = 'sum aligned contributions, divide by pooled woba_denom'
    elif field == 'delta_run_exp':
        aggregation = 'sum once per decision'
    if table == 'pitches':
        if field in fc.PITCH_FLAGS:
            source = 'derived within pitches'
        if field.startswith('previous_'):
            null = 'no ordered predecessor or missing value'
        elif field.startswith('on_'):
            null = 'empty base or missing state'
        elif field == 'events':
            null = 'no recorded ending label'
        elif field in ('pitching_team','batting_team'):
            meaning += '. Top means home pitching, Bot means away pitching.'
        elif field == 'game_type':
            meaning += ' S denotes spring games.'
        elif field == 'sequence_ok':
            aggregation = 'once per PA'
    elif table == 'plate_appearances':
        if field in fc.END or field in {'first_'+f for f in fc.START}:
            first = field not in fc.END
            key = field.removeprefix('first_')
            meaning = ('First' if first else 'Last')+' observed decision. '+sql_tools.DEFINITIONS[key]
            null = 'ambiguous order, empty base or unavailable source value' if key.startswith('on_') else 'ambiguous order or unavailable source value'
        if field in ('hits','at_bats','strikeouts','walks'):
            meaning += ' One if credited to the observed ending, zero otherwise among completed PAs.'
            null = 'no unambiguous completed ending'
        if field == 'events':
            null = 'ambiguous order or no recorded event on last decision'
    elif table in ('appearances','player_seasons','team_seasons') and field in ('hits','walks','at_bats','strikeouts','completed_pa'):
        meaning += ' Sum within role for last observed participants. Zero includes no completed endings.'
    elif table == 'appearances' and field == 'observed_order':
        null = 'batter or team pitching order unresolved'
    elif table == 'games' and field in ('last_home_score','last_away_score'):
        null = 'unreliable sequencing or missing post-score'
    elif table in ('logs','fielding'):
        if field in ('game_pk','player_id'):
            null = 'no unambiguous bridge'
        elif field in ('lineup_order','lineup_slot'):
            null = 'outside batting order'
        elif field in ('pitcher_order','earned_runs','strikeouts','outs','batters_faced'):
            null = 'non-pitcher'
        elif field in ('passed_balls','wild_pitches','stolen_bases_allowed','caught_stealing'):
            null = 'non-catcher or missing credit'
        if field in ('game_type','game_date'):
            meaning = fc.FIELDING_NOTES[field]
    if table in fc.DERIVED and field=='game_type':
        meaning += ' S denotes spring games.'
    if field=='is_home':
        aggregation = 'one flag per gid and team'
    return meaning,unit,aggregation,null,source


def describe(table, field):
    from .mart_schema import FIELDS
    if field not in (fc.PITCHES if table=='pitches' else fc.RELATIONS[table]):
        raise KeyError((table,field))
    label = LABEL.get(field,field.replace('_',' ').capitalize())
    if table in FIELDS:
        _, meaning, unit, aggregation = FIELDS[table][field]
        null, source = NULL, SOURCES[table]
        if field=='home_runs' and table=='game_summaries':
            label = 'Home club runs'
        if field in ('era','whip','k_per_9','bb_per_9','hr_per_9','ops','avg','slg','obp','outs_share','starts_share'):
            null = 'zero denominator or missing component'
    else:
        meaning,unit,aggregation,null,source = _details(table,field)
    if not all(isinstance(s,str) and s.strip() for s in (meaning,unit,aggregation,null,source)):
        raise ValueError(f'incomplete dictionary entry for {table}.{field}')
    return dict(name=label,meaning=meaning,unit=unit,
                aggregation=aggregation,null=null,source=source)


SQL_TYPES = {'int16':'SMALLINT','int32':'INTEGER','int64':'BIGINT','string':'VARCHAR',
             'date32[day]':'DATE','bool':'BOOLEAN','double':'DOUBLE'}


def _physical(root):
    """Read the projected columns from every validated annual schema.

    Coverage comes from the two detailed parent populations. No row, name,
    literal archive location, or free-form file metadata enters a contract.
    """
    from .mart_schema import FIELDS
    import pyarrow.compute as pc

    directory = os.open(root,os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        index = foundation_reader.catalog(directory)
    finally:
        os.close(directory)
    if 'mart' not in index or not index['partitions']:
        raise ValueError('expected a sealed mart edition')
    tables = {'pitches':fc.PITCHES, **fc.RELATIONS}
    if set(tables) != SOURCES.keys() or set(tables) != {'pitches',*fc.GRAINS}:
        raise ValueError('unreviewed or obsolete table')
    if set(tables) != (JOINS.keys() | FIELDS.keys()):
        raise ValueError('missing or obsolete join contract')
    for name,fields in FIELDS.items():
        if list(fields) != tables[name]:
            raise ValueError(f'inconsistent catalog columns for {name}')
    result = {}
    for year in sorted(map(int,index['partitions'])):
        with archive.relation_file(root,year,'pitches') as (part,_):
            observed = foundation_reader.coverage(part,year)['observed']
            pitch = (min(d['first'] for d in observed.values()),max(d['last'] for d in observed.values()),sorted(observed))
        with archive.relation_file(root,year,'logs') as (part,_):
            meta = part.schema_arrow.metadata
            dates = [date.fromisoformat(meta[key].decode()) for key in (b'first',b'last')]
            codes = pc.unique(part.read(columns=['game_type'],use_threads=False)['game_type']).to_pylist()
            if any(d.year != year for d in dates) or dates[0]>dates[1] or not set(codes)<={'R','F','D','L','W'}:
                raise ValueError('unreviewed Daily Logs coverage')
            logs = (str(dates[0]),str(dates[1]),sorted(codes))
        for table,fields in tables.items():
            if table=='savant_defense' and str(year) not in index['defense'].get(table,{}):
                continue
            with archive.relation_file(root,year,table) as (part,_):
                schema = part.schema_arrow
                columns = {k:SQL_TYPES[str(schema.field(k).type)] for k in fields}
                if table in FIELDS and columns != {k:v[0] for k,v in FIELDS[table].items()}:
                    raise ValueError(f'unexpected SQL type for {table}')
            if table=='player_identities':
                population = (min(pitch[0],logs[0]),max(pitch[1],logs[1]),sorted(set(pitch[2]+logs[2])))
            elif table=='savant_defense':
                population = (str(year),str(year),['R'])
            else:
                population = pitch if table=='pitches' or table in fc.DERIVED else logs
            existing,coverage = result.setdefault(table,(columns,{}))
            if existing != columns:
                raise ValueError(f'schema changed between seasons in {table}')
            coverage[str(year)] = list(population)
    return result


def _contracts(physical):
    from .mart_schema import JOINS as curated_joins
    grains = {'pitches':PITCH_GRAIN,**fc.GRAINS}
    joins = JOINS | curated_joins
    for table,(columns,coverage) in physical.items():
        grain = grains[table]
        years = sorted(map(int,coverage))
        codes = ', '.join(sorted(set().union(*(p[2] for p in coverage.values()))))
        population = (f'{min(p[0] for p in coverage.values())} through {max(p[1] for p in coverage.values())}, '
                      f'competitions {codes}. Parent coverage only, no completeness claim.')
        locator = f'dataset:logical/{table}'
        text = f'{grain} {joins[table]} Source — {SOURCES[table]}. {population}'
        yield rec(f'schema:{table}', 'schema', table, text, [table.replace('_',' ')],
                  'contract',locator,VERSION,years,table=table,grain=grain,source_relation=SOURCES[table],
                  joins=joins[table],population=population,coverage=coverage,columns=list(columns))
        for field,dtype in columns.items():
            attrs = describe(table,field)
            key = f'{table}.{field}'
            text = (f"{key} ({dtype}, {attrs['unit']}). {attrs['meaning']} "
                    f"Aggregation — {attrs['aggregation']}. NULL — {attrs['null']}. "
                    f"Source — {attrs['source']}.")
            aliases = [field,attrs['name']]
            if table=='pitches' and field in sql_tools.FIELDS:
                aliases.extend(sql_tools.FIELDS[field][1])
            yield rec(f'schema:{table}:{field}', 'schema', key, text,
                      list(dict.fromkeys(aliases)), 'contract',locator+'#'+field,VERSION,years,
                      table=table,field=field,type=dtype,population=population,grain=grain,
                      **{('source_relation' if k=='source' else k):v for k,v in attrs.items()})


def records(root):
    rows = {}
    for row in _contracts(_physical(root)):
        row.update(language='en', reviewed=REVIEW)
        rows[row['id']] = row
    count = sum('field' not in row['attributes'] for row in rows.values())
    return rows, dict(version=VERSION,tables=count,columns=len(rows)-count,sha256=kb.checksum(rows))


def verify(root, path):
    """Reject missing, extra, stale or mis-typed definitions before a switch."""
    expected,summary = records(root)
    with closing(kb.connect(path)) as c:
        c.execute('BEGIN')
        fingerprint,manifest = c.execute('select fingerprint,manifest from build').fetchone()
        info = json.loads(manifest)
        if (info.get('dictionary') != summary or fingerprint != info['fingerprint']
                or info.get('edition_seal') != (root/'READY').read_text()):
            raise ValueError('schema index belongs to a different edition or dictionary revision')
        entries = c.execute("""select body,ref,id,collection,source from active join records using(ref)
                               where id >= 'schema:' and id < 'schema;'""")
        for entry in entries:
            row = kb.unpack(entry)
            row.pop('ref')
            if entry['collection']!='schema' or entry['source']!='contract' or expected.pop(entry['id'],None)!=row:
                raise ValueError('unknown or stale dictionary record')
        if expected:
            raise ValueError('incomplete dictionary')
    return summary


def markdown(root):
    """Portable aggregate documentation. Never export private record examples."""
    from . import retrosheet
    rows,meta = records(root)
    yield '# Analytical data dictionary\n'
    yield '**'+retrosheet.CREDIT+'**\n'
    yield ('Identity linkage uses the [Chadwick Baseball Bureau Persons Register]'
           '(https://github.com/chadwickbureau/register) under [ODC-By 1.0]'
           '(https://opendatacommons.org/licenses/by/1-0/).\n')
    yield (f"Generated from reviewed metadata and validated Parquet schemas. "
           f"Revision `{meta['version']}` covers {meta['tables']} tables and {meta['columns']} columns.\n")
    yield ('The Aggregation column describes how to combine observations when a summary is useful. '
           'Under the [research processing policy](DETAILED_DATA_PROCESSING_POLICY.md), '
           'authorized observations can also be inspected individually. '
           'Check join cardinality before summing repeated credits.\n')
    yield ('The period and competition codes apply to all fields of the table. '
           'R covers regular games, S spring, F wild card, D division series, L league championship and W World Series. '
           'Check per-season tracking coverage and measured sample counts before aggregation.\n')
    yield ('The default NULL meaning is unrecorded or inapplicable. '
           'Keep measured zeros. Pool additive components within a common role and competition before computing rates. '
           'Column types use DuckDB SQL spelling.\n')
    yield '| Relation | Columns | Source |'
    yield '|---|---:|---|'
    for row in rows.values():
        a = row['attributes']
        if 'field' not in a:
            table = a['table']
            yield f"| [`{table}`](#{table}) | {len(a['columns'])} | {a['source_relation']} |"
    for r in rows.values():
        a = r['attributes']
        if 'field' not in a:
            yield f"\n## `{a['table']}`\n"
            yield a['grain']+'\n'
            yield a['joins']+'\n'
            yield f"Source — {a['source_relation']}. {a['population']}\n"
            yield '| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |'
            yield '|---|---|---|---|---|---|---|'
        else:
            null = a['null'] if a['null']!=NULL else 'default'
            cells = [f"`{a['field']}`",a['type'],a['name'],a['meaning'],a['unit'],a['aggregation'],null]
            yield '| '+' | '.join(cell.replace('|',r'\|') for cell in cells)+' |'


if __name__=='__main__':
    cli = argparse.ArgumentParser(description='Generate Markdown from a sealed analytical edition')
    cli.add_argument('edition',type=Path)
    print('\n'.join(markdown(cli.parse_args().edition.resolve())))
