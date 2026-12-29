"""Review cues over already eligible SQL results. No new query or inferred user intent."""
from .foundation_catalog import FIELDERS


def fields(node):
    from sqlglot import exp
    return {c.name.casefold() for c in node.find_all(exp.Column)} if node is not None else set()


def positive_weight_base(predicate):
    """A recognized restriction on the rows, not a nonzero group total."""
    from sqlglot import exp
    if predicate is None:return False
    node=predicate.this if isinstance(predicate,exp.Where) else predicate
    node=node.unnest()
    if isinstance(node,exp.And):return any(positive_weight_base(term) for term in node.flatten())
    if not isinstance(node,(exp.GT,exp.GTE,exp.EQ)):return False
    if not isinstance(node.this,exp.Column) or node.this.name.casefold()!='woba_denom':return False
    bound=node.expression
    return (isinstance(bound,exp.Literal) and not bound.is_string
            and (float(bound.this)>0 or isinstance(node,exp.GT) and float(bound.this)==0))


def batting_checks(tree):
    from sqlglot import exp
    for agg in tree.find_all(exp.Sum,exp.Avg):
        if 'woba_value' not in fields(agg.this):continue
        parent=agg.find_ancestor(exp.Select)
        if parent and positive_weight_base(parent.args.get('where')):continue
        if isinstance(agg.parent,exp.Filter) and positive_weight_base(agg.parent.expression):continue
        case=agg.this
        if (isinstance(case,exp.Case) and not case.this and 'woba_value' not in fields(case.args.get('default'))
                and all(positive_weight_base(arm.this) for arm in case.args['ifs']
                        if 'woba_value' in fields(arm.args['true']))):continue
        yield ('Source weights can be positive even when woba_denom is zero or NULL. COALESCE and a '
               'positive group denominator do not fix this. For a weighted rate restrict BOTH sums '
               'with FILTER (WHERE woba_denom>0) before ranking. Keep other PA stats separate.')
        break
    used=fields(tree)
    if 'iso_value' in used and tree.find(exp.Div) and 'at_bats' not in used:
        yield ('Check the ISO denominator. Strikeouts count as AB. Subtracting walks, HBP and strikeouts from PA '
               'does not give AB. Use completed plate_appearances, SUM(iso_value)/NULLIF(SUM(at_bats),0) '
               'or verify extra bases and scoring exclusions independently.')


def role_checks(tree):
    """A recruitment criterion, a split and an aggregate population are different."""
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    from .sql_lineage import BATTER_CREDITS
    roles={'pitcher_order','is_starter'}
    pitching={'strikeouts','outs','earned_runs','batters_faced'}
    for scope in traverse_scope(tree):
        select=scope.expression
        if not isinstance(select,exp.Select):continue
        sources={obj.name for _,obj in scope.selected_sources.values() if isinstance(obj,exp.Table)}
        if 'logs' not in sources:continue
        # scope.columns omits unqualified HAVING fields (possible aliases).
        used={c.name.casefold() for c in scope.walk() if isinstance(c,exp.Column)}
        order={'lineup_order','lineup_slot'}
        if used & pitching and fields(select.args.get('where')) & order:
            yield ('Batting order conditions restrict pitching credits to participants with those batting '
                   'assignments. Pitcher roles use pitcher_order. Check the split was requested.')
        if used & BATTER_CREDITS and not used & order and any(
                isinstance(n,exp.Count) and isinstance(n.this,exp.Distinct) and
                fields(n.this) & {'retro_id','player_id'} for n in scope.walk()):
            yield ('Distinct participant IDs can include players without a batting slot. For a headcount '
                   'check actual participation, assigned slots, qualification and missing IDs separately.')
        if not used & roles:continue
        if used & BATTER_CREDITS and fields(select.args.get('where')) & roles:
            yield ('Pitching order filters remove batting credits on days when a hitter also pitched. '
                   'For total batting lines use all participants and qualify by positive batting workload. '
                   'Retain the pitching filter only for a specifically requested split.')
        if 'is_starter' in used and 'pitcher_order' not in used:
            where=select.args.get('where')
            if where and any('is_starter' in fields(test) and (isinstance(test,exp.Not) or
                             (flag:=test.find(exp.Boolean)) is not None and not flag.this)
                             for test in where.find_all(exp.Not,exp.EQ,exp.Is)):
                yield 'is_starter=false also selects non-pitchers. Use pitcher_order>1 for relief appearances and their workloads.'
        if sources & {'pitches','plate_appearances','appearances'} and 'game_pk' not in used:
            yield 'No game_pk in this role join. A player ID alone cannot match outings. Check game, player and club together before aggregating.'
        if 'player_seasons' in sources and used & pitching:
            yield 'Season totals cannot be partitioned by joining them to pitching appearances. Compute starts and relief from their own outings.'
        # Requiring a non-null order merely excludes non-pitchers. It still
        # pools starts with relief if the split is only a HAVING condition.
        where=select.args.get('where')
        if where and any(c.name.casefold() in roles and not isinstance(c.parent,exp.Is)
                         for c in where.find_all(exp.Column)):continue
        if fields(select.args.get('group')) & roles:continue
        if not any(c.name.casefold() in roles and not c.find_ancestor(exp.Where)
                   for c in scope.walk() if isinstance(c,exp.Column)):continue
        # Resolve positional GROUP BY keys before warning about a lost split.
        group=select.args.get('group')
        if group and any(k.is_int and 1<=int(k.this)<=len(select.expressions)
                         and fields(select.expressions[int(k.this)-1]) & roles for k in group.expressions):continue
        if any(isinstance(node,exp.Sum) and fields(node) & pitching and not fields(node) & roles
               and not isinstance(node.parent,exp.Filter) for node in scope.walk()):
            yield ('Check mixed pitching roles. An unfiltered total can include BOTH starts and relief even when '
                   'HAVING or another aggregate tests role. Split all role-specific credits and denominators by outing.')


def grain_checks(tree):
    """Local review cues where a query reduces credits at different grains."""
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    from .foundation_catalog import TOTALS
    from .sql_lineage import BATTER_CREDITS, LOG_TOTALS
    for scope in traverse_scope(tree):
        query=scope.expression
        if not isinstance(query,exp.Select):continue
        tables={alias:obj.name for alias,(_,obj) in scope.selected_sources.items() if isinstance(obj,exp.Table)}
        relations=set(tables.values())
        sums=[node for node in scope.walk() if isinstance(node,exp.Sum)]
        dual={'appearances','player_seasons','team_seasons'}
        if (len(tables)==1 and not query.args.get('joins') and relations & dual
                and any(fields(agg) & set(TOTALS.split()) for agg in sums)
                and not any(isinstance(n,exp.Column) and n.name.lower()=='role' for n in scope.walk())):
            yield ('This total combines batter and pitcher rows. For a single perspective filter or group by role '
                   'before adding credits. Check for duplicate contributions before using this total.')
        if 'fielding' in relations and query.args.get('joins'):
            yield ('Multiple fielding positions can duplicate batting or pitching credits. Aggregate each side '
                   'first at shared grain, including club, competition and period. Check unmatched IDs.')
        if 'logs' in relations:
            if any(isinstance(agg.this,exp.Column) and agg.this.name.lower() in ('runs','against')
                   and tables.get(agg.this.table,'logs')=='logs' for agg in sums):
                yield ('Team runs repeat on participant rows. Verify one contribution per gid and team before '
                       'summing runs or runs allowed. SUM(DISTINCT runs) loses equal scores from different games.')
            for ratio in (n for n in scope.walk() if isinstance(n,exp.Div)):
                left,right=fields(ratio.this),fields(ratio.expression)
                pitching=LOG_TOTALS.keys()-BATTER_CREDITS
                if left & pitching and right & BATTER_CREDITS or right & pitching and left & BATTER_CREDITS:
                    yield ('This ratio crosses pitching and batting credits. Check batting_strikeouts and pa '
                           'against strikeouts and batters_faced. Keep intentional cross-role measures labeled.')
                    break
        if len(relations)<2 or not query.args.get('joins'):continue
        grains={'pitches':1,'plate_appearances':2,'appearances':3,'logs':3,'games':4,
                'player_seasons':5,'team_seasons':6}
        finer=min((grains[t] for t in relations if t in grains),default=0)
        for agg in sums:
            if not isinstance(agg.this,exp.Column):continue
            parent=tables.get(agg.this.table)
            if (grains.get(parent,0)>finer and agg.this.name.lower() in (set(TOTALS.split()) | LOG_TOTALS.keys())):
                yield (f'SUM of {parent} credits after joining finer rows may multiply contributions. '
                       'Check counts before and after the join. Reduce each side to the shared key, '
                       'or use EXISTS for eligibility only.')
                break


def _curated_rates(tree):
    """Read the actual aggregate argument, even behind a misleading output alias."""
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    from . import mart_catalog
    if any(alias.columns for alias in tree.find_all(exp.TableAlias)):return
    for scope in traverse_scope(tree):
        relations={k:source.name for k,(_,source) in scope.selected_sources.items()
                   if isinstance(source,exp.Table) and source.name in mart_catalog.FIELDS}
        if not relations:continue
        sole=next(iter(relations.values())) if len(scope.selected_sources)==1 else None
        for node in scope.walk():
            if not isinstance(node,(exp.Avg,exp.Sum)) or not isinstance(node.this,exp.Column):continue
            arg=node.this
            table=relations.get(arg.table) if arg.table else sole
            if table is None:continue
            key=arg.name.casefold()
            spec=mart_catalog.FIELDS[table].get(key)
            if not spec or spec[0]!='DOUBLE' or spec[2]=='innings':continue
            op='Mean' if isinstance(node,exp.Avg) else 'Sum'
            yield (f'{op} of {table}.{key} gives equal weight to each defined row. '
                   'To report a pooled rate, sum matching, non-missing components first '
                   'and recompute the rate. Check any zero-opportunity rows. '+spec[1])


def interpretation_checks(tree):
    """Explain the arithmetic without vetoing a novel method or introducing an extra pass."""
    from sqlglot import exp
    from itertools import islice
    yield from islice(dict.fromkeys(_curated_rates(tree)),3)
    used=fields(tree)
    if 'delta_run_exp' in used:
        yield ('delta_run_exp is a batting-side change in runs. A positive offensive gain is adverse '
               'for the pitcher. Follow any sign reversal in the formula and name the opportunity unit.')
    if 'delta_home_win_exp' in used:
        yield ('Home-side win expectancy change belongs to a PA. Check repetition across pitch rows '
               'and batting side before attributing the sign or accumulating changes.')
    if 'delta_pitcher_run_exp' in used:
        yield 'Verify the sign and availability of delta_pitcher_run_exp separately before comparing perspectives.'
    if any(agg.this.find(exp.Div) for agg in tree.find_all(exp.Avg)):
        yield ('AVG of ratios gives each defined row one vote. For a pooled opportunity rate use sums '
               'of matching components and compare eligibility, including zero and missing denominators.')
    for ratio in tree.find_all(exp.Div):
        den=ratio.expression.unnest()
        if isinstance(den,exp.Nullif):den=den.this.unnest()
        if not isinstance(den,exp.Count) or not isinstance(den.this,exp.Star):continue
        if 'description' in fields(ratio.this):
            yield ('The base is COUNT(*) over every retained row in the group. Before calling this a '
                   'per-swing rate, verify that the input population itself contains only eligible '
                   'swings. Otherwise describe the actual per-row rate and compute swing counts separately.')
            break
    for window in tree.find_all(exp.Window):
        rank=window.this
        if not isinstance(rank,(exp.DenseRank,exp.Rank,exp.RowNumber)):continue
        if isinstance(rank,exp.RowNumber):
            yield 'ROW_NUMBER gives unique positions even for equal measurements. Verify ties before claiming a sole leader.'
        elif isinstance(rank,exp.DenseRank):
            yield 'DENSE_RANK counts distinct ordering keys. Competition rank skips positions after ties.'
        if order:=window.args.get('order'):
            if order.find(exp.Round):
                yield 'Ranking uses rounded values. Compare unrounded measurements first unless rounded ties were intended.'
            if len(order.expressions)>1 and not isinstance(rank,exp.RowNumber):
                yield 'Ranks tie only on the full ordering key. Additional ID keys can split equal measurements.'
        break


def expression_checks(tree):
    from sqlglot import exp
    from .sql_lineage import LOG_TOTALS
    from .foundation_catalog import FIELDING_TOTALS, TOTALS
    counts=set(LOG_TOTALS) | set(FIELDING_TOTALS) | {'started','reported_start'} | set(TOTALS.split()) | {'is_starter','completed','is_dh'}
    for aggregate in tree.find_all(exp.Max,exp.Min):
        if (isinstance(aggregate.this,exp.Column)
                and aggregate.this.name.casefold() in ('player_id','batter','pitcher','retro_id')):
            yield ('A minimum or maximum ID is not a verified identity for an aggregate. For player comparisons '
                   'group on the unchanged player ID and project it directly, including through CTEs. '
                   'In logs group on player_id and retro_id to retain unmapped players. A team extremum '
                   'cannot establish affiliation. Keep club stints separate from whole-player totals.')
            break
    for counted in tree.find_all(exp.Count):
        operand=counted.this
        if isinstance(operand,exp.Column) and operand.name.casefold() in counts:
            yield 'COUNT of a credit or flag counts non-NULL rows, including zeros. Check whether the intended total requires SUM or a conditional count.'
            break
        if isinstance(operand,(exp.Predicate,exp.And,exp.Or,exp.Not)) or (
                isinstance(operand,exp.Case) and isinstance(operand.args.get('default'),exp.Literal)
                and all(isinstance(arm.args['true'],exp.Literal) for arm in operand.args['ifs'])):
            yield 'COUNT includes false and zero. For successes use COUNT(*) FILTER (WHERE condition) and keep the eligible population separately.'
            break
    for avg in tree.find_all(exp.Avg):
        case=avg.this
        if isinstance(case,exp.Case) and (case.args.get('default') is None or isinstance(case.args['default'],exp.Null)):
            outcomes={arm.args['true'] for arm in case.args['ifs']}
            if len(outcomes)==1 and isinstance(next(iter(outcomes)),exp.Literal):
                yield 'AVG of a single literal with NULL otherwise skips all failures. Define eligible opportunities and include zeros for failures.'
                break
    for div in tree.find_all(exp.Div):
        base=div.expression.unnest()
        if isinstance(base,exp.Nullif):base=base.this.unnest()
        if div.this.unnest()==base:
            yield 'Identical numerator and denominator. Check the population and any shadowed aliases.'
            break
    yield from grain_checks(tree)
    yield from batting_checks(tree)
    yield from role_checks(tree)


def flat_rates(tree,out):
    """Look at complete results, never an ordered top-page sample or guessed metric names."""
    from sqlglot import exp
    rows=out['rows']
    if (len(rows)<3 or not isinstance(tree,exp.Select) or len(tree.expressions)!=len(out['columns'])
            or any(e.is_star for e in tree.expressions)):return []
    results=[]
    for i,item in enumerate(tree.expressions):
        if not item.find(exp.Div,exp.Avg):continue
        values={row[i] for row in rows if row[i] is not None}
        if len(values)<=1 and (not values or type(next(iter(values))) in (int,float)):
            results.append(str(i+1))
    return results


def designated_side(tree):
    """Only prove a side for a direct Daily Logs scan with a conjunctive filter."""
    from sqlglot import exp
    from .sql_tools import where_terms
    if (not isinstance(tree,exp.Select) or len(list(tree.find_all(exp.Select)))!=1
            or [t.name for t in tree.find_all(exp.Table)]!=['logs'] or tree.find(exp.Join)
            or any(alias.columns for alias in tree.find_all(exp.TableAlias))):return
    for term in where_terms(tree):
        field=term.unnest()
        value=True
        if isinstance(field,exp.Not):
            value=False
            field=field.this.unnest()
        elif isinstance(field,(exp.Is,exp.EQ)) and isinstance(field.expression,exp.Boolean):
            value=field.expression.this
            if field.args.get('negate'):continue
            field=field.this
        if isinstance(field,exp.Column) and field.name.casefold()=='is_home':
            return 'home' if value else 'away'


def inspect(tree,out,version):
    """Only defer Analytics' shortcut on an actionable concern. Preserve valid siblings."""
    checks=list(dict.fromkeys(expression_checks(tree)))
    if side:=designated_side(tree):
        version['designated_side']=side
        if any(item.unalias().is_string for item in tree.expressions):
            checks.append(f'This result covers only designated {side} participants. Check literal labels against '
                          'that restriction. A side designation does not identify the park.')
    if columns:=flat_rates(tree,out):
        checks.append('No variation among defined values or no defined results in output column(s) '
                      +', '.join(columns)+' (1-based). Check event counts, NULLs, numerator and denominator '
                      'over the intended population before ranking. A tie or missing coverage can be real.')
    if checks:
        version['review_calculation']=True
    checks.extend(interpretation_checks(tree))
    from .mart_catalog import FIELDS
    binding=version.get('statistical',{})
    groups=binding.get('groups',{})
    if (binding.get('grain') in FIELDS and 'retro_id' not in groups.values()
            and any(field=='player_id' and key in out['columns']
                    and any(row[out['columns'].index(key)] is None for row in out['rows'])
                    for key,field in groups.items())):
        checks.append('NULL player_id can pool unrelated players in the same group. Keep retro_id '
                      'in the grouping for individual records and report unmatched identities separately.')
    used=fields(tree)
    if 'woba_value' in used:
        checks.append('If reporting a weighted rate, describe it as a source-weighted estimate and identify '
                      'the eligible denominator. Do not call it official wOBA without checking event treatment and season weights.')
    if used & FIELDERS.keys():
        checks.append('Fielders identify pre-pitch defensive assignments. Distinct games can overlap across positions. '
                      'Neither exposure nor batting performance establishes defensive quality.')
    spans=version.get('source_spans_not_census',{}).get('statcast_R',{})
    # A warning about a calendar boundary, never a certificate of completeness.
    if early:=[end for _,end in spans.values() if end[5:]<'09-25']:
        checks.append('Regular-season Statcast coverage ends early ('+', '.join(early)+'). '
                      'Use actual observation dates and check common periods before comparing totals. Logs can have different coverage.')
    if checks:
        version['population_checks']=checks+version.get('population_checks',[])
