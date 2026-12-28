"""Trace native dimensions that were actually observed together.

Only keys can travel this way. Selection, grouping, join multiplicity,
formulas, sample sizes and methodological fitness require separate review.
No release or chart authority is conferred here.
"""
from .foundation_catalog import RELATIONS


def player_keys(table):
    """Only unmodified, native participant IDs in the actual result."""
    from .sql_tools import PLAYER_IDS
    return {name for group in table.get('version',{}).get('observed_keys',())
            for name, original in group['columns'].items()
            if original in PLAYER_IDS and name in table['columns']}


def trace(tree, inputs, result, years):
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    from .sql_tools import COLUMNS, PLAYER_IDS

    ctes = [cte.alias.casefold() for cte in tree.find_all(exp.CTE)]
    if (len(set(ctes))!=len(ctes) or not result['rows'] or tree.find(exp.Union, exp.GroupingSets, exp.Rollup)
            or any(a.columns for a in tree.find_all(exp.TableAlias))
            or any(t.get('local_only') for t in inputs.values())):
        return []
    # Track each use of each source separately, including self-joins.
    dimensions = PLAYER_IDS | {'team', 'position', 'position_number', 'season', 'game_year', 'game_date',
                               'game_type', 'pitching_team', 'batting_team', 'role', 'retro_id'}
    projections, fields = {}, {}
    for scope in traverse_scope(tree):
        fields = projections[scope] = {}
        select = scope.expression
        if not isinstance(select, exp.Select) or scope.outer_columns:
            continue
        aliases = [alias.casefold() for alias in scope.selected_sources]
        if len(set(aliases))!=len(aliases):
            continue
        sources = {}
        for alias, (_, source) in scope.selected_sources.items():
            if not isinstance(source, exp.Table):
                keys = projections.get(source, {})
            elif source.name in inputs:
                table = inputs[source.name]
                keys = {k: ((i,), group['relation'], original, (source.name,k,i))
                        for i, group in enumerate(table.get('version',{}).get('observed_keys', ()))
                        for k, original in group['columns'].items()}
            else:
                native = COLUMNS if source.name == 'pitches' else RELATIONS.get(source.name, ())
                keys = {k: ((), source.name, k, None) for k in native if k in dimensions}
            sources[alias] = {k: ((alias, owner), relation, original, key)
                              for k, (owner, relation, original, key) in keys.items()}
        sole = next(iter(sources.values())) if len(sources)==1 else {}
        # DuckDB resolves colliding names or stars in ways that can obscure
        # which column reached the output. Omit ambiguous associations.
        if any(e.is_star for e in select.expressions):
            if len(select.expressions)==1 and isinstance(star:=select.expressions[0],exp.Star) and not any(star.args.values()):
                fields.update(sole)
            continue
        names = [e.output_name.casefold() for e in select.expressions if e.output_name]
        if len(set(names))!=len(names):
            continue
        for expr in select.expressions:
            col = expr.unalias()
            # The linked relations carry a native game date, not a year field.
            if isinstance(col,exp.Extract) and col.this.name.upper()=='YEAR':
                date = col.expression
                if isinstance(date,exp.Column):
                    owner = sources.get(date.table,{}) if date.table else sole
                    edge = owner.get(date.name)
                    if edge and edge[2:] == ('game_date',None):
                        fields[expr.output_name] = (*edge[:2],'season',None)
            elif isinstance(col,exp.Column):
                owner = sources.get(col.table,{}) if col.table else sole
                if col.name in owner:
                    fields[expr.output_name] = owner[col.name]

    groups = {}
    for name, (owner, relation, original, key) in fields.items():
        if name in result['columns']:
            groups.setdefault((owner,relation),{})[name] = (original,key)
    out = []
    for (owner, relation), columns in groups.items():
        if not any(original in PLAYER_IDS for original,_ in columns.values()):
            continue
        group = dict(relation=relation, columns={k:v for k,(v,_) in columns.items()},years=years)
        if edge:=next(iter(columns.values()))[1]:
            # Recheck typed tuple membership, not the marginal value sets.
            parent = inputs[edge[0]]
            if not parent.get('digest'):
                continue
            old = [parent['columns'].index(key[1]) for _,key in columns.values()]
            new = [result['columns'].index(k) for k in columns]
            def typed(row,indices):
                return tuple((type(row[i]),row[i]) for i in indices)
            tuples = {typed(row,old) for row in parent['rows']}
            if not all(typed(row,new) in tuples for row in result['rows']):
                continue
            group['parent_digest'] = parent['digest']
            group['parent_input'] = list(inputs).index(edge[0])
            group['years'] = parent['version']['observed_keys'][edge[2]]['years']
        out.append(group)
    return out


def retained(run, ref, table):
    """Recheck source grants, invalidations and qualified input bindings."""
    from .assessment import defective_refs
    from .lab import input_restriction

    tables = (run.memory or {}).get('native_tables',{})
    if ref in defective_refs(run):
        return False
    seen, visiting = set(), set()
    def visit(t):
        if id(t) in visiting:
            return False
        visiting.add(id(t))
        if t.get('local_only') or input_restriction(run,t):
            return False
        parents = []
        for dependency in t.get('inputs',()):
            parent = tables.get(dependency)
            if not parent or dependency not in seen and not visit(parent):
                return False
            seen.add(dependency)
            parents.append(parent.get('digest'))
        for group in t['version'].get('observed_keys',()):
            if group['relation'] not in t['version'].get('source_relations',()):
                return False
            if 'parent_digest' in group:
                ordinal = group['parent_input']
                if ordinal>=len(parents) or group['parent_digest']!=parents[ordinal]:
                    return False
        visiting.remove(id(t))
        return True
    return visit(table)


def batter_column(table):
    """Only an observed batting key, never a transformed metric or roster claim."""
    candidates = [name for group in table['version'].get('observed_keys',())
                  if group['relation'] in ('pitches','plate_appearances')
                  for name, original in group['columns'].items() if original=='batter']
    if len(candidates)==1:
        return table['columns'].index(candidates[0])
