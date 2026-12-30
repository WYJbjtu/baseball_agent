"""Statistical names are display hints. They never establish a binding or a release."""
from functools import lru_cache
import re
from typing import Annotated

from pydantic import BeforeValidator


def _field(relation, column):
    from .data_dictionary import describe
    try:
        return describe(relation, column)
    except (KeyError, ValueError):
        return None


def _noun(label):
    return label[0].lower() + label[1:] if label[:2].istitle() else label


def source_fields(tree, version):
    """Expose dictionary meaning for native fields and simple summaries under aliases.

    The operator stays visible. A mean of rates cannot become a pooled rate.
    Omit metadata already available from stronger display bindings.
    """
    from sqlglot import exp
    from .sql_tools import ID
    if (not isinstance(tree, exp.Select) or tree.ctes or tree.args.get('joins')
            or not tree.args.get('from_') or not isinstance(source := tree.args['from_'].this, exp.Table)
            or tree.find(exp.Subquery) or any(a.columns for a in tree.find_all(exp.TableAlias))
            or len(tree.expressions) > 40 or any(e.is_star for e in tree.expressions)):
        return {}
    names = [e.output_name for e in tree.expressions]
    if len(names) != len({n.casefold() for n in names}):
        return {}
    summaries = {exp.Min: 'Minimum', exp.Max: 'Maximum', exp.Avg: 'Mean',
                 exp.Median: 'Median', exp.Sum: 'Sum'}
    known = version.get('statistical', {})
    fields = {}
    for expr in tree.expressions:
        key = expr.output_name
        if (key in known.get('groups', {}) or key in known.get('metrics', {})
                or key in version.get('measure_labels', {})):
            continue
        value = expr.unalias()
        operation = summaries.get(type(value))
        column = value.this if operation else value
        if (isinstance(column, exp.Column) and column.table in ('', source.alias_or_name)
                and ID.fullmatch(key) and (info := _field(source.name, column.name))):
            label = info['name']
            if operation:
                label = f'{operation} of {_noun(label)}'
            fields[key] = dict(source=f'{source.name}.{column.name}', label=label, unit=info['unit'])
    return fields


def count(relation, op):
    """Name the checked operand without inferring a baseball event from a row."""
    from sqlglot import exp
    arg = op.this
    distinct = isinstance(arg, exp.Distinct)
    if distinct and len(arg.expressions) == 1:
        arg = arg.expressions[0]
    if isinstance(arg, exp.Star):
        return 'row count'
    field = _field(relation, arg.name) if isinstance(arg, exp.Column) else None
    if not field:
        return 'Distinct values' if distinct else 'Rows with a value'
    name = _noun(field['name'])
    return f'Distinct {name} values' if distinct else f'Rows with {name}'


@lru_cache(maxsize=1)
def _native_names():
    from .data_dictionary import LABEL
    from .foundation_catalog import RELATIONS, PITCHES
    from .sql_lineage import DISPLAY_MEASURES
    names = {*LABEL, *LABEL.values(), *PITCHES}
    names.update(field for fields in RELATIONS.values() for field in fields)
    names.update(name for name, _ in DISPLAY_MEASURES.values())
    return {s.replace('_', ' ').casefold() for s in names}


def _clean(value):
    """Only short editorial phrases. Ignore invalid decorations individually."""
    if not isinstance(value, dict) or not 0 < len(value) <= 6:
        return {}
    return {k: v for k, v in value.items() if isinstance(k, str) and isinstance(v, str)
            and len(v) <= 32 and re.fullmatch(r'[^\W_\d]+(?:[ -][^\W_\d]+)*', v)
            and v.casefold() not in _native_names()}


CustomLabels = Annotated[dict[str, str], BeforeValidator(_clean)]


def title(run, view, column, meta, *, fallback='Custom measure'):
    """Custom names are editorial and scoped to one unambiguous source."""
    base = meta.get('label') or fallback
    if (run and view and (view.ref or len(getattr(view, 'refs', None) or ()) == 1)
            and not getattr(view, 'order', None)
            and not run.restricted and not run.copy_protected
            and (custom := view.custom_labels.get(column))
            and (meta.get('custom') or not meta and base == 'Custom measure')):
        return 'Custom · ' + custom
    return base


def focus(run):
    """An assessed finding may point to exact columns, never to labels or values."""
    by_table = {}
    if not run.workspace.entries:
        return by_table
    from .workspace import invalid
    blocked = invalid(run)
    for key in reversed(run.workspace.entries):
        finding = run.workspace.read(run, 'composer', key, blocked=blocked)
        if not finding or finding['assessment'] != 'supported' or len(finding['evidence']) != 1:
            continue
        ref, = finding['evidence']
        if not ref.startswith('t') or ref in by_table:
            continue
        metrics = finding.get('details', {}).get('metrics')
        if not isinstance(metrics,str):continue
        columns = [k.strip() for k in metrics.split(',')]
        if (len(columns) == len(set(columns)) <= 6 and
                all(k in run.tables[ref]['columns'] and re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,62}', k)
                    for k in columns)):
            by_table[ref] = columns
    return by_table


def defaults(version, candidates, focus=(), limit=3):
    """Use a finding, compact complete set or sole ranking criterion. Never take a prefix."""
    if focus and len(focus) <= limit and set(focus) <= set(candidates):
        return focus
    if len(candidates) <= 3:
        return candidates
    ranked = {order['column'] for order in version.get('rank_order', {}).values()}
    if len(ranked) == 1 and ranked.issubset(candidates):
        return list(ranked)
    return []
