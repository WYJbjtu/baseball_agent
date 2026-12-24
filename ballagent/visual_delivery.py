"""Turn-local visual delivery receipt. No model text, source values or selections from prose."""
from collections import Counter
import re
from typing import Literal

from pydantic import Field

from .domain import Strict, normal


class VisualMember(Strict):
    """One explicitly identified card, panel, trend point or dated venue."""
    subject: str | None = Field(default=None, min_length=1, max_length=100)
    year: int | None = Field(default=None, ge=1876, le=2100)
    role: Literal['pitcher', 'batter'] | None = None
    game_type: Literal['R', 'S', 'F', 'D', 'L', 'W'] | None = None
    pitch_type: str | None = Field(default=None, pattern='^[A-Z0-9]{1,4}$')
    stand: Literal['L', 'R'] | None = None
    p_throws: Literal['L', 'R'] | None = None
    zone: Literal['fixed', 'personal'] | None = None


class VisualNeed(Strict):
    kind: Literal['identity', 'players', 'trend', 'mix', 'locations', 'heat', 'density', 'scatter',
                  'park', 'field', 'zone', 'board', 'chart', 'bars', 'relationship', 'python']
    quote: str = Field(min_length=1, max_length=2400)
    count: int = Field(default=1, ge=1, le=2048)
    members: list[VisualMember] = Field(default_factory=list, max_length=60)


INTERPRET = ''' In visuals include ONLY graphics explicitly requested, with a short verbatim quote from this question. Do not infer a required visual from a comparison, example, suggestion or delegated choice. identity = compact player or team identity cards (names, portraits or monograms, no statistics; subject only, no role or year), players = statistical player cards, trend = season line (one chart can show multiple groups), bars = category bar chart, relationship = numeric scatter plot, mix = repertoire, locations = measured plate distribution (heat, density or scatter ONLY for plate locations), field = tactical illustration, zone = illustrative targets, park = park profile, chart = other plot, python = explicitly custom Python figure. One entry per comparison. count is the number of cards, panels or diagrams. In members give one object per explicit card or panel, or each requested point on a single trend. For one multi-line comparison use one trend, count 1 with all its members. Request separate trends only when explicitly asked. Use subject ONLY for a named player, ID, club or venue, copied literally. For population series omit subject and role. A pitch, statistic or population is NOT a named entity: use pitch_type alone for a pitch code. Include only user-specified scope: numeric year, player role, game_type (R regular), pitch_type, stand (batter side), p_throws (pitcher hand), zone (fixed/personal). Never guess IDs, groups, seasons, defaults or filters. Omit members for delegated subjects without a specified scope, chart and python.'''


def record(run, question, needs, *, prior=(), continuing=False):
    """Only literal anchors can create a debt. Prior entries were checked on their own turn."""
    active = list(prior)
    sources = [question]
    if continuing and run.context.prior:
        sources.extend(run.context.prior[k] for k in ('question','subject_question','refinement') if run.context.prior.get(k))
    numbers = {v for source in sources for v in re.findall(r'\d+', source)}
    for need in needs:
        if not need.quote.strip() or need.quote not in question:
            continue
        members = []
        for member in need.members:
            scope = member.model_dump(exclude_none=True)
            if member.subject and not (member.subject in numbers if member.subject.isdecimal() else
                                       member.subject.strip() and any(member.subject in s for s in sources)):
                scope.pop('subject')
            if member.year and str(member.year) not in numbers:
                scope.pop('year')
            if scope and scope not in members:
                members.append(scope)
        spec = dict(kind=need.kind, quote=need.quote, count=need.count)
        if members and need.kind not in ('chart', 'python'):
            spec['members'] = members
            if need.kind not in ('trend','bars','relationship'):
                spec['count'] = max(need.count, len(members))
        if spec not in active:
            active.append(spec)
    run.task.visuals = active
    if active:
        run.event('visual_request', required=requested(run))


def requested(run):
    if run.task.visuals:
        counts = Counter()
        for spec in run.task.visuals:
            counts[spec['kind']] += spec['count']
        return dict(counts)
    return next((e['required'] for e in reversed(run.events) if e['event'] == 'visual_request'), {})


def component(spec):
    kind = spec['kind']
    if kind == 'board':
        return spec['view']
    if kind == 'locations':
        return spec['display']
    if kind == 'chart':
        return {'bars':'bars','lines':'trend','scatter':'relationship'}[spec['display']]
    return kind


def _units(run, *, scoped=False):
    """Distinct records in the final packet, not pre-checkpoint compiler events."""
    seen = set()
    plan = run.presentation or {}
    if plan.get('v') == 1 and plan.get('request') == run.id:
        for index, item in enumerate(plan['items']):
            spec = item['spec']
            name = component(spec)
            separate = spec['kind'] in ('identity', 'players', 'locations')
            if spec['kind']=='chart':
                from .statistical import units
                per_line=name=='trend' and requested(run).get('trend',0)>1
                for signature,scopes in units(run,item,per_line,scoped):
                    if (name,signature) not in seen:
                        seen.add((name,signature))
                        yield name,index,scopes
                continue
            if name == 'trend':
                # Repeating a chart at a second anchor isn't a second series.
                series = tuple(sorted((k, r.get('metrics', {}).get('m0', {}).get('column')) for k, r in item['records'].items()))
                if (name, series) in seen:
                    continue
                seen.add((name, series))
            for ref in spec['refs'] if separate else [None]:
                if ref is not None:
                    if (name, ref) in seen:
                        continue
                    seen.add((name, ref))
                scopes = []
                if scoped:
                    from .presentation import bound_scope
                    # A trend is one chart with several points. A card or panel
                    # can only speak for its own row, not a sibling on the page.
                    try:
                        scopes = [bound_scope(run, spec, key, item['records'].get(key))
                                  for key in ([ref] if separate else spec.get('refs', [None]))]
                    except (KeyError, TypeError, IndexError, ValueError, AttributeError, OSError):
                        pass  # An unavailable binding cannot pay scoped debt or veto prose.
                yield name, index, scopes
    memory = run.memory or {}
    for row in memory.get('analytical_focus', {}).get('tables', []):
        if row.get('figure') and row['ref'] in memory.get('native_tables', {}):
            digest = row['figure']['sha256']
            if digest not in seen:
                yield 'python', None, []
                seen.add(digest)


def delivered(run):
    return dict(Counter(name for name, _, _ in _units(run)))


FAMILIES = {'locations': ('heat', 'density', 'scatter'), 'board': ('field', 'zone'),
            'chart': ('trend', 'mix', 'heat', 'density', 'scatter', 'bars', 'relationship', 'python')}


def missing(required, sent):
    return {kind: deficit for kind, count in required.items()
            if (deficit := count - sum(sent.get(k, 0) for k in FAMILIES.get(kind, (kind,)))) > 0}


def _matches(member, scope):
    for key, value in member.items():
        if key == 'subject':
            names = set()
            for label in scope.get('subjects', ()):
                if isinstance(label, str):
                    names.add(normal(label))
                    last, comma, first = label.partition(',')
                    if comma:
                        names.add(normal(first+' '+last))
            if normal(value) not in names:
                return False
        elif scope.get(key) != value:
            return False
    return True


def _coverage(run):
    """One-to-one assignment: a broad request must not consume the only specific match."""
    needs = run.task.visuals
    if not needs:
        return missing(requested(run), delivered(run)), [], []
    units = list(_units(run, scoped=any(n.get('members') for n in needs)))
    slots = []
    for i, need in enumerate(needs):
        members = need.get('members', [])
        # A single common scope applies across a requested quantity. Trend
        # points must occur together, not on unrelated charts.
        trend = need['kind'] == 'trend'
        groups = [members] if need['kind'] in ('trend','bars','relationship') or len(members) <= 1 else [[m] for m in members]
        if trend and need['count'] > 1:
            # One request may enumerate all points for two distinct roles or
            # subjects. Never spread one series' required years across charts.
            by_series = {}
            for member in members:
                key = tuple(sorted((k,v) for k,v in member.items() if k != 'year'))
                by_series.setdefault(key, []).append(member)
            if len(by_series) == need['count']:
                groups = list(by_series.values())
        repeat = len(groups) == 1 and (trend or not any('subject' in m for m in members))
        for j in range(max(len(groups), min(need['count'], len(units)))):
            group = groups[0] if repeat else groups[j] if j < len(groups) else []
            kinds = FAMILIES.get(need['kind'], (need['kind'],))
            candidates = [k for k, (kind, _, scopes) in enumerate(units) if kind in kinds and
                          all(any(_matches(m, s) for s in scopes) for m in group)]
            slots.append((i, bool(group), candidates))
    assigned = {}
    def place(slot, seen):
        for k in slot[2]:
            if k in seen:
                continue
            seen.add(k)
            if k not in assigned or place(assigned[k], seen):
                assigned[k] = slot
                return True
        return False
    # Prefer the specifically named member or design in an otherwise tied shortfall.
    for slot in sorted(slots, key=lambda s: (len(s[2]), not s[1], needs[s[0]]['kind'] in FAMILIES)):
        place(slot, set())
    fulfilled = Counter(s[0] for s in assigned.values())
    matched = sorted({units[k][1] for k, s in assigned.items() if s[1]})
    deficit = Counter()
    due = []
    for i, need in enumerate(needs):
        if gap := need['count'] - fulfilled[i]:
            deficit[need['kind']] += gap
            due.append(need)
    return dict(deficit), due, matched


def outstanding(run):
    """Private, explicitly anchored unfinished requests, never rendered records or prose."""
    return _coverage(run)[1]


def terminal(run):
    """Separate evidence closure (often before composition) from overall delivery."""
    result = next((e for e in reversed(run.events) if e['event'] == 'objective_terminal'), {})
    if result.get('status') in ('supported', 'measured', 'explained') and requested(run):
        if _coverage(run)[0]:
            reason = result.get('reason')
            if reason in ('requirements_supported','sufficient_evidence','explanation','native_measurement'):
                reason = 'presentation_incomplete'
            return {**result, 'status': 'partial', 'reason': reason}
    return result


def report(run):
    """Project only bounded producer-defined enums and handles. Never forward exceptions."""
    required, sent = requested(run), delivered(run)
    available, selected, compiled, rejected = [], [], [], []
    reviewed, offered, admitted, selectors = [], [], [], []
    catalog = False
    acquired = []
    normalized = attempted = repaired = 0
    for e in run.events:
        event = e['event']
        if event == 'analysis_result':
            shape = e['spatial']+' grid' if e.get('spatial') else 'PNG' if e.get('figure') else 'table'
            acquired.append(e['ref']+' '+shape+(' (local only)' if e.get('local_only') else ''))
        elif event == 'visual_options':
            available = e['options']
        elif event == 'visual_context':
            if e['role'] == 'judge':
                reviewed = list(dict.fromkeys([*reviewed,*e['tables']]))
            else:
                offered = e['tables']
                catalog = e['catalog']
                selectors = e.get('selectors',[])
        elif event == 'assessment':
            admitted = e.get('tables', [])
        elif event == 'native_delivery' and e.get('provisional'):
            rejected.append('review incomplete; provisional tables not drawable')
        elif event == 'visual_normalized':
            normalized += 1
        elif event == 'visual_repair':
            attempted += e['attempted']
        elif event == 'visual_repaired':
            repaired += 1
        elif event == 'visual_selection':
            selected.append(e['selection'])
        elif event == 'visual_compiled':
            compiled.append(e['component'])
        elif event == 'visual_skipped':
            rejected.append(e['reason'])
    if not (required or acquired or reviewed or available or sent or selected or rejected or offered):
        return None
    accepts = {kind: list(FAMILIES.get(kind, (kind,))) for kind in required}
    deficit, _, matched = _coverage(run)
    return dict(requested=required, accepts=accepts, available=list(dict.fromkeys(available)), catalog=catalog,
                selector_options=selectors,
                acquired=acquired, judge=reviewed, admitted=admitted,
                composer=offered, selected=selected, compiled=compiled, rejected=rejected,
                normalized=normalized, repair_attempted=attempted, repaired=repaired,
                delivered=sent, missing=deficit, matched_items=matched)
