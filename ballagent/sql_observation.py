"""An additional release check for measurements in direct pitch aggregates.

Carry one hidden witness through projections and filters. Preserve the original
measures and populations. Do not inject a new HAVING clause, replace an
ineligible measurement with a missing value, or rank a censored population.
This check is specific to direct reductions over pitches. It cannot prove
arbitrary derivations safe against reconstruction.
"""
from collections import Counter
from threading import Lock

from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope

from .foundation_catalog import INTEGERS, REALS, TEXT
from .sql_release import reduces

MARK = '__ba_singleton_pitch'
KEY = ('game_pk','at_bat_number','pitch_number')
MEASURE = (exp.Avg,exp.Sum,exp.Min,exp.Max,exp.Median,exp.PercentileCont,exp.PercentileDisc)
HINT = ('A pitch statistic had only one measured observation. Keep the table private. '
        'Recover independent counts alone at the original grain, or measure a broader '
        'population with matched non-null counts. State scope changes. Never infer a '
        'withheld value from totals, complements or repeated queries.')
UNVERIFIED = ('Unable to verify the pitch measurement sample. Compute direct aggregates '
              'on pitches with explicit keys, matched non-null counts and filters. '
              'Join independently permitted results using artifacts SQL.')
OVERLAP = ('Pitch summaries can isolate a measurement by subtraction. Keep the table private. '
           'Use independent counts or disjoint groups at a broader grain. Do not recover '
           'omitted values through totals, complements or repeated queries.')


def evidence(value, fields):
    """COUNT the measured arm of a conditional, never its fallback literal."""
    value=value.unnest()
    if isinstance(value,exp.Predicate):return None
    if isinstance(value,exp.If):
        branch=exp.If(this=value.this.copy(),true=value.args['true'].copy())
        default=value.args.get('false')
        return evidence(exp.Case(ifs=[branch],default=default.copy() if default is not None else None),fields)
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
    """Track origin through single-source CTEs. Never turn an expression into a pitch key."""
    if isinstance(source,exp.Table):
        return {c:c for c in columns if c in REALS or c in KEY} if source.name=='pitches' else {}
    if not isinstance(source,Scope) or not isinstance(source.expression,exp.Select) or reduces(source):return {}
    if base:=single_source(source):
        inherited=pitch_fields(base,columns)
    else:
        # A joined intermediate can duplicate a pitch. Propagate an
        # uncertain measurement instead of accepting its alias as a sample.
        inherited={k:None for _,src in source.selected_sources.values()
                   for k,v in pitch_fields(src,columns).items() if v not in KEY}
    result={}
    for item in source.expression.expressions:
        if item.is_star:result.update(inherited)
        elif isinstance(col:=item.unalias(),exp.Column) and col.name.casefold() in inherited:
            result[item.alias_or_name.casefold()]=inherited[col.name.casefold()]
        else:
            # Derived arithmetic remains measured. A fallback value or an
            # earlier window may disguise how many pitches were measured.
            fields={**result,**inherited}
            values={k for k,v in fields.items() if v in REALS or v is None}
            if evidence(col,values) is None:continue
            origins={fields.get(c.name.casefold()) for c in col.find_all(exp.Column)
                     if c.name.casefold() in values}
            verified=(len(origins)==1 and not col.find(exp.Window,exp.Coalesce,exp.Case,exp.If))
            result[item.alias_or_name.casefold()]=next(iter(origins)) if verified else None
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


def sample_checks(scope, columns, selected=None):
    """Build counts from the actual aggregate argument and FILTER, including joined keys."""
    select=scope.expression
    aliases={a:fields for a,(_,src) in scope.selected_sources.items() if (fields:=pitch_fields(src,columns))}
    measures={k for fields in aliases.values() for k,origin in fields.items() if origin in REALS or origin is None}
    uncertain={k for fields in aliases.values() for k,origin in fields.items() if origin is None}
    counts=[]
    if not measures:return counts
    for item in select.expressions:
        if selected is not None and item.alias_or_name.casefold() not in selected:continue
        for fn in item.find_all(*MEASURE):
            if fn.find_ancestor(exp.Select) is not select:continue
            call=fn.parent if isinstance(fn.parent,exp.Filter) else fn
            if isinstance(call.parent,exp.Window) and call.parent.this is call:continue
            arg=fn.this
            if isinstance(arg,exp.Distinct):
                if len(arg.expressions)!=1:return None
                arg=arg.expressions[0]
            measured=evidence(arg,measures)
            if measured is None:continue
            if uncertain and evidence(arg,uncertain) is not None:return None
            predicate=call.expression.this.copy() if isinstance(call,exp.Filter) else None
            if select.args.get('joins'):
                # Repeated matches do not turn one pitch into a sample.
                if len(aliases)!=1:return None
                alias,fields=next(iter(aliases.items()))
                keys={native:k for k,native in fields.items()}
                if not set(KEY)<=keys.keys():return None
                key=exp.Tuple(expressions=[exp.column(keys[k],table=alias) for k in KEY])
                counted=exp.Distinct(expressions=[key])
                present=exp.Not(this=exp.Is(this=measured,expression=exp.Null()))
                predicate=exp.and_(predicate,present) if predicate is not None else present
            else:
                counted=measured
            count=exp.Count(this=counted)
            if predicate is not None:
                count=exp.Filter(this=count,expression=exp.Where(this=predicate))
            if count not in counts:counts.append(count)
    return counts


def probe(tree, columns):
    """Return a checked candidate, or a static reason the result must stay local."""
    candidate=tree.copy()
    scopes=traverse_scope(candidate)
    uses=Counter(src for s in scopes for _,src in s.selected_sources.values() if isinstance(src,Scope))
    checks=[]
    checked=set()
    for scope in scopes:
        top=scope
        while top.is_union:top=top.parent
        if top.expression is not candidate or not isinstance(scope.expression,exp.Select):continue
        outer=scope.expression
        scope,wrappers,selected=reduction(scope)
        checked.add(scope)
        counts=sample_checks(scope,columns,selected)
        if counts is None:return None,UNVERIFIED
        flags=[exp.EQ(this=count,expression=exp.Literal.number(1)) for count in counts]
        checks.append((outer,scope,wrappers,flags))
    if any(n.name.casefold()==MARK for n in candidate.find_all(exp.Identifier)):return None,UNVERIFIED
    # A final join of independently aggregated inputs has no raw pitch
    # columns itself. Carry each branch's check into that join, without
    # duplicating its rows or changing its predicates or group keys.
    for branch in scopes:
        if branch in checked or not isinstance(branch.expression,exp.Select) or not reduces(branch):continue
        counts=sample_checks(branch,columns)
        if counts is None:return None,UNVERIFIED
        if not counts:continue
        consumers=[(alias,scope,flags) for _,scope,_,flags in checks
                   for alias,(_,src) in scope.selected_sources.items() if src is branch]
        if uses[branch]!=1 or len(consumers)!=1:return None,UNVERIFIED
        alias,scope,flags=consumers[0]
        if (any(j.args.get('method')=='NATURAL' for j in scope.expression.args.get('joins',()))
                or branch.expression.args.get('distinct') or any(i.is_star for i in branch.expression.expressions)):
            return None,UNVERIFIED
        witness=exp.or_(*(exp.EQ(this=c,expression=exp.Literal.number(1)) for c in counts))
        branch.expression.append('expressions',exp.alias_(witness,MARK))
        marker=exp.column(MARK,table=alias)
        if reduces(scope):marker=exp.Max(this=marker)
        # NULL on the unmatched side of an outer join carries no measurement.
        flags.append(exp.Coalesce(this=marker,expressions=[exp.false()]))
    if not any(flags for *_,flags in checks):return None,None
    for outer,scope,wrappers,flags in checks:
        select=scope.expression if flags else outer
        if len(select.expressions)>=40 or select.args.get('distinct') or any(x.is_star for x in select.expressions):
            return None,UNVERIFIED
        select.append('expressions',exp.alias_(exp.or_(*flags) if flags else exp.false(),MARK))
        if flags and not carry(wrappers,scope,uses):return None,UNVERIFIED
    return candidate,None


def conditions(expression,aliases=None):
    """A conjunction with more terms can only narrow a direct sample."""
    if expression is None:return frozenset()
    term=expression.unnest()
    if isinstance(term,exp.And):return conditions(term.this,aliases) | conditions(term.expression,aliases)
    # Exactly one native source. Remove the table alias only, never change
    # literal strings, operand order, or collapse arbitrary Boolean logic.
    copy=term.copy()
    for col in copy.find_all(exp.Column):
        col.set('table',None)
        name=col.name.casefold()
        col.set('this',exp.to_identifier((aliases or {}).get(name,name)))
    # Exact equality on one native category makes bins disjoint. Avoid
    # implicit numeric/text conversions and unverified expressions.
    if isinstance(copy,exp.EQ) and isinstance(copy.this,exp.Column) and isinstance(copy.expression,exp.Literal):
        field,value=copy.this.name,copy.expression
        if field in TEXT and value.is_string:return frozenset([(field,value.this)])
        if field in INTEGERS and value.is_int:return frozenset([(field,int(value.this))])
    return frozenset([copy.sql(dialect='duckdb',identify=True)])


def native_projection(source):
    """Resolve unchanged columns and population through a single input path."""
    if isinstance(source,exp.Table):
        return (None,frozenset()) if source.name=='pitches' else None
    if not isinstance(source,Scope) or not (parent:=single_source(source)):return None
    select=source.expression
    if any(select.args.get(k) for k in ('distinct','limit','offset')):return None
    if not (binding:=native_projection(parent)):return None
    aliases,terms=binding
    if where:=select.args.get('where'):terms |= conditions(where.this,aliases)
    if len(select.expressions)==1 and select.expressions[0].is_star:return aliases,terms
    fields={}
    for item in select.expressions:
        column=item.unalias().unnest()
        if not isinstance(column,exp.Column) or item.is_star:return None
        name=column.name.casefold()
        if aliases is not None and name not in aliases:return None
        fields[item.alias_or_name.casefold()]=aliases[name] if aliases is not None else name
    return fields,terms


def additive_checks(tree,candidate):
    """Bind direct sums and means to exact sample sizes. Reuse explicit
    counts where available. Hidden operands are removed before registration.
    """
    if not isinstance(tree,exp.Select):return {}
    if tree.find(exp.GroupingSets,exp.Rollup):
        # An invisible bin can still be obtained by subtracting the
        # surviving bins from a subtotal.
        if (tree.find(exp.Having,exp.Limit,exp.Offset) or any(
                s.args.get('where') and s.find(exp.GroupingSets,exp.Rollup) and
                not s.args.get('group') for s in tree.find_all(exp.Select))):
            return {'subtotal':True}
        return {}
    scope=traverse_scope(tree)[-1]
    if len(scope.selected_sources)!=1 or scope.subquery_scopes:return {}
    if not (binding:=native_projection(next(iter(scope.selected_sources.values()))[1])):return {}
    aliases,base=binding
    measures={k:v for k,v in aliases.items() if v in REALS} if aliases is not None else {k:k for k in REALS}
    where=tree.args.get('where')
    if where:base |= conditions(where.this,aliases)
    specs={}
    hidden=[]
    outputs=[e.unalias().sql(dialect='duckdb',identify=True) for e in tree.expressions]
    for item in tree.expressions:
        for fn in item.find_all(exp.Avg,exp.Sum):
            call=fn.parent if isinstance(fn.parent,exp.Filter) else fn
            if isinstance(call.parent,exp.Window):continue
            measured=evidence(fn.this,measures)
            if measured is None:continue
            arg=measured.unnest()
            scope=base
            if isinstance(fn.parent,exp.Filter):
                scope |= conditions(fn.parent.expression.this,aliases)
            if isinstance(arg,exp.Case) and len(arg.args['ifs'])==1 and not arg.this:
                arm=arg.args['ifs'][0]
                if not isinstance(arg.args.get('default'),(type(None),exp.Null,exp.Literal)):continue
                scope |= conditions(arm.this,aliases)
                arg=arm.args['true'].unnest()
            if not isinstance(arg,exp.Column) or arg.name.casefold() not in measures:continue
            key=(measures[arg.name.casefold()],scope)
            if key in specs:continue
            count=exp.Count(this=measured)
            if isinstance(fn.parent,exp.Filter):
                count=exp.Filter(this=count,expression=fn.parent.expression.copy())
            rendered=count.sql(dialect='duckdb',identify=True)
            if rendered in outputs:
                specs[key]=outputs.index(rendered)
            else:
                marker=f'{MARK}_{len(hidden)}'
                if len(candidate.expressions)>=40 or any(i.name.casefold()==marker for i in tree.find_all(exp.Identifier)):
                    return None
                specs[key]=len(candidate.expressions)
                candidate.append('expressions',exp.alias_(count,marker))
                hidden.append(marker)
    grouped=bool(tree.args.get('group'))
    return dict(specs=specs,hidden=hidden,grouped=grouped,
                partial=grouped and any(tree.args.get(k) for k in ('having','limit','offset')))


def complementary_bins(seen,pending):
    """Disjoint equality bins can together reveal the last observation.

    Require identical years and all other predicates. Count each bin only
    once, regardless of aliases, duplicate reads or aggregate function.
    """
    affected={field for field,_ in pending}
    totals={}
    bins={}
    for samples in (seen,pending):
        for (field,n),entries in samples.items():
            if field not in affected:continue
            for period,terms,partial in entries:
                if partial:continue
                totals[field,period,terms]=n
                for term in terms:
                    if isinstance(term,tuple):
                        dimension,value=term
                        partition=(field,period,terms-{term},dimension)
                        bins.setdefault(partition,{})[value]=n
    return any(len(parts)>1 and totals.get(key[:3])==sum(parts.values())+1 for key,parts in bins.items())


def overlap(work,years,checks,out,withheld):
    """Check direct nested additive populations within and across SQL jobs.

    A complete larger estimate and an estimate for all but one of its
    measurements can expose that measurement, even when each passes alone.
    This is a narrow safeguard, not a guarantee for arbitrary derivations.
    """
    if checks.get('subtotal'):return True
    hidden=checks.get('hidden',[])
    if hidden and out['columns'][-len(hidden):]!=hidden:raise ValueError('invalid pitch sample markers')
    period=frozenset(years)
    pending={}
    for (field,terms),position in checks.get('specs',{}).items():
        sizes=[row[position] for row in out['rows']]
        if any(type(n) is not int or n<0 for n in sizes):raise ValueError('invalid pitch sample size')
        # Ordinary GROUP BY bins are disjoint. Their returned sum is a
        # subset of the input when HAVING or LIMIT can omit bins.
        total=sum(sizes)
        if total:pending.setdefault((field,total),set()).add((period,terms,checks['partial']))
        if checks['grouped']:
            for n in set(sizes)-{0}:
                pending.setdefault((field,n),set()).add((period,terms,True))
    if hidden:
        del out['columns'][-len(hidden):]
        for row in out['rows']:del row[-len(hidden):]
    if withheld or not pending:return False
    # Job computation can be parallel. Keep only predicate signatures and
    # cardinalities inside this execution. Never archive or project this map.
    lock,seen=work.metadata.setdefault('pitch_sample_checks',(Lock(),{}))
    with lock:
        if complementary_bins(seen,pending):return True
        for (field,n),entries in pending.items():
            larger=seen.get((field,n+1),set()) | pending.get((field,n+1),set())
            smaller=seen.get((field,n-1),())
            for period,terms,partial in entries:
                if any(not cut and period<=years and clauses<=terms for years,clauses,cut in larger):return True
                if not partial and any(years<=period and terms<=clauses for years,clauses,_ in smaller):return True
        for key,entries in pending.items():seen.setdefault(key,set()).update(entries)
    return False
