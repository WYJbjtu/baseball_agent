"""Native plate-crossing histograms. No pitch rows, paths or sampled locations leave SQL."""
from __future__ import annotations

import re

from .sql_tools import ToolError, where_terms

KEYS = {'pitcher', 'batter', 'pitch_type', 'game_type', 'stand', 'p_throws', 'balls', 'strikes',
        'pitching_team', 'batting_team', 'inning'}
NUMERIC_KEYS = {'pitcher', 'batter', 'inning', 'balls', 'strikes'}
COLUMNS = ['n', 'located', 'inside', *[f'cell{i}' for i in range(1, 10)], 'window', 'density']
FRAMES = {'fixed': '1.5 ≤ plate_z < 3.5 ft', 'personal': 'sz_bot ≤ plate_z < sz_top per pitch; finite sz_bot < sz_top'}
SHAPE = 'zone requires SELECT categorical keys or COUNT(*) FROM pitches, optional simple WHERE (AND of = or IN) and matching GROUP BY; no joins, aliases of keys, order, limit or other expressions'


def prepare(tree, zone, source):
    """Normalize grouping shorthand into an ordinary privacy-checked COUNT query.

    Accept only real dimensions, never arbitrary expressions as grouping keys.
    The COUNT projection is also what goes through the usual SQL/entity checks.
    """
    from sqlglot import exp

    def key(node):
        value = node.unalias()
        if isinstance(value, exp.Column) and value.name in KEYS and not value.table and node.alias_or_name == value.name:
            return value.name
        year = (value.expression if isinstance(value, exp.Extract) and value.this.name.upper() == 'YEAR'
                else value.this if isinstance(value, exp.Year) else None)
        if isinstance(year, exp.Column) and not year.table and year.name == 'game_date' and node.alias in ('season', 'year', ''):
            return 'season'
        if isinstance(value, exp.Count) and isinstance(value.this, exp.Star) and not value.expressions:
            return 'n'
        raise ToolError(SHAPE)

    if (zone not in FRAMES or source not in ('parquet', 'postgres') or not isinstance(tree, exp.Select)
            or any(v for k, v in tree.args.items() if k not in ('from_', 'expressions', 'where', 'group'))
            or not tree.args.get('from_') or tree.args['from_'].this != exp.to_table('pitches')):
        raise ToolError(SHAPE)
    fields = [key(item) for item in tree.expressions]
    dims = [name for name in fields if name != 'n']
    if len(dims) > 6 or len(set(fields)) != len(fields):
        raise ToolError(SHAPE)
    if group := tree.args.get('group'):
        def grouping(expr):
            if expr.is_int and 1 <= int(expr.this) <= len(fields):
                return fields[int(expr.this)-1]
            if isinstance(expr, exp.Column) and expr.name in ('year', 'season') and not expr.table:
                return 'season'
            return key(expr)
        if (len(group.expressions) != len(dims) or any(v for k, v in group.args.items() if k != 'expressions')
                or set(map(grouping, group.expressions)) != set(dims)):
            raise ToolError(SHAPE)
    filters = {}
    for term in where_terms(tree):
        if (not isinstance(term, (exp.EQ, exp.In)) or not isinstance(term.this, exp.Column) or term.this.table
                or term.this.name not in KEYS | {'game_date'} or term.this.name in filters):
            raise ToolError(SHAPE)
        values = [term.expression] if isinstance(term, exp.EQ) else term.expressions
        if not 1 <= len(values) <= 12 or not all(isinstance(x, exp.Literal) and re.fullmatch(r'[A-Za-z0-9_-]{1,20}', x.this) for x in values):
            raise ToolError(SHAPE)
        col = term.this.name
        if not all(x.is_int if col in NUMERIC_KEYS else x.is_string for x in values):
            raise ToolError(SHAPE)
        filters[col] = [x.this for x in values]
    # Rebuild each predicate, not the submitted statement. Identifiers and values
    # above are closed, including ID filters checked again by sql_tools.execute.
    clauses = []
    for name, values in filters.items():
        terms = values if name in NUMERIC_KEYS else [f"'{x}'" for x in values]
        clauses.append(f'{name} = {terms[0]}' if len(terms) == 1 else f'{name} IN ({", ".join(terms)})')
    where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
    keys = ['CAST(EXTRACT(YEAR FROM game_date) AS INT) AS season' if name == 'season' else name for name in dims]
    grouped = ' GROUP BY ' + ', '.join(str(i+1) for i in range(len(keys))) if keys else ''
    sql = 'SELECT ' + ', '.join([*keys, 'COUNT(*) AS n']) + ' FROM pitches' + where + grouped
    meta = {'schema': 'plate-grid-1', 'zone': zone, 'groups': dims, 'filters': filters,
            'coordinates': 'Pitch centers at plate crossing, catcher view, +x right, +z up; −17/24 ≤ plate_x < 17/24 ft',
            'vertical': FRAMES[zone], 'population': 'n observed pitch rows; located = finite plate_x and plate_z with valid applicable bounds',
            'grid': 'inside = sum of cell1..cell9, 3×3 counts top left first, rows left to right; normalize by located within group',
            'density': '12×9 counts top left first, 1/6 zone steps, x [−1/2,3/2), z [−1/3,7/6); window = plotted count. Not paths or calls.'}
    return sql, meta


def statement(tree, meta, source, columns):
    """Extend the checked COUNT query with a fixed, server-defined SQL aggregate."""
    personal = meta['zone'] == 'personal'
    needed = {'plate_x', 'plate_z'} | ({'sz_bot', 'sz_top'} if personal else set())
    if missing := needed - set(columns):
        raise ToolError('unavailable zone fields: ' + ', '.join(sorted(missing)))
    # SQL NULL, NaN and ±infinity do not satisfy this finite-value check on
    # PostgreSQL or DuckDB. Strict half-open comparisons avoid edge clipping.
    valid = ' AND '.join(f'({name} - {name} = 0)' for name in sorted(needed))
    if personal:
        valid += ' AND sz_top > sz_bot'
    # Keep the zone edges themselves exact, including the personalized top.
    def z_edge(k):
        if not personal:
            return f'({9+2*k} / 6.0)'  # 1.5 + k/3 feet
        if k == 0:
            return 'sz_bot'
        if k == 6:
            return 'sz_top'
        return f'(sz_bot + (sz_top - sz_bot) * ({k} / 6.0))'

    def partition(field, edges, reverse=False):
        last = len(edges)-2
        cases = [f'WHEN {field} < {edges[0]} THEN -1']
        for i, edge in enumerate(edges[1:]):
            cases.append(f'WHEN {field} < {edge} THEN {last-i if reverse else i}')
        return 'CASE ' + ' '.join(cases) + ' ELSE -1 END'

    x = partition('plate_x', [f'({17*i} / 72.0)' for i in range(-6, 7)])
    y = partition('plate_z', [z_edge(i) for i in range(-2, 8)], reverse=True)
    dialect = 'postgres' if source == 'postgres' else 'duckdb'
    # These fragments are from the regenerated, validated aggregate only.
    keys = ''.join(item.sql(dialect=dialect, identify=True) + ', ' for item in tree.expressions[:-1])
    where = tree.args['where'].sql(dialect=dialect, identify=True) if tree.args.get('where') else ''
    grouped = tree.args['group'].sql(dialect=dialect) if tree.args.get('group') else ''
    names = ''.join(f'"{name}", ' for name in meta['groups'])
    counts = ', '.join(f'COUNT(*) FILTER (WHERE tile = {i})' for i in range(108))
    order = ' ORDER BY ' + ', '.join(str(i+1) for i in range(len(meta['groups']))) if names else ''
    # NULL tile = invalid observation; −1 = valid but outside the display.
    bins = (f'(SELECT {names}CASE WHEN valid THEN CASE WHEN xi<0 OR yi<0 THEN -1 ELSE yi*12+xi END END AS tile FROM '
            f'(SELECT {keys}({valid}) AS valid, {x} AS xi, {y} AS yi FROM pitches {where}) cells) bins')
    population = 'COUNT(*) AS n, COUNT(tile) AS located'
    if source == 'postgres':
        # PG inlines the CASE into every FILTER. Count once per tile first;
        # only the bounded histogram (incl. NULL and -1) needs 108 filters.
        bins = f'(SELECT {names}tile, COUNT(*) AS freq FROM {bins} GROUP BY {names}tile) histogram'
        population = ('COALESCE(SUM(freq),0)::bigint AS n, '
                      'COALESCE(SUM(freq) FILTER (WHERE tile IS NOT NULL),0)::bigint AS located')
        counts = ', '.join(f'COALESCE(MAX(freq) FILTER (WHERE tile = {i}),0)' for i in range(108))
    sql = f'SELECT {names}{population}, ARRAY[{counts}] AS density FROM {bins} {grouped}{order}'
    return sql, needed


def counts(n, located, density):
    if (not isinstance(density, list) or len(density) != 108
            or not all(type(c) is int and 0 <= c <= 2**53-1 for c in (n, located, *density))
            or not (sum(density) <= located <= n)):
        raise ToolError('invalid spatial aggregate')
    # Zone occupies columns 3..8 and rows 1..6. Coarsen each 2×2 block,
    # guaranteeing that both charts describe the very same observations.
    cells = [sum(density[i + offset] for offset in (0, 1, 12, 13))
             for row in (1, 3, 5) for i in (12*row+3, 12*row+5, 12*row+7)]
    return [n, located, sum(cells), *cells, sum(density), density]


def _label(tab, meta, row):
    values = {'season': list(map(str, tab['years'])), **meta['filters']}
    for key, value in zip(meta['groups'], row):
        values[key] = [str(value) if value is not None else 'unclassified']
    parts = [', '.join(values.pop('season'))]
    competition = '/'.join(values.pop('game_type', []))
    parts.append('Regular season' if competition == 'R' else f'Game type {competition}' if competition else 'All game types')
    for key, items in values.items():
        text = '/'.join(items)
        if key in ('pitcher', 'batter') and len(items) == 1:
            candidates = {s['name'] for group in tab.get('entities', {}).values() for s in group if str(s['mlbam']) == text}
            candidates.update(s['name'] for s in tab['version'].get('subjects', []) if s['role'] == key and str(s['mlbam']) == text)
            name = next(iter(candidates)) if len(candidates) == 1 else tab.get('labels', {}).get(text)
            if name and re.fullmatch(r"[\w '’.,-]{1,80}", name):
                text = name
        if key in ('stand', 'p_throws') and text in ('L', 'R'):
            side = 'Left' if text == 'L' else 'Right'
            parts.append(f'vs {side}-handed batters' if key == 'stand' else f'{side}-handed pitchers')
            continue
        prefix = {'pitch_type': '', 'stand': 'Batter side ', 'p_throws': 'Throws '}.get(key, key.replace('_', ' ').capitalize() + ' ')
        parts.append(prefix + text)
    return ' · '.join(parts)


def groups(tab):
    """Resolve only registered native tables, never matching aliases or model marks."""
    meta = tab.get('version', {}).get('spatial')
    if (tab.get('local_only') or tab.get('source') not in ('parquet', 'postgres') or tab.get('inputs')
            or not isinstance(meta, dict) or meta.get('schema') != 'plate-grid-1' or meta.get('zone') not in FRAMES
            or not isinstance(meta.get('groups'), list) or not isinstance(meta.get('filters'), dict)
            or tab.get('columns') != meta['groups'] + COLUMNS):
        return []
    output = []
    for row in tab['rows']:
        body = row[len(meta['groups']):]
        if len(body) != len(COLUMNS):
            return []
        try:
            checked = counts(body[0], body[1], body[-1])
        except ToolError:
            return []
        if checked != body:
            return []
        label = _label(tab, meta, row)
        if not label.isprintable() or re.search(r'[<>]|://|www\.', label, re.I):
            return []
        years = [row[meta['groups'].index('season')]] if 'season' in meta['groups'] else tab['years']
        if not years or any(type(y) is not int or y not in tab['years'] for y in years):
            return []
        # MLB Statcast changed the measurement plane in 2026. Never imply
        # that personal normalization moves a crossing to the other plane.
        plane = 'front' if max(years) < 2026 else 'middle' if min(years) >= 2026 else 'mixed'
        output.append(dict(label=label, n=body[0], located=body[1], inside=body[2],
                           cells=body[3:12], zone=meta['zone'], plane=plane, window=body[12], density=body[13]))
    return output


def summaries(tab):
    """Named numerical checks for synthesis, not a second measurement or population."""
    names = [f'{y} {x}' for y in ('top', 'middle', 'bottom') for x in ('left', 'center', 'right')]
    rows = []
    for index, group in enumerate(groups(tab)):
        located, inside = group['located'], group['inside']
        cells = group['cells']
        peak = max(cells)
        outside = located - inside

        def pct(count):
            return 100 * count / located if located else None

        rows.append(dict(row=index, label=group['label'], zone=group['zone'], plane=group['plane'],
                         observed=group['n'], located=located, excluded=group['n']-located,
                         inside=inside, outside=outside, inside_pct_of_located=pct(inside),
                         outside_pct_of_located=pct(outside),
                         cells_top_first=[cells[i:i+3] for i in (0, 3, 6)],
                         modal_zone_cells=[name for name, count in zip(names, cells) if peak and count == peak],
                         modal_cell_count=peak, modal_cell_pct_of_located=pct(peak),
                         plotted_density_count=group['window'], outside_density_window=located-group['window']))
    return rows
