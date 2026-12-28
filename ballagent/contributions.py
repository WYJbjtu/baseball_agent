"""Conservative separation of native outputs from a rejected contribution.

A scoped Judge note can *withdraw* an output. Only the runtime can establish
that a different, already executed operation does not depend on it.
"""
from collections import Counter


def _selection(table, clauses):
    """Replay only the parser on an existing bounded, checked query."""
    try:
        import sqlglot
        from sqlglot import exp
        tree = sqlglot.parse_one(table['code'], read='postgres' if table['source']=='postgres' else 'duckdb')
        if (not isinstance(tree, exp.Select) or len(tree.expressions) != len(table['columns'])
                or any(value for k,value in tree.args.items() if k not in clauses)
                or len(list(tree.find_all(exp.Table))) != 1 or tree.find(exp.Subquery, exp.Window)
                or any(a.columns for a in tree.find_all(exp.TableAlias))):
            return None
        return tree
    except (ImportError, ValueError, TypeError, KeyError, RecursionError):
        return None
    except sqlglot.errors.SqlglotError:
        return None


def isolated_outputs(table, note):
    """Require independent native aggregates, never an identity or grouping key.

    An incorrect population, shared expression, nested query or unknown
    reference falls back to withdrawing the entire artifact and its lineage.
    """
    names = set(note.get('columns', ()))
    if (note.get('defect') not in ('measurement','interpretation') or not names
            or table.get('local_only') or table.get('inputs') or table.get('source') not in ('parquet','postgres')
            or table.get('version',{}).get('spatial') or not names < set(table['columns'])):
        return ()
    tree = _selection(table, {'expressions','from_','where','group'})
    if tree is None:return ()
    from sqlglot import exp
    fields = table['columns']
    if len(set(s.casefold() for s in fields)) != len(fields):return ()
    outputs = set()
    clean = set()
    affected = set()
    for field, expr in zip(fields,tree.expressions):
        part = expr.unalias()
        if isinstance(part, exp.Column) and field not in names:continue
        if not isinstance(part,(exp.Count,exp.Avg,exp.Sum,exp.Min,exp.Max)):return ()
        # Plain inputs only, with no computed operand shared between siblings.
        if (not isinstance(part.this,(exp.Column,exp.Star)) or part.expressions
                or any(v for k,v in part.args.items() if k not in ('this','big_int'))):return ()
        outputs.add(field.casefold())
        signature = (part.key, part.this.name.casefold())
        (affected if field in names else clean).add(signature)
    if not clean or clean & affected:return ()
    if any(column.name.casefold() in outputs for column in tree.find_all(exp.Column)):return ()
    return tuple(i for i,field in enumerate(fields) if field in names)


def independent_projection(parent, child):
    """An exact, full-row projection through one unmodified table reference.

    Reject filters, ranking, joins, aggregates, Python, positional clauses,
    renamed input columns and other ways an omitted field may affect the result.
    """
    if (child.get('source') != 'artifacts' or len(child.get('inputs', ())) != 1
            or child.get('local_only') or parent.get('local_only')
            or child.get('years') != parent.get('years') or not child.get('rows')):
        return False
    tree = _selection(child, {'expressions','from_'})
    if tree is None:return False
    from sqlglot import exp
    original = child.get('version',{}).get('method_inputs',child['inputs'])
    if original != [tree.find(exp.Table).name]:return False
    restricted = parent['version']['withdrawn_outputs']
    fields = parent['columns']
    indices = []
    for expr in tree.expressions:
        column = expr.unalias()
        if not isinstance(column,exp.Column) or column.name not in fields:return False
        index = fields.index(column.name)
        if index in restricted:return False
        indices.append(index)
    try:
        expected = Counter(tuple((type(r[i]),r[i]) for i in indices) for r in parent['rows'])
        actual = Counter(tuple((type(v),v) for v in r) for r in child['rows'])
        return actual == expected
    except (TypeError, IndexError):
        return False


def restrict(table, indices):
    """Copy metadata only. Preserve native rows, method, method inputs and digest."""
    version = table['version']
    positions = sorted(set(version.get('withdrawn_outputs', ())).union(indices))
    return {**table, 'version':{**version, 'withdrawn_outputs':positions}}


def closures(tables, whole=(), disputed=()):
    """Return all unavailable handles and the subset with scoped defects."""
    bad, scoped = set(whole), set()
    if not bad and not disputed and not any(t.get('version',{}).get('withdrawn_outputs') for t in tables.values()):
        return bad, scoped
    for ref in sorted(tables, key=lambda k:int(k[1:])):
        t = tables[ref]
        inputs = t.get('inputs',())
        if ref in bad:continue
        if any(k in disputed or (k in bad and (k not in scoped or
                not independent_projection(tables[k], t))) for k in inputs):
            bad.add(ref)
        elif t.get('version',{}).get('withdrawn_outputs'):
            bad.add(ref)
            scoped.add(ref)
    return bad, scoped
