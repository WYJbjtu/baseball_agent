"""Detect incoherent count/measurement pairs in conditional aggregate pivots.

A dropped dimension alone doesn't prove an error. An explicit sample threshold
and a corresponding statistic with no common source row are stronger evidence.
Probe only reduced CTEs in an already releasable native query. The caller
recompiles and checks the entire instrumented SELECT before running it.
"""
from collections import defaultdict

from sqlglot import exp


MARK = '__ba_pivot_mismatch'
INNER = '__ba_pivot_source'


def groups(select):
    """Resolve plain single-source grouping columns and projection ordinals."""
    group = select.args.get('group')
    if (not group or any(v for k, v in group.args.items() if k != 'expressions')
            or select.args.get('joins') or select.parent and select.args.get('with_')):
        return set()
    result = set()
    for term in group.expressions:
        if term.is_int and 1 <= int(term.this) <= len(select.expressions):
            term = select.expressions[int(term.this)-1].unalias()
        if not isinstance(term, exp.Column):
            return set()
        result.add(term.name.casefold())
    return result


def conditional(item):
    """Identify same-cell MIN/MAX selectors. Sums and weighted rates are different methods."""
    fn = item.unalias()
    if isinstance(fn, exp.Filter) and isinstance(fn.expression, exp.Where):
        test, fn = fn.expression.this, fn.this
        value = fn.this
    elif isinstance(fn, (exp.Min, exp.Max)) and isinstance(fn.this, (exp.Case, exp.If)):
        branch = fn.this
        if isinstance(branch, exp.Case):
            if len(branch.args['ifs']) != 1 or branch.this or not isinstance(branch.args.get('default'), (type(None), exp.Null)):
                return
            branch = branch.args['ifs'][0]
        if not isinstance(branch.args.get('false'), (type(None), exp.Null)):
            return
        test, value = branch.this, branch.args.get('true')
    else:
        return
    if (item.alias and isinstance(fn, (exp.Min, exp.Max)) and isinstance(value, exp.Column)
            and isinstance(test.unnest(), exp.EQ)):
        test = test.unnest()
        if isinstance(test.this, exp.Column) and isinstance(test.expression, exp.Literal):
            return (type(fn), test.this.name.casefold(), test.expression), value.name.casefold()


def paired_cells(producer, pivot):
    keys, retained = groups(producer), groups(pivot)
    if not retained or not retained < keys:
        return
    if len({e.alias_or_name.casefold() for e in pivot.expressions}) != len(pivot.expressions):
        return
    fields = {e.alias_or_name.casefold(): e.unalias() for e in producer.expressions}
    if len(fields) != len(producer.expressions):
        return
    if any(not isinstance(fields.get(k), exp.Column) or fields[k].name.casefold() != k for k in retained):
        return
    cells = defaultdict(list)
    for item in pivot.expressions:
        if arm := conditional(item):
            cell, name = arm
            cells[cell].append((name, item.alias.casefold()))
    for (_, split, value), columns in cells.items():
        dropped = keys - retained - {split}
        if not dropped or split not in keys or not isinstance(fields.get(split), exp.Column) or fields[split].name.casefold() != split:
            continue
        for n, n_out in columns:
            count = fields.get(n)
            if not isinstance(count, exp.Count) or not isinstance(count.this, (exp.Star, exp.Column)):
                continue
            for m, m_out in columns:
                stat = fields.get(m)
                if (isinstance(stat, (exp.Avg, exp.Median, exp.PercentileCont, exp.PercentileDisc))
                        and isinstance(stat.this, exp.Column)
                        and (isinstance(count.this, exp.Star) or count.this.name.casefold() == stat.this.name.casefold())):
                    yield dropped, retained, split, value, n, n_out, m, m_out


def eligible_output(tree, pivot, parent, count, metric):
    # Avoid injecting an expression into a reduction, a DISTINCT or ORDER BY ALL.
    # Only act on a direct count threshold with a consumed statistic.
    if tree.args.get('group') or tree.args.get('distinct') or not tree.args.get('where'):
        return False
    cols = tree.expressions
    if any(c.find(exp.AggFunc, exp.Select) for c in cols):
        return False
    if any(c.is_star for c in cols):
        if len(cols) != 1 or len(pivot.expressions) >= 40 or tree.args.get('joins'):
            return False
    elif len(cols) >= 40 or not any(c.name.casefold() == metric and c.table.casefold() in ('', parent)
                                   for item in cols for c in item.find_all(exp.Column)):
        return False
    if order := tree.args.get('order'):
        if any(term.this.name.casefold() == 'all' or term.this.is_int and int(term.this.this) > len(cols)
               for term in order.expressions):
            return False
    where = tree.args['where'].this.unnest()
    for predicate in where.flatten() if isinstance(where, exp.And) else (where,):
        predicate = predicate.unnest()
        if not isinstance(predicate, (exp.GT, exp.GTE)):
            continue
        col = predicate.this
        if (isinstance(col, exp.Column) and col.name.casefold() == count
                and (col.table.casefold() == parent or not col.table and not tree.args.get('joins'))
                and predicate.expression.is_int):
            return True
    return False


def mismatch(source, parent, retained, split, value, n, n_out, m, m_out):
    def matches(k, out):
        left, right = exp.column(k, table=INNER), exp.column(out, table=parent)
        return exp.or_(left.eq(right), exp.and_(left.is_(exp.Null()), right.is_(exp.Null())))
    tests = [matches(k, k) for k in sorted(retained)]
    tests.extend([exp.column(split, table=INNER).eq(value.copy()),
                  exp.column(n, table=INNER).eq(exp.column(n_out, table=parent)),
                  exp.column(m, table=INNER).eq(exp.column(m_out, table=parent))])
    sub = exp.select('1').from_(exp.alias_(exp.to_table(source), INNER, table=True)).where(*tests)
    return exp.and_(exp.column(n_out, table=parent).is_(exp.Null()).not_(),
                    exp.column(m_out, table=parent).is_(exp.Null()).not_(), exp.Exists(this=sub).not_())


def inspect(tree, dimensions):
    """Return a review cue plus an optional copy with a final, internal boolean."""
    if not isinstance(tree, exp.Select) or not tree.args.get('with_') or not tree.args.get('from_'):
        return None, None
    ctes = {c.alias.casefold(): c.this for c in tree.ctes if isinstance(c.this, exp.Select)}
    outer = tree.args['from_'].this
    if not isinstance(outer, exp.Table):
        return None, None
    pivot = tree if tree.args.get('group') else ctes.get(outer.name.casefold(), tree)
    if not pivot.args.get('from_') or not isinstance(inner := pivot.args['from_'].this, exp.Table):
        return None, None
    producer = ctes.get(inner.name.casefold())
    if producer is None:
        return None, None
    parent = outer.alias_or_name.casefold()
    probes, dropped = [], set()
    for lost, keys, split, value, n, count, m, metric in paired_cells(producer, pivot):
        dropped.update(lost)
        if (pivot is not tree and eligible_output(tree, pivot, parent, count, metric)
                and keys <= {c.name.casefold() for c in pivot.expressions if isinstance(c, exp.Column)}):
            probes.append(mismatch(inner.name, parent, keys, split, value, n, count, m, metric))
            if len(probes) == 4:
                break
    if not dropped:
        return None, None
    names = ', '.join(sorted(dropped & dimensions))[:65] or 'an extra dimension'
    hint = (f'Pivot drops {names}. Pool original rows by retained key and pivot category before pivoting, '
            'or keep the subgroup. For independent extrema join separate summaries.')
    if (not probes or producer.parent.args.get('materialized') is False
            or any(i.name.casefold() in (MARK, INNER) for i in tree.find_all(exp.Identifier))):
        return hint, None
    return hint, tree.select(exp.alias_(exp.or_(*probes), MARK))
