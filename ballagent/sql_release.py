"""Publication check for native SQL. Never run or rewrite a model's query here.

A scope carrying unreduced rows stays private through filters, joins, flags and
windows. Its projection maps each output to whether it may be a grouping key,
not whether it may be published. Only an actual reduction on checked keys can
end that path. The separate registered-extract rule is in sql_tools.
"""
from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope

from . import mart_catalog
from .sql_tools import COLUMNS, DIMENSIONS, GROUP_FIELDS, RELATIONS


RAW = ('Unreduced native path. DISTINCT and OVER do not aggregate rows. For a cohort, group by '
       'its stable keys with COUNT(*) in each native branch before joining, ranking or UNION. '
       'Recover needed statistics at that grain. Individual records remain local.')
KEY = ('Unverified grouping key. Use explicit keys from the input grain or CASE with literal categories. '
       'Aggregate measures instead of grouping by them. For a repeated fact verify one distinct '
       'non-null value per key before using MAX. Never encode an individual measurement.')
PROJECTION = ('Ambiguous intermediate lineage. Use unique explicit columns across joins; avoid '
              'positional column renames, shadowed aliases and wildcard joins. Aggregate each grain first if needed.')
SUBSET = ('Row selection before reduction. Rank or LIMIT the grouped population, then join '
          'selected keys back for a separate aggregate. For a recorded role use a curated '
          'indicator if available. Row order alone cannot establish role.')
LATERAL = ('Unproven outer reference in a joined subquery. Qualify its columns with local source aliases '
           'or define it separately with WITH and join on explicit keys.')
NATIVE = {'pitches': COLUMNS, 'players': ('player_id', 'player_name'), **RELATIONS}
DIMENSION = DIMENSIONS | GROUP_FIELDS
# The rule is part of the reviewed field contract. An identically named
# column on a different relation or an alias cannot inherit it.
MART_KEYS = {relation: {name for name, spec in fields.items() if spec[3] == mart_catalog.DIMENSION_RULE}
             for relation, fields in mart_catalog.FIELDS.items()}


def reduces(scope):
    # COUNT(*) OVER (...) and COUNT(*) FILTER (...) OVER (...) do not reduce.
    # But COUNT(*) *inside* RANK() OVER (ORDER BY COUNT(*)) is a real reduction.
    for node in scope.walk():
        if not isinstance(node, (exp.Count, exp.CountIf, exp.Avg, exp.Sum, exp.Min, exp.Max, exp.Corr,
                                 exp.Median, exp.PercentileCont, exp.PercentileDisc,
                                 exp.Stddev, exp.StddevPop, exp.StddevSamp, exp.Variance, exp.VariancePop)):
            continue
        call = node.parent if isinstance(node.parent, exp.Filter) else node
        if not isinstance(call.parent, exp.Window) or call.parent.this is not call:
            return True
    return False


def groupable(term, sources):
    """Follow the actual expression. No name, including a native spelling, confers authority."""
    term = term.unnest()
    if isinstance(term, exp.Window) and isinstance(term.this, (exp.Lag, exp.Lead)):
        # A preceding category stays a category. Do not trust a default
        # expression, offset-dependent substitute, or lagged measurement.
        offset = term.this.args.get('offset')
        return (not term.this.args.get('default') and (offset is None or isinstance(offset, exp.Literal))
                and groupable(term.this.this, sources))
    if term.find(exp.Query, exp.Star, exp.Window, exp.AggFunc):
        return False
    if isinstance(term, exp.Case):
        # Conditions may test a measurement; the result must not copy it.
        values = [arm.args['true'] for arm in term.args['ifs']] + [term.args.get('default')]
        return all(v is None or groupable(v, sources) for v in values)
    if isinstance(term, exp.Predicate):  # a boolean flag, not the tested fields
        return True
    for col in term.find_all(exp.Column):
        key = col.name.casefold()
        if col.table:
            binding = sources.get(col.table.casefold(), {})
            if binding is not None and not binding.get(key):
                return False
        else:
            # Across USING joins, check every possible raw binding. Require
            # qualification to refer exclusively to a previously reduced side.
            possible = [s[key] for s in sources.values() if s is not None and key in s]
            if not possible or not all(possible):
                return False
    return True


def grouping_error(select, sources):
    group = select.args.get('group')
    if not group:
        return None
    if group.args.get('all'):
        # DuckDB groups every unaggregated projection. Accept a checkable
        # list, with no stars, windows, or implicit mixed expressions.
        if any(v for k,v in group.args.items() if k!='all'):
            return KEY
        for i,item in enumerate(select.expressions,1):
            term=item.unalias().unnest()
            if (term.find(exp.AggFunc) and not term.find(exp.Query,exp.Window) and
                    all(c.find_ancestor(exp.AggFunc,exp.Filter) for c in term.find_all(exp.Column))):
                continue
            if not groupable(term,sources):
                return KEY+f' Check output {i}.'
        return None
    allowed={'expressions','grouping_sets','grouping_sets_as_group_by_element','rollup'}
    if any(k not in allowed and v for k, v in group.args.items()):
        return KEY
    # A subtotal omits some dimensions. The union of all keys in all
    # grouping sets must be safe, including ordinals and input aliases.
    terms=list(group.expressions)
    for item in [*group.args.get('grouping_sets',[]),*group.args.get('rollup',[])]:
        for field in item.expressions:
            if isinstance(field,exp.Tuple):terms.extend(field.expressions)
            else:terms.append(field)
    aliases = {}
    for item in select.expressions:
        if item.alias:
            aliases.setdefault(item.alias.casefold(), []).append(item.this)
    unverified=[]
    # Report catalog keys and positions only. SQL fragments, private
    # measurement values and model-defined aliases stay out of diagnostics.
    native={field for values in NATIVE.values() for field in values}
    for i,term in enumerate(terms,1):
        term = term.unnest()
        label=f'group term {i}'
        if term.is_int:
            if not isinstance(term, exp.Literal):
                return KEY
            position = int(term.this)
            if not 1 <= position <= len(select.expressions) or any(e.is_star for e in select.expressions):
                return KEY
            field=select.expressions[position-1]
            label=f'output {position}'
            if isinstance(field,exp.Column) and field.name.casefold() in native:label+=f' ({field.name.casefold()})'
            term = field.unalias()
        elif isinstance(term, exp.Column) and not term.table and term.name.casefold() in aliases:
            # GROUP BY may bind to an input ahead of an output alias. Prove both.
            name = term.name.casefold()
            if len(aliases[name]) != 1 or any(s is not None and name in s and not s[name] for s in sources.values()):
                unverified.append(name if name in native else label)
                continue
            term = aliases[name][0]
        elif isinstance(term,exp.Column) and term.name.casefold() in native:
            label=term.name.casefold()
        if not groupable(term, sources):
            unverified.append(label)
    if unverified:return KEY+' Check '+', '.join(dict.fromkeys(unverified))[:140]+'.'
    return None


def projection(select, sources, *, qualified_stars=False):
    result = {}
    for item in select.expressions:
        if item.is_star:
            if isinstance(item, exp.Column) and (len(sources)==1 or qualified_stars):
                star,fields=item.this,sources.get(item.table.casefold())
            elif len(sources)==1:
                star,fields=item,next(iter(sources.values()))
            else:
                return None
            if not fields or not isinstance(star, exp.Star) or any(star.args.values()):
                return None
            if result.keys() & fields.keys():
                return None
            result.update(fields)
            continue
        name = item.alias_or_name.casefold()
        if not name or name in result:
            return None
        result[name] = groupable(item.unalias(), sources)
        if not result[name] and name in DIMENSION:
            return None
    return result


def membership(scope, sources):
    """An IN or EXISTS filter inside a reduction never returns its private projection."""
    if not scope.is_subquery or not reduces(scope.parent):
        return False
    select = scope.expression
    predicate = select.parent.parent if isinstance(select.parent, exp.Subquery) else select.parent
    parent = predicate.parent
    while isinstance(parent, (exp.And, exp.Or, exp.Not, exp.Paren)):
        parent = parent.parent
    return (isinstance(predicate, (exp.In, exp.Exists)) and isinstance(parent, exp.Where)
            and len(select.expressions) == 1 and groupable(select.expressions[0].unalias(), sources))


def ambiguous_lateral(scope, pitch_columns):
    # DuckDB can implicitly read the preceding relation from a JOIN (SELECT ...),
    # including inside its CTEs. An apparently independent summary could thus
    # return an outer measurement as a grouping key. Require local bindings.
    cursor = scope
    while cursor.parent:
        if cursor.is_derived_table and len(cursor.parent.selected_sources) > 1:
            break
        cursor = cursor.parent
    else:
        return False
    # SQLGlot treats unqualified names as potentially external. Only an
    # observed local schema, not the union of possible fields, can resolve them.
    local = set()
    for _, obj in scope.selected_sources.values():
        if isinstance(obj, exp.Table):
            local.update(pitch_columns if obj.name == 'pitches' else NATIVE.get(obj.name, ()))
    return (any(s.table not in scope.selected_sources for s in scope.stars) or
            any(col.table or col.name not in local for col in scope.external_columns))


def native_blocker(tree, inputs, pitch_columns):
    """Return a bounded repair hint, or None for a fully reduced native path."""
    if all(t.name in inputs for t in tree.find_all(exp.Table)):
        return None
    if any(a.columns for a in tree.find_all(exp.TableAlias)):
        return PROJECTION
    names = [cte.alias.casefold() for cte in tree.find_all(exp.CTE)]
    if len(names) != len(set(names)):
        return PROJECTION
    raw, consumed = {}, set()
    # Closed mart schemas alone determine a qualified star's expansion.
    # Do not extend this proof to private pitch fields, arbitrary inputs,
    # joins against unknown schemas, or a computed star.
    mart_only = all(t.name in MART_KEYS or t.name.casefold() in names for t in tree.find_all(exp.Table))
    for scope in traverse_scope(tree):
        if ambiguous_lateral(scope, pitch_columns):
            return LATERAL
        sources = {}
        for alias, (_, obj) in scope.selected_sources.items():
            key = alias.casefold()
            if key in sources:
                return PROJECTION
            if isinstance(obj, Scope):
                sources[key] = raw.get(obj)
                if obj in raw:
                    consumed.add(obj)
            else:
                # None means an already reduced scope or processor-eligible
                # artifact. Registered private inputs never enter this check.
                columns = NATIVE.get(obj.name)
                if not columns and obj.name not in inputs:
                    return PROJECTION
                keys = DIMENSION | MART_KEYS.get(obj.name, set())
                sources[key] = {k:k in keys for k in columns} if columns else None
        if all(s is None for s in sources.values()):
            continue
        select = scope.expression
        if not isinstance(select, exp.Select):
            return RAW
        if error:=grouping_error(select, sources):
            return error
        if reduces(scope):
            continue
        if (select.args.get('limit') or select.args.get('offset') or
                any(isinstance(n, (exp.RowNumber, exp.Rank, exp.DenseRank, exp.FirstValue, exp.LastValue))
                    for n in scope.walk())):
            return SUBSET
        if membership(scope, sources):
            continue
        if not (scope.is_cte or scope.is_derived_table):
            return RAW
        if len(sources) > 1 and select.args.get('distinct'):
            # A many-source DISTINCT cohort must be formed from unmodified
            # native dimensions, not a deduplication of joined measurements.
            owners = {alias for alias, (_, obj) in scope.selected_sources.items()
                      if isinstance(obj, exp.Table) and obj.name in NATIVE}
            if not all(isinstance(e, exp.Column) and e.table in owners and groupable(e, sources)
                       for e in select.expressions):
                return PROJECTION
        fields = projection(select, sources, qualified_stars=mart_only)
        if not fields:
            return PROJECTION
        raw[scope] = fields
    return RAW if raw.keys() - consumed else None
