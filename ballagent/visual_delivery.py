"""Turn-local visual delivery receipt. No model text, source values or selections from prose."""
from collections import Counter
from typing import Literal

from pydantic import Field

from .domain import Strict


class VisualNeed(Strict):
    kind: Literal['players', 'trend', 'mix', 'locations', 'heat', 'density', 'scatter',
                  'park', 'field', 'zone', 'board', 'chart', 'python']
    quote: str = Field(min_length=1, max_length=2400)
    count: int = Field(default=1, ge=1, le=2048)


OPENING = ''' Separately, even for explain, put ONLY explicitly requested graphics in visuals, with a short exact quote from this question. One entry per kind; count is the minimum number of cards, panels or diagrams if specified. players = player cards, trend = season line, mix = repertoire bars, locations = plate distribution (prefer heat, density or scatter if specified), field = tactical diagram, zone = illustrative pitch targets, park = separate park profile, chart = other measured plot, python = explicitly required custom Python plot. Do not infer a graphic from a comparison, player name, park mention or tactic. Omit optional suggestions. Use explain for a lesson using the built-in 2025 park profile or diagram, even with a named venue. A hypothetical on a dated schematic is not a demand to research an actual play or verify a current venue. A separate factual verification request still needs plan.'''


def record(run, question, needs):
    # A proposal without a verbatim user anchor cannot create an obligation.
    required = {}
    for need in needs:
        if need.quote.strip() and need.quote in question:
            required[need.kind] = max(required.get(need.kind, 0), need.count)
    if required:
        run.event('visual_request', required=required)


def requested(run):
    return next((e['required'] for e in run.events if e['event'] == 'visual_request'), {})


def component(spec):
    kind = spec['kind']
    if kind == 'board':
        return spec['view']
    if kind == 'locations':
        return spec['display']
    return kind


def delivered(run):
    """Count distinct records in the final packet, not pre-checkpoint compiler events."""
    counts = Counter()
    seen = set()
    plan = run.presentation or {}
    if plan.get('v') == 1 and plan.get('request') == run.id:
        for item in plan['items']:
            spec = item['spec']
            name = component(spec)
            if spec['kind'] in ('players', 'locations'):
                for ref in spec['refs']:
                    if (name, ref) not in seen:
                        counts[name] += 1
                        seen.add((name, ref))
            else:
                counts[name] += 1
    memory = run.memory or {}
    for row in memory.get('analytical_focus', {}).get('tables', []):
        if row.get('figure') and row['ref'] in memory.get('native_tables', {}):
            digest = row['figure']['sha256']
            if digest not in seen:
                counts['python'] += 1
                seen.add(digest)
    return dict(counts)


FAMILIES = {'locations': ('heat', 'density', 'scatter'), 'board': ('field', 'zone'),
            'chart': ('trend', 'mix', 'heat', 'density', 'scatter', 'python')}


def missing(required, sent):
    return {kind: deficit for kind, count in required.items()
            if (deficit := count - sum(sent.get(k, 0) for k in FAMILIES.get(kind, (kind,)))) > 0}


def terminal(run):
    """Separate evidence closure (often before composition) from overall delivery."""
    result = next((e for e in reversed(run.events) if e['event'] == 'objective_terminal'), {})
    if result.get('status') in ('supported', 'measured', 'explained') and (needs := requested(run)):
        if missing(needs, delivered(run)):
            reason = result.get('reason')
            if reason in ('requirements_supported','sufficient_evidence','explanation','native_measurement'):
                reason = 'presentation_incomplete'
            return {**result, 'status': 'partial', 'reason': reason}
    return result


def report(run):
    """Project only bounded producer-defined enums and handles. Never forward exceptions."""
    required, sent = requested(run), delivered(run)
    available, selected, compiled, rejected = [], [], [], []
    reviewed, offered, admitted = [], [], []
    catalog = False
    acquired = []
    for e in run.events:
        event = e['event']
        if event == 'analysis_result':
            shape = e['spatial']+' grid' if e.get('spatial') else 'PNG' if e.get('figure') else 'table'
            acquired.append(e['ref']+' '+shape+(' (local only)' if e.get('local_only') else ''))
        elif event == 'visual_options':
            available = e['options']
        elif event == 'visual_context':
            if e['role'] == 'judge':
                reviewed = e['tables']
            else:
                offered = e['tables']
                catalog = e['catalog']
        elif event == 'assessment':
            admitted = e.get('tables', [])
        elif event == 'native_delivery' and e.get('provisional'):
            rejected.append('review incomplete; provisional tables not drawable')
        elif event == 'visual_selection':
            selected.append(e['selection'])
        elif event == 'visual_compiled':
            compiled.append(e['component'])
        elif event == 'visual_skipped':
            rejected.append(e['reason'])
    if not (required or acquired or reviewed or available or sent or selected or rejected or offered):
        return None
    accepts = {kind: list(FAMILIES.get(kind, (kind,))) for kind in required}
    return dict(requested=required, accepts=accepts, available=available, catalog=catalog,
                acquired=acquired, judge=reviewed, admitted=admitted,
                composer=offered, selected=selected, compiled=compiled, rejected=rejected,
                delivered=sent, missing=missing(required, sent))
