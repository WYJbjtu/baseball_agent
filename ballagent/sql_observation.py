"""An additional release check for measurements in direct pitch aggregates.

Carry one hidden witness through projections and filters. Preserve the original
measures and populations. Do not inject a new HAVING clause, replace an
ineligible measurement with a missing value, or rank a censored population.
This check is specific to direct reductions over pitches. It cannot prove
arbitrary derivations safe against reconstruction.
"""
from collections import Counter

from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope

from .foundation_catalog import REALS
from .sql_release import reduces

MARK = '__ba_singleton_pitch'
KEY = ('game_pk','at_bat_number','pitch_number')
MEASURE = (exp.Avg,exp.Sum,exp.Min,exp.Max,exp.Median,exp.PercentileCont,exp.PercentileDisc)
HINT = ('A pitch statistic had only one measured observation. Use counts alone, '
        'broaden the population, or explicitly require at least two measured pitches '
        'for each reported statistic and disclose that restriction.')
UNVERIFIED = ('Unable to verify the pitch measurement sample. Use a smaller direct '
              'aggregate on pitches with explicit columns before joining results.')


def evidence(value, fields):
    """COUNT the measured arm of a conditional, never its fallback literal."""
    value=value.unnest()
    if isinstance(value,exp.Predicate):return None
    if isinstance(value,exp.Case):
        probe=value.copy()
        found=False
        for arm in probe.args['ifs']:
            measured=evidence(arm.args['true'],fields)
            found |= measured is not None
            arm.set('true',measured or exp.Null())
        default=value.args.get('default')
        otherwise=evidence(default,fields) if default is not None else None
        probe.set('default',otherwise)
        return probe if found or otherwise is not None else None
    if isinstance(value,exp.Coalesce) and all(isinstance(x,exp.Literal) for x in value.expressions):
        return evidence(value.this,fields)
    if any(c.name.casefold() in fields for c in value.find_all(exp.Column)):return value.copy()


def single_source(scope):
    """Only follow projections that cannot duplicate or aggregate input rows."""
    select=scope.expression
    if (isinstance(select,exp.Select) and len(scope.selected_sources)==1 and
            not select.args.get('group') and not select.args.get('joins') and not reduces(scope)):
        return next(iter(scope.selected_sources.values()))[1]


def pitch_fields(source, columns):
    """Track unchanged native columns through single-source CTEs and aliases."""
    if isinstance(source,exp.Table):
        return {c:c for c in columns if c in REALS or c in KEY} if source.name=='pitches' else {}
    if not isinstance(source,Scope) or not (base:=single_source(source)):return {}
    inherited=pitch_fields(base,columns)
    result={}
    for item in source.expression.expressions:
        if item.is_star:result.update(inherited)
        elif isinstance(col:=item.unalias(),exp.Column) and col.name.casefold() in inherited:
            result[item.alias_or_name.casefold()]=inherited[col.name.casefold()]
    return result


def projection(select, selected):
    """DuckDB permits a later projection to reuse an earlier output alias."""
    stars=any(item.is_star for item in select.expressions)
    if stars and selected is None:return None,None
    needed=set(selected or ())
    refs=set(needed) if stars else set()
    for item in reversed(select.expressions):
        if selected is None or item.alias_or_name.casefold() in needed:
            names={col.name.casefold() for col in item.find_all(exp.Column)}
            needed.update(names)
            refs.update(names)
    return (None if selected is None else needed),refs


def reduction(scope):
    """A terminal filter can exclude a small group. Check only the surviving rows
    and measured columns actually projected through that filter.
    """
    wrappers=[]
    selected=None
    while isinstance(base:=single_source(scope),Scope) and isinstance(base.expression,exp.Select):
        select=scope.expression
        wrappers.append(scope)
        _,selected=projection(select,selected)
        scope=base
    selected,_=projection(scope.expression,selected)
    return scope,wrappers,selected


def carry(wrappers, source, uses):
    """Forward a marker through a single consumer. No new joins or predicates."""
    for wrapper in reversed(wrappers):
        if uses[source]!=1:return False
        select=wrapper.expression
        if select.args.get('distinct') or len(select.expressions)>=40:return False
        stars=[i for i,x in enumerate(select.expressions) if x.is_star]
        if not stars:
            select.append('expressions',exp.column(MARK))
        elif stars!=[len(select.expressions)-1]:
            # The hidden flag must stay last, including SELECT *, extra.
            names=[x.alias_or_name for x in source.expression.expressions[:-1]]
            if len(stars)!=1 or not all(names) or '*' in names:return False
            star=select.expressions[stars[0]].find(exp.Star)
            if not star or any(star.args.values()):return False
            before,after=select.expressions[:stars[0]],select.expressions[stars[0]+1:]
            select.set('expressions',[*before,*(exp.column(k) for k in names),*after,exp.column(MARK)])
        source=wrapper
    return True


def probe(tree, columns):
    """Return a checked candidate, or a static reason the result must stay local."""
    candidate=tree.copy()
    checks=[]
    scopes=traverse_scope(candidate)
    uses=Counter(src for s in scopes for _,src in s.selected_sources.values() if isinstance(src,Scope))
    for scope in scopes:
        select=scope.expression
        top=scope
        while top.is_union:top=top.parent
        if top.expression is not candidate or not isinstance(select,exp.Select):continue
        outer=select
        scope,wrappers,selected=reduction(scope)
        select=scope.expression
        aliases={a:fields for a,(_,src) in scope.selected_sources.items() if (fields:=pitch_fields(src,columns))}
        measures={k for fields in aliases.values() for k,origin in fields.items() if origin in REALS}
        witnesses=[]
        checks.append((outer,scope,wrappers,witnesses))
        if not measures:continue
        for item in select.expressions:
            if selected is not None and item.alias_or_name.casefold() not in selected:continue
            for fn in item.find_all(*MEASURE):
                if fn.find_ancestor(exp.Select) is not select:continue
                call=fn.parent if isinstance(fn.parent,exp.Filter) else fn
                if isinstance(call.parent,exp.Window) and call.parent.this is call:continue
                arg=fn.this
                if isinstance(arg,exp.Distinct):
                    if len(arg.expressions)!=1:return None,UNVERIFIED
                    arg=arg.expressions[0]
                measured=evidence(arg,measures)
                if measured is None:continue
                predicate=call.expression.this.copy() if isinstance(call,exp.Filter) else None
                if select.args.get('joins'):
                    # Repeated matches do not turn one pitch into a sample.
                    if len(aliases)!=1:return None,UNVERIFIED
                    alias,fields=next(iter(aliases.items()))
                    keys={native:k for k,native in fields.items()}
                    if not set(KEY)<=keys.keys():return None,UNVERIFIED
                    key=exp.Tuple(expressions=[exp.column(keys[k],table=alias) for k in KEY])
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
    if not any(flags for *_,flags in checks):return None,None
    if any(n.name.casefold()==MARK for n in candidate.find_all(exp.Identifier)):return None,UNVERIFIED
    for outer,scope,wrappers,flags in checks:
        select=scope.expression if flags else outer
        if len(select.expressions)>=40 or select.args.get('distinct') or any(x.is_star for x in select.expressions):
            return None,UNVERIFIED
        select.append('expressions',exp.alias_(exp.or_(*flags) if flags else exp.false(),MARK))
        if flags and not carry(wrappers,scope,uses):return None,UNVERIFIED
    return candidate,None
