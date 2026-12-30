"""Turn-local Composer choices. Never a roster, new evidence or persistent draft."""
import json
import re

from . import assignments, lineups, presentation


STYLE = """
Write only finished copy. Resolve the choice, names, counts, arithmetic and direction before the first sentence. State the result once. If a number of cases was requested, keep that exact number in the comparison, tables and visuals. Supporting research and alternate candidates are not extra deliverables. Use a short answer for a single choice. A strikeout is not a measured swing and miss. A home run total does not measure contact quality or approach. Equal game counts cannot rule out schedule, park, health or opponent effects. Do not supply examples of actual parks, players, lineup changes or contextual facts from memory. Keep inference proportional to the measured contrast. A power metric is not the probability of reaching base. Use native labels, never guess a name from a numeric ID. Omit technical IDs when names are available. Distinguish a rate per inning from a share of batters faced. Explain the decisive reason and a genuine tradeoff. Keep meaningful alternatives clearly conditional. No planning, discarded drafts, self-questions, reversals, or comments about editing. Respect the precise baseball unit, era and depth requested. An opposing pitcher can define a matchup without needing a pitching staff. Never turn a lineup into a roster or invent extra investigations. State limitations that affect the choice. Treat proposed roles as decisions. Do not infer defensive merit from hitting or guaranteed pitches, runs or protection from batting order. In a hypothetical exercise explain intended usage rather than asserting unverified records, health, availability or handedness.
"""

RATES = """
Verify each baseball rate against its actual components before writing. AVG = H/AB. SLG = total bases/AB. ISO = SLG − AVG. OBP = (H+BB+HBP)/(AB+BB+HBP+SF). A sacrifice fly counts in that denominator, a sacrifice bunt does not. OPS = OBP + SLG. Pool counts first, compute component rates at full precision, round only the final results. A zero denominator means undefined. For per-nine pitching rates multiply the relevant event count by 27 and divide by outs in those same outings. A K rate per batter faced has a different denominator. When comparing volumes, separate opportunity counts from rates per opportunity. Check any claim about which groups expanded or fell against the same two endpoints. Missing observations can affect means even if both samples are large.
"""


PLAY = """
For each scenario track the starting outs and name each occupied base. Evaluate each out in chronological order. A runner forced by the batter becoming a runner can be tagged for a force out before reaching the required base. Retiring a trailing runner, including the batter at first, removes the force ahead immediately. Reversing the order of outs can change a force to a time play. Each force requires an unbroken chain of occupied bases from first through that runner at the start of the play. With runners on second and third only, FIRST is open and neither runner is forced. For scoring, identify the actual THIRD out. A batter-runner out before first, a force out, or a preceding runner out for missing a base can nullify a run regardless of timing. For an ordinary time play, the runner touching home must be a different runner from the one tagged out. Check that both paths and the timing are possible. Do not add a variation unless requested.
"""


def scope(run):
    return set(getattr(run.task.understanding,'deliverables',None) or ())


def defer_preview(run):
    return (bool(scope(run)) or run.recovering_role=='composer' or
            any(e['event']=='generation_recovery' and e['role']=='composer' for e in run.events))


def can_edit(run):
    return (run.product_meter and not run.restricted and not run.finishing()
            and not run.finalizing_for_capacity and not run.acquisition_stop)


def order_text(item):
    """Plain text remains available when the client cannot mount the card."""
    return ' · '.join(n+' '+r['name']+(' ('+r['position']+')' if r.get('position') else '')
                      for n,k in zip('①②③④⑤⑥⑦⑧⑨',item['spec']['refs'],strict=True)
                      for r in [item['records'][k]])


def repeats_order(text,item=None):
    """Avoid repeating a checked card as a second numbered list."""
    slots=re.findall(r'(?m)^\s*(?:\|\s*)?(?:\*\*)?([1-9])(?:\*\*)?(?:\s*\||[.)、]\s+)',text)
    if '123456789' in ''.join(slots):return True
    if all(mark in text for mark in '①②③④⑤⑥⑦⑧⑨'):return True
    if not item:return False
    # An inline sequence can disagree even when the first two names
    # coincide. Require a list of short entries and actual card names.
    from .domain import normal
    names={normal(r['name']) for r in item['records'].values()}
    listed=set()
    for line in text.splitlines():
        normalized=normal(line)
        if len(names)==9 and all(name in normalized for name in names):return True
        if '|' in line or re.match(r'^\s*[-*+•]\s+',line):
            listed.update(name for name in names if name in normalized)
            if len(listed)==9:return True
        parts=re.split(r'[,，、·→]',line)
        if len(parts)<8:continue
        for i in range(len(parts)-7):
            middle=[normal(s.strip(' *')) for s in parts[i+1:i+7]]
            if (all(0<len(s)<=64 and len(s.split())<=6 and not any(c.isdigit() for c in s)
                    for s in middle) and len(names.intersection(middle))>=2):return True
    return False


def bind_order(run,raw):
    """Resolve the proposed nine before any layout, paging or rendering.

    An unknown optional metric may be dropped only if exactly the same
    rows, identity, team, period and matchup independently bind. A failed
    scope, role or identity check is never repaired by dropping a constraint.
    """
    presentation.require(len(json.dumps(raw,allow_nan=False).encode())<=6500,'selector byte limit')
    normalized=presentation.normalize(dict(raw,after=1))
    if assignments.playable(run):
        # Diagnose an omitted slot before the nine-entry schema rejects it.
        # Only position codes and lengths are safe to echo. These entries
        # have not yet had their identity and evidence bindings checked.
        sizes=[f'{len(v)} {k}' for k in ('order','rows','positions')
               if isinstance(v:=normalized.get(k),list) and len(v)!=9]
        if sizes:
            issues=['Expected nine entries, received '+', '.join(sizes)]
            positions=normalized.get('positions')
            if positions is None and isinstance(normalized.get('order'),list):
                positions=[p.get('position') for p in normalized['order'] if isinstance(p,dict)]
            if isinstance(positions,list):
                missing=assignments.missing_positions(positions,assignments.ninth(run))
                if missing:issues.append('Missing '+', '.join(missing))
            raise assignments.IncompleteOrder(issues,[])
    view=lineups.Lineup.model_validate(normalized)
    spec,records=lineups.batting_order(view,run)
    return dict(after=1,spec=dict(v=1,**spec),records=records)


def recovery(prompt,data):
    """Preserve all evidence and restrictions. Discard optional layout work,
    never continue an exhausted sentence or ask the model to revise it.
    """
    writing,marker,guide=prompt.partition(presentation.GUIDE)
    required=data.get('requested_graphics') and not data.get('article_only')
    compact=dict(data)
    if not required:
        compact.pop('presentation_options_not_evidence',None)
    elif marker:
        writing+=presentation.GUIDE+guide
    instruction=("""
Produce a fresh, short, finished answer in the user's language. Do not discuss an earlier attempt. Decide silently and give a single conclusion, its key support and any essential limitation. One compact paragraph or list per requested result. No introduction, draft reasoning, corrections, rhetorical questions, inspection or optional extensions. Use only supplied evidence for facts. Stop immediately after the requested content."""
                 + (' Append ONLY explicitly required and supported selectors.' if required else ' Prose only.'))
    return writing+instruction,compact
