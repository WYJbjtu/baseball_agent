"""Deterministic comparisons on checked native cells, scoped to returned groups.

No new evidence handle. A comparison inherits its containing table's identity,
disposition, source, clauses, grain, years and method. Only complete projections
can carry these reductions. The same lineage and operand checks drive charts.
"""
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from fractions import Fraction
import math
import re

from . import artifacts, statistical
from .runtime import Stop


_enabled = ContextVar('comparisons', default=True)


@contextmanager
def ordinary_projection():
    """Controlled study only. Keep the existing numeric aids and original rows."""
    token = _enabled.set(False)
    try:
        yield
    finally:
        _enabled.reset(token)


def _ranks(values):
    """Competition ranks on measured values before display rounding."""
    ranks = {}
    for position, value in enumerate(sorted(values, reverse=True), start=1):
        ranks.setdefault(value, position)
    return ranks


def _number(cell):
    if cell['value'] is None:
        return None
    if pair := cell.get('counts'):
        return Fraction(pair['numerator'], pair['denominator']) * pair.get('multiplier', 1)
    return Fraction(cell['value'])


def _scale(m):
    if m.get('quantity') == 'fraction of rows' or m.get('unit') == 'fraction':
        return 'fraction', 100, 'percentage points'
    if m.get('unit') == '%':
        return '%', 1, 'percentage points'
    if m.get('unit'):
        return m['unit'], 1, m['unit']
    if pair := m.get('counts'):
        # A scaled ratio need not measure a percentage or a subset.
        unit = m['label'] if pair['multiplier'] == 27 else f"per {pair['multiplier']} denominator units"
    elif m.get('quantity') == 'row count' or m.get('quantity', '').startswith('COUNT('):
        unit = 'count'
    elif m.get('quantity'):
        unit = m['label']
    elif statistical._count_terms(m['definition']) is not None:
        unit = 'count'
    else:
        # A count expression can begin a ratio lacking either witness.
        raise ValueError('unverified statistic')
    return unit, 1, unit


def _pair(first, second, scale):
    a, b = map(_number, (first, second))
    if a is None or b is None:
        return None
    delta = (b - a) * scale
    result=dict(second_minus_first=float(delta), absolute_gap=float(abs(delta)),
                higher='second' if delta > 0 else 'first' if delta < 0 else 'tie')
    if delta:
        hi,lo=(second,first) if delta>0 else (first,second)
        result.update(higher_key=hi['key'],lower_key=lo['key'])
    return result, abs(delta)


def ordered_pair(tab, axis, name, metric):
    """Use the same key order and unit in small arithmetic aids as in checked series."""
    rows = [dict(zip(tab['columns'],r,strict=True)) for r in tab['rows']]
    field = tab['version']['statistical']['groups'][axis]
    unit,scale,difference_unit = _scale(metric)
    operands = sorted([dict(key=row[axis], row=i, **statistical._value(dict(metric,column=name),row))
                       for i,row in enumerate(rows)],key=lambda c:c['key'])
    if any(c['key'] is None for c in operands):return
    if pair:=_pair(*operands,scale):
        return dict(varying=field,ordered_rows=[c['row'] for c in operands],
                    value_unit=unit,difference_unit=difference_unit,**pair[0])


def _relation(tab, rows, columns, metrics, axis):
    """For a wide comparison use the SQL column split. Otherwise vary one group key."""
    groups = tab['version']['statistical']['groups']
    first = metrics[columns[0]]
    unit, scale, difference_unit = _scale(first)
    if any(_scale(metrics[k]) != (unit, scale, difference_unit) for k in columns):
        return
    records = defaultdict(list)
    for i, row in enumerate(rows):
        scope = {field: row[k] for k, field in groups.items()}
        for k in columns:
            metric = dict(metrics[k], column=k)
            cell = statistical._value(metric, row)
            if metric.get('counts') and 'counts' not in cell:
                return
            if key := metric.get('sum_column'):
                cell['total'] = row[key]
            fixed = {k: v for k, v in scope.items() if k != axis}
            if len(columns) == 1:
                for key, value in metric.get('split', {}).items():
                    if key in scope and value != scope[key]:
                        return
                    fixed[key] = value
            index = tuple(fixed.items())
            split = metric['split'][axis] if len(columns) > 1 else scope[axis]
            records[index].append(dict(row=i, column=k, key=split, **cell))
    result = []
    gaps = []
    for index, cells in records.items():
        cells.sort(key=lambda c: c['key'])
        if len({c['key'] for c in cells}) != len(cells):
            return
        ranks = _ranks([v for c in cells if (v := _number(c)) is not None])
        for cell in cells:
            cell['descending_rank'] = ranks.get(_number(cell))
        group = dict(fixed=dict(index), operands=cells)
        if any(c['value'] is None for c in cells):
            group['missing_rows'] = [c['row'] for c in cells if c['value'] is None]
        if len(cells) > 2 and len(ranks) > 1:
            # Compare neighboring distinct values, preserving all tied rows.
            # These are standing gaps, not changes through time.
            tiers = defaultdict(list)
            for c in cells:
                if (value := _number(c)) is not None:
                    tiers[value].append(c['row'])
            levels = sorted(tiers, reverse=True)
            group['adjacent_ranks'] = [
                dict(higher_rows=tiers[a], lower_rows=tiers[b], higher_minus_lower=float((a - b) * scale))
                for a, b in zip(levels, levels[1:])]
        if len(cells) == 2 and (pair := _pair(*cells, scale)):
            group.update(pair[0])
            gaps.append((group, pair[1]))
        result.append(group)
    if not any(sum(c['value'] is not None for c in g['operands']) >= 2 for g in result):
        return
    # Comparing gap sizes only makes sense for the identical contrast.
    if len(gaps) > 1 and len({tuple(c['key'] for c in g['operands']) for g, _ in gaps}) == 1:
        largest = _ranks([value for _, value in gaps])
        smallest = _ranks([-value for _, value in gaps])
        for group, value in gaps:
            group.update(widest_rank=largest[value], narrowest_rank=smallest[-value])
    item = dict(varying=axis, value_unit=unit, difference_unit=difference_unit,
                grain=tab['version']['statistical']['grain'],
                fixed_scope=tab['version']['statistical']['scope'],years=tab['years'],
                definitions={k: metrics[k]['definition'] for k in columns},
                ranks='returned groups only, ties share competition rank, nulls excluded',
                groups=result, chart_metrics=list(columns))
    if clauses:=tab['version']['statistical'].get('clauses'):
        item['selection']=clauses
    if first.get('credit_role'):
        item['credit_role'] = first['credit_role']
    if first.get('quantity', '').startswith('avg:'):
        item['weighting'] = 'one per non-null measured observation'
    if first.get('quantity')=='fraction of rows':
        item['weighting'] = 'indicator mean over all rows including null-tested rows'
    if first.get('counts'):
        item['weighting'] = 'ratio of projected counts within each group'
        item['components']={k:metrics[k]['counts'] for k in columns}
        item['definitions'].update({pair[part]:metrics[pair[part]]['definition']
                                    for pair in item['components'].values()
                                    for part in ('numerator','denominator') if pair[part] in metrics})
    return item


def checked(ref, tab, tables=None, budget=9500):
    """Return complete series only. No rank over a preview or mixed SQL branches."""
    binding = tab.get('version', {}).get('statistical')
    if (not _enabled.get() or not binding or tab.get('local_only') or artifacts.heterogeneous(tab)
            or tab['version'].get('withdrawn_outputs')
            or not 1 <= len(tab['rows']) <= 40 or not statistical._native(tab, tables or {})):
        return []
    try:
        rows = [dict(zip(tab['columns'], r, strict=True)) for r in tab['rows']]
        for row in rows:
            statistical._scope(tab, row)
        groups = binding['groups']
        if any(r[k] is None for r in rows for k in groups):
            return []
        metrics = statistical._metrics(binding)
        columns = statistical.preferred(metrics)
        # Compare repeated members within the other keys. A second changing
        # key is always held fixed, never pooled away or silently discarded.
        axes = [(field, len({r[k] for r in rows})) for k, field in groups.items()
                if field != 'role']
        axes.sort(key=lambda x: x[1] != 2)
        proposals = []
        wide = defaultdict(list)
        for k in columns:
            m = metrics[k]
            if len(split := m.get('split', {})) == 1 and m.get('quantity'):
                axis = next(iter(split))
                if axis not in groups.values() and axis not in binding['scope'] and axis != 'role':
                    wide[m['quantity'], axis, m.get('credit_role')].append(k)
        for (_, axis, _), pair in wide.items():
            if len(pair) == 2 and statistical._comparable([metrics[k] for k in pair]):
                proposals.append((pair, axis))
        proposals.extend(([k], axis) for axis, n in axes if n >= 2 for k in columns)
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return []
    output = []
    ordinal = 0
    for keys, axis in proposals[:16]:
        try:
            item = _relation(tab, rows, keys, metrics, axis)
            if not item:
                continue
            item['ref'] = ref
            for group in item['groups']:
                if 'absolute_gap' not in group:
                    continue
                try:
                    expression = _equation(tab, axis, group, item)
                except ValueError:
                    continue  # No safe compact label. Keep the operands and ranks.
                if expression:
                    group['insert'] = '{{pair:' + ref + ':' + str(ordinal) + '}}'
                    group['renders'] = expression
                    ordinal += 1
            cost = artifacts.size(item) + 2
            if cost > budget:
                # Sacrifice optional standing differences before any operand.
                for group in item['groups']:
                    group.pop('adjacent_ranks', None)
                cost = artifacts.size(item) + 2
            if cost > budget:
                # The containing native binding still carries the clauses
                # and component definitions. Preserve a previously fitting pair.
                item.pop('selection', None)
                item.pop('components', None)
                item['definitions']={k:item['definitions'][k] for k in keys}
                cost=artifacts.size(item)+2
            if cost <= budget:
                output.append(item)
                budget -= cost
        except (KeyError, TypeError, ValueError, ArithmeticError):
            # An unsupported operand disables this aid, never the native row.
            continue
    return output


def _equation(tab, axis, group, item):
    """Compact optional inline arithmetic. Only verified labels and native units."""
    unit = item['value_unit']
    if unit not in ('mph', 'rpm', '%', 'fraction', 'ft', 'in', 'count', 'degrees', '°',
                    'ER / 9 IP', 'K / 9 IP'):
        return
    def label(key, value):
        if key in ('batter', 'pitcher', 'player_id'):
            from .sql_lineage import id_columns
            grouping = tab['version']['statistical']['groups']
            if not any(grouping.get(k) == key for k in id_columns(tab)):
                raise ValueError('unbound label')
            name = tab.get('labels', {}).get(str(value))
            if not name:
                raise ValueError('unresolved identity')
            value = name
        if not re.fullmatch(r"[\w ',.\-’]{1,60}", str(value)) or 'www.' in str(value).lower():
            raise ValueError('unsafe label')
        return str(value)
    def number(v):
        if isinstance(v, int):
            return str(v)
        if not math.isfinite(v):
            raise ValueError('nonfinite')
        return f'{v:.6g}'
    prefix = ' · '.join(label(k, v) for k, v in group['fixed'].items())
    a, b = group['operands']
    left, right = label(axis, a['key']), label(axis, b['key'])
    if left == right:
        return
    difference = group['second_minus_first']
    sign = '+' if difference > 0 else ''
    delta_unit = 'pp' if item['difference_unit'] == 'percentage points' else unit
    if unit == 'count':
        unit = delta_unit = ''
    multiplier = 100 if unit == 'fraction' else 1
    suffix = '%' if unit in ('%', 'fraction') else (' ' + unit) if unit else ''
    x, y = a['value'] * multiplier, b['value'] * multiplier
    if difference and number(x) == number(y):
        return
    gap = sign + number(difference) + ((' ' + delta_unit) if delta_unit else '')
    return ((prefix + ' · ' if prefix else '') +
            f"{left} {number(x)}{suffix} → {right} {number(y)}{suffix} (Δ {gap})")


def _scope_advice(views):
    """Describe differences in visible groupings without ruling out other methods."""
    axes={}
    for view in views:
        if view.get('access'):continue
        binding=(view.get('native_bindings') or view.get('version', {})).get('statistical')
        if binding and binding.get('groups') and binding.get('grain') and view.get('ref'):
            axes[view['ref']]=(binding['grain'],set(binding['groups'].values()))
    for ref,(grain,fields) in axes.items():
        for other,(other_grain,other_fields) in axes.items():
            if (grain==other_grain and fields-other_fields and other_fields-fields and
                    not any(g==grain and keys>=(fields | other_fields) for g,keys in axes.values())):
                return ref,(f'{ref} groups by {", ".join(sorted(fields))} and {other} by '
                            f'{", ".join(sorted(other_fields))}. Separate marginal distributions '
                            'cannot establish a joint relationship. Check filters, conditional measures '
                            'and matched opportunities before combining. A tactical inference remains '
                            'a hypothesis without that link. Consider selection and small samples '
                            'when comparing many splits.')


def enrich(run, role, views, room):
    """Use spare projection capacity only. Never evict a method, row or request."""
    remaining = min(18000, room)
    inserted = []
    count = 0
    result = []
    eligible=[v for v in views if (tab:=run.tables.get(v.get('ref'))) and not tab.get('local_only')
              and (role=='judge' or run.assessment and v['ref'] in run.assessment.refs)]
    advice=_scope_advice(eligible)
    for view in views:
        ref = view.get('ref')
        tab = run.tables.get(ref)
        if advice and ref==advice[0] and (cost:=artifacts.size(advice[1])+48)<=remaining:
            view=dict(view,scope_check=advice[1])
            remaining-=cost
            advice=None
        if (tab and view.get('complete') and not view.get('where') and not view.get('access')
                and (role == 'judge' or run.assessment and ref in run.assessment.refs)
                and (view.get('native_bindings') or view.get('version', {})).get('statistical')
                and view.get('rows') == tab['rows'] and view.get('columns') == tab['columns']
                and not view.get('checked_comparisons') and remaining > 512):
            items = checked(ref, tab, run.tables)
            if items and (cost := artifacts.size(items) + 48) <= remaining:
                remaining -= cost
                count += len(items)
                view = dict(view, checked_comparisons=items)
                inserted.extend(g['insert'] for item in items for g in item['groups'] if 'insert' in g)
        result.append(view)
    if count:
        run.event('checked_comparisons', role=role, series=count)
    return result, inserted


def expand(body, run, allowed):
    """Bind article selectors to the actual last projection, never a model-supplied value."""
    if '{{pair:' not in body:
        return body
    visual = next((e for e in reversed(run.events) if e['event'] == 'visual_context'
                   and e['role'] == 'composer'), {})
    projected = set(visual.get('pair_tokens', []))
    bindings = {}
    for ref, citation in run.assessment.table_lines:
        if (ref not in run.assessment.refs or str(citation) not in allowed
                or '{{pair:' + ref + ':' not in body):
            continue
        for item in checked(ref, run.tables[ref], run.tables):
            for g in item['groups']:
                if g.get('insert') in projected:
                    bindings[g['insert']] = g['renders'] + f' [{citation}]'
    def replace(match):
        if match[0] not in bindings:
            raise Stop('invalid comparison selection')
        return bindings[match[0]]
    if body.count('{{pair:') > 40:
        raise Stop('too many comparison selections')
    answer = re.sub(r'\{\{pair:t\d+:\d+\}\}', replace, body)
    if '{{pair:' in answer or len(answer) > 48000:
        raise Stop('invalid comparison selection')
    run.event('comparison_inserted', count=body.count('{{pair:'))
    return answer
