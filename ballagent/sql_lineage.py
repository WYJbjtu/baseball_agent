"""Native display lineage from the checked SQL AST, never from aliases or prose."""

MEASURES = {'release_speed':('pitch speed','mph'), 'release_spin_rate':('spin','rpm'),
            'launch_speed':('exit speed','mph'), 'hit_distance_sc':('hit distance','ft'),
            'plate_x':('plate x','ft'), 'plate_z':('plate z','ft'), 'launch_angle':('launch angle','°')}


# MEASURES also gates aggregate release from private extracts. Display metadata
# for a direct pitches query must not enlarge that permission.
DISPLAY_MEASURES = {
    **MEASURES,
    'pfx_x':('horizontal movement (catcher view)','ft'),
    'pfx_z':('vertical movement (catcher view)','ft'),
    # api_break_* scales need source validation; do not stamp an inferred unit.
    'release_pos_x':('release x','ft'), 'release_pos_y':('release y','ft'), 'release_pos_z':('release z','ft'),
    'release_extension':('release extension','ft'), 'effective_speed':('effective speed','mph'),
    'arm_angle':('arm angle','°'), 'spin_axis':('spin axis (0° = 360°)','°'),
    'bat_speed':('bat speed','mph'), 'swing_length':('swing length','ft'),
    'attack_angle':('attack angle','°'), 'attack_direction':('attack direction','°'),
    'swing_path_tilt':('swing path tilt','°'), 'hyper_speed':('adjusted exit speed','mph'),
    'intercept_ball_minus_batter_pos_x_inches':('intercept minus batter x','in'),
    'intercept_ball_minus_batter_pos_y_inches':('intercept minus batter y','in'),
}

# Retrosheet credits are participant totals. runs and against repeat across
# the team and must never be labelled additive at this grain.
LOG_TOTALS = {
    'pa':'batting PA', 'ab':'at bats', 'hits':'batting hits', 'home_runs':'home runs',
    'rbi':'RBI', 'batting_strikeouts':'batting strikeouts', 'outs':'pitching outs',
    'strikeouts':'pitching strikeouts', 'earned_runs':'earned runs', 'batters_faced':'batters faced',
}
BATTER_CREDITS = {'pa','ab','hits','home_runs','rbi','batting_strikeouts'}


def log_credit(aggregate):
    """Recognize only unchanged additive credits on a native participant row."""
    from sqlglot import exp
    if not isinstance(aggregate,exp.Sum):return
    field=aggregate.this
    if isinstance(field,exp.Coalesce):
        # These batting credits are non-null in the sealed Logs schema.
        # Pitching credits are nullable. Never reinterpret a missing outing.
        if (field.expressions!=[exp.Literal.number(0)] or not isinstance(field.this,exp.Column)
                or field.this.name not in BATTER_CREDITS):return
        field=field.this
    if isinstance(field,exp.Column) and field.name in LOG_TOTALS:return field.name


def row_version(tab, values, role=None):
    """Resolve separate rows (UNION) or separate measurements (CASE/FILTER)."""
    version=tab.get('version',{})
    empty={'dimensions':[], 'aggregate_columns':[]}
    if 'variants' in version:
        matches=[v for v in version['variants'] if all(k in values and values[k]==x for k,x in v['match'].items())
                 and ('annual_key' not in v or values.get(v['annual_key']) is not None)]
        version=matches[0] if len(matches)==1 else empty
    if choices:=version.get('role_bindings'):
        if not role and len(choices)==1:return next(iter(choices.values()))
        return choices.get(role,empty)
    return version


def id_columns(tab):
    """Only columns known to be player IDs in every arm qualify for directory labels."""
    version=tab.get('version',{})
    if 'dimensions' not in version:return {'pitcher','batter'}
    return set.intersection(*(set(v.get('identity_columns',v.get('role_columns',{}).values()))
                              for v in version.get('variants',[version])))


def condition_fields(predicate, allowed=None):
    """Only positive, conjunctive native predicates establish a role and split."""
    from sqlglot import exp
    from .sql_tools import FILTER_FIELDS
    if allowed is None:allowed=FILTER_FIELDS | {'pitcher','batter'}
    fields={}
    for term in predicate.flatten() if isinstance(predicate,exp.And) else [predicate]:
        if not isinstance(term,exp.EQ) or not isinstance(term.this,exp.Column) or term.this.name not in allowed:return None
        field=term.this.name;value=term.expression
        if not isinstance(value,exp.Literal) or not (value.is_int or value.is_string) or field in fields:return None
        fields[field]=int(value.this) if value.is_int else value.this
    return fields


def conditional_scope(fields):
    fields=fields.copy()
    roles=fields.keys() & {'pitcher','batter'}
    if len(roles)!=1:return None
    role=roles.pop();pid=fields.pop(role)
    if type(pid) is int and pid>0:return role,pid,fields


def nonnull_column(term):
    from sqlglot import exp
    test=term.this if isinstance(term,exp.Not) else term
    if (isinstance(test,exp.Is) and bool(test.args.get('negate'))!=isinstance(term,exp.Not)
            and isinstance(test.expression,exp.Null) and isinstance(test.this,exp.Column)):
        return test.this


def counted_field(predicate):
    """COUNT(1) under X IS NOT NULL measures X, not every row in the group."""
    from sqlglot import exp
    terms=list(predicate.flatten()) if isinstance(predicate,exp.And) else [predicate]
    targets=[(i,c) for i,t in enumerate(terms) if (c:=nonnull_column(t)) is not None]
    if len(targets)!=1:return None
    i,column=targets[0]
    rest=terms[:i]+terms[i+1:]
    return column,exp.and_(*rest) if rest else None


def role_bindings(out, scopes):
    # Select only the measurements and matching non-null counts established by
    # this predicate. Neither an unrelated rate nor the other role can hitchhike.
    choices={}
    for role,pid,filters in scopes.values():
        if any((other,scope)!=(pid,filters) for key,other,scope in scopes.values() if key==role):continue
        metrics=[name for name,scope in scopes.items() if scope[0]==role]
        counts=list(dict.fromkeys(c for name in metrics for c in out['samples'][name]))
        choices[role]={**{k:out[k] for k in ('dimensions','dimension_columns','season_column') if k in out},
                       'display_ids':{role:pid},'filters':filters,'aggregate_columns':metrics+counts,
                       'count_columns':counts,'pitch_samples':counts,
                       **{k:{n:out[k][n] for n in metrics} for k in ('units','measure_labels','samples')}}
        if circular:=[m for m in metrics if m in out.get('circular_columns',())]:
            choices[role]['circular_columns']=circular
    if choices:out['role_bindings']=choices


def projected_arm(arm, definitions):
    """Metadata only: follow a transparent projection of a single native SELECT.

    No joins, derived outer values, implicit star positions or shadowing. Keep
    the original measured expressions and predicates. Never run this tree.
    """
    from sqlglot import exp
    def plain(select):
        return (isinstance(select,exp.Select) and len(list(select.find_all(exp.Table)))==1
                and len(list(select.find_all(exp.Select)))==1 and not select.args.get('joins')
                and not any(a.columns for a in select.find_all(exp.TableAlias))
                and not any(e.is_star for e in select.expressions))
    if not plain(arm):return None
    relation=arm.find(exp.Table).name
    if relation=='pitches':return arm
    source=definitions.get(relation)
    if (not plain(source) or source.find(exp.Table).name!='pitches' or
            any(k not in ('from_','expressions','order','limit','offset') and value for k,value in arm.args.items())):
        return None
    columns={e.alias_or_name:e.unalias() for e in source.expressions}
    if not all(columns) or len({k.casefold() for k in columns})!=len(source.expressions):return None
    projected=[]
    for item in arm.expressions:
        field=item.unalias()
        if isinstance(field,exp.Column) and field.name in columns:field=columns[field.name]
        elif not isinstance(field,(exp.Null,exp.Literal)):return None
        projected.append(field.copy())
    result=source.copy();result.set('expressions',projected)
    return result


def variants(tree, bind):
    """Trace UNION ALL columns by position and a proven discriminator, not alias.

    An annual branch and a NULL-year subtotal may share a literal tag. They
    remain distinct, and a subtotal never supplies a point on a trend.
    """
    from sqlglot import exp
    if not isinstance(tree,exp.Union):return None
    def arms(node):
        if isinstance(node,exp.Union) and not node.args.get('distinct') and not node.args.get('by_name'):
            yield from arms(node.this)
            yield from arms(node.expression)
        else:yield node
    branches=list(arms(tree))
    if not all(isinstance(b,exp.Select) for b in branches):return None
    names=[e.alias_or_name for e in branches[0].expressions]
    if (not all(names) or len(set(n.casefold() for n in names))!=len(names) or
            any(len(b.expressions)!=len(names) for b in branches)):return None
    definitions={cte.alias:cte.this for cte in tree.ctes}
    if any(cte.args['alias'].columns for cte in tree.ctes):return None
    if len({k.casefold() for k in definitions})!=len(tree.ctes):return None
    projections=[projected_arm(b,definitions) for b in branches]
    if any(p is None for p in projections):return None
    tags=[]
    for i,name in enumerate(names):
        labels=[b.expressions[i].unalias() for b in projections]
        if all(isinstance(x,exp.Literal) and x.is_string for x in labels):
            tags.append((name,[x.this for x in labels]))
    if tags:
        bindings=[]
        for branch in projections:
            copy=branch.copy()
            copy.set('expressions',[exp.alias_(e.unalias(),name) for e,name in zip(copy.expressions,names,strict=True)])
            bindings.append(bind(copy))
        for discriminator,labels in sorted(tags,key=lambda t:-len(set(t[1]))):
            tagged=[{'match':{discriminator:label},**v} for label,v in zip(labels,bindings,strict=True)]
            for label in set(labels):
                same=[i for i,s in enumerate(labels) if s==label]
                if len(same)==1:continue
                annual=[i for i in same if 'season_column' in tagged[i]]
                if len(same)!=2 or len(annual)!=1:break
                year=tagged[annual[0]]['season_column']
                pooled=next(i for i in same if i not in annual)
                total=projections[pooled]
                if (total.args.get('group') or not total.find(exp.AggFunc) or
                        not isinstance(total.expressions[names.index(year)].unalias(),exp.Null)):break
                tagged[annual[0]]['annual_key']=year
                tagged[pooled]['match'][year]=None
                tagged[pooled]['pooled_key']=year
            else:return {'dimensions':[], 'aggregate_columns':[], 'variants':tagged}
    return {'dimensions':[], 'aggregate_columns':[],
            'binding_warning':'Unlabelled UNION: check each arm by position. Column names come from the first arm only; do not compare unlike measures.'}


def grouping_keys(tree):
    """Show changes of grain in multi-stage methods, not inferred row uniqueness."""
    from sqlglot import exp
    groups=[]
    for group in tree.find_all(exp.Group):
        select=group.parent
        if not isinstance(select,exp.Select) or any(k!='expressions' and v for k,v in group.args.items()):return []
        keys=[]
        for key in group.expressions:
            if key.is_int and 1<=int(key.this)<=len(select.expressions) and not any(e.is_star for e in select.expressions):
                key=select.expressions[int(key.this)-1].unalias()
            if isinstance(key,exp.Column):keys.append(key.sql())
            elif isinstance(key,exp.Extract) and isinstance(key.expression,exp.Column):keys.append(key.sql())
            else:return []  # don't partially describe a compound grouping
        groups.append(keys)
    return groups if len(groups)>1 and sum(len(k) for g in groups for k in g)<=320 else []


def _mart_credit(relation, column):
    """Season credit lineage for display, never a release rule.

    Resolve at the native relation. Strikeouts change perspective across
    relations and a numeric dimension or precomputed rate is not additive.
    """
    from . import mart_catalog as mart
    if relation == 'player_batting_seasons':
        if column in mart.BATTING or column in ('singles', 'total_bases'):
            return 'batter'
    elif relation == 'player_pitching_seasons':
        if column in mart.PITCHING or column in ('games', 'starts', 'relief', 'wins', 'losses', 'saves'):
            return 'pitcher'
    elif relation == 'club_seasons':
        if column in mart.BATTING or column in ('singles', 'total_bases'):
            return 'batter'
        if column in mart.TEAM_PITCHING:
            return 'pitcher'


def ratio_components(tree, *, arithmetic_only=False):
    """Bind projected operands of explicit count ratios. No metric inference.

    Equality includes FILTER/CASE, qualifiers and all conditions, not aliases or
    coincident values. A decimal multiplier also avoids PG integer division.
    """
    from sqlglot import exp
    from .foundation_catalog import FIELDING_TOTALS, TOTALS, RELATIONS
    if not isinstance(tree,exp.Select) or any(e.is_star for e in tree.expressions):return {}
    direct=not tree.find(exp.Subquery,exp.Window,exp.With) and len(list(tree.find_all(exp.Table)))==1
    if not direct and not arithmetic_only:return {}
    names=[e.alias_or_name.casefold() for e in tree.expressions if e.alias_or_name]
    if len(names)!=len(set(names)):return {}
    counts={}
    for e in tree.expressions:
        value=e.unalias()
        agg=value.this if isinstance(value,exp.Filter) else value
        if not e.alias:continue
        # Native observed totals, not similarly named model-defined columns.
        relation=tree.find(exp.Table).name if direct else None
        total=(direct and isinstance(agg,exp.Sum) and isinstance(agg.this,exp.Column)
               and agg.this.name in RELATIONS.get(relation,())
               and (agg.this.name in (LOG_TOTALS if relation=='logs' else FIELDING_TOTALS if relation=='fielding' else TOTALS.split())
                    or _mart_credit(relation,agg.this.name))
               and not any(a.columns for a in tree.find_all(exp.TableAlias)))
        if total or isinstance(agg,(exp.Count,exp.CountIf)) or (isinstance(agg,exp.Sum) and isinstance(agg.this,exp.Case)
                and agg.this.args.get('default')==exp.Literal.number(0)
                and all(arm.args.get('true')==exp.Literal.number(1) for arm in agg.this.args['ifs'])):
            counts.setdefault(value,[]).append(e.alias)
    out={}
    for e in tree.expressions:
        ratio=e.unalias().unnest()
        if not e.alias or not isinstance(ratio,exp.Div):continue
        num,den=ratio.this,ratio.expression
        if isinstance(den,exp.Nullif) and den.expression==exp.Literal.number(0):den=den.this
        if isinstance(num,exp.Cast) and num.to.this.value=='DOUBLE':
            factor,term=exp.Literal.number('1.0'),num.this
        elif isinstance(num,exp.Mul):
            factor,term=num.this,num.expression
            if not isinstance(factor,exp.Literal):factor,term=term,factor
        elif ratio.args.get('typed') is False:  # DuckDB /, not PG integer division
            factor,term=exp.Literal.number('1.0'),num
        else:continue
        scales=('1.0','100.0','100') if ratio.args.get('typed') is False else ('1.0','100.0')
        if not isinstance(factor,exp.Literal) or factor.is_string or factor.this not in scales:continue
        if len(counts.get(term,()))==len(counts.get(den,()))==1 and term!=den:
            out[e.alias]={'numerator':counts[term][0],'denominator':counts[den][0],'multiplier':int(float(factor.this))}
    return out


def count_ratio_scale(expr):
    """Scale of a count/count expression, independently of whether counts are projected."""
    from sqlglot import exp
    ratio=expr.unalias().unnest()
    if not isinstance(ratio,exp.Div):return None
    num,den=ratio.this,ratio.expression
    if isinstance(den,exp.Nullif) and den.expression==exp.Literal.number(0):den=den.this
    factor=1
    if isinstance(num,exp.Cast) and num.to.this.value=='DOUBLE':num=num.this
    elif isinstance(num,exp.Mul) and num.this in (exp.Literal.number('1.0'),exp.Literal.number('100.0')):
        factor=int(float(num.this.this));num=num.expression
    elif ratio.args.get('typed') is not False:return None  # possible integer division
    if all(isinstance(v.this if isinstance(v,exp.Filter) else v,(exp.Count,exp.CountIf)) for v in (num,den)):
        return factor


def _per_nine(value,cols,relation):
    """Only the same projected, unrounded K or ER and credited outs."""
    from sqlglot import exp
    if not isinstance(value,exp.Div) or not isinstance(value.this.unnest(),exp.Mul):return
    num,den=value.this.unnest(),value.expression.unnest()
    if isinstance(den,exp.Nullif) and den.expression==exp.Literal.number(0):den=den.this
    factor,term=num.this,num.expression
    if not isinstance(factor,exp.Literal):factor,term=term,factor
    strikeouts='pitching_strikeouts' if relation=='club_seasons' else 'strikeouts'
    if (not isinstance(factor,exp.Literal) or factor.is_string or factor.this not in ('27.0','27')
            or factor.this=='27' and value.args.get('typed') is not False
            or not all(isinstance(a,exp.Sum) and isinstance(a.this,exp.Column) for a in (term,den))
            or den.this.name!='outs' or term.this.name not in ('earned_runs',strikeouts)):return
    a,b=([k for k,v in cols.items() if v==expr] for expr in (term,den))
    if len(a)==len(b)==1:
        return dict(label='K / 9 IP' if term.this.name==strikeouts else 'ER / 9 IP',
                    counts=dict(numerator=a[0],denominator=b[0],multiplier=27),credit_role='pitcher')


def _credit_share(relation,num,den):
    """Subset relationships of native nonnegative credits at the same grain.

    Check physical operands, including any per-aggregate predicates. Unlike a
    share, a ratio such as strikeouts per walk can legitimately exceed one.
    """
    from sqlglot import exp
    if isinstance(num,exp.Filter) and isinstance(den,exp.Filter) and num.expression==den.expression:
        num,den=num.this,den.this
    if not all(isinstance(n,exp.Sum) and isinstance(n.this,exp.Column) for n in (num,den)):
        return False
    if relation=='logs':
        subsets={'pa':{'hits','ab','home_runs','batting_strikeouts'},
                 'ab':{'hits','home_runs','batting_strikeouts'},'hits':{'home_runs'},
                 'batters_faced':{'strikeouts'}}
    elif relation in ('player_batting_seasons','club_seasons','player_pitching_seasons'):
        subsets={'pa':{'hits','ab','home_runs','strikeouts','walks','hbp'},
                 'ab':{'hits','home_runs'},'hits':{'home_runs','doubles','triples','singles'},
                 'batters_faced':{'pitching_strikeouts' if relation=='club_seasons' else 'strikeouts'}}
    elif relation in ('plate_appearances','appearances','player_seasons','team_seasons'):
        subsets={'completed_pa':{'hits','at_bats','walks','strikeouts'},
                 'at_bats':{'hits','strikeouts'},'pitch_rows':{'automatic_rows'}}
    else:return False
    return num.this.name in subsets.get(den.this.name,())


def _outing_role(term):
    from sqlglot import exp
    if (isinstance(term,(exp.EQ,exp.GT,exp.GTE)) and isinstance(term.this,exp.Column)
            and term.this.name=='pitcher_order'):
        return {(exp.EQ,'1'):'Starter',(exp.GT,'1'):'Relief',(exp.GTE,'2'):'Relief'}.get(
            (type(term),term.expression.sql()))


def _explicit_mean(value, cols):
    """Display equivalence only. Require the native non-null sample as an output."""
    from sqlglot import exp
    ratio=value.unnest()
    if not isinstance(ratio,exp.Div) or ratio.args.get('typed') is not False:return
    total,count=ratio.this.unnest(),ratio.expression.unnest()
    if isinstance(count,exp.Nullif) and count.expression==exp.Literal.number(0):count=count.this.unnest()
    if not (isinstance(total,exp.Sum) and isinstance(total.this,exp.Column)
            and isinstance(count,exp.Count) and not count.expressions and count.this==total.this):return
    field=total.this.name
    if field not in DISPLAY_MEASURES or field=='spin_axis':return
    sample=next((k for k,v in cols.items() if v==count),None)
    if sample is None:return
    title,unit=DISPLAY_MEASURES[field]
    metric=dict(label='mean '+title,unit=unit,quantity='avg:'+field,sample=sample)
    if witness:=next((k for k,v in cols.items() if v==total),None):metric['sum_column']=witness
    return metric


def measured_projection(tree, inputs, result):
    """A slice of a measured relation may keep its meaning, never acquire it.

    No relabelling, re-aggregation, joins, Python, or private ancestors. Check
    actual row membership too, so re-import/conversion can't change a value.
    This does not authorize release, a player card, or a new population.
    """
    from sqlglot import exp
    if len(inputs)!=1 or not isinstance(tree,exp.Select):return {}
    ref,parent=next(iter(inputs.items()));version=parent['version']
    binding=version.get('statistical')
    if (not binding or parent.get('local_only') or parent['inputs'] or parent['source'] not in ('parquet','postgres')
            or version.get('spatial') or version.get('variants') or version.get('binding_warning')
            or len(list(tree.find_all(exp.Table)))!=1 or tree.find(exp.Table).name!=ref
            or any(alias.columns for alias in tree.find_all(exp.TableAlias))
            or any(v for k,v in tree.args.items() if k not in ('expressions','from_','where','limit','order','offset'))
            or tree.find(exp.Window,exp.Subquery,exp.AggFunc)):return {}
    fields=result['columns']
    if any(not isinstance(e,exp.Column) for e in tree.expressions):
        if not (len(tree.expressions)==1 and isinstance(star:=tree.expressions[0],exp.Star)
                and not any(star.args.values()) and fields==parent['columns']):return {}
    elif [e.name for e in tree.expressions]!=fields:return {}
    if (len({k.casefold() for k in fields})!=len(fields) or not set(fields)<=set(parent['columns'])
            or not binding['groups'].keys()<=set(fields)):return {}
    metrics={}
    for name,m in binding['metrics'].items():
        counts=m.get('counts')
        if name not in fields or m.get('sample',name) not in fields or m.get('sum_column',name) not in fields:continue
        if counts and not {counts['numerator'],counts['denominator']}<=set(fields):continue
        metrics[name]=m
    if not metrics:return {}
    indices=[parent['columns'].index(k) for k in fields]
    members={tuple(row[j] for j in indices) for row in parent['rows']}
    if not all(tuple(row) in members for row in result['rows']):return {}
    clauses=[*binding['clauses'],*(tree.args[k].sql() for k in ('where','order','limit','offset') if tree.args.get(k))]
    if sum(map(len,clauses))>560:return {}
    keep={'filters','source_spans_not_census','relations','population_checks'}
    out={k:version[k] for k in keep if k in version}
    for key in ('measure_labels','units','samples','identity_columns','club_columns','ratio_components'):
        if items:={k:v for k,v in version.get(key,{}).items() if k in metrics or k in binding['groups']}:out[key]=items
    if 'samples' in out:
        out['samples']={k:[n for n in names if n in fields] for k,names in out['samples'].items()}
    if (season:=version.get('season_column')) in fields:out['season_column']=season
    if ranks:=[k for k in version.get('rank_columns',()) if k in fields]:
        out['rank_columns']=ranks
        if order:={k:m for k,m in version.get('rank_order',{}).items() if k in ranks and m['column'] in fields}:
            out['rank_order']=order
    return dict(out,projection_of={'source':parent['source'],'digest':parent['digest'],'rows':len(parent['rows'])},
                statistical=dict(binding,metrics=metrics,clauses=clauses),dimensions=list(binding['groups']))


def shortlist_binding(tree, inputs, result):
    """A positive IN over one retained identity set cannot multiply credits.

    Bind statistics only on the primary aggregate. Do not inherit the
    earlier table's periods, roles, positions or candidate eligibility.
    """
    from sqlglot import exp
    from .sql_tools import where_terms
    if (len(inputs)!=1 or not isinstance(tree,exp.Select) or tree.find(exp.Join,exp.With,exp.Union)
            or len(list(tree.find_all(exp.Subquery)))!=1 or any(a.columns for a in tree.find_all(exp.TableAlias))):
        return
    ref,parent=next(iter(inputs.items()))
    if (parent.get('local_only') or parent.get('inputs') or parent.get('source')!='parquet'
            or not parent.get('digest') or 'dimensions' not in parent.get('version',{})):return
    term=next((t for t in where_terms(tree) if isinstance(t,exp.In) and t.args.get('query')),None)
    if (not term or not isinstance(term.this,exp.Column)
            or term.this.name not in ('pitcher','batter','player_id')):return
    query=term.args['query'].this
    if (not isinstance(query,exp.Select) or not query.args.get('from_')
            or not isinstance(source:=query.args['from_'].this,exp.Table) or source.name!=ref
            or any(v for k,v in query.args.items() if k not in ('from_','expressions','distinct'))
            or len(query.expressions)!=1 or not isinstance(key:=query.expressions[0],exp.Column)
            or key.table not in ('',source.alias_or_name) or key.name not in id_columns(parent)):return
    native=[t.copy() for t in where_terms(tree) if t!=term]
    primary=tree.copy()
    primary.set('where',exp.Where(this=exp.and_(*native)) if native else None)
    b=display_bindings(primary).get('statistical')
    if not b or term.this.name not in b['groups'].values():return
    column=next(k for k,v in b['groups'].items() if v==term.this.name)
    if column not in result['columns'] or key.name not in parent['columns']:return
    pos=result['columns'].index(column)
    i=parent['columns'].index(key.name)
    ids={r[i] for r in parent['rows'] if type(r[i]) is int and r[i]>0}
    if not all(type(row[pos]) is int and row[pos] in ids for row in result['rows']):return
    clauses=[*b['clauses'],f'Participants restricted to {ref}.{key.name}']
    if sum(map(len,clauses))<=560:
        return dict(b,clauses=clauses,shortlist=True)


def _selected_game_order(tree):
    """Link a native Logs game lookup to original hitters, by game AND club."""
    from sqlglot import exp
    from .sql_tools import where_terms
    if (not tree.ctes or len({c.alias.casefold() for c in tree.ctes})!=len(tree.ctes)
            or len(list(tree.find_all(exp.Select)))!=len(tree.ctes)+1
            or not isinstance(lookup:=tree.ctes[0].this,exp.Select)
            or not lookup.args.get('from_') or lookup.args.get('joins')
            or not isinstance(source:=lookup.args['from_'].this,exp.Table) or source.name!='logs'
            or not tree.args.get('joins')):return
    distinct=lookup.args.get('distinct')
    if distinct:
        if distinct.args.get('on') or lookup.args.get('group'):return
    elif not lookup.args.get('group'):return
    join=tree.args['joins'][0]
    game,logs=tree.args['from_'].this,join.this
    if not isinstance(logs,exp.Table) or join.side or join.method or join.kind not in ('','INNER'):return
    if game.name=='logs':game,logs=logs,game
    if logs.name!='logs' or game.name!=tree.ctes[0].alias:return
    g,l=game.alias_or_name,logs.alias_or_name
    if g.casefold()==l.casefold():return
    def fields(node):
        group=node.args.get('group')
        keys=group.expressions if group else []
        return {c.name:c.table for i,e in enumerate(node.expressions,1)
                if isinstance(c:=e.unalias(),exp.Column) and c.name==e.output_name
                and (not group or c in keys or exp.Literal.number(i) in keys)}
    for node in (tree,*(c.this for c in tree.ctes)):
        if (not isinstance(node,exp.Select) or any(e.is_star for e in node.expressions)
                or len({e.output_name.casefold() for e in node.expressions})!=len(node.expressions)):return
        if group:=node.args.get('group'):
            if any(v for k,v in group.args.items() if k!='expressions'):return
            for key in group.expressions:
                if key.is_int and 1<=int(key.this)<=len(node.expressions):
                    key=node.expressions[int(key.this)-1].unalias()
                if not isinstance(key,exp.Column):return
    game_fields={'gid','team','game_date','game_pk','game_number','game_type','opponent','is_home'}
    player_fields={'lineup_slot','player_id','retro_id','is_dh','lineup_order'}
    for node in (lookup,tree):
        if any(isinstance(e.this,exp.Column) and e.this.name in game_fields|player_fields
               and e.this.name!=e.output_name for e in node.expressions):return
    physical={k for k,v in fields(lookup).items() if k in game_fields and v in ('',source.alias_or_name)}
    if 'gid' not in physical or distinct and len(physical)!=len(lookup.expressions):return
    # Extra score columns must come from a separate side of a LEFT JOIN.
    # Trace just its native grouped game key. No score or count is a
    # measured player field, even when the join is one-to-one.
    def by_game(edge,owner,other):
        on=edge.args.get('on')
        return (not edge.method and isinstance(on,exp.EQ)
                and all(isinstance(c,exp.Column) and c.name=='gid' for c in (on.this,on.expression))
                and {on.this.table,on.expression.table}=={owner,other} and owner.casefold()!=other.casefold())
    scores={}
    for cte in tree.ctes[1:]:
        node=cte.this
        if (not node.args.get('group') or not node.args.get('from_')
                or not isinstance(origin:=node.args['from_'].this,exp.Table)
                or origin.name not in scores.keys()|{'logs'} or fields(node).get('gid') not in ('',origin.alias_or_name)):return
        for edge in node.args.get('joins',[]):
            if (not isinstance(edge.this,exp.Table) or edge.this.name!=game.name
                    or edge.side or edge.kind not in ('','INNER')
                    or not by_game(edge,origin.alias_or_name,edge.this.alias_or_name)):return
        scores[cte.alias]=len(node.args['group'].expressions)==1
    owners={g.casefold(),l.casefold()}
    for edge in tree.args['joins'][1:]:
        if (edge.side!='LEFT' or edge.kind not in ('','OUTER') or not isinstance(edge.this,exp.Table)
                or not scores.get(edge.this.name) or edge.this.alias_or_name.casefold() in owners
                or not by_game(edge,g,edge.this.alias_or_name)):return
        owners.add(edge.this.alias_or_name.casefold())
    literals={}
    for term in where_terms(lookup):
        if (isinstance(term,exp.EQ) and isinstance(a:=term.this,exp.Column)
                and a.table in ('',source.alias_or_name) and a.name in ('team','opponent','game_type')
                and term.expression.is_string):
            if a.name in literals:return
            literals[a.name]=term.expression.this
    matched=set();scope={}
    on=join.args.get('on')
    for term in [*(on.flatten() if isinstance(on,exp.And) else (on,)),*where_terms(tree)]:
        if not isinstance(term,exp.EQ) or not isinstance(a:=term.this,exp.Column):return
        b=term.expression
        if (isinstance(b,exp.Column) and a.name==b.name and {a.table,b.table}=={g,l} and a.name in physical):
            matched.add(a.name)
        elif a.table==l and a.name=='lineup_order' and b==exp.Literal.number(1):
            scope['lineup_order']=1
        elif (a.table==l and a.name in ('team','opponent','game_type') and b.is_string and a.name not in scope
              and literals.get(a.name,b.this if a.name=='game_type' else None)==b.this):
            scope[a.name]=b.this
        else:return
    if 'gid' not in matched or 'team' not in matched|scope.keys() or 'lineup_order' not in scope:return
    groups={k:k for k,owner in fields(tree).items() if
            owner==g and k in physical or owner==l and k in game_fields|player_fields}
    if not {'gid','team','game_date','lineup_slot','player_id'}<=groups.keys()|scope.keys():return
    if any(e.output_name.casefold() in game_fields|player_fields and e.output_name not in groups
           for e in tree.expressions):return
    return dict(grain='logs',groups=groups,scope=scope,metrics={},
                clauses=['Original Retrosheet starters matched to the selected game and club'])


def joined_order(tree):
    """Native starting slots only. Game joins can multiply batting credits.

    Use the logs side of each group, never a joined or computed identifier.
    The lineup compiler must still establish one game, team and nine unique
    original slots. No additional aggregate, label or chart rights follow.
    """
    from sqlglot import exp
    from .sql_tools import DIMENSIONS, GROUP_FIELDS, ID, where_terms
    if not isinstance(tree,exp.Select) or not tree.args.get('joins') or not tree.args.get('from_'):return
    base=tree.args['from_'].this
    group=tree.args.get('group')
    if (not isinstance(base,exp.Table) or not group or tree.args.get('distinct')
            or any(cte.alias.casefold()=='logs' for cte in tree.ctes)
            or tree.find(exp.Subquery) or any(a.columns for a in tree.find_all(exp.TableAlias))
            or any(v for k,v in group.args.items() if k!='expressions')):return
    if selected:=_selected_game_order(tree):return selected
    if base.name!='logs':return
    owner=base.alias_or_name
    for join in tree.args['joins']:
        other=join.this.alias_or_name
        on=join.args.get('on')
        if (not isinstance(join.this,exp.Table) or other.casefold()==owner.casefold()
                or join.side not in ('','LEFT') or join.kind not in ('','INNER')):return
        # Additional equalities may narrow a game, never substitute for its
        # key. Only the directly grouped logs side supplies starter identity.
        keys=set()
        for term in on.flatten() if isinstance(on,exp.And) else (on,):
            if (not isinstance(term,exp.EQ) or not isinstance(term.this,exp.Column)
                    or not isinstance(term.expression,exp.Column)
                    or {term.this.table,term.expression.table}!={owner,other}
                    or term.this.name!=term.expression.name):return
            keys.add(term.this.name)
        if not keys & {'game_pk','gid'} or keys-{'game_pk','gid','team','game_date','game_number','game_type'}:return
    columns={e.output_name:e.unalias() for e in tree.expressions}
    if (not all(ID.fullmatch(name) for name in columns)
            or len({k.casefold() for k in columns})!=len(tree.expressions)):return
    fields={'game_date','game_number','game_pk','gid','team','game_type','opponent','lineup_slot',
            'lineup_order','player_id','retro_id','is_dh','retro_team','retro_opponent','is_home'}
    groups={}
    for key in group.expressions:
        if key.is_int and 1<=int(key.this)<=len(columns):
            key=tree.expressions[int(key.this)-1].unalias()
        if not isinstance(key,exp.Column) or key.table!=owner or key.name not in fields:return
        matches=[name for name,column in columns.items() if column==key]
        if len(matches)!=1 or key.name in groups.values():return
        name=matches[0]
        if name!=key.name and name.casefold() in fields|DIMENSIONS|GROUP_FIELDS:return
        groups[name]=key.name
    scope={};clauses=['Native Retrosheet lineup keys selected through game joins']
    for term in where_terms(tree):
        if not (isinstance(term,exp.EQ) and isinstance(term.this,exp.Column) and term.this.table==owner):continue
        field=term.this.name;value=term.expression
        if field in scope:return
        if field=='game_date' and isinstance(value,exp.Cast) and value.to.this.value=='DATE':
            value=value.this
        if not isinstance(value,exp.Literal):continue
        if field in ('team','game_date','gid','game_type') and value.is_string:scope[field]=value.this
        elif field in ('game_number','game_pk','lineup_order') and value.is_int:scope[field]=int(value.this)
        else:continue
        clauses.append(term.sql())
    keys=set(groups.values())|scope.keys()
    if (not {'lineup_slot','player_id','team','lineup_order'}<=keys
            or scope.get('lineup_order',1)!=1 or sum(map(len,clauses))>560
            or not (keys & {'gid','game_pk'} or {'game_date','game_number'}<=keys)):return
    return dict(grain='logs',groups=groups,scope=scope,clauses=clauses,metrics={})


def proposal_batting(tree):
    """A position join can repeat a hitter on several candidate lists.

    For one proposed order, allow unchanged per-hitter values calculated
    BEFORE the join. Neither fielding experience nor the ranking formula
    becomes a batting measure. Repeated identities cannot enter one nine.
    """
    from sqlglot import exp
    from .identity import whole_source
    if (not isinstance(tree,exp.Select) or len(tree.ctes)!=3 or tree.find(exp.Subquery)
            or len(list(tree.find_all(exp.Join)))!=1 or any(a.columns for a in tree.find_all(exp.TableAlias))
            or not tree.args.get('from_') or not isinstance(final:=tree.args['from_'].this,exp.Table)
            or final.name!=tree.ctes[-1].alias
            or any(v for k,v in tree.args.items() if k not in ('from_','with_','expressions','where','order','limit','offset'))):
        return
    sources={c.alias:c.this for c in tree.ctes[:2]}
    ranked=tree.ctes[-1].this
    if (len(sources)!=2 or not isinstance(ranked,exp.Select) or not ranked.args.get('from_')
            or not ranked.args.get('joins') or ranked.args.get('group') or ranked.args.get('distinct')
            or any(e.is_star for e in ranked.expressions)):return
    projected=[e.output_name for e in ranked.expressions]
    if not all(projected) or len({c.casefold() for c in projected})!=len(projected):return
    if not (len(tree.expressions)==1 and whole_source(tree.expressions[0],final.alias_or_name)):
        # Explicit equivalent of SELECT *. A reordered or replaced column
        # must not silently inherit the inner expression's measurement.
        if (len(projected)!=len(tree.expressions) or
                any(not isinstance(e,exp.Column) or e.table not in ('',final.alias_or_name)
                    or e.name!=col for e,col in zip(tree.expressions,projected))):return
    join=ranked.args['joins'][0]
    a,b=ranked.args['from_'].this,join.this
    if not isinstance(a,exp.Table) or not isinstance(b,exp.Table) or {a.name,b.name}!=sources.keys():return
    if isinstance(sources[a.name],exp.Union):a,b=b,a
    on=join.args.get('on')
    if (not isinstance(sources[a.name],exp.Select) or not isinstance(sources[b.name],exp.Union)
            or join.side or join.kind not in ('','INNER') or join.method or not isinstance(on,exp.EQ)
            or not all(isinstance(c,exp.Column) and c.name=='player_id' for c in (on.this,on.expression))
            or {on.this.table,on.expression.table}!={a.alias_or_name,b.alias_or_name}
            or a.alias_or_name.casefold()==b.alias_or_name.casefold()):return
    if not any(isinstance(c:=e.unalias(),exp.Column) and e.alias_or_name==c.name=='player_id'
               and c.table in (a.alias_or_name,b.alias_or_name) for e in ranked.expressions):return
    binding=display_bindings(sources[a.name]).get('statistical')
    if not binding or binding['groups'] not in ({'player_id':'batter'},{'player_id':'player_id'}):return
    if binding['groups']['player_id']=='player_id' and binding['scope'].get('role')!='batter':return
    columns={c.name for e in ranked.expressions if isinstance(c:=e.unalias(),exp.Column)
             and c.table==a.alias_or_name and e.alias_or_name==c.name}
    metrics={k:m for k,m in binding['metrics'].items() if k in columns and m.get('sample',k) in columns
             and m.get('sum_column',k) in columns and (not m.get('counts')
             or all(m['counts'][name] in columns for name in ('numerator','denominator')))}
    if metrics:
        return dict(binding,metrics=metrics,clauses=[*binding['clauses'],
                    'Batting sample before the participant join. Totals do not split by defensive assignment.'])


def outing_binding(tree):
    """Classify a native pitching sample by the same game's unique log line.

    The sealed bridge is one-to-one on linked games and mapped players.
    Require all three keys and restrict the measured operands to the primary
    relation. In particular SUM(logs.earned_runs) after a pitch join would
    multiply the pitching line by the number of pitches.
    """
    from sqlglot import exp
    from .sql_tools import where_terms
    if (not isinstance(tree,exp.Select) or not tree.args.get('from_')
            or len(tree.args.get('joins',()))!=1 or tree.find(exp.With,exp.Subquery,exp.Union)
            or any(a.columns for a in tree.find_all(exp.TableAlias))):return
    join=tree.args['joins'][0]
    primary,logs=tree.args['from_'].this,join.this
    if not isinstance(primary,exp.Table) or not isinstance(logs,exp.Table):return
    if primary.name=='logs':primary,logs=logs,primary
    if (primary.name not in ('pitches','plate_appearances','appearances') or logs.name!='logs'
            or join.kind not in ('','INNER') or join.side or join.method):return
    alias,other=primary.alias_or_name,logs.alias_or_name
    if alias.casefold()==other.casefold():return
    keys=set()
    on=join.args.get('on')
    for term in on.flatten() if isinstance(on,exp.And) else (on,):
        if (not isinstance(term,exp.EQ) or not isinstance(term.this,exp.Column)
                or not isinstance(term.expression,exp.Column)
                or {term.this.table,term.expression.table}!={alias,other}):return
        pair={c.table:c.name for c in (term.this,term.expression)}
        keys.add((pair[alias],pair[other]))
    appearances=primary.name=='appearances'
    if keys!={('game_pk','game_pk'),('team' if appearances else 'pitching_team','team'),
              ('player_id' if appearances else 'pitcher','player_id')}:return
    native=[];role=None
    for term in where_terms(tree):
        if (isinstance(term,(exp.EQ,exp.GT,exp.GTE)) and isinstance(term.this,exp.Column)
                and term.this.table==other and term.this.name=='pitcher_order'):
            if role:return
            role=_outing_role(term)
            if not role:return
        else:native.append(term)
    if not role:return
    projected=tree.copy()
    projected.set('joins',None)
    projected.set('from_',exp.From(this=primary.copy()))
    projected.set('where',exp.Where(this=exp.and_(*native)) if native else None)
    if any(c.table!=alias for c in projected.find_all(exp.Column)):return
    b=display_bindings(projected).get('statistical')
    if (not b or appearances and b['scope'].get('role')!='pitcher'
            or ('player_id' if appearances else 'pitcher') not in set(b['groups'].values())|b['scope'].keys()):return
    clauses=[role+' outings · matched game, player and club in Daily Logs',*b['clauses']]
    if sum(map(len,clauses))<=560:
        return dict(b,joined=True,clauses=clauses,scope=dict(b['scope'],outing=role))


def projected_groups(tree, source, binding, positions, seen):
    """Follow one unchanged set of group keys and their measured operands."""
    from sqlglot import exp
    from .identity import whole_source
    from .sql_tools import COLUMNS, DIMENSIONS, GROUP_FIELDS, ID
    allowed={'with_','expressions','from_','where','order','limit','offset'}
    if any(v for k,v in tree.args.items() if k not in allowed):return
    owner=tree.args['from_'].this.alias_or_name
    def arithmetic(value):
        # A scalar calculated alongside the native columns leaves their
        # grain untouched. Never inherit a definition, metric or selection
        # right for the scalar itself. Exclude row-producing functions.
        operators=(exp.Add,exp.Sub,exp.Mul,exp.Div,exp.Neg,exp.Nullif,exp.Paren,
                   exp.Round,exp.Cast,exp.DataType,exp.DataTypeParam,
                   exp.Column,exp.Identifier,exp.Literal,exp.Null)
        return (all(isinstance(node,operators) for node in value.walk())
                and all(c.name in source and c.table in ('',owner) for c in value.find_all(exp.Column)))
    reserved=seen | set(COLUMNS) | DIMENSIONS | GROUP_FIELDS | {'year'}
    mapping={};windows={};names=[]
    for e in tree.expressions:
        value=e.unalias()
        if whole_source(e,owner):
            if mapping:return
            mapping={k:k for k in source}
            names.extend(source)
            continue
        name=e.alias_or_name
        if not ID.fullmatch(name):return
        names.append(name)
        if isinstance(value,exp.Column) and value.name in source and value.table in ('',owner):
            if value.name in mapping:return
            if value.name in positions and name!=value.name:return
            if name!=value.name and name.casefold() in reserved:
                if name not in ('season','year') or binding['groups'].get(value.name) not in ('game_year','season'):return
            mapping[value.name]=name
        elif e.alias and name.casefold() not in reserved:
            # Auxiliary calculations cannot bind a value, denominator or
            # identity. An ordinal may select rows with its definition shown.
            if isinstance(value,exp.Window) and isinstance(value.this,(exp.Rank,exp.DenseRank,exp.RowNumber)):
                windows[name]=e
            elif not (value.find(exp.Window) or isinstance(value,exp.Case) and not value.find(exp.AggFunc)
                      or arithmetic(value)):return
        else:return
    if len({n.casefold() for n in names})!=len(names) or not binding['groups'].keys()<=mapping.keys():return
    groups={mapping[k]:v for k,v in binding['groups'].items()}
    metrics={}
    for key,metric in binding['metrics'].items():
        if key not in mapping:continue
        if sample:=metric.get('sample'):
            if sample not in mapping:continue
            metric=dict(metric,sample=mapping[sample])
        if total:=metric.get('sum_column'):
            if total not in mapping:continue
            metric=dict(metric,sum_column=mapping[total])
        if counts:=metric.get('counts'):
            a,b=counts['numerator'],counts['denominator']
            if a not in mapping or b not in mapping:continue
            metric=dict(metric,counts=dict(counts,numerator=mapping[a],denominator=mapping[b]))
        metrics[mapping[key]]=metric
    if not metrics:return
    clauses=list(binding['clauses'])
    for window in windows.values():
        for c in window.find_all(exp.Column):
            if c.table not in ('',owner) or not (definition:=source.get(c.name)):return
            if definition!=c.name and definition not in clauses:clauses.append(definition)
        clauses.append(window.sql())
    # A projected rank can be compared with a scalar cutoff from the same
    # ranked CTE, including ties. An unprojected ordinal is still explained
    # by the window definition above. Neither rank becomes a measurement.
    cutoff=set()
    if (where:=tree.args.get('where')) and (lookup:=where.find(exp.Subquery)):
        from .sql_tools import where_terms
        test=lookup.parent
        sub=lookup.this
        if (not isinstance(test,(exp.EQ,exp.LTE,exp.GTE,exp.LT,exp.GT)) or test.expression is not lookup
                or test not in where_terms(tree) or not isinstance(test.this,exp.Column)
                or test.this.table not in ('',owner) or test.this.name not in positions
                or not isinstance(sub,exp.Select) or len(sub.expressions)!=1
                or any(v for k,v in sub.args.items() if k not in ('from_','expressions','where'))
                or not sub.args.get('from_') or not isinstance(base:=sub.args['from_'].this,exp.Table)
                or base.name!=tree.args['from_'].this.name
                or not isinstance(agg:=sub.expressions[0],(exp.Min,exp.Max))
                or not isinstance(agg.this,exp.Column) or agg.this.name!=test.this.name
                or agg.expressions or not where_terms(sub)):return
        for term in where_terms(sub):
            if (not isinstance(term,exp.EQ) or not isinstance(term.this,exp.Column)
                    or not term.expression.is_int or term.this.name not in positions):return
        if any(c.table not in ('',base.alias_or_name) for c in sub.find_all(exp.Column)):return
        cutoff=set(positions)
    positions=(positions & mapping.keys())|windows.keys()
    explained=groups.keys()|metrics.keys()|positions
    for key in ('where','order','limit','offset'):
        if key=='order' and not (tree.args.get('limit') or tree.args.get('offset')):continue
        if clause:=tree.args.get(key):
            # A hidden expression used to select points would leave the
            # displayed population unexplained, even with correct values.
            if any(c.name not in explained and not (key=='where' and c.name in cutoff)
                   for c in clause.find_all(exp.Column)):return
            if key=='order' and any(term.this.is_int and not (
                    1<=int(term.this.this)<=len(names) and names[int(term.this.this)-1] in explained)
                    for term in clause.expressions):return
            clauses.append(clause.sql())
    if sum(map(len,clauses))>560:return
    # A scalar or window sibling gets a name solely to detect collisions
    # in the next scope. It cannot acquire a native definition on re-use.
    origins=dict.fromkeys(names)
    for k,name in mapping.items():
        if name==k:origins[name]=source[k]
    return origins,dict(binding,groups=groups,metrics=metrics,clauses=clauses),positions,seen|{k.casefold() for k in names}


def grouped_projection(tree, base, out):
    """Follow a linear chain of projections from one physical aggregation."""
    native=display_bindings(base)
    if not (binding:=native.get('statistical')):return
    source={e.alias_or_name:e.sql() for e in base.expressions}
    state=source,binding,set(native.get('rank_columns',())),{k.casefold() for k in source}
    for node in [*(c.this for c in tree.ctes[1:]),tree]:
        if not (state:=projected_groups(node,*state)):return
    out['statistical']=state[1]


def statistical_binding(tree, out):
    """One physical aggregate, optionally followed by a projection.

    Keep the actual grouping and formula, not the spelling of an output
    alias. This is only display metadata; it never authorizes SQL or release.
    """
    from sqlglot import exp
    from . import metric_labels
    from .foundation_catalog import DERIVED, FIELDING_TOTALS, TOTALS, RELATIONS
    from .sql_tools import COLUMNS, DIMENSIONS, GROUP_FIELDS, ID, where_terms
    if (not isinstance(tree,exp.Select) or tree.find(exp.Join,exp.Union)
            or any(a.columns for a in tree.find_all(exp.TableAlias))):return
    if not tree.args.get('from_') or tree.args.get('distinct') or out.get('role_bindings'):return
    # A scalar lookup in a top-level date predicate only filters the outer
    # participant rows. Preserve their native start keys, never attribute
    # measures or any of the inner scope to the resulting order.
    lookup=tree.find(exp.Subquery)
    if lookup and tree.ctes:
        if (len(list(tree.find_all(exp.Subquery)))!=1 or not tree.args.get('where')
                or tree.args['where'].find(exp.Subquery) is not lookup):return
    elif lookup:
        predicate=lookup.parent
        if (tree.ctes or tree.args['from_'].this.name!='logs'
                or len(list(tree.find_all(exp.Subquery)))!=1
                or not isinstance(predicate,exp.EQ) or predicate.expression is not lookup
                or not isinstance(predicate.this,exp.Column) or predicate.this.name!='game_date'
                or predicate not in where_terms(tree)):return
    base=tree
    if tree.ctes:
        if (len({cte.alias.casefold() for cte in tree.ctes})!=len(tree.ctes)
                or len(list(tree.find_all(exp.Select)))!=len(tree.ctes)+1+int(bool(lookup))):return
        for cte,node in zip(tree.ctes,[*(c.this for c in tree.ctes[1:]),tree],strict=True):
            if (not isinstance(node,exp.Select) or not node.args.get('from_')
                    or node.args['from_'].this.name!=cte.alias):return
        base=tree.ctes[0].this
        if not base.args.get('from_') or base.args.get('distinct'):return
        if base.args.get('group'):return grouped_projection(tree,base,out)
        if lookup or len(tree.ctes)!=1:return
        # A filtered native projection can introduce a verified season
        # key, never substitute another field behind a native name.
        for e in base.expressions:
            if isinstance(e,exp.Column) or isinstance(e,exp.Star) and not any(e.args.values()):continue
            if not e.alias or e.alias in COLUMNS or e.alias!=out.get('season_column'):return
    relation=base.args['from_'].this.name
    if relation not in ('pitches',*RELATIONS):return
    fields=set(COLUMNS if relation=='pitches' else RELATIONS[relation])
    cols={e.alias_or_name:e.unalias() for e in tree.expressions}
    if (len(cols)!=len(tree.expressions) or len({n.casefold() for n in cols})!=len(cols)
            or not all(ID.fullmatch(n) for n in cols) or any(e.is_star for e in tree.expressions)):return
    group=tree.args.get('group')
    if group and any(v for k,v in group.args.items() if k!='expressions'):return
    # Require every grouping dimension to survive the projection. A hidden
    # split makes it impossible to assign even a unique-looking point.
    def annual_cast(value):
        if isinstance(value,exp.Cast) and value.to.this.value in ('INT','BIGINT'):
            key=value.this
            if (isinstance(key,exp.Column) and key.name in ('season','game_year')
                    or isinstance(key,(exp.Year,exp.Extract))):return key
        return value
    groups={}
    for key in group.expressions if group else ():
        if key.is_int and 1<=int(key.this)<=len(cols):
            name=list(cols)[int(key.this)-1]
        else:
            matches=[k for k,v in cols.items() if v==key or annual_cast(v)==key
                     or isinstance(key,exp.Column) and not key.table and k==key.name]
            if len(matches)!=1:return
            name=matches[0]
        value=annual_cast(cols[name])
        if isinstance(value,exp.Column) and value.name in fields & (DIMENSIONS|GROUP_FIELDS) and value.name!='player_name':
            field=value.name
        elif name==out.get('season_column') and relation=='pitches':field='season'
        elif (isinstance(value,exp.Extract) and value.this.name.upper()=='YEAR'
              and isinstance(value.expression,exp.Column) and value.expression.name=='game_date'):field='season'
        elif isinstance(value,exp.Year) and isinstance(value.this,exp.Column) and value.this.name=='game_date':field='season'
        else:return
        alias=(field in ('season','game_year') and name in ('season','year')
               or field in ('pitcher','batter') and name=='player_id')
        if field in groups.values() or name in ('pitcher','batter','player_id','game_year','season','year') and name!=field and not alias:return
        groups[name]=field
    # Retrosheet participant keys include game identifiers, opposing club,
    # slots and substitution flags. All are checked against native columns.
    # Existing column and component byte limits also bound these groups.
    if (relation!='logs' and len(groups)>5) or {'game_year','season'}<=set(groups.values()):return
    scope={}
    for term in where_terms(base)+(where_terms(tree) if tree is not base else []):
        if relation=='logs' and (role:=_outing_role(term)):
            scope['outing']=role
        if not (isinstance(term,exp.EQ) and isinstance(term.this,exp.Column)
                and term.this.name in fields & (DIMENSIONS|GROUP_FIELDS)):continue
        value=term.expression
        if (term.this.name=='game_date' and isinstance(value,exp.Cast) and value.to.this.value=='DATE'
                and isinstance(value.this,exp.Literal) and value.this.is_string):
            from datetime import date
            try:scope['game_date']=date.fromisoformat(value.this.this).isoformat()
            except ValueError:pass
        elif isinstance(value,exp.Literal) and (value.is_int or value.is_string):
            scope[term.this.name]=int(value.this) if value.is_int else value.this
    # The true predicate and selection remain readable even for a derived
    # cohort. A LIMIT/OFFSET is not evidence of the size of the population.
    clauses=[]
    for node in ([base,tree] if tree is not base else [tree]):
        clauses.extend(e.sql() for e in node.expressions if e.alias in out.get('rank_columns',()))
        for key in ('where','having','order','limit','offset'):
            if key=='order' and not (node.args.get('limit') or node.args.get('offset')):continue
            if node.args.get(key):clauses.append(node.args[key].sql())
    if sum(map(len,clauses))>560:return
    metrics={}
    for name,value in cols.items():
        if name in groups or value.find(exp.Window) or len(value.sql())>300:continue
        used={c.name for c in value.find_all(exp.Column)}
        if used-fields or used & {'game_year','game_date','season'} and not isinstance(value,exp.Count):continue
        agg=value.this if isinstance(value,exp.Filter) else value
        predicate=value.expression.this if isinstance(value,exp.Filter) else None
        case=agg.this if isinstance(agg.this,exp.Case) else None
        flag=False
        if case and predicate is None and not case.this and len(case.args['ifs'])==1:
            term=case.args['ifs'][0]
            flag=(term.args['true']==exp.Literal.number(1) and case.args.get('default')==exp.Literal.number(0))
            if ((flag and isinstance(agg,(exp.Sum,exp.Avg))) or case.args.get('default') is None
                    or isinstance(case.args.get('default'),exp.Null)):
                predicate=term.this
        split=condition_fields(predicate,fields & (DIMENSIONS|GROUP_FIELDS)) if predicate is not None else None
        if name in out.get('units',{}):
            if name in out.get('circular_columns',()) or not out.get('samples',{}).get(name):continue
            metric=dict(label=out['measure_labels'][name],unit=out['units'][name],sample=out['samples'][name][0])
            arg=agg.this
            if isinstance(arg,exp.Case):arg=arg.args['ifs'][0].args['true']
            if isinstance(arg,exp.Column):
                op=agg.key
                if isinstance(agg,(exp.PercentileCont,exp.PercentileDisc)):
                    op+='('+agg.expression.sql()+')'
                metric['quantity']=op+':'+arg.name
        elif flag and isinstance(agg,(exp.Sum,exp.Avg)):
            # CASE ... ELSE 0 includes every input row, even a NULL tested
            # field. Never describe this as a share among measured rows.
            label='row count' if isinstance(agg,exp.Sum) else 'fraction of rows'
            metric=dict(label=label,quantity=label)
            if not split:
                metric.update(label='Qualifying rows' if isinstance(agg,exp.Sum) else 'Share of rows',custom=True)
            if isinstance(agg,exp.Avg):
                metric['unit']='fraction'
                witness=next((k for k,v in cols.items() if isinstance(v,exp.Count) and isinstance(v.this,exp.Star)),None)
                if witness:metric['sample']=witness
        elif isinstance(agg,exp.Count):
            metric=dict(label=metric_labels.count(relation, agg))
            if isinstance(agg.this,exp.Case) or predicate is not None and not split:
                metric['custom']=True
            if isinstance(agg.this,(exp.Star,exp.Column)) and not agg.expressions:metric['quantity']=agg.sql()
            if relation=='logs' and scope.get('outing') and predicate is None:
                if (isinstance(agg.this,exp.Distinct) and len(agg.this.expressions)==1
                        and isinstance(col:=agg.this.expressions[0],exp.Column) and col.name=='gid'):
                    metric.update(label='Games', credit_role='pitcher',participation=True)
                elif isinstance(agg.this,exp.Star):
                    metric.update(label='Pitching lines',credit_role='pitcher',participation=True)
        elif isinstance(agg,exp.CountIf):
            metric=dict(label='Qualifying rows',custom=True)
        elif isinstance(agg,exp.Sum) and isinstance(agg.this,exp.Column) and relation in DERIVED and agg.this.name in TOTALS.split():
            metric=dict(label='total '+agg.this.name.replace('_',' '),quantity=agg.sql())
        elif (relation=='fielding' and isinstance(agg,exp.Sum) and isinstance(agg.this,exp.Column)
              and agg.this.name in FIELDING_TOTALS):
            metric=dict(label='total '+agg.this.name.replace('_',' '),quantity=agg.sql())
        elif relation=='logs' and (credit:=log_credit(agg)):
            metric=dict(label='total '+LOG_TOTALS[credit],quantity=agg.sql())
            if credit in BATTER_CREDITS:
                metric['batting_credit']=True
            metric['credit_role']='batter' if metric.get('batting_credit') else 'pitcher'
        elif (group and isinstance(agg,exp.Sum) and isinstance(agg.this,exp.Column)
              and (role:=_mart_credit(relation,agg.this.name))):
            from .data_dictionary import describe
            label=describe(relation,agg.this.name)['name']
            if agg.this.name=='strikeouts':
                label='batting strikeouts' if role=='batter' else 'pitching strikeouts'
            metric=dict(label='total '+label,
                        quantity=agg.sql(),credit_role=role)
            # A pinch-runner can score or steal without taking a turn.
            if role=='batter' and agg.this.name not in ('runs','steals','caught_stealing','rbi'):
                metric['batting_credit']=True
        elif (relation in ('logs','player_pitching_seasons','club_seasons')
              and (rate:=_per_nine(value,cols,relation))):
            metric=rate
        elif relation=='pitches' and (mean:=_explicit_mean(value,cols)):
            metric=mean
        elif pair:=out.get('ratio_components',{}).get(name):
            metric=dict(label='Custom ratio',custom=True,counts=pair)
        elif count_ratio_scale(value):
            metric=dict(label='Custom ratio',custom=True)
        else:continue
        if split:metric['split']=split
        elif predicate is not None and not flag and not metric['label'].endswith(' (conditional)'):
            metric['label']+=' (conditional)'
        # Distinct predicates in a wide table are comparable only if the
        # underlying quantity itself (not just its physical unit) agrees.
        metrics[name]=dict(metric,definition=value.sql())
    for key,m in list(metrics.items()):
        if not (pair:=m.get('counts')):continue
        num,den=(metrics.get(pair[k]) for k in ('numerator','denominator'))
        if not num or not den:continue
        if num.get('split') and num['split']==den.get('split'):
            m['split']=num['split']
        if num.get('credit_role') and num['credit_role']==den.get('credit_role'):
            m['credit_role']=num['credit_role']
        # Preserve the ratio's exact definition. A rate is not a percentage
        # or an official statistic merely because of a model-chosen alias.
        if (pair['multiplier'] in (1,100) and num['label'].startswith('total ')
                and den['label'].startswith('total ')):
            m['label']=('100 × ' if pair['multiplier']==100 else '')+num['label'][6:]+' / '+den['label'][6:]
            m.pop('custom',None)
        if pair['multiplier'] in (1,100) and _credit_share(relation,cols[pair['numerator']],cols[pair['denominator']]):
            m['unit']='fraction' if pair['multiplier']==1 else '%'
    if lookup:
        keys=set(groups.values())
        if (scope.get('lineup_order')==1 and {'game_date','lineup_slot','player_id'}<=keys
                and 'team' in keys|scope.keys() and keys & {'game_number','gid','game_pk'}):
            out['recorded_order']=dict(grain='logs',groups=groups,scope=scope,clauses=clauses,metrics={})
        return
    if metrics:
        out['statistical']=dict(grain=relation,groups=groups,scope=scope,clauses=clauses,metrics=metrics)


def display_bindings(tree, *, extract=None):
    """Trace exact field, role and measured-count lineage through transparent scopes."""
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    from .sql_tools import COLUMNS, DIMENSIONS, GROUP_FIELDS, where_terms
    if tree.find(exp.GroupingSets,exp.Rollup):
        # Subtotals and genuine NULL categories can coincide. Preserve the
        # measured table and ID labels, never chart the two as peers.
        from .identity import native_keys
        return {'dimensions':[], 'aggregate_columns':[], **(native_keys(tree) or {}),
                'binding_warning':'Overlapping grouping sets. Never sum across levels. GROUPING(key)=1 marks a subtotal; without that flag a NULL key can also be a missing value.'}
    if (combined:=variants(tree,display_bindings)) is not None:return combined
    if tree.find(exp.Union):
        from .identity import native_keys
        out={'dimensions':[], 'aggregate_columns':[], **(native_keys(tree) or {}),
                'binding_warning':'Complex UNION: verify quantities, roles and denominators in the underlying branches.'}
        if 'player_id' in out.get('identity_columns',{}) and (binding:=proposal_batting(tree)):
            out['proposal_batting']=binding
        return out
    scopes={};raw_scopes=set();meta={};direct=False
    for scope in traverse_scope(tree):
        select=scope.expression
        meta=scopes[scope]={}
        if not isinstance(select,exp.Select) or scope.outer_columns or len(scope.selected_sources)!=1:
            continue
        source=next(iter(scope.selected_sources.values()))[1]
        previous=scopes.get(source,{})
        if any(a.columns for a in select.find_all(exp.TableAlias)):continue
        direct=isinstance(source,exp.Table) and source.name=='pitches'
        if direct:previous={c:('field',c) for c in COLUMNS}
        elif extract and isinstance(source,exp.Table):
            previous={c:('field',c) for c in extract['aggregate_input']}
        # A projection after aggregation cannot reinterpret a group as a pitch.
        raw=direct or source in raw_scopes or bool(extract and extract['input_grain']=='pitch')
        if raw and not any(select.args.get(k) for k in ('group','distinct','having','joins')) and not select.find(exp.AggFunc):
            raw_scopes.add(scope)
        local_ranks={}
        nonnull={c.name for term in where_terms(select) if (c:=nonnull_column(term)) is not None}
        for field in select.expressions:
            name,value=field.alias_or_name,field.unalias()
            if isinstance(value,exp.Window) and isinstance(value.this,(exp.Rank,exp.DenseRank)):
                order=value.args.get('order')
                meta[name]=('rank',None)
                if order and len(order.expressions)==1 and not value.args.get('partition_by'):
                    key=order.expressions[0].this
                    targets=[e.alias_or_name for e in select.expressions if e.alias_or_name and e.unalias()==key]
                    if len(targets)==1:
                        local_ranks[name]=(targets[0],value,order)
                    elif (isinstance(key,exp.Column) and key.name in previous
                          and any(isinstance(e,exp.Star) and not any(e.args.values()) for e in select.expressions)):
                        local_ranks[name]=(key.name,value,order)
            elif isinstance(value,exp.Column) and value.name in previous:
                info=previous[value.name]
                # No field can be given another native identity by a rename.
                if info[0]!='field' or info[1]==name or name not in COLUMNS and (name not in ('year','season') or info[1] in ('season','game_year')):
                    meta[name]=info
            elif isinstance(value,exp.Star) and not any(value.args.values()):
                meta.update(previous)
            elif isinstance(value,(exp.Cast,exp.Year,exp.Extract)):
                key=value.this if isinstance(value,exp.Cast) and value.to.this.value in ('INT','BIGINT') else value
                arg=(key.this if isinstance(key,exp.Year) else key.expression if isinstance(key,exp.Extract)
                     and key.this.name.upper()=='YEAR' else None)
                if isinstance(arg,exp.Column) and previous.get(arg.name)==('field','game_date') and name not in COLUMNS:
                    meta[name]=('field','season')
                elif isinstance(key,exp.Column) and previous.get(key.name)==('field','game_year') and (name=='game_year' or name not in COLUMNS):
                    meta[name]=('field','game_year')
            else:
                agg=value.this if isinstance(value,exp.Filter) else value
                predicate=value.expression if isinstance(value,exp.Filter) else None
                if isinstance(predicate,exp.Where):predicate=predicate.this
                arg=agg.this
                # CASE without ELSE (or ELSE NULL) has the same measured set
                # as a matching FILTER. ELSE 0, competing arms and transforms do not.
                if (predicate is None and isinstance(arg,exp.Case) and not arg.this and len(arg.args['ifs'])==1
                        and (arg.args.get('default') is None or isinstance(arg.args['default'],exp.Null))):
                    condition=arg.args['ifs'][0]
                    predicate=condition.this;arg=condition.args['true']
                if predicate is not None and (measured:=counted_field(predicate)):
                    if (isinstance(agg,exp.Count) and (arg==exp.Literal.number(1) or isinstance(arg,exp.Star))
                            or isinstance(arg,exp.Column) and arg==measured[0]):
                        # AVG(x) and COUNT(x) already ignore null x. Do not
                        # remove a non-null check on a *different* measure.
                        arg,predicate=measured
                if isinstance(agg,(exp.Avg,exp.Min,exp.Max,exp.Count,exp.Median,exp.PercentileCont,exp.PercentileDisc)) and isinstance(arg,(exp.Column,exp.Star)):
                    column=arg.name
                    base=previous.get(column)
                    original=base[1] if base and base[0]=='field' else None
                    if isinstance(agg,exp.Count):meta[name]=('count',scope,column,raw,predicate)
                    else:
                        op=agg.key
                        if isinstance(agg,(exp.PercentileCont,exp.PercentileDisc)):
                            op=('continuous' if isinstance(agg,exp.PercentileCont) else 'discrete')+' quantile '+agg.expression.sql()
                        meta[name]=('measurement',scope,column,raw,predicate,column in nonnull,original,op)
                elif value.find(exp.AggFunc) and not value.find(exp.Subquery,exp.Window):meta[name]=('derived',scope,name)
        # Keep this edge only through unchanged projections. A later CTE
        # can give a different quantity the same column spelling.
        for rank,(key,window,order) in local_ranks.items():
            if key in meta:
                target=dict(column=key,mode='dense' if isinstance(window.this,exp.DenseRank) else 'competition',
                            descending=bool(order.expressions[0].args.get('desc')))
                meta[rank]=('rank',target,meta[key])
    out={'dimensions':[], 'aggregate_columns':[]};conditional={}
    for name,info in meta.items():
        if info[0]=='field':
            field=info[1]
            if name==field or field in ('season','game_year') and name in ('year','season'):out['dimensions'].append(name)
            elif field in DIMENSIONS or field in GROUP_FIELDS:out.setdefault('dimension_columns',{})[field]=name
            if field in ('pitcher','batter'):out.setdefault('role_columns',{})[field]=name
            if field in ('season','game_year'):out['season_column']=name
            if field=='player_name':out['pitcher_name_column']=name
        elif info[0]=='count':
            out['aggregate_columns'].append(name)
            out.setdefault('count_columns',[]).append(name)
            if info[3]:
                out.setdefault('pitch_samples',[]).append(name)
                if info[2]=='*' and len(scopes)==1 and info[4] is None:out.setdefault('pitch_counts',[]).append(name)
        elif info[0]=='rank':
            out.setdefault('rank_columns',[]).append(name)
            if info[1] and meta.get(info[1]['column']) is info[2]:
                out.setdefault('rank_order',{})[name]=info[1]
        elif info[0]=='derived':out['aggregate_columns'].append(name)
        elif info[0]=='measurement':
            out['aggregate_columns'].append(name)
            _,owner,column,raw,predicate,required,original,op=info
            if raw and original=='player_name' and op in ('min','max') and predicate is None:
                out['pitcher_name_column']=name
            if raw and original in DISPLAY_MEASURES:
                title,unit=DISPLAY_MEASURES[original]
                statistic='mean' if op=='avg' else op
                if original=='spin_axis':
                    out.setdefault('circular_columns',[]).append(name)
                    statistic='linear '+statistic
                out.setdefault('units',{})[name]=unit
                out.setdefault('measure_labels',{})[name]=statistic+' '+title
                if len(scopes)==1 and not extract and predicate is not None:
                    fields=condition_fields(predicate)
                    if fields and (scope:=conditional_scope(fields)):
                        conditional[name]=scope
                    elif fields and not fields.keys() & {'pitcher','batter'}:
                        out.setdefault('measure_filters',{})[name]=fields
                    else:
                        out['measure_labels'][name]+=' (conditional)'
            counts=[k for k,v in meta.items() if v==('count',owner,column,raw,predicate)
                    or required and v==('count',owner,'*',raw,predicate)]
            out.setdefault('samples',{})[name]=counts
    if conditional and not out.get('role_columns'):role_bindings(out,conditional)
    if pairs:=ratio_components(tree):out['ratio_components']=pairs
    elif pairs:=ratio_components(tree,arithmetic_only=True):
        # Equality of projected operands across a derived input cannot
        # establish its grain or make an additional chart eligible.
        out['projected_arithmetic']=pairs
    # One direct annual series, no player/club, unverified subsets or year-specific
    # formula branches. Bind only measured means with n or explicit count ratios.
    terms=where_terms(tree)
    tags={t.this.name:t.expression.this for t in terms if isinstance(t,exp.EQ) and isinstance(t.this,exp.Column)
          and t.this.name in ('game_type','description','pitch_type','stand','p_throws')
          and isinstance(t.expression,exp.Literal) and t.expression.is_string and len(t.expression.this)<=32}
    if (len(scopes)==1 and direct and out.get('season_column') and tree.args.get('group')
            and not tree.find(exp.Window,exp.Subquery,exp.Join,exp.Having,exp.Limit,exp.Offset)
            and len(tree.args['group'].expressions)==1 and not tree.args.get('distinct')
            and len(tags)==len(terms) and tags.get('game_type')=='R'):
        eligible=[]
        expressions={e.alias_or_name:e for e in tree.expressions}
        for name in out['aggregate_columns']:
            expr=expressions[name]
            fields={c.name for c in expr.find_all(exp.Column)}
            if not fields or fields - (DISPLAY_MEASURES.keys() | {'bb_type','launch_speed_angle','description','pitch_type','automatic'}):continue
            scale=count_ratio_scale(expr)
            if scale:out.setdefault('population_scales',{})[name]=scale
            measured=(name in out.get('units',{}) and out.get('samples',{}).get(name)
                      and isinstance(expr.unalias(),exp.Avg) and isinstance(expr.unalias().this,exp.Column))
            if scale or name in out.get('ratio_components',{}) or measured:eligible.append(name)
        if eligible:out.update(population_metrics=eligible,filters=tags)
    if not extract:
        from .identity import native_keys
        keys=native_keys(tree)
        if keys is None:
            return {'dimensions':[],'aggregate_columns':[],
                    'binding_warning':'Ambiguous SQL output names. Use distinct aliases before binding labels or measures.'}
        if out.get('role_columns'):out['identity_columns']={}
        out.update(keys)
        statistical_binding(tree,out)
        from .metric_labels import source_fields
        if names := source_fields(tree, out):
            out['source_fields'] = names
        if outing:=outing_binding(tree):out['statistical']=outing
        if order:=joined_order(tree):out['recorded_order']=order
    return out
