"""Request-local SQL over contracted logical relations. Never execute the input string.

Validate the dialect AST including every nested scope, render it afresh, bind the
logical names to trusted inputs, then execute under the engine's independent guards.
"""
from datetime import date, datetime
from decimal import Decimal
import json
import math
from pathlib import Path
import re

from . import archive, foundation_reader, pg
from .foundation_catalog import FIELDERS, NOTES, PITCHES, RELATIONS
from .runtime import Stop
from .sql_lineage import MEASURES, display_bindings, grouping_keys, variants

FIELDS = json.loads((Path(__file__).with_name('knowledge_assets')/'fields.json').read_bytes())
# Optional analytical dimensions. Only the intersection with the verified
# relation/partition is ever advertised or bound. game_pk is not a club key.
CLUB_FIELDS = {
    'home_team':'home club code', 'away_team':'visiting club code',
    'inning_topbot':'half inning: Top = home defense, Bot = away defense',
    'pitching_team':'fielding club code', 'batting_team':'hitting club code',
    'at_bat_number':'plate appearance sequence in game', 'pitch_number':'pitch sequence in PA',
    'is_starter':'source starter indicator; check categories before use',
}
LEGACY = tuple(dict.fromkeys([*FIELDS,*CLUB_FIELDS]))
COLUMNS = tuple(dict.fromkeys([*LEGACY,*PITCHES]))
DEFINITIONS = {k:v[0] for k,v in FIELDS.items()} | CLUB_FIELDS | NOTES
BASES = {'pitches','players',*RELATIONS}
LOG_SCORE = ('In logs, final scores repeat per participant. Remove runs, against from GROUP BY. '
             'Use MAX(runs) AS team_runs, MAX(against) AS opponent_runs within each gid, team. '
             'For starters keep lineup_slot, player_id in the group with lineup_order=1. '
             'Count the score only once per game and side for totals.')
# Additional direct grouping vocabulary is NOT permission to declassify a private extract.
GROUP_FIELDS = set('''type pitch_name pitch_number game_year bb_type launch_speed_angle hit_location
    previous_pitch_type previous_description automatic sequence_ok outs_when_up bat_score_diff home_score_diff
    if_fielding_alignment of_fielding_alignment n_thruorder_pitcher n_priorpa_thisgame_player_at_bat
    team opponent role season entry_inning exit_inning observed_order completed first_outs_when_up
    pitcher_count batter_count game_number park_code gid retro_id retro_team retro_opponent is_home lineup_slot
    lineup_order is_pinch_hitter is_pinch_runner is_dh pitcher_order position position_number position_order started reported_start
    board metric through_date qualifier unit opportunity_unit
    bats throws primary_position is_pitcher reported_dh used_dh'''.split()) | set(FIELDERS)
PLAYER_IDS = {'player_id','pitcher','batter','previous_pitcher','first_pitcher','first_batter',
              *FIELDERS,*(f'{prefix}on_{k}b' for prefix in ('','first_') for k in (1,2,3))}
FILTER_FIELDS = {'game_type','pitch_type','stand','p_throws','pitching_team','batting_team','balls','strikes','inning','game_date','description'}
DIMENSIONS = {'pitch_type','game_type','pitcher','batter','player_name','player_id','game_pk','game_date','inning','p_throws','stand','zone','balls','strikes','events','description'} | (set(CLUB_FIELDS)-{'at_bat_number','pitch_number'})
ID = re.compile(r'[a-zA-Z_][a-zA-Z_0-9]{0,62}\Z', re.ASCII)
MAX_ROWS = 2048
SAFE_NODES = set('''Select From Where With CTE Table TableAlias Subquery Join Group Having Order Ordered Limit Offset
 Identifier Literal Star Alias Column Distinct Filter And Or Not Between In Exists Is Null Boolean Paren
 EQ NEQ LT LTE GT GTE Add Sub Mul Div Neg Mod Case If Coalesce Nullif Cast DataType DataTypeParam
 Window WindowSpec Count Avg Sum Min Max Round Abs Floor Ceil Sqrt Stddev StddevPop Variance VariancePop
 Corr RowNumber Rank DenseRank Lag Lead FirstValue LastValue Lower Upper Like ILike Extract Var
 Union TimestampTrunc DateTrunc TimeToStr StddevSamp Year Month Day'''.split())
DUCK_ANALYSIS = {'GroupingSets','Rollup','Grouping','GroupingId','Tuple',
                 'CountIf','Median','PercentileCont','PercentileDisc'}


class ToolError(ValueError):
    """Bounded feedback to Analytics, not a global replan."""


class ResultBoundary(ToolError):
    """Only static diagnostics cross the process boundary, never partial cells."""
    remedies = {
        'columns': 'use unique aliases for at most 40 outputs; project needed keys and measurements',
        'scalar': 'expected bounded scalar cells; cast or reduce the incompatible expression',
        'size': 'result too large; aggregate or request an explicit subset with stable ordering',
        'python': 'return a smaller structured result with distinct names and finite JSON values',
        'figure': 'reduce the figure dimensions or omit the figure and return the measured values',
    }

    def __init__(self, kind):
        self.kind=kind
        super().__init__('Execution completed, result not registered: '+self.remedies[kind])


def derived_names(scope, known):
    """Track explicit derived outputs through stars. Never read a physical row."""
    from sqlglot import exp
    if scope.outer_columns:
        yield from scope.outer_columns
        return
    for field in scope.expression.selects:
        if field.is_star and isinstance(field,(exp.Column,exp.Star)):
            qualifier=field.table if isinstance(field,exp.Column) else ''
            for alias,(_,source) in scope.selected_sources.items():
                if not qualifier or qualifier.lower()==alias.lower():
                    yield from known.get(id(source),())
        elif field.output_name:
            yield field.output_name


def compile_query(sql, source, relations):
    import sqlglot
    if sqlglot.__version__!='30.18.0':raise ToolError('install the pinned analytics extra (SQL parser version mismatch)')
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    dialect='postgres' if source=='postgres' else 'duckdb'
    if len(sql)>12000 or any(c in sql for c in ('\\','\x00','$','--','/*','*/','`')):
        raise ToolError('unsupported SQL syntax; use a single analytical SELECT')
    try:
        statements=sqlglot.parse(sql,read=dialect)
        if len(statements)!=1 or not isinstance(tree:=statements[0],(exp.Select,exp.Union)):
            raise ToolError('one SELECT or WITH SELECT required')
        nodes=list(tree.walk())
        if len(nodes)>700 or sum(isinstance(n,exp.Table) for n in nodes)>12:
            raise ToolError('query complexity limit: split into reusable grouped results; query tN or join distinct selected keys to the native relation')
        permitted=SAFE_NODES | DUCK_ANALYSIS if dialect=='duckdb' else SAFE_NODES
        for n in nodes:
            if type(n).__name__ not in permitted:
                if isinstance(n,exp.WithinGroup):
                    raise ToolError('Use quantile_cont(column, 0.5) on parquet or compute percentiles over grouped inputs in Python.')
                raise ToolError('unsupported SQL operation: '+type(n).__name__)
            if (isinstance(n,exp.Tuple) and not isinstance(n.parent,exp.GroupingSets)
                    and not (isinstance(n.parent,exp.Distinct) and isinstance(n.parent.parent,exp.Count))):
                raise ToolError('tuples only within GROUPING SETS or COUNT(DISTINCT (key1,key2)); compare scalar keys explicitly')
            if isinstance(n,(exp.GroupingSets,exp.Rollup)):
                parent=n.parent
                if (not isinstance(parent,exp.Group) or len(parent.args.get('grouping_sets',[]))+len(parent.args.get('rollup',[]))!=1
                        or not 1<=len(n.expressions)<=8):
                    raise ToolError('Use a single GROUPING SETS or ROLLUP of at most eight entries; combine other totals separately.')
            if isinstance(n,(exp.PercentileCont,exp.PercentileDisc)):
                q=n.expression
                if not (isinstance(q,exp.Literal) and not q.is_string and re.fullmatch(r'\d{1,16}(?:\.\d{1,16})?',q.this)
                        and 0<=Decimal(q.this)<=1):
                    raise ToolError('Use quantile_cont(column, fraction) or quantile_disc(column, fraction) with a literal between 0 and 1.')
            if isinstance(n,exp.Identifier) and not ID.fullmatch(n.name):raise ToolError('invalid identifier')
            if isinstance(n,exp.Table) and (not isinstance(n.this,exp.Identifier) or n.db or n.catalog):raise ToolError('use only unqualified catalog relations')
            if isinstance(n,exp.Column) and (n.db or n.catalog):raise ToolError('unauthorized qualifier')
            if isinstance(n,exp.With) and n.args.get('recursive'):raise ToolError('recursive CTE unavailable')
            if isinstance(n,exp.Var) and n.name.upper() not in ('YEAR','MONTH','DAY','WEEK','QUARTER','DOW','DOY','HOUR'):raise ToolError('unsupported date unit')
            if isinstance(n,exp.DataType) and n.this.value not in ('DATE','TIMESTAMP','INT','BIGINT','DECIMAL','DOUBLE','FLOAT','TEXT','VARCHAR','BOOLEAN'):raise ToolError('unsupported cast type')
            if isinstance(n,exp.DataTypeParam) and (not n.this.is_int or not 0<=int(n.this.this)<=38):raise ToolError('type precision limit')
            if isinstance(n,exp.Literal) and (len(n.this)>220 or not n.is_string and not re.fullmatch(r'\d{1,16}(?:\.\d{1,16})?',n.this)):raise ToolError('literal outside supported range')
            if isinstance(n,exp.Select) and any(n.args.get(k) for k in ('into','locks','options','operation_modifiers','kind','hint')):raise ToolError('unsupported SELECT modifier')
        used=set();bound=set()
        for cte in tree.find_all(exp.CTE):
            if cte.alias.lower() in relations:raise ToolError('relation '+cte.alias+' is already available; reference it directly, not as a new CTE')
            if cte.alias.lower().startswith(('pg_','sql_','__ba_')):raise ToolError('choose a distinct non-system CTE name')
        projected={}
        for scope in traverse_scope(tree):
            if dialect=='duckdb' and scope.parent:
                # Quoted identifiers still fold case. DuckDB can rename one
                # of two outputs silently, leaving later weights divided by
                # their own numerator. Require a distinct alias at the source.
                names=derived_names(scope,projected)
                seen={}
                for name in names:
                    previous=seen.get(name.lower())
                    if previous is not None:
                        raise ToolError(f'DuckDB treats {previous} and {name} as the same column. '
                                        'Give row values and totals distinct aliases and update later references.')
                    seen[name.lower()]=name
                projected[id(scope)]=tuple(seen.values())
            for _,(node,obj) in scope.selected_sources.items():
                if isinstance(node,exp.Table):bound.add(id(node))
                if isinstance(obj,exp.Table):
                    if obj.name not in relations:raise ToolError(f'unknown relation {obj.name}; use one of '+', '.join(sorted(relations))[:150])
                    used.add(obj.name)
        if any(id(n) not in bound for n in tree.find_all(exp.Table)):raise ToolError('unbound relation reference')
        if not used:raise ToolError('query must read a registered relation')
        # Quoting all identifiers also prevents a name changing into a server keyword.
        return tree.sql(dialect=dialect,identify=True,comments=False,unsupported_level=sqlglot.ErrorLevel.RAISE),used,tree
    except ToolError:raise
    except (sqlglot.errors.SqlglotError, AttributeError, ValueError, RecursionError) as exc:
        raise ToolError('invalid SQL: '+type(exc).__name__) from None


def years_ok(years):
    if not years or len(set(years))!=len(years) or not all(type(y) is int and 1876<=y<=2100 for y in years):raise ToolError('choose distinct catalog years')


def schema(source,years,work):
    if source=='postgres':
        meta=pg.metadata(work.run)
        if meta['state']!='reader verified':raise ToolError('unavailable source: '+meta['state'])
        cols=meta['tables']['public.statcast_pitches']
        # Project-authored common view, not a transfer of the local PG RAG edition.
        return {k:cols[pg_field(k)] for k in LEGACY if pg_field(k) in cols}
    if source!='parquet':raise ToolError('expected parquet or postgres')
    years_ok(years)
    if work.root is None:raise ToolError('archive not configured')
    listed=(work.run.source_catalog or {}).get('archive',{}).get('listed_partition_years')
    if listed is not None and set(years)-set(listed):raise ToolError('year not listed in Parquet; inspect available years in list_datasets')
    schemas=[]
    try:
        for y in years:
            with archive.season_file(work.root,y) as (p,_):
                names=COLUMNS if foundation_reader.partition(p,'pitches') else LEGACY
                schemas.append({f.name:str(f.type) for f in p.schema_arrow if f.name in names})
    except FileNotFoundError:raise ToolError('missing Parquet partition; inspect available years in list_datasets') from None
    return {k:v for k,v in schemas[0].items() if all(s.get(k)==v for s in schemas)}


def pg_field(k):return {'pitcher':'pitcher_id','batter':'batter_id'}.get(k,k)


def result_table(cur, *, spatial_meta=None):
    cols=[d[0] for d in cur.description]
    if not 0<len(cols)<=40 or len(set(cols))!=len(cols):raise ResultBoundary('columns')
    def scalar(v):
        if isinstance(v,(date,datetime)):return v.isoformat()
        if isinstance(v,Decimal):v=float(v)
        if isinstance(v,float) and not math.isfinite(v):return None
        if v is None or type(v) in (bool,int,float) or isinstance(v,str) and len(v)<=300:return v
        raise ResultBoundary('scalar')
    if spatial_meta:
        from . import spatial
        keys=spatial_meta['groups']
        if cols!=keys+['n','located','density']:raise ToolError('invalid spatial projection')
        cols=keys+spatial.COLUMNS
        rows=[list(map(scalar,row[:-3]))+spatial.counts(*row[-3:]) for row in cur.fetchmany(MAX_ROWS+1)]
    else:
        rows=[list(map(scalar,row)) for row in cur.fetchmany(MAX_ROWS+1)]
    if len(rows)>MAX_ROWS or len(json.dumps(rows))>512000:raise ResultBoundary('size')
    return {'columns':cols,'rows':rows}


def release_blocker(tree, inputs, *, pitch_columns=()):
    """Return only static feedback, never private methods, aliases or cells."""
    if any(t.get('local_only') for t in inputs.values()):
        if aggregate_release(tree, inputs):return None
        if len(inputs)==1 and next(iter(inputs.values())).get('version',{}).get('aggregate_input'):
            return ('Restricted extract: use a single artifacts SELECT without filters, joins, windows or '
                    'transforms. Group unchanged dimensions, COUNT rows, pair every AVG(x) with COUNT(x).')
        return ('Private input is not an attested projection. Recompute a grouped result in one authorized '
                'native query; no general SQL or Python transformation can release this input.')
    from .sql_release import native_blocker
    return native_blocker(tree, inputs, pitch_columns)


def private_result(tree, inputs):
    return bool(release_blocker(tree, inputs))


def where_terms(tree):
    """Only top-level conjuncts are guarantees for all rows of this SELECT."""
    from sqlglot import exp
    where=tree.args.get('where')
    if not where:return []
    return list(where.this.flatten()) if isinstance(where.this,exp.And) else [where.this]


def method_notes(tree):
    """Surface material population risks from the actual expression, not inferred question type."""
    from sqlglot import exp
    fields={n.name.lower() for n in tree.find_all(exp.Column)}
    notes=[]
    if 'type' in fields and any(v.is_string and v.this=='S' for v in tree.find_all(exp.Literal)):
        notes.append("type='S' includes TAKEN called strikes (and foul or bunt strikes). It cannot establish a swing. "
                     "Check OR branches and complements for called strikes. Use description to distinguish swings, misses and bunts.")
    if tree.find(exp.Limit,exp.Offset):
        notes.append('LIMIT/OFFSET in the method. A complete preview covers only returned rows, not all qualifiers. Check selection, sort and ties; report population size only from a separate pre-limit count.')
    if 'launch_speed' in fields and not any(
            isinstance(term,exp.EQ) and isinstance(term.this,exp.Column) and term.this.name.lower()=='description'
            and term.expression==exp.Literal.string('hit_into_play') for term in where_terms(tree)):
        notes.append("launch_speed includes fouls. Check for description='hit_into_play' on fair contact, including within CTEs or conditional aggregates. Hard-hit numerator and denominator need the same measured-EV population.")
    if 'estimated_ba_using_speedangle' in fields:
        notes.append('Only contacts with an estimate can be compared: restrict actual hits and expected hits to identical eligible rows; SUM(probability) is a count, AVG(probability) a rate.')
    if 'events' in fields and tree.find(exp.Count,exp.Sum):
        notes.append('For observed PA/BF count terminal outcomes, excluding NULL, truncated_pa and administrative labels (game_advisory). AB and tracked contact have different bases.')
        if any(isinstance(e.this,exp.Column) and e.this.name.lower()=='events' and not isinstance(e.parent,exp.Not)
               for e in tree.find_all(exp.In)):
            notes.append('Event lists select a subset. An enumerated list can omit terminal events such as catcher_interf. Do not call a selected-event count all PA or use it for K%, BB% or BF without verifying coverage. Keep independently valid measures.')
    if 'description' in fields and tree.find(exp.Div):
        notes.append('Check event-rate denominators against the actual expression, not aliases. Whiff% is misses per swing; misses per pitch measure swinging-strike rate. Name any event exclusions.')
    if ('rowid' in fields or 'ctid' in fields or
            {'balls','strikes'}<=fields and 'pitch_number' not in fields and
            (tree.find(exp.Lag,exp.Lead) or any(j.this.name=='pitches' for j in tree.find_all(exp.Join) if isinstance(j.this,exp.Table)))):
        notes.append('Storage order and game/inning/matchup joins cannot establish pitch adjacency. For a state split, group the current pitch by pre-pitch count directly; exact transitions need ordered PA and pitch keys.')
    if tree.find(exp.Avg) and tree.find(exp.Div):
        rates={a.alias for a in tree.find_all(exp.Alias) if a.this.find(exp.Div)}
        if any(avg.find(exp.Div) or isinstance(avg.this,exp.Column) and avg.this.name in rates for avg in tree.find_all(exp.Avg)):
            notes.append('AVG skips undefined ratios. For paired rates check positive denominators in both cells and count usable pairs, not merely shared IDs.')
    if fields & {'inning','game_pk'} and fields & {'pitcher','player_name','batter'}:
        if not fields & {'pitching_team','batting_team','inning_topbot'}:
            notes.append('Both teams share game and inning IDs. This grouping cannot assign a player to a club; check for a separate, explicit side binding.')
        if 'inning' in fields and not fields & {'is_starter','at_bat_number'}:
            notes.append('Inning 1 participants are NOT verified starters. Require a separate role or sequence record; do not pick one by name, ID or pitch count.')
    if fields & {'plate_x','plate_z'}:
        notes.append('Plate coordinates measure location, not movement, break or intended target.')
    if fields & {'pitch_number','previous_pitch_type','previous_description'}:
        notes.append('Sequence keys order recorded decisions, including automatic awards. Check sequence_ok, missing types and any substitutions before interpreting adjacent throws.')
    relations={t.name for t in tree.find_all(exp.Table)}
    if foundation_reader.MART & relations:
        notes.append('Materialized facts: pool numerators and denominators before computing rates. Keep game_type and team. Collapse positions before joining player totals. Games can overlap across clubs.')
    if 'fielding' in relations:
        notes.append('Defense by position: games overlap. Use COUNT(DISTINCT gid), team-listed started and fielding_outs / 3 for innings. Zero outs can be participation. Check missing catcher counts. Usage alone cannot grade defense.')
    if 'savant_defense' in relations:
        notes.append('Check through_date, qualifier, metric, board, position and unit. Never sum overall and split records, components and totals or repeated workloads. NULL is unmeasured.')
    if 'logs' in relations:
        text_id=any(isinstance(c.this,exp.Column) and c.this.name.lower()=='player_id'
                    and c.to.this.value in ('TEXT','VARCHAR') for c in tree.find_all(exp.Cast))
        merged_id=any({'player_id','retro_id'}<={c.name.lower() for c in node.find_all(exp.Column)}
                      for node in tree.find_all(exp.Coalesce,exp.Case) if not node.find(exp.AggFunc))
        if text_id or merged_id:
            notes.append('A text or mixed player key cannot verify MLBAM labels. For per-player groups, '
                         'return and GROUP BY player_id, retro_id separately. For a native ranking use direct '
                         'aggregates such as COUNT_IF(condition) and COUNT(*) from logs, optionally followed '
                         'by SELECT *, DENSE_RANK() OVER (ORDER BY metric DESC) AS pos from that grouped CTE.')
        notes.append('Retrosheet participant credits: check unmatched game and player IDs; non-pitchers have NULL pitcher_order. Reduce to one side per gid before summing team runs. Do not repeat outing totals per pitch.')
    if tree.find(exp.Having) and any(isinstance(n.this,exp.Star) for h in tree.find_all(exp.Having) for n in h.find_all(exp.Count)):
        notes.append('COUNT(*) thresholds use rows at the current grain. Check actual opportunities: decisions, completed PA/BF, outings and team-season stints differ. For nullable measures test matched measured n.')
    if relations & {'player_seasons','team_seasons','appearances'}:
        notes.append('Keep roles separate. Each decision contributes to both a pitcher and batter. Ending IDs need not receive official credit.')
    if 'observed_order' in fields:
        notes.append('First observed pitching entry is a proxy; verify pitcher_order against compatible logs for a credited role.')
    if 'zone' in fields:
        notes.append('Zone codes measure location. Outside-zone bins do not isolate the edges or corners. Check nulls and denominators separately.')
    return notes


def ratio_columns(tree):
    """Unambiguous arithmetic on primitive aggregates (positions, not guessed aliases).

    A returned conditional count divided by count(*) is a *row share*, not
    necessarily a valid baseball rate. Never infer a denominator across joins,
    scopes, missing measurements, multiple competing counts or an existing rate.
    """
    from sqlglot import exp
    if (not isinstance(tree,exp.Select) or len(list(tree.find_all(exp.Table)))!=1 or tree.find(exp.Div,exp.Window,exp.Filter)
            or len(list(tree.find_all(exp.Select)))!=1 or any(x.is_star for x in tree.expressions)):return []
    cols=[x.unalias() for x in tree.expressions]
    counts=[(i,v.this) for i,v in enumerate(cols) if isinstance(v,exp.Count)]
    if len(counts)!=1:return []
    n,denom=counts[0]
    measured=set()
    for term in where_terms(tree):
        # The pinned DuckDB and PostgreSQL parsers encode IS NOT NULL differently.
        test=term.this if isinstance(term,exp.Not) else term
        if (isinstance(test,exp.Is) and bool(test.args.get('negate'))!=isinstance(term,exp.Not)
                and isinstance(test.expression,exp.Null) and isinstance(test.this,exp.Column)):
            measured.add(test.this.name)
    all_rows=isinstance(denom,exp.Star) or isinstance(denom,exp.Column) and denom.name in measured
    pairs=[];flags=[]
    for i,v in enumerate(cols):
        if not isinstance(v,exp.Sum):continue
        x=v.this
        if isinstance(x,exp.Column) and (x==denom or all_rows and x.name in measured):
            pairs.append((i,n))
        if (all_rows and isinstance(x,exp.Case) and x.args.get('default')==exp.Literal.number(0)
                and all(a.args['true']==exp.Literal.number(1) for a in x.args['ifs'])):flags.append((i,n))
    # Several conditional tallies can themselves be alternate denominators.
    # Don't manufacture a rate for each against the grand total (e.g. hits
    # and eligible contacts divided by every pitch). Explicit ratios survive.
    return sorted(pairs+(flags if len(flags)==1 else []))


def aggregate_input(tree, inputs):
    """Only direct projections of native fields can become aggregate inputs.

    No derived values (not even renamed fields), external tables, limiting,
    windows, arbitrary joins or Python. Keep enough scope to assess the result
    without exporting the private query, a row or an alias from that query.
    """
    from sqlglot import exp
    if (inputs or not isinstance(tree,exp.Select) or len(list(tree.find_all(exp.Table)))!=1
            or tree.find(exp.Table).name!='pitches' or any(a.columns for a in tree.find_all(exp.TableAlias))
            or any(k not in ('expressions','from_','where','distinct','order') and v for k,v in tree.args.items())
            or tree.find(exp.Subquery,exp.Window,exp.AggFunc) or tree.args.get('distinct') and tree.args['distinct'].args.get('on')):
        return {}
    if not all(isinstance(e,exp.Column) and e.name in LEGACY for e in tree.expressions):return {}
    fields=[e.name for e in tree.expressions]
    if not all(isinstance(t,exp.EQ) and isinstance(t.this,exp.Column) and isinstance(t.expression,exp.Literal)
               and t.this.name in FILTER_FIELDS | {'pitcher','batter'}
               and (t.expression.is_int or t.expression.is_string) and (t.this.name not in ('pitcher','batter') or t.expression.is_int)
               for t in where_terms(tree)):return {}
    return {'aggregate_input':fields,'input_grain':'distinct keys' if tree.args.get('distinct') else 'pitch'}


def aggregate_release(tree, inputs):
    """One checked aggregate over an attested native extract, never general SQL declassification."""
    from sqlglot import exp
    if (len(inputs)!=1 or not isinstance(tree,exp.Select) or len(list(tree.find_all(exp.Table)))!=1
            or tree.find(exp.Table).name not in inputs or any(a.columns for a in tree.find_all(exp.TableAlias))
            or any(k not in ('expressions','from_','group','order') and v for k,v in tree.args.items())
            or tree.find(exp.Subquery,exp.Window)):return False
    tab=next(iter(inputs.values()));v=tab.get('version',{})
    if (tab.get('source') not in ('parquet','postgres') or tab.get('inputs') or not v.get('aggregate_input')
            or v['aggregate_input']!=tab['columns'] or v.get('input_grain') not in ('pitch','distinct keys')):return False
    # The engine may disambiguate duplicate aliases. They must never change
    # which non-null count controls release of a measured mean.
    names=[field.alias_or_name.casefold() for field in tree.expressions]
    if len(set(names))!=len(names):return False
    if order:=tree.args.get('order'):
        for item in order.expressions:
            term=item.this
            if term.is_int and 0<int(term.this)<=len(names):continue
            if not isinstance(term,exp.Column) or term.name.casefold() not in names:return False
    group=tree.args.get('group')
    if group and any(k!='expressions' and x for k,x in group.args.items()):return False
    keys=set()
    for e in group.expressions if group else []:
        if e.is_int and 0<int(e.this)<=len(tree.expressions):e=tree.expressions[int(e.this)-1]
        if not isinstance(e,exp.Column) or e.name not in DIMENSIONS or e.name not in tab['columns']:return False
        keys.add(e.name)
    means=set();counts=set()
    for field in tree.expressions:
        if isinstance(field,exp.Column) and field.name in keys:continue
        value=field.unalias()
        if isinstance(value,exp.Count) and isinstance(value.this,(exp.Star,exp.Column)) and not value.expressions:
            counts.add(value.this.name)
        elif (isinstance(value,exp.Avg) and isinstance(value.this,exp.Column) and value.this.name in MEASURES
              and v['input_grain']=='pitch' and field.alias):means.add(value.this.name)
        else:return False
        if field.alias in tab['columns']:return False
    return bool(counts) and means<=counts


def plain_aggregate(tree):
    """Shape of a mechanical scalar read, not an assertion about user intent."""
    from sqlglot import exp
    if not isinstance(tree,exp.Select) or any(k not in ('expressions','from_','where') and v for k,v in tree.args.items()):return False
    if (len(list(tree.find_all(exp.Table)))!=1 or tree.find(exp.Table).name!='pitches'
            or len(list(tree.find_all(exp.Select)))!=1 or not tree.args.get('where')):return False
    means=set();counts=set()
    for expr in tree.expressions:
        agg=expr.this if isinstance(expr,exp.Alias) else expr
        if not isinstance(agg,(exp.Count,exp.Avg,exp.Min,exp.Max)):return False
        arg=agg.this
        if isinstance(agg,exp.Count) and isinstance(arg,exp.Star):continue
        if not isinstance(arg,exp.Column) or arg.name not in ('release_speed','release_spin_rate'):return False
        if isinstance(agg,exp.Count):counts.add(arg.name)
        if isinstance(agg,exp.Avg):means.add(arg.name)
    # COUNT(*) is not a measured sample size when speed or spin is missing.
    if not means<=counts:return False
    terms=where_terms(tree)
    return (all(isinstance(t,exp.EQ) and isinstance(t.this,exp.Column) and isinstance(t.expression,exp.Literal)
                and t.this.name in ('game_type','pitch_type','pitcher','batter','stand','p_throws') for t in terms)
            and any(t.this.name=='game_type' for t in terms))


def execute(source,sql,years,inputs,work,*,zone=None):
    from sqlglot import exp
    from . import populations
    run=work.run
    if source not in ('parquet','postgres','artifacts'):raise ToolError('unknown SQL source')
    if source!='artifacts':years_ok(years)
    allowed=set(inputs) | ({'pitches'} if source!='artifacts' else set())
    for ref,t in inputs.items():
        if not re.fullmatch(r'[rt]\d{1,3}',ref) or not all(ID.fullmatch(k) for k in t['columns']):raise ToolError('use identifier column aliases for a dependent join')
    if source=='postgres':allowed.add('players')
    if source=='parquet':allowed.update(foundation_reader.allowed(run))
    compiled,used,tree=compile_query(sql,source,allowed)
    spatial_meta=None
    if zone:
        from . import spatial
        if inputs:raise ToolError('zone requires a direct pitches query')
        aggregate,spatial_meta=spatial.prepare(tree,zone,source)
        compiled,used,tree=compile_query(aggregate,source,{'pitches'})
    if source!='artifacts':
        # A CTE cannot see a cohort from a season excluded by the outer trusted
        # view. Report this directly rather than a plausible-looking empty join.
        for eq in tree.find_all(exp.EQ):
            if not eq.expression.is_int:continue
            field=eq.this
            date_col=field.this if isinstance(field,exp.Year) else field.expression if isinstance(field,exp.Extract) and field.this.name.upper()=='YEAR' else None
            if isinstance(date_col,exp.Column) and date_col.name=='game_date' and int(eq.expression.this) not in years and not inputs:
                raise ToolError(f'Year {eq.expression.this} excluded by years={years} on pitches, including all CTEs. Include every required year or JOIN the earlier tN cohort.')
        for col in tree.find_all(exp.Column):
            if col.name in ('pitcher_id','batter_id') and col.name not in {k for t in inputs.values() for k in t['columns']} and col.name not in {a.alias for a in tree.find_all(exp.Alias)}:
                raise ToolError('Logical pitches columns on both sources are pitcher and batter (MLBAM IDs), not '+col.name)
    known_ids=set(work.prior_ids.values())|{v['mlbam'] for group in run.entity_candidates.values() for v in group}
    known_ids.update(int(s) for s in re.findall(r'(?<!\d)\d{5,9}(?!\d)',work.question))
    if run.established_subject:
        name,i=run.established_subject;known_ids.add(run.passages[i].identity(name))
    # A literal can select an actual ID on a joined, processor-eligible
    # shortlist. Not an identity inference from an alias or a membership
    # claim: the exact input and filter remain in the assessed method.
    from .assessment import defective_refs
    from .observed_keys import player_keys
    bad=defective_refs(run)
    for ref in used.intersection(inputs):
        t=inputs[ref];v=t.get('version',{})
        if ref in bad or t.get('local_only'):continue
        for field in set(v.get('identity_columns',())) | player_keys(t):
            if field not in t['columns']:continue
            pos=t['columns'].index(field)
            known_ids.update(row[pos] for row in t['rows'] if type(row[pos]) is int and row[pos]>0)
    from .continuity import selected_ids
    identities=selected_ids(run)
    known_ids.update(identities)
    def bind(select):
        scope_info=display_bindings(select)
        def add_subject(info,role,pid):
            names={v['name'] for group in run.entity_candidates.values() for v in group if v['mlbam']==pid} or {k for k,v in work.prior_ids.items() if v==pid}
            if len(names)==1:info.setdefault('subjects',[]).append({'role':role,'name':next(iter(names)),'mlbam':pid})
            elif pid in known_ids and pid>0:
                # A supplied ID can label a card, not establish a future turn's named subject.
                info.setdefault('display_ids',{})[role]=pid
        # A prepared identity requires a single-relation positive filter.
        if (not isinstance(select,exp.Select) or len(list(select.find_all(exp.Select)))!=1
                or len(list(select.find_all(exp.Table)))!=1 or select.find(exp.Table).name!='pitches'
                or select.args.get('joins') or select.args.get('with_')
                or any(alias.columns for alias in select.find_all(exp.TableAlias))):return scope_info
        for term in where_terms(select):
            if (isinstance(term,exp.EQ) and isinstance(term.this,exp.Column) and isinstance(term.expression,exp.Literal)
                    and term.this.name in FILTER_FIELDS):
                value=term.expression
                if value.is_int or value.is_string:
                    scope_info.setdefault('filters',{})[term.this.name]=int(value.this) if value.is_int else value.this
            if isinstance(term,exp.EQ) and isinstance(term.this,exp.Column) and term.this.name in ('pitcher','batter') and term.expression.is_int:
                add_subject(scope_info,term.this.name,int(term.expression.this))
        for role,info in scope_info.get('role_bindings',{}).items():
            pid=info.pop('display_ids')[role]
            add_subject(info,role,pid)
            # A conditional pitcher's sample can still be restricted to a
            # specific batter (and conversely). Keep the matchup on the card.
            for subject in scope_info.get('subjects',[]):
                if subject['role']!=role:info.setdefault('subjects',[]).append(subject)
            for other,bound in scope_info.get('display_ids',{}).items():
                if other!=role:info.setdefault('display_ids',{})[other]=bound
            info['filters']={**scope_info.get('filters',{}),**info['filters']}
        return scope_info
    scope_info={}
    if source!='artifacts':
        scope_info=variants(tree,bind) or bind(tree)
        # Retrieval cues only. An identifier match is not lineage or a grant.
        scope_info['method_fields']=sorted({c.name for c in tree.find_all(exp.Column)} & set(COLUMNS))
        if notes:=method_notes(tree):scope_info['population_checks']=notes
        if pairs:=ratio_columns(tree):scope_info['ratio_columns']=pairs
        if not spatial_meta and not inputs and len(years)==1 and plain_aggregate(tree):scope_info['plain_aggregate']=True
    for n in tree.walk():
        if isinstance(n,(exp.EQ,exp.In,exp.Like,exp.ILike)) and isinstance(n.this,exp.Column) and n.this.name.lower() in ('player_name','display_name','alternate_names') and any(isinstance(v,exp.Literal) for v in [n.expression,*n.expressions]):
            raise ToolError('resolve_entity first, then filter on the stable pitcher or batter MLBAM ID; player_name is only a label')
        if isinstance(n,(exp.EQ,exp.In)) and isinstance(n.this,exp.Column) and n.this.name.lower() in PLAYER_IDS:
            vals=[n.expression] if isinstance(n,exp.EQ) else n.expressions
            if any(isinstance(v,exp.Literal) and v.this.isdecimal() and int(v.this) not in known_ids for v in vals):
                raise ToolError('unbound MLBAM literal: resolve_entity with the exact ID in query, or JOIN the actual selected tN keys and filter that input. A directory label does not establish eligibility.')
            for ref in {identities[int(v.this)] for v in vals if isinstance(v,exp.Literal)
                        and v.this.isdecimal() and int(v.this) in identities}:
                run.event('decision_identity_binding',ref=ref)
                if run.tables[ref]['version'].get('register_identity'):
                    scope_info['register_identity']=True
    native=used & ({'pitches'} | set(RELATIONS))
    if not native<=foundation_reader.analytical_sources(run):
        raise ToolError('relation outside the requested source scope')
    if source!='artifacts' and not native:raise ToolError('use resolve_entity for directory searches')
    if native & RELATIONS.keys():
        scope_info['relations']=sorted(native)
        if native & {'logs','fielding',*foundation_reader.MART}:scope_info['retrosheet']=True
        if 'player_identities' in native:scope_info['register_identity']=True
    # Native pitch extracts stay worker-local. Only a grouped projection of
    # private inputs can be a processor-facing result. SQL still has full use
    # of intermediate records for joins, CTEs and downstream local work.
    private_input=any(t.get('local_only') for t in inputs.values())
    cols=schema(source,years,work) if source!='artifacts' else {}
    feedback=release_blocker(tree,inputs,pitch_columns=cols)
    local=bool(feedback)
    if local:
        if ('logs' in native and tree.find(exp.Group)
                and any(c.name.lower() in ('runs','against') for c in tree.find_all(exp.Column))):
            feedback+=' '+LOG_SCORE
        if source!='artifacts':scope_info.update(aggregate_input(tree,inputs))
        if not scope_info.get('aggregate_input'):scope_info['release_feedback']=feedback
    if source=='artifacts' and private_input and not local:
        tab=next(iter(inputs.values()));parent=tab['version']
        scope_info=display_bindings(tree,extract=parent)
        for k in ('subjects','display_ids','filters','input_grain','population_checks','method_fields'):
            if k in parent:scope_info[k]=parent[k]
        scope_info['aggregate_source']={'source':tab['source'],'years':tab['years'],'fields':parent['aggregate_input']}
    if not local and (groups:=grouping_keys(tree)):scope_info['groupings_sql']=groups
    required=set()
    if spatial_meta:
        if local:raise ToolError('zone requires a publishable aggregate')
        compiled,required=spatial.statement(tree,spatial_meta,source,cols)
        scope_info['spatial']=spatial_meta
    pivot_check=None
    if source=='parquet' and not (local or inputs or spatial_meta):
        from . import sql_pivot
        hint,probe=sql_pivot.inspect(tree,DIMENSIONS | GROUP_FIELDS)
        if hint:scope_info.setdefault('population_checks',[]).insert(0,hint)
        if probe is not None:
            # One statement under the original limits and source permissions.
            # A probe that would exceed them stays a review cue only.
            try:
                checked,reads,parsed=compile_query(probe.sql(dialect='duckdb',identify=True),'parquet',allowed)
            except ToolError:
                pass
            else:
                if reads==used and not release_blocker(parsed,{},pitch_columns=cols):
                    compiled,pivot_check=checked,hint
    from .providers import research
    witness=False
    if research() and source=='parquet' and 'pitches' in native and not (local or spatial_meta):
        from . import sql_observation
        probe,reason=sql_observation.probe(tree,cols)
        if probe is not None:
            samples=sql_observation.additive_checks(tree,probe)
            if samples is None:
                probe,reason=None,sql_observation.UNVERIFIED
        if probe is not None:
            try:
                checked,reads,parsed=compile_query(probe.sql(dialect='duckdb',identify=True),'parquet',allowed)
            except ToolError:
                reason=sql_observation.UNVERIFIED
            else:
                if pivot_check or reads!=used or release_blocker(parsed,inputs,pitch_columns=cols):
                    reason=sql_observation.UNVERIFIED
                else:
                    compiled,witness=checked,True
        if reason:
            local=True
            scope_info['release_feedback']=reason
    command=f'SELECT * FROM ({compiled}) AS measured_result LIMIT {MAX_ROWS+1}'
    if source=='postgres':
        if any(inputs[k].get('local_only') for k in used & inputs.keys()):raise ToolError('local-only inputs cannot be forwarded to another source')
        meta=pg.metadata(run);span=meta['date_coverage']
        if not all(span) or any(y<int(span[0][:4]) or y>int(span[1][:4]) for y in years):raise ToolError('year outside observed PostgreSQL date range')
        periods=' OR '.join(f"(game_date >= DATE '{y}-01-01' AND game_date < DATE '{y+1}-01-01')" for y in years)
        view=', '.join(f'"{pg_field(k)}" AS "{k}"' for k in cols)
        command=f'WITH pitches AS (SELECT {view} FROM ONLY public.statcast_pitches WHERE {periods}), players AS (SELECT player_id,player_name FROM ONLY public.player_dictionary) '+command
        # No ambient extension/schema resolution. Only two verified ordinary local tables.
        with pg.reader(run) as cur:
            run.db_call('sql_shape');cur.execute("SELECT count(*)=2 AND bool_and(c.relkind='r' AND NOT c.relrowsecurity AND NOT c.relhasrules AND NOT EXISTS (SELECT FROM pg_attribute a JOIN pg_type t ON a.atttypid=t.oid WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped AND (a.attgenerated<>'' OR t.typnamespace <> 'pg_catalog'::regnamespace OR t.typtype<>'b' OR t.typname NOT IN ('int2','int4','int8','float4','float8','numeric','text','varchar','bpchar','timestamp','timestamptz','date','bool')))) FROM pg_class c WHERE c.oid IN ('public.statcast_pitches'::regclass,'public.player_dictionary'::regclass)")
            if cur.fetchone()!=(True,):raise ToolError('unverified relation types or policies')
            run.db_call('snapshot');cur.execute("SELECT pg_current_snapshot()::text, transaction_timestamp(), current_setting('server_version_num')")
            snapshot,stamp,pg_version=cur.fetchone()
            bindings=[]
            for ref in sorted(used & inputs.keys()):
                t=inputs[ref];rows=t['rows'];cols=t['columns']
                if not rows or len(rows)>512:raise ToolError('join input must contain 1–512 rows; project keys first in artifacts SQL')
                if any(type(v) not in (str,int,float,bool,type(None)) for row in rows for v in row):raise ToolError('project scalar join keys with Python first')
                labels=','.join('"'+k+'"' for k in cols)
                fmt='('+','.join(['%s']*len(cols))+')'
                values=','.join(cur.mogrify(fmt,r).decode('utf8') for r in rows)
                bindings.append(f'{ref}({labels}) AS (VALUES {values})')
            actual=command.replace('WITH ','WITH '+', '.join(bindings)+', ',1) if bindings else command
            run.db_call('estimate');cur.execute('EXPLAIN (FORMAT JSON) '+actual)
            plan=cur.fetchone()[0][0]['Plan']
            def heavy(p):return p['Total Cost']>8_000_000 or p['Plan Rows']>30_000_000 or any(heavy(child) for child in p.get('Plans',[]))
            if heavy(plan):raise ToolError('estimated workload too large; narrow or pre-aggregate the join')
            run.db_call('execute_sql');run.event('sql_execution',source=source)
            cur.execute(actual);out=result_table(cur,spatial_meta=spatial_meta)
        if not (local or spatial_meta):populations.inspect(tree,out,scope_info)
        return out|{'local_only':local},actual,{**scope_info,'snapshot':snapshot,'transaction_utc':stamp.isoformat(),'postgres_version':pg_version,'observed_at':meta['observed_at'],'years':years,'date_coverage':span}
    from .duck_worker import run_query
    out,stamps,spans=run_query(run,source,command=command,root=str(work.root) if source=='parquet' else None,
        years=years,relations=sorted(native),columns=list(cols),spatial=spatial_meta,disclose=not local and not private_input,
        inputs={ref:{k:inputs[ref][k] for k in ('columns','rows')} for ref in used & inputs.keys()})
    if witness:
        position=-1-len(samples.get('hidden',()))
        if out['columns'][position]!=sql_observation.MARK or any(type(row[position]) is not bool for row in out['rows']):
            raise ToolError(sql_observation.UNVERIFIED)
        single=any(row[position] for row in out['rows'])
        overlap=sql_observation.overlap(work,years,samples,out,single)
        out['columns'].pop()
        for row in out['rows']:row.pop()
        if single or overlap:
            local=True
            scope_info['release_feedback']=sql_observation.HINT if single else sql_observation.OVERLAP
    if pivot_check:
        if out['columns'].pop()!=sql_pivot.MARK or any(type(row[-1]) is not bool for row in out['rows']):
            raise ToolError('Unverified pivot shape. Use explicit grouped columns and distinct aliases.')
        if any(row.pop() for row in out['rows']):
            raise ToolError('No source group has both the qualifying count and statistic in a returned cell. '+pivot_check)
    if stamps:scope_info['partitions']=stamps
    if spans:scope_info['source_spans_not_census']=spans
    if not (private_input or local or spatial_meta):
        from .observed_keys import trace
        if observed:=trace(tree,inputs,out,years):
            scope_info['observed_keys']=observed
    if source=='parquet' and inputs and not (private_input or local or spatial_meta):
        from .sql_lineage import shortlist_binding
        if binding:=shortlist_binding(tree,inputs,out):
            scope_info.update(statistical=binding,shortlist_digest=next(iter(inputs.values()))['digest'])
    if source=='artifacts' and not private_input and not local:
        from .sql_lineage import measured_projection
        from .identity import joined_keys
        scope_info.update(measured_projection(tree,inputs,out))
        scope_info.update(joined_keys(tree,inputs,out))
    if private_input and not local:
        # A group of one would copy its dimension values without reducing
        # any rows. Require an actual count witnessing aggregation, and never
        # let a singleton average expose the sole non-null measurement.
        counts=[i for i,e in enumerate(tree.expressions) if isinstance(e.unalias(),exp.Count)]
        if tree.args.get('group') and any(max(row[i] for i in counts)<2 for row in out['rows']):local=True
        # Recheck each actual AVG by projection position. Display metadata is
        # optional and must never be part of the private-data release proof.
        paired={}
        for field in tree.expressions:
            mean=field.unalias()
            if not isinstance(mean,exp.Avg):continue
            witness=next((i for i in counts if tree.expressions[i].unalias().this.name==mean.this.name),None)
            if witness is None or any(row[witness]==1 for row in out['rows']):local=True
            else:paired[mean.this.name]=witness
        if local:
            scope_info['release_feedback']=('Private extract: a group did not demonstrate reduction or a mean '
                                            'had just one measurement. Use fewer dimensions or a broader eligible sample.')
        elif paired and research() and tab['source']=='parquet':
            # The attested extractor permits only direct pitch fields and
            # native equality filters. Recover its exact predicates locally,
            # independent of optional display bindings and user-facing SQL.
            from . import sql_observation
            original=compile_query(tab['code'],'parquet',{'pitches'})[2]
            where=original.args.get('where')
            terms=sql_observation.conditions(where.this if where else None)
            samples=dict(specs={(k,terms):i for k,i in paired.items()},
                         grouped=bool(tree.args.get('group')),partial=False)
            if sql_observation.overlap(work,tab['years'],samples,out,False):
                local=True
                scope_info['release_feedback']=sql_observation.OVERLAP
    if not (local or spatial_meta or private_input):populations.inspect(tree,out,scope_info)
    return out|{'local_only':local},command,{**scope_info,'years':years,'inventory_ref':(run.source_catalog or {}).get('archive',{}).get('inventory_ref')}
