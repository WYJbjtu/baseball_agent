"""Deterministic structure for a proposed nine. No player ratings or batting strategy."""
from .foundation_catalog import FIELDERS, POSITIONS
from .sql_lineage import id_columns, row_version

FIELD = POSITIONS[1:]
ROLES = (*POSITIONS, 'DH')
BY_NUMBER = dict(enumerate(POSITIONS, 1))
PARTICIPANTS = {'pitcher': 'P', **FIELDERS}


def playable(run):
    reading = run.task.understanding
    scope = getattr(reading, 'deliverables', None) or ()
    return ('batting_order' in scope and 'recorded_order' not in scope
            and getattr(reading, 'fielding', None) in ('alignment', 'experience'))


def ninth(run):
    return {'dh': 'DH', 'no_dh': 'P'}.get(getattr(run.task.understanding, 'batting_rule', None))


def missing_positions(positions, rule):
    missing = [pos for pos in FIELD if pos not in positions]
    if rule and rule not in positions:
        missing.append(rule)
    elif not rule and 'P' not in positions and 'DH' not in positions:
        missing.append('DH or P')
    return missing


def _observed(tab, groups, year):
    """Use dimensions from the same native participant, never joined marginals."""
    positions = {}
    for group in groups:
        fields = group['columns']
        if len(set(fields.values()))!=len(fields):
            continue
        indices = {v:tab['columns'].index(k) for k,v in fields.items()}
        rows = tab['rows']
        if year is not None:
            season = indices.get('season',indices.get('game_year'))
            if season is not None:
                rows = [r for r in rows if r[season]==year]
            elif 'game_date' in indices:
                rows = [r for r in rows if str(r[indices['game_date']]).startswith(str(year)+'-')]
            elif group['years']!=[year]:
                continue  # Pooled workload cannot identify a single season.
        if group['relation'] in ('fielding','player_fielding_seasons','game_starting_lineups') and 'player_id' in indices:
            for row in rows:
                pid = row[indices['player_id']]
                if 'position' in indices:
                    pos = row[indices['position']]
                elif 'position_number' in indices:
                    number = row[indices['position_number']]
                    pos = BY_NUMBER.get(number) if type(number) is int else None
                else:
                    continue
                if pos in POSITIONS and type(pid) is int and pid>0:
                    positions.setdefault(pos,{})[pid] = None
        elif group['relation']=='pitches':
            for key,pos in PARTICIPANTS.items():
                if key not in indices:
                    continue
                for row in rows:
                    if type(pid:=row[indices[key]]) is int and pid>0:
                        positions.setdefault(pos,{})[pid] = None
    return {pos:list(players) for pos,players in positions.items()}


def position_groups(tab, *, legacy_labels=False, year=None):
    """Find candidate pairs, even in a one-position supplemental cohort.

    Native results need unchanged identity and position lineage. Judge
    still owns the method, scope and workload.
    Never interpret a numeric batting slot, rank, count or team as a position.
    """
    version = tab.get('version', {})
    if tab.get('local_only') or not tab.get('rows'):
        return {}
    if observed:=version.get('observed_keys'):
        if positions:=_observed(tab,observed,year):
            return positions
        if year is not None and any({'position','position_number'} & set(g['columns'].values()) or
                                    PARTICIPANTS.keys() & set(g['columns'].values()) for g in observed):
            return {}
    if year is not None and tab.get('years')!=[year]:
        return {}
    if 'dimensions' not in version:
        return {}
    columns = tab['columns']
    keys = id_columns(tab).intersection(columns)
    if len(keys) != 1:
        return {}
    key, = keys
    source = version.get('identity_columns', {}).get(key)
    direct = PARTICIPANTS.get(source)
    binding = version.get('statistical', {})
    native = binding.get('grain') == 'fielding'
    grouped = binding.get('groups', {}) if native else {}
    if native:
        scope = binding.get('scope', {})
        direct = scope.get('position') or BY_NUMBER.get(scope.get('position_number'))
        if grouped.get(key) != 'player_id' or not (
                direct or {'position','position_number'}.intersection(grouped.values())):
            return {}
    sources = version.get('source_relations') or version.get('relations') or ()
    if sources and ('fielding' if native else 'pitches') not in sources:
        return {}
    # Legacy grouped inputs can carry just dimensions and identity columns.
    # For workbench results a constant attached to an unrelated player key
    # is never enough, even when the method mentions a defensive field.
    legacy = legacy_labels and not (sources or binding or 'aggregate_columns' in version or tab.get('code'))
    if not (native or direct or version.get('variants') or legacy):
        return {}
    candidates = []
    for j, col in enumerate(columns):
        if col == key:
            continue
        if grouped.get(col) in ('position','position_number'):
            candidates = [j]
            break
        if native:
            continue
        values = [row[j] for row in tab['rows']]
        if not all(v is None or isinstance(v, str) and v in ROLES for v in values):
            continue
        # Resolve a tagged UNION by its proven branch, independent of
        # the output name or number of defensive roles in the cohort.
        if 'variants' in version:
            if all(col in branch['match'] for branch in version['variants']):
                candidates.append(j)
        elif legacy and (col.lower() in ('position', 'pos', 'defensive_position', 'fielding_position')
                         or len(set(values)-{None}) >= 6):
            candidates.append(j)
    if not direct and len(candidates) != 1 and 'variants' not in version:
        return {}
    i = columns.index(key)
    groups = {}
    for row in tab['rows']:
        pos = direct or (row[candidates[0]] if candidates else None)
        if not direct and candidates and grouped.get(columns[candidates[0]]) == 'position_number':
            pos = BY_NUMBER.get(pos) if type(pos) is int else None
        if 'variants' in version:
            # The constant used to discriminate two UNION branches can
            # disagree with the actual fielder column in one of them.
            origin = row_version(tab,dict(zip(columns,row))).get('identity_columns',{}).get(key)
            if candidates and PARTICIPANTS.get(origin) != pos:
                continue
            pos = PARTICIPANTS.get(origin)
        if pos in ROLES and type(row[i]) is int and row[i] > 0:
            groups.setdefault(pos, {})[row[i]] = None
    return {pos: list(ids) for pos, ids in groups.items()}


def admitted_groups(run, refs=None, *, year=None):
    from .presentation import table
    from .observed_keys import retained
    groups = {}
    if not run.assessment:
        return groups
    for ref, _ in run.assessment.table_lines:
        if (refs is not None and ref not in refs) or ref in run.assessment.unreviewed:
            continue
        try:
            tab, _ = table(run, ref)
        except (KeyError, ValueError, TypeError):
            continue
        if not retained(run,ref,tab):
            continue
        if pairs := position_groups(tab,legacy_labels=not playable(run),year=year):
            groups[ref] = pairs
    return groups


def coverage(groups, rule):
    """Augmenting paths detect shared candidates without choosing a lineup.

    A failed path identifies roles competing for too few distinct people.
    DH has no defensive experience requirement. Pitcher is part of the
    batting nine only in a no-DH game. This is an upper bound across groups,
    before checking periods, workload, batting or any other qualifications.
    """
    roles = FIELD + (('P',) if rule == 'P' else ())
    pool = {pos: set() for pos in roles}
    for table in groups.values():
        for pos in roles:
            pool[pos].update(table.get(pos, ()))
    used = {}

    def augment(pos, seen):
        if pos in seen:
            return False
        seen.add(pos)
        for pid in pool[pos]:
            if pid not in used or augment(used[pid], seen):
                used[pid] = pos
                return True
        return False

    conflicts = []
    for pos in roles:
        seen = set()
        if pool[pos] and not augment(pos, seen):
            conflicts.append(sorted(seen))
    return dict(position_refs=list(groups), missing_groups=[p for p in roles if not pool[p]],
                competing_for_too_few_players=conflicts, max_distinct_defenders=len(used))


def research_context(run):
    """A diagnostic about outputs, never an admission or evidence of absence."""
    rule = ninth(run)
    info = dict(positions_once=[*FIELD, rule or 'DH or P'],
                check='Keep nine distinct identities. Separate eligibility, workload, quality and sequencing. '
                      'For actual experience keep a direct player_id and position grouping or grouped fielder IDs, '
                      'with usable alternatives for scarce positions. Check methods and scope.')
    if run.tables:
        # A fresh review can include newly executed, as-yet-unassessed results.
        from .assessment import defective_refs
        from .lab import input_restriction
        bad = defective_refs(run)
        groups = {k: g for k, t in run.tables.items()
                  if k not in bad and not input_restriction(run,t) and (g := position_groups(t))}
        info.update(coverage(groups, rule),
                    scope='Candidate labels across visible tables, before checking filters or batting eligibility. '
                          'Missing groups may reflect limited acquisition or projection. Inspect existing evidence '
                          'or seek unresolved roles when material. Preserve supported candidates.')
    return info


class IncompleteOrder(ValueError):
    """Only the diagnostic (positions and slot numbers) may reach a model."""
    def __init__(self, issues, retained, *, corrections=None):
        super().__init__('. '.join(issues))
        self.retained = retained
        self.corrections = corrections


def position_correction(rows, rule, experience):
    '''One feasible repair for Composer's own nine, never a personnel choice.

    Minimize changes with dynamic programming over subsets of the nine
    positions. Only slot numbers and positions leave this calculation.
    '''
    if (experience is None or len(rows)!=9 or {r['slot'] for r in rows}!=set(range(1,10))
            or len({r['player'] for r in rows if r['player'] is not None})!=9):
        return
    # Never decide which batting rule applies to an unspecified scenario.
    if not rule:
        extra={r.get('position') for r in rows} & {'DH','P'}
        if len(extra)!=1:return
        rule,=extra
    best={frozenset():{}}
    for row in rows:
        choices=[p for p in (*FIELD,rule) if p=='DH' or any(
            row['player'] in group.get(p,()) for group in experience.values())]
        candidates={}
        for used,edits in best.items():
            for pos in choices:
                if pos in used:continue
                key=used|{pos}
                new=edits if pos==row.get('position') else {**edits,str(row['slot']):pos}
                if key not in candidates or len(new)<len(candidates[key]):
                    candidates[key]=new
        best=candidates
    return next(iter(best.values()),None)


def validate(rows, *, complete=False, rule=None, experience=None):
    """Check individually bound picks together, before layout or article text."""
    issues = []
    invalid = set()
    assignments = {}
    people = {}
    for row in rows:
        player, pos, slot = row['player'], row.get('position'), row['slot']
        if player is not None:
            people.setdefault(player, []).append(slot)
        elif complete:
            issues.append(f'Unresolved identity in slot {slot}')
            invalid.add(slot)
        if pos:
            assignments.setdefault(pos, []).append(slot)
            if experience is not None and pos != 'DH' and not any(
                    player in table.get(pos, ()) for table in experience.values()):
                issues.append(f'No matched experience for {pos} in slot {slot}')
                invalid.add(slot)
        elif complete:
            issues.append(f'Unassigned slot {slot}')
            invalid.add(slot)
    duplicates = [('Duplicate batter', v) for v in people.values()]
    duplicates.extend((f'Duplicate {pos}', v) for pos, v in assignments.items())
    for label, slots in duplicates:
        if len(slots) > 1:
            issues.append(f'{label} in slots {", ".join(map(str, slots))}')
            invalid.update(slots)
    if complete:
        missing = missing_positions(assignments, rule)
        if rule:
            other = 'P' if rule == 'DH' else 'DH'
            if other in assignments:
                issues.append(f'Use {rule} instead of {other} in this scenario')
                invalid.update(assignments[other])
        if missing:
            issues.append('Missing ' + ', '.join(missing))
    if {'P', 'DH'} <= assignments.keys() and not rule:
        issues.append('P and DH cannot occupy separate batting slots')
        invalid.update(assignments['P'] + assignments['DH'])
    if issues:
        raise IncompleteOrder(issues, [r for r in rows if r['slot'] not in invalid],
                              corrections=position_correction(rows,rule,experience) if complete else None)
