"""An additional release check for measurements in direct pitch aggregates.

Append one hidden witness to terminal projections. Preserve the original
measures and populations. Do not inject a new HAVING clause, replace an
ineligible measurement with a missing value, or rank a censored population.
This check is specific to direct reductions over pitches. It cannot prove
arbitrary derivations safe against reconstruction.
"""
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

from .foundation_catalog import REALS

MARK = '__ba_singleton_pitch'
KEY = ('game_pk','at_bat_number','pitch_number')
MEASURE = (exp.Avg,exp.Sum,exp.Min,exp.Max,exp.Median,exp.PercentileCont,exp.PercentileDisc)
HINT = ('A pitch statistic had only one measured observation. Use counts alone, '
        'broaden the population, or explicitly require at least two measured pitches '
        'for each reported statistic and disclose that restriction.')
UNVERIFIED = ('Unable to verify the pitch measurement sample. Use a smaller direct '
              'aggregate on pitches with explicit columns before joining results.')


def evidence(value):
    """COUNT the measured arm of a conditional, never its fallback literal."""
    value=value.unnest()
    if isinstance(value,exp.Predicate):return None
    if isinstance(value,exp.Case):
        probe=value.copy()
        found=False
        for arm in probe.args['ifs']:
            measured=evidence(arm.args['true'])
            found |= measured is not None
            arm.set('true',measured or exp.Null())
        default=value.args.get('default')
        otherwise=evidence(default) if default is not None else None
        probe.set('default',otherwise)
        return probe if found or otherwise is not None else None
    if isinstance(value,exp.Coalesce) and all(isinstance(x,exp.Literal) for x in value.expressions):
        return evidence(value.this)
    if any(c.name.casefold() in REALS for c in value.find_all(exp.Column)):return value.copy()


def probe(tree, columns):
    """Return a checked candidate, or a static reason the result must stay local."""
    candidate=tree.copy()
    checks=[]
    for scope in traverse_scope(candidate):
        select=scope.expression
        top=scope
        while top.is_union:top=top.parent
        if top.expression is not candidate or not isinstance(select,exp.Select):continue
        aliases=[a for a,(_,src) in scope.selected_sources.items() if isinstance(src,exp.Table) and src.name=='pitches']
        witnesses=[]
        checks.append((select,witnesses))
        if not aliases:continue
        for item in select.expressions:
            for fn in item.find_all(*MEASURE):
                if fn.find_ancestor(exp.Select) is not select:continue
                call=fn.parent if isinstance(fn.parent,exp.Filter) else fn
                if isinstance(call.parent,exp.Window) and call.parent.this is call:continue
                arg=fn.this
                if isinstance(arg,exp.Distinct):
                    if len(arg.expressions)!=1:return None,UNVERIFIED
                    arg=arg.expressions[0]
                measured=evidence(arg)
                if measured is None:continue
                predicate=call.expression.this.copy() if isinstance(call,exp.Filter) else None
                if select.args.get('joins'):
                    # Repeated matches do not turn one pitch into a sample.
                    if len(aliases)!=1 or not set(KEY)<=set(columns):return None,UNVERIFIED
                    key=exp.Tuple(expressions=[exp.column(k,table=aliases[0]) for k in KEY])
                    counted=exp.Distinct(expressions=[key])
                    present=exp.Not(this=exp.Is(this=measured,expression=exp.Null()))
                    predicate=exp.and_(predicate,present) if predicate is not None else present
                else:
                    counted=measured
                count=exp.Count(this=counted)
                if predicate is not None:
                    count=exp.Filter(this=count,expression=exp.Where(this=predicate))
                witness=exp.EQ(this=count,expression=exp.Literal.number(1))
                if witness not in witnesses:witnesses.append(witness)
    if not any(flags for _,flags in checks):return None,None
    if any(n.name.casefold()==MARK for n in candidate.find_all(exp.Identifier)):return None,UNVERIFIED
    for select,flags in checks:
        if len(select.expressions)>=40 or select.args.get('distinct') or any(x.is_star for x in select.expressions):
            return None,UNVERIFIED
        select.append('expressions',exp.alias_(exp.or_(*flags) if flags else exp.false(),MARK))
    return candidate,None
