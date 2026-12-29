"""Measured statistical views over checked native groupings. No graph values from prose."""
from collections import defaultdict
import math
import re

from . import metric_labels, presentation as p
from .teams import ALIASES, CLUBS
from .visual_delivery import requested


PERIODS = {'season','game_year'}
MAX_POINTS = 120


def _scope(tab, values):
    binding=tab['version']['statistical']
    scope={**binding['scope'], **{field:values[k] for k,field in binding['groups'].items()}}
    # Do not make a filtered date, LIMIT, or a multi-year aggregate a dated point.
    period=next((k for k in PERIODS if k in scope),None)
    if PERIODS<=scope.keys():
        p.require(scope['season']==scope['game_year'],'inconsistent season dimensions')
    year=scope.get(period) if period else tab['years'][0] if len(tab['years'])==1 else None
    if period or year is not None:
        year=p.integer(year,1876)
        p.require(year in tab['years'],'season outside source scope')
    scope['year']=year
    return scope


def _labels(tab, scope):
    labels=[]
    for field in tab['version']['statistical']['groups'].values():
        if field in PERIODS:continue
        value=scope[field]
        if value is None:value='(missing)'
        elif field in ('pitcher','batter','player_id'):
            pid=p.integer(value,1)
            name=tab.get('labels',{}).get(str(pid))
            value=f'{name} ({pid})' if name else str(pid)
        labels.append(field.replace('_',' ')+'='+str(value))
    return p.safe_label(' · '.join(labels)) if labels else ''


def _value(metric, values):
    value=values[metric['column']]
    p.require(value is None or type(value) in (int,float) and math.isfinite(value) and abs(value)<2**53)
    item={'value':value}
    if column:=metric.get('sample'):
        item['n']=p.integer(values[column])
        p.require((value is None)==(item['n']==0),'inconsistent measured sample')
        if witness:=metric.get('sum_column'):
            total=values[witness]
            p.require((total is None if not item['n'] else type(total) in (float,int) and math.isfinite(total)
                       and math.isclose(value,total/item['n'],rel_tol=1e-10,abs_tol=1e-12)),
                      'inconsistent mean operands')
    if metric.get('quantity')=='fraction of rows' and value is not None:
        p.require(0<=value<=1,'invalid fraction')
        if 'n' in item:
            p.require(abs(value*item['n']-round(value*item['n']))<=1e-7,'inconsistent indicator sample')
    if pair:=metric.get('counts'):
        num,den=pair['numerator'],pair['denominator']
        if values[num] is not None and values[den] is not None:
            a,b=p.integer(values[num]),p.integer(values[den])
            if metric.get('unit') in ('fraction','%'):
                p.require(a<=b,'invalid subset count')
            p.require((value is None if not b else value is not None and math.isclose(value,pair['multiplier']*a/b)),
                      'inconsistent ratio operands')
            item['counts']=dict(numerator=a,denominator=b,columns=[num,den])
            if pair['multiplier']!=1:item['counts']['multiplier']=pair['multiplier']
        else:
            p.require(value is None,'missing ratio operands')
    return item


def _series(metric):
    return ' · '.join(f'{k.replace("_"," ")}={v}' for k,v in metric.get('split',{}).items())


def _count_terms(definition):
    """Canonical definitions from admitted native metrics only. Never execute text."""
    from sqlglot import exp, parse_one
    from sqlglot.errors import SqlglotError
    try:
        node=parse_one(definition)
    except (SqlglotError,RecursionError):
        return None
    if isinstance(node,exp.CountIf):
        test=node.this
    elif (isinstance(node,exp.Filter) and isinstance(node.this,exp.Count) and not node.this.expressions
          and isinstance(node.this.this,exp.Star) and not any(node.this.this.args.values())):
        test=node.expression.this
    elif isinstance(node,exp.Count) and not node.expressions:
        if isinstance(node.this,exp.Column):return [exp.not_(node.this.is_(exp.Null()))]
        return [] if isinstance(node.this,exp.Star) and not any(node.this.args.values()) else None
    elif isinstance(node,exp.Sum) and isinstance(case:=node.this,exp.Case) and not case.this:
        arms=case.args.get('ifs',[])
        if (len(arms)!=1 or arms[0].args.get('true')!=exp.Literal.number(1)
                or case.args.get('default')!=exp.Literal.number(0)):return None
        test=arms[0].this
    else:return None
    return list(test.flatten()) if isinstance(test,exp.And) else [test]


def _count_subset(term, base):
    """Prove containment of positive categorical tests on the same input.

    A set of recorded outcomes can be a subset of another, independently
    of whether either set constitutes a complete baseball definition.
    """
    from sqlglot import exp
    if term==base:return True
    if not (isinstance(base,exp.In) and isinstance(base.this,exp.Column)
            and isinstance(term,(exp.EQ,exp.In)) and term.this==base.this):return False
    smaller=term.expressions if isinstance(term,exp.In) else [term.expression]
    return bool(smaller and all(item.is_string for item in [*smaller,*base.expressions])
                and set(smaller)<=set(base.expressions))


def _metrics(binding):
    """A count share is comparable only across categories of the same base.

    The native operand map already certifies the actual ratio, including scale.
    Here the numerator must add one category to the denominator's predicates.
    A positive category also implies that field is non-null.
    """
    from sqlglot import exp
    from .sql_lineage import condition_fields, nonnull_column
    from .sql_tools import FILTER_FIELDS
    original=binding['metrics']
    result=original.copy()
    allowed=FILTER_FIELDS-set(binding['groups'].values())-binding['scope'].keys()
    for col,m in original.items():
        pair=m.get('counts')
        if not pair or pair['multiplier'] not in (1,100):continue
        a,b=pair['numerator'],pair['denominator']
        if a not in original or b not in original:continue
        num,den=(_count_terms(original[c]['definition']) for c in (a,b))
        if not num or den is None:continue
        # A conjunctive restriction of a known count base establishes a
        # fraction even for thresholds and other non-categorical conditions.
        # No category, baseball merit, or official metric name is implied.
        unit='fraction' if pair['multiplier']==1 else '%'
        if all(any(_count_subset(term,base) for term in num) for base in den):
            result[col]=dict(m,unit=unit)
        for i,term in enumerate(num):
            split=condition_fields(term,allowed)
            if not split or len(split)!=1:continue
            key=next(iter(split))
            if type(split[key]) is str and not re.fullmatch(r'[A-Za-z0-9_ -]{1,48}',split[key]):continue
            rest=num[:i]+num[i+1:]
            if any(c.name==key for t in rest for c in t.find_all(exp.Column)):continue
            base=[t for t in den if nonnull_column(t)!=term.this]
            if sorted(t.sql() for t in base)!=sorted(t.sql() for t in rest):continue
            result[col]=dict(m,label='Share of counted rows',unit=unit,split=split,quantity=f'share:{key}:{b}')
            break
    return result


def _comparable(metrics):
    # A shared unit or an alias cannot make unlike measures comparable.
    # Only permit wide comparisons of one statistic under different splits.
    return (all(m.get('quantity') and m.get('split') for m in metrics)
            and len({(m['quantity'],m.get('unit'),m.get('credit_role'),frozenset(m['split'])) for m in metrics})==1
            and len({_series(m) for m in metrics})==len(metrics))


def _native(tab, tables):
    inputs=tab.get('inputs',())
    if tab['version'].get('statistical',{}).get('shortlist'):
        digest=tab['version'].get('shortlist_digest')
        if not digest or tab['source']!='parquet' or len(inputs)!=1:return False
        parent=tables.get(inputs[0])
        return (parent and not parent.get('inputs') and not parent.get('local_only')
                and parent['source']=='parquet' and parent.get('digest')==digest)
    if tab['source'] in ('parquet','postgres'):return not inputs
    projection=tab['version'].get('projection_of')
    if tab['source']!='artifacts' or not projection or len(inputs)!=1:return False
    parent=tables.get(inputs[0])
    return (parent and not parent.get('inputs') and not parent.get('local_only') and
            parent['source'] in ('parquet','postgres') and parent['source']==projection['source'] and
            parent['years']==tab['years'] and parent['digest']==projection['digest'] and
            parent['version'].get('statistical'))


def player_record(run,view,ref,index,tab,values,role,selected,focus=()):
    """Bind one checked group, independently of the legacy pitch-metric path.

    Only direct, retained group keys or a verified selection on those
    keys identify a role. A roster join, label, rank or position cannot.
    """
    from . import lineups, teams
    b=tab['version']['statistical']
    grain=b['grain']
    known=b['metrics']
    scope=_scope(tab,values)
    tagged={k:scope[k] for k in ('pitcher','batter') if scope.get(k) is not None}
    if grain in ('pitches','plate_appearances'):
        if not role:
            p.require(len(tagged)==1,'missing or ambiguous player role')
            role=next(iter(tagged))
        p.require(role in tagged,'player ID not bound to role')
        pid=p.integer(tagged[role],1)
        club=scope.get('pitching_team' if role=='pitcher' else 'batting_team')
    else:
        p.require(grain in ('player_seasons','appearances','logs','player_batting_seasons',
                            'player_pitching_seasons'),'not a participant group')
        pid=p.integer(scope['player_id'],1)
        club=scope.get('team')
    ranks=tab['version'].get('rank_columns',[])
    rank=view.rank or (ranks[0] if len(ranks)==1 else None)
    fields=[m for m in selected if m.column!=rank or m.unit or m.n]
    if selected:
        p.require(fields,'missing measured metric')
        columns=[m.column for m in fields]
    else:
        sole={m.get('credit_role') for m in known.values()}-{None}
        pick=role or (sole.pop() if len(sole)==1 else None)
        columns=metric_labels.defaults(tab['version'],preferred(known, pick if grain=='logs' else None),focus,6)
    if grain=='player_batting_seasons':
        # These tables also include participants with no PA.
        lineups._batter(scope,b,values)
        actual='batter'
    elif grain=='player_pitching_seasons':
        # The mart is built from actual pitching lines, including zero-out outings.
        actual='pitcher'
    elif grain=='logs':
        roles={known[key].get('credit_role') for key in columns}
        p.require(len(roles)==1 and None not in roles,'mixed or unknown credit roles')
        actual=roles.pop()
        # Zero credits are possible on the other side of a two-way line.
        # A role needs a positive credit or native participation evidence.
        p.require(actual=='pitcher' and scope.get('pitcher_order') is not None
                  or actual=='batter' and scope.get('lineup_slot') in range(1,10)
                  or any(m.get('credit_role')==actual and not m.get('counts') and
                         values[k] is not None and p.integer(values[k])>0 for k,m in known.items()),
                  'no credited participation')
    elif not tagged:
        actual=scope.get('role')
    else:
        actual=role
    p.require(actual in ('pitcher','batter') and role in (None,actual),'missing or ambiguous player role')
    p.require(columns,'missing measured metric')
    scope,row,_=lineups._row(run,view,index,player_columns=columns,table_ref=ref)
    year=row['year']
    for m,metric in zip(fields,row['metrics'].values()):
        p.require(not m.unit or m.unit==metric['unit'],'metric unit mismatch')
        p.require(not m.n or m.n==metric.get('sampleColumn'),'metric sample mismatch')
        if m.places is not None:metric['places']=m.places
    period={'R':'Regular season','S':'Spring','F':'Wild Card','D':'Division Series',
            'L':'LCS','W':'World Series'}.get(row['scope'].get('game_type'),'Scoped sample')
    filters={k:v for k,v in {**scope,**row['scope']}.items()
             if k not in ('year','season','game_year','player_id','retro_id','role','team','game_type',actual)}
    club=teams.canonical(club)
    result=dict(player=pid, name=p.names(tab,actual,pid,values,tab['version']),role=actual,year=year,
                team=club if year and club in teams.CLUBS else None,period=period,source=row['source'],
                filters=' · '.join(f'{k.replace("_"," ")} {v}' for k,v in filters.items()),
                metrics=row['metrics'],measurement={k:v for k,v in row.items() if k!='metrics'})
    if year is None:result['pooledYears']=sorted(tab['years'])
    if rank:
        p.require(rank in ranks,'unverified rank column')
        if rank_matches(tab['version'],rank,columns):
            result['rank']=p.integer(values[rank],1)
    return result


def rank_matches(version,key,columns):
    """Only display a bare rank badge with its single underlying measure.

    Partitioned standings, secondary sort keys and other methods remain in
    the original result with their SQL. They have no unqualified badge.
    """
    order=version.get('rank_order',{}).get(key)
    return order and [order['column']]==list(columns)


def preferred(metrics,role=None):
    """Prefer informative quantities to their already displayed witnesses."""
    supporting={m['sample'] for m in metrics.values() if 'sample' in m}
    supporting.update(m['counts'][k] for m in metrics.values() if 'counts' in m for k in ('numerator','denominator'))
    eligible=[k for k,m in metrics.items() if k not in supporting and (not role or m.get('credit_role')==role)]
    return sorted(eligible,key=lambda k:not (metrics[k].get('counts') or metrics[k].get('sample')))


def _method(tab):
    v=tab['version']
    return tab.get('code'),v['statistical'],v.get('filters'),v.get('rank_columns')


def chart(view, run):
    from .product_composer import publishable
    keys=view.handles()
    p.require(len(set(view.metrics))==len(view.metrics),'duplicate chart measure')
    p.require(len(keys)==1 or not view.rows,'select subsets from one table')
    records={};sources={};periods=set();positions=set();total=0;coverage={}
    for ref in keys:
        tab,citation=p.table(run,ref)
        v=tab['version']
        p.require(_native(tab,run.memory['native_tables']) and tab['years'] and v.get('statistical')
                  and not v.get('spatial'),'chart needs native measured groups')
        if projection:=v.get('projection_of'):
            p.require(len(keys)==1,'compare projections separately')
            citation+=f" ← {tab['inputs'][0]} · {projection['source']}"
            total+=projection['rows']-len(tab['rows'])
        if not sources:
            method=_method(tab)
            binding=v['statistical']
            available=_metrics(binding)
            metrics=[dict(available[name],column=name) for name in view.metrics]
            if view.display=='scatter':p.require(len(metrics)==2,'scatter needs two measured axes')
            else:p.require(len(metrics)==1 or _comparable(metrics),'different quantities or missing split')
            # A combined chart uses one shared quantity title for all split series.
            if len(metrics)==1 or view.display=='scatter':
                for metric in metrics:
                    metric['label']=metric_labels.title(run,view,metric['column'],metric)
            text=' '.join([*binding['clauses'],*(m['definition'] for m in metrics)])
            # Comparisons are plain SQL in the definition disclosure, not
            # markup. Check all other text and the original copy boundary.
            p.safe_label(re.sub(r' (?:[<>]=?|<>) ',' ',text))
            p.require(publishable(run,text),'copy protection')
        else:
            p.require(method[0] and _method(tab)==method and periods.isdisjoint(tab['years']),
                      'combine only disjoint seasons of the same method')
        periods.update(tab['years'])
        if binding['scope'].get('game_type')=='R':
            coverage.update(v.get('source_spans_not_census',{}).get('statcast_R',{}))
        sources[ref]=citation
        total+=len(tab['rows'])
        indices=view.rows or range(len(tab['rows']))
        p.require(0<len(indices)==len(set(indices)) and len(records)+len(indices)<=MAX_POINTS,
                  'select distinct chart rows within point limit')
        ranks=v.get('rank_columns',())
        for i in indices:
            values=dict(zip(tab['columns'],tab['rows'][i],strict=True))
            scope=_scope(tab,values)
            label=_labels(tab,scope)
            position=(scope['year'],label)
            p.require(len(label)<=220 and position not in positions,'ambiguous chart grouping')
            positions.add(position)
            row=dict(group=label,year=scope['year'],values=[_value(m,values) for m in metrics])
            if len(ranks)==1 and rank_matches(v,ranks[0],view.metrics):
                row['rank']=p.integer(values[ranks[0]],1)
            records[f'{ref}:{i}']=row
    p.require(len(records)*len(metrics)<=MAX_POINTS or view.display=='scatter','select fewer chart points')
    observed=defaultdict(set)
    for row in records.values():
        for j,item in enumerate(row['values']):
            series=observed[row['group'],j]
            if item['value'] is not None:series.add(row['year'])
    if view.display=='lines':
        p.require(len(observed)<=6 and all(None not in years and len(years)>=2 for years in observed.values()),
                  'each line needs at least two measured seasons')
        records=dict(sorted(records.items(),key=lambda r:r[1]['year']))
    elif view.display=='scatter':
        p.require(len(records)>=2 and all(v['value'] is not None for row in records.values() for v in row['values']),
                  'scatter needs paired non-null observations')
    else:
        p.require(2<=sum(map(len,observed.values()))<=60,'bars need 2–60 measured groups')
    # The receipt counts a multi-line plot as one comparison unless the
    # user explicitly requested distinct trends. Keep the browser in sync.
    separate=view.display=='lines' and requested(run).get('trend',0)>1
    spec=dict(kind='chart',display=view.display,metrics=metrics,refs=list(records),sources=sources,
                periods=sorted(periods),total=total,grain=binding['grain'],scope=binding['scope'],
                clauses=binding['clauses'],coverage=coverage,units=len(observed) if separate else 1)
    # The categorical map supplements the bars. No estimates for omitted zones
    # or implied denominator across limited or filtered results.
    if (view.display=='bars' and len(keys)==1 and not view.rows and len(metrics)==1
            and not tab.get('inputs') and binding['grain']=='pitches'
            and list(binding['groups'].values())==['zone']
            and metrics[0]['definition']=='COUNT(*)' and view.metrics[0] in v.get('pitch_counts',())):
        index=tab['columns'].index(next(iter(binding['groups'])))
        zones=[row[index] for row in tab['rows']]
        known={1,2,3,4,5,6,7,8,9,11,12,13,14}
        if (all(z is None or type(z) is int and z in known for z in zones)
                and all(type(r['values'][0]['value']) is int and r['values'][0]['value']>=0
                        for r in records.values())):
            spec['gameday_zones']=zones
    return spec,records


def _member(tab, row, metric):
    values=dict(zip(tab['columns'],tab['rows'][row],strict=True))
    scope=_scope(tab,values)
    for k,v in metric.get('split',{}).items():
        if scope.get(k,v)!=v:return {}
        scope[k]=v
    ids=[(r,scope[r]) for r in ('pitcher','batter','player_id') if scope.get(r) is not None]
    if len(ids)==1:
        role,pid=ids[0]
        if role!='player_id':scope['role']=role
        elif metric.get('credit_role'):
            # Participant IDs alone do not bind a batting or pitching role.
            # A zero on the other side of a two-way line proves no appearance.
            credit=metric['credit_role']
            if (credit=='pitcher' and scope.get('pitcher_order') is not None
                    or credit=='batter' and scope.get('lineup_slot') in range(1,10)
                    or any(m.get('credit_role')==credit and not m.get('counts') and
                           values[k] is not None and p.integer(values[k])>0
                           for k,m in tab['version']['statistical']['metrics'].items())):
                scope['role']=credit
        scope['subjects']=[str(pid),tab.get('labels',{}).get(str(pid)),*p.player_aliases(pid)]
        for group in tab.get('entities',{}).values():
            scope['subjects'].extend(v['name'] for v in group if v['mlbam']==pid)
    elif not ids:
        clubs={scope[k] for k in ('team','batting_team','pitching_team') if scope.get(k)}
        if len(clubs)==1:
            club=clubs.pop();code=ALIASES.get(club,club)
            scope['subjects']=[club,code,CLUBS.get(code)]
        # A population may have a measured side of the ball without
        # identifying a player. A verified hand grouping can also establish
        # the population for otherwise neutral counts or proportions. Never
        # infer an individual, or a role when both hands are present.
        if not clubs and tab['version']['statistical']['grain']=='pitches':
            field=metric.get('quantity','').partition(':')[2]
            if field in ('release_speed','release_spin_rate','release_extension','release_pos_x','release_pos_y',
                         'release_pos_z','effective_speed','arm_angle','spin_axis','pfx_x','pfx_z'):
                scope['role']='pitcher'
            elif field in ('bat_speed','swing_length','attack_angle','attack_direction','swing_path_tilt'):
                scope['role']='batter'
            elif (scope.get('p_throws') in ('L','R')) != (scope.get('stand') in ('L','R')):
                scope['role']='pitcher' if scope.get('p_throws') in ('L','R') else 'batter'
    return scope


def units(run,item,separate,scoped):
    """One composed plot by default; split only explicitly separate requested series."""
    spec=item['spec'];points=defaultdict(dict)
    for key,row in item['records'].items():
        ref,index=key.split(':')
        for j,metric in enumerate(spec['metrics']):
            if row['values'][j]['value'] is None:continue
            scope={}
            if scoped:
                try:scope=_member(run.memory['native_tables'][ref],int(index),metric)
                except (KeyError,ValueError,AttributeError,TypeError,OSError,IndexError):pass
            points[(row['group'],j) if separate else None][key,metric['column']]=scope
    for group in points.values():yield tuple(sorted(group)),list(group.values())


def proposals(tables, needs, focus=None):
    """Propose native selectors. The same compiler still checks every offer."""
    related=defaultdict(list)
    for ref,t in tables.items():
        v=t.get('version',{})
        if not (b:=v.get('statistical')) or v.get('role_bindings'):continue
        if not t.get('inputs') and (code:=t.get('code')):related[code].append(ref)
        metrics=_metrics(b)
        counts={m['sample'] for m in metrics.values() if 'sample' in m}
        counts.update(m['counts'][key] for m in metrics.values() if 'counts' in m for key in ('numerator','denominator'))
        columns=[k for k in metrics if k not in counts]
        if not columns:continue
        select=dict(kind='chart',ref=ref)
        if len(t['rows'])>MAX_POINTS or len(t['rows'])>60 and v.get('rank_columns'):
            # A return order alone isn't a rank; offer the whole leading tier
            # including ties only when the SQL actually computed positions.
            ranks=v.get('rank_columns',())
            if len(ranks)!=1 or ranks[0] not in t['columns']:continue
            idx=t['columns'].index(ranks[0])
            indices=[i for i,r in enumerate(t['rows']) if type(r[idx]) is int and 1<=r[idx]<=10]
            if not 2<=len(indices)<=60:continue
            select['rows']=indices
        wide=defaultdict(list)
        for col in columns:
            m=metrics[col]
            if m.get('split') and m.get('quantity'):wide[m['quantity'],m.get('unit')].append(col)
        sets=[cols for cols in wide.values() if 1<len(cols)<=6 and _comparable([metrics[k] for k in cols])]
        together={k for group in sets for k in group}
        sets.extend([k] for k in columns if k not in together)
        # Keep measurements with sample sizes ahead of incidental row counts
        # in the limited selector list. Leave paired-axis order intact.
        preferred_columns = (focus or {}).get(ref, ())
        sets.sort(key=lambda cols: (not set(cols).intersection(preferred_columns),
                                   not any('sample' in metrics[k] or 'counts' in metrics[k] for k in cols)))
        for cols in sets[:4]:
            if PERIODS.intersection(b['groups'].values()):yield dict(select,display='lines',metrics=cols)
            if 'bars' in needs or set(b['groups'].values())-PERIODS or len(cols)>1:yield dict(select,display='bars',metrics=cols)
        if len(preferred_columns)==2 and set(preferred_columns)<=set(columns):
            yield dict(select,display='scatter',metrics=preferred_columns)
        elif len(columns)==2:
            yield dict(select,display='scatter',metrics=columns)
    for refs in related.values():
        if not 1<len(refs)<=10:continue
        version=tables[refs[0]]['version']
        fields=preferred(version['statistical']['metrics'])
        hints={(tuple(focus[ref])) for ref in refs if focus and ref in focus}
        selected=list(hints.pop()) if len(hints)==1 else ()
        for col in metric_labels.defaults(version,fields,selected):
            yield dict(kind='chart',refs=refs,display='lines',metrics=[col])
