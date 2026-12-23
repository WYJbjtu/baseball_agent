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
    return set.intersection(*(set(v.get('role_columns',{}).values()) for v in version.get('variants',[version])))


def condition_fields(predicate):
    """Only positive, conjunctive native predicates establish a role and split."""
    from sqlglot import exp
    from .sql_tools import FILTER_FIELDS
    allowed=FILTER_FIELDS | {'pitcher','batter'}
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
        if not isinstance(select,exp.Select) or group.args.get('all'):return []
        keys=[]
        for key in group.expressions:
            if key.is_int and 1<=int(key.this)<=len(select.expressions) and not any(e.is_star for e in select.expressions):
                key=select.expressions[int(key.this)-1].unalias()
            if isinstance(key,exp.Column):keys.append(key.sql())
            elif isinstance(key,exp.Extract) and isinstance(key.expression,exp.Column):keys.append(key.sql())
            else:return []  # don't partially describe a compound grouping
        groups.append(keys)
    return groups if len(groups)>1 and sum(len(k) for g in groups for k in g)<=320 else []


def ratio_components(tree):
    """Bind projected operands of explicit count ratios. No metric inference.

    Equality includes FILTER/CASE, qualifiers and all conditions, not aliases or
    coincident values. A decimal multiplier also avoids PG integer division.
    """
    from sqlglot import exp
    if (not isinstance(tree,exp.Select) or tree.find(exp.Subquery,exp.Window,exp.With) or
            len(list(tree.find_all(exp.Table)))!=1 or any(e.is_star for e in tree.expressions)):return {}
    names=[e.alias_or_name.casefold() for e in tree.expressions if e.alias_or_name]
    if len(names)!=len(set(names)):return {}
    counts={}
    for e in tree.expressions:
        value=e.unalias()
        agg=value.this if isinstance(value,exp.Filter) else value
        if not e.alias:continue
        if isinstance(agg,exp.Count) or (isinstance(agg,exp.Sum) and isinstance(agg.this,exp.Case)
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
        else:continue
        if not isinstance(factor,exp.Literal) or factor.is_string or factor.this not in ('1.0','100.0'):continue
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
    if all(isinstance(v.this if isinstance(v,exp.Filter) else v,exp.Count) for v in (num,den)):
        return factor


def display_bindings(tree, *, extract=None):
    """Trace exact field, role and measured-count lineage through transparent scopes."""
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    from .sql_tools import COLUMNS, DIMENSIONS, GROUP_FIELDS, where_terms
    if (combined:=variants(tree,display_bindings)) is not None:return combined
    if tree.find(exp.Union):
        return {'dimensions':[], 'aggregate_columns':[],
                'binding_warning':'Complex UNION: verify quantities, roles and denominators in the underlying branches.'}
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
        nonnull={c.name for term in where_terms(select) if (c:=nonnull_column(term)) is not None}
        for field in select.expressions:
            name,value=field.alias_or_name,field.unalias()
            if isinstance(value,exp.Window) and isinstance(value.this,(exp.Rank,exp.DenseRank)):
                meta[name]=('rank',)
            elif isinstance(value,exp.Column) and value.name in previous:
                info=previous[value.name]
                # No field can be given another native identity by a rename.
                if info[0]!='field' or info[1]==name or name not in COLUMNS and (name not in ('year','season') or info[1]=='season'):
                    meta[name]=info
            elif isinstance(value,exp.Star) and not any(value.args.values()):
                meta.update(previous)
            elif isinstance(value,(exp.Cast,exp.Year,exp.Extract)):
                key=value.this if isinstance(value,exp.Cast) and value.to.this.value in ('INT','BIGINT') else value
                arg=(key.this if isinstance(key,exp.Year) else key.expression if isinstance(key,exp.Extract)
                     and key.this.name.upper()=='YEAR' else None)
                if isinstance(arg,exp.Column) and previous.get(arg.name)==('field','game_date') and name not in COLUMNS:
                    meta[name]=('field','season')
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
                if isinstance(agg,(exp.Avg,exp.Min,exp.Max,exp.Count)) and isinstance(arg,(exp.Column,exp.Star)):
                    column=arg.name
                    base=previous.get(column)
                    original=base[1] if base and base[0]=='field' else None
                    if isinstance(agg,exp.Count):meta[name]=('count',scope,column,raw,predicate)
                    else:meta[name]=('measurement',scope,column,raw,predicate,column in nonnull,original,agg.key)
                elif value.find(exp.AggFunc) and not value.find(exp.Subquery,exp.Window):meta[name]=('derived',)
    out={'dimensions':[], 'aggregate_columns':[]};conditional={}
    for name,info in meta.items():
        if info[0]=='field':
            field=info[1]
            if name==field or field=='season' and name=='year':out['dimensions'].append(name)
            elif field in DIMENSIONS or field in GROUP_FIELDS:out.setdefault('dimension_columns',{})[field]=name
            if field in ('pitcher','batter'):out.setdefault('role_columns',{})[field]=name
            if field=='season':out['season_column']=name
            if field=='player_name':out['pitcher_name_column']=name
        elif info[0]=='count':
            out['aggregate_columns'].append(name)
            out.setdefault('count_columns',[]).append(name)
            if info[3]:
                out.setdefault('pitch_samples',[]).append(name)
                if info[2]=='*' and len(scopes)==1 and info[4] is None:out.setdefault('pitch_counts',[]).append(name)
        elif info[0]=='rank':out.setdefault('rank_columns',[]).append(name)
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
    return out
