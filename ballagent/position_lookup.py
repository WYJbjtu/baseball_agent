"""Curated batch queries over the existing linked edition, no new data store."""
from . import foundation_reader, sql_tools
from .assessment import defective_refs
from .observed_keys import player_keys
from .sql_lineage import id_columns
from .sql_tools import ToolError
from .providers import common


def query(action, work):
    """Compile to the normal workbench so restrictions, caching, execution
    receipts, credits, names, assessment and dependency checks all apply.
    """
    from .lab import bind_inputs
    source = action.query or 'fielding'
    if (source not in ('fielding','logs') or action.source not in (None,'auto','parquet')
            or action.columns or action.where or action.offset or action.summarize
            or action.sql or action.code or action.zone or action.queries or action.pages
            or action.also_sql or len(action.input_artifacts)>1):
        raise ToolError('lookup_positions takes years, player_ids or one tN and optional query=fielding or logs')
    sql_tools.years_ok(action.years)
    if source not in foundation_reader.allowed(work.run) or common():
        raise ToolError('position lookup outside source or MLBAM processing permission')
    index = foundation_reader.inventory(work,action.years)
    if any(source not in index.get(y,{}).get('relations',{}) for y in action.years):
        raise ToolError(f'{source} unavailable for some selected years. Inspect coverage or use observed pre-pitch IDs.')
    ids = sorted(set(action.player_ids))
    if action.input_artifacts:
        ref, = action.input_artifacts
        if not ref.startswith('t') or ref in defective_refs(work.run):
            raise ToolError('use a valid current tN key source')
        table = bind_inputs(work.run,[ref])[ref]
        columns = table['columns']
        keys = id_columns(table).intersection(columns) if 'dimensions' in table['version'] else set()
        keys.update(player_keys(table))
        if table.get('local_only') or len(keys)!=1 or not keys.issubset(columns):
            raise ToolError('need one unambiguous authorized MLBAM key column')
        key, = keys
        if not sql_tools.ID.fullmatch(key):
            raise ToolError('use an identifier for the selected cohort key')
        i = columns.index(key)
        members = {row[i] for row in table['rows'] if type(row[i]) is int and row[i]>0}
        if ids:
            if set(ids)-members:
                raise ToolError('requested IDs outside supplied cohort')
        elif not 1<=len(members)<=32:
            raise ToolError('choose 1–32 observed IDs from this cohort')
        # IN protects the native workload from duplicate input membership.
        select = f'SELECT "{key}" FROM {ref}'
        if ids:
            select += f' WHERE "{key}" IN ({",".join(map(str,ids))})'
    elif ids:
        # Literal IDs use the normal verified directory/user-ID checks.
        select = ','.join(map(str,ids))
    else:
        raise ToolError('provide player_ids or input_artifacts with a measured tN cohort')
    fields = 'player_id, retro_id, EXTRACT(YEAR FROM game_date) AS season, game_type, team'
    if source=='logs':
        sql = f"""SELECT {fields}, COUNT(DISTINCT gid) AS dh_games,
            COUNT_IF(lineup_order=1) AS original_lineup_dh_games
            FROM logs WHERE is_dh AND player_id IN ({select})
            GROUP BY 1,2,3,4,5 ORDER BY 1,3,4,5"""
    else:
        partition = 'player_id, retro_id, EXTRACT(YEAR FROM game_date), game_type, team'
        sql = f"""SELECT {fields}, position, COUNT(DISTINCT gid) AS games,
            COUNT_IF(started) AS team_starts,
            COUNT_IF(started!=reported_start) AS start_disagreements,
            SUM(fielding_outs) AS defensive_outs,
            SUM(fielding_outs)*1.0 / NULLIF(SUM(SUM(fielding_outs)) OVER (PARTITION BY {partition}),0) AS share_of_defensive_outs
            FROM fielding WHERE player_id IN ({select})
            GROUP BY 1,2,3,4,5,6 ORDER BY 1,3,4,5,10 DESC,6"""
    return action.model_copy(update=dict(tool='execute_sql',source='parquet',sql=sql))
