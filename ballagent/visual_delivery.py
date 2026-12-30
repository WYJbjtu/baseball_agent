"""Turn-local visual delivery receipt. No model text, source values or selections from prose."""
from collections import Counter
import re
from typing import Literal

from pydantic import Field, model_validator

from .domain import Strict, normal


class VisualMember(Strict):
    """One explicitly identified card, panel, trend point or dated venue."""
    subject: str | None = Field(default=None, min_length=1, max_length=100)
    year: int | None = Field(default=None, ge=1876, le=2100)
    role: Literal['pitcher', 'batter'] | None = None
    mode: Literal['recorded','proposed','hypothetical'] | None = None
    game_type: Literal['R', 'S', 'F', 'D', 'L', 'W', 'postseason'] | None = None
    game_type_quote: str | None = Field(default=None,min_length=1,max_length=80)
    pitch_type: str | None = Field(default=None, pattern='^[A-Z0-9]{1,4}$')
    stand: Literal['L', 'R'] | None = None
    p_throws: Literal['L', 'R'] | None = None
    vs: Literal['L', 'R'] | None = None
    zone: Literal['fixed', 'personal'] | None = None


class VisualNeed(Strict):
    @model_validator(mode='before')
    @classmethod
    def shared_order_scope(cls,value):
        # One common mode/hand is sometimes supplied on the order instead
        # of its members. Accept only lossless moves, never resolve conflicts.
        if not isinstance(value,dict) or value.get('kind')!='lineup':return value
        common={k:value[k] for k in ('mode','vs') if k in value}
        members=value.get('members',[])
        if not common or not isinstance(members,list):return value
        if any(not isinstance(m,dict) or any(m.get(k,v)!=v for k,v in common.items()) for m in members):return value
        return {**{k:v for k,v in value.items() if k not in common},
                'members':[{**common,**m} for m in members] or [common]}


    kind: Literal['identity', 'players', 'trend', 'mix', 'locations', 'heat', 'density', 'scatter',
                  'park', 'field', 'zone', 'board', 'chart', 'bars', 'relationship', 'python', 'team', 'lineup']
    quote: str = Field(min_length=1, max_length=2400)
    count: int = Field(default=1, ge=1, le=2048)
    measure_quote: str | None = Field(default=None, min_length=1, max_length=500)
    measures_per_entry: int | None = Field(default=None, ge=1, le=100)
    members: list[VisualMember] = Field(default_factory=list, max_length=60)


INTERPRET = ''' In visuals include ONLY graphics explicitly requested, with a short verbatim quote of the graphic instruction itself. If the user gives the instruction in its own sentence, copy that whole sentence as quote, not a measurement phrase elsewhere. A comparison, summary, table or list alone never requires a chart. Only copy a graphic instruction, never an example, suggestion or delegated choice. lineup = explicitly requested graphic of the batting order or lineup card. A plain order, assignment, or roster request is not a visual requirement. count one per order, NOT per player. For named members of one order keep all together. Within members use mode only when explicit: recorded actual starting order vs proposed or hypothetical choices. For a lineup against a specified opposing hand use vs (L or R). Use p_throws only for an explicit demand for measurements split by pitcher hand. Keep a common scope on one entry without a named hitter when it applies to all nine. team = explicitly requested club badge or card, optional season. A club name on an order is its subject. Never add a separate team graphic just for that name. For a lineup include game_type only with game_type_quote copying the explicit competition name, never inferred from the date, opponent or score. Dated club display vocabulary is available for names on the graphic, including the proper club name in the requested year. This alone is a visual request. Never assume a user seeking the correct team name wants an official logo, document or verification. Retain any expressly requested history, source, verification or measurements. A badge identifies the club and edition year. Competition identifies participants but does not scope the badge itself. For team only include game_type on requested measurements. For team and lineup only, measures_per_entry is the number of statistics explicitly requested ON EACH club or hitter, e.g. two for a lineup card displaying both AVG and OBP. Always copy the exact phrase asking for those numbers into measure_quote. Omit both fields for an ordinary order, names or positions, selection criterion, a separate game total, or stats requested only in prose. identity = compact player or team identity cards (names, portraits or monograms, no statistics; subject only, no role or year), players = statistical player cards, trend = season line (one chart can show multiple groups), bars = category bar chart, relationship = numeric scatter plot, mix = repertoire, locations = measured plate distribution (heat, density or scatter ONLY for plate locations), field = tactical illustration, zone = illustrative targets, park = park profile, chart = other plot, python = explicitly custom Python figure. One entry per comparison. count is the number of cards, panels or diagrams. In members give one object per explicit card or panel, or each requested point on a single trend. For one multi-line comparison use one trend, count 1 with all its members. Request separate trends only when explicitly asked. Use subject ONLY for a named player, ID, club or venue, copied literally. For population series omit subject and role. A pitch, statistic or population is NOT a named entity: use pitch_type alone for a pitch code. Include only user-specified scope: numeric year, player role, game_type (R regular, postseason for playoffs/季后赛, S spring training ONLY, F wild card, D division series, L league championship, W World Series), pitch_type, stand (batter side), p_throws (pitcher hand), zone (fixed/personal). Never guess IDs, groups, seasons, defaults or filters. Omit members for delegated subjects without a specified scope, chart and python.'''


INTERPRET += """ When the user asks for a chart, graph or plot and leaves the format open, use kind chart without members. Keep the statistical scope in the research requirements. Reserve bars, relationship and trend for explicit graphic designs or scoped series. Never infer a required design from the shape of the data."""


def _comparison_only(quote):
    """A generic plot needs a graphic anchor beyond a request to compare.

    Restrict this check to unambiguous English comparison anchors. Leave
    mixed-language requests and named components to the interpreter.
    """
    return (quote.isascii()
            and re.search(r'\b(?:comparisons?|compare|contrasts?|side[- ]by[- ]side)\b',quote,re.I)
            and not re.search(r'\b(?:visual\w*|graphs?|charts?|plots?|plotted|plotting|draw\w*|'
                              r'figures?|graphics?|diagrams?|illustrat\w*|infographics?|maps?|'
                              r'histograms?|bars?|sparklines?|scatter\w*|timelines?)\b',quote,re.I))


_COMPETITION = {
    'R':r'\bregular[- ]season\b|常[规規][赛賽]|例行[赛賽]|temporada regular',
    'S':r'\bspring training\b|春[训訓]|entrenamientos de primavera',
    'postseason':r'\b(?:post[- ]?season|play[- ]?offs?|post?emporada)\b|季[后後][赛賽]|ポストシーズン',
    'F':r'\b(?:wild[- ]?card|[AN]LWC)\b|外卡',
    'D':r'\b(?:division series|[AN]LDS)\b|分[区區][赛賽]|分[区區]系列[赛賽]',
    'L':r'\b(?:league championship series|[AN]LCS)\b|[联聯]盟冠[军軍][赛賽]',
    'W':r'\b(?:world series|fall classic|WS|serie mundial)\b|世界大[赛賽]|ワールドシリーズ',
}


def _lineup_competition(member, sources):
    """Bind a named competition, never one guessed from a calendar date."""
    literal = (member.game_type_quote or '').strip()
    spans = [literal] if literal and any(literal in source for source in sources) else []
    for text in [*spans, *sources]:
        candidates = {code for code,pattern in _COMPETITION.items() if re.search(pattern,text,re.I)}
        if member.game_type in candidates:
            return member.game_type
        if len(candidates)==1:
            return candidates.pop()
        if candidates:
            return None
    # An explicit literal can name a competition in another language.
    if (spans and literal!=member.subject and not literal.isascii()
            and any(c.isalpha() for c in literal) and not any(c.isdigit() for c in literal)):
        return member.game_type


def _order_subject(need, orders, question):
    """A bare club label shared with an order is not a second instruction."""
    if need.kind!='team' or not any(need.quote.strip()==m.subject for m in need.members):
        return False
    if not any(need.quote in v.quote or any(m.subject==need.quote for m in v.members) for v in orders):
        return False
    rest=re.sub(r'\b(?:batting[- ]order|line[- ]?up) cards?\b|打[序线線]卡','',question,flags=re.I)
    return not re.search(r'\b(?:cards?|badges?|crests?|monograms?|logos?|emblems?|insignia|escudos?|tarjetas?)\b'
                         r'|徽章|[队隊]徽|[队隊]卡|标志|標誌|バッジ|ロゴ',rest,re.I)


def _visual_anchor(quote, question):
    """Restore typography to the original span. Never extend to semantic claims."""
    if not quote.strip():return ''
    if quote in question:return quote
    # Models sometimes normalize a dash inside an order or year range.
    pattern=r'[-–—‑]'.join(re.escape(p) for p in re.split('[-–—‑]',quote))
    match=re.search(pattern,question)
    return match[0] if match else ''


def _generic_chart(need, question):
    """Only an unqualified graphic instruction can relax an inferred plot type.

    Check the original clause even if the interpreter quoted just "chart".
    A requested series, point, named design or panel remains specific.
    """
    if need.kind not in ('bars','relationship','trend') or need.count!=1:
        return False
    if re.search(r'\b(?:bars?|lines?|trends?|series|scatter\w*|axes|axis|panels?|histograms?|'
                 r'heatmaps?|density|python|matplotlib|relationships?)\b',question,re.I):
        return False
    clauses=re.split(r'[,.;!?，。；！？\n]|\b(?:and|plus)\b',question,flags=re.I)
    graphic=r'(?:chart|plot|graph|figure|visuali[sz]ation)'
    matches=[s.strip() for s in clauses if re.search(graphic+'|[图圖]表',s,re.I)
             and (need.quote.strip() in s or s.strip() in need.quote)]
    if len(matches)!=1:return False
    return re.fullmatch(
        r'(?:(?:please|also|include|add|show|give|provide|draw|make|create|supply|me)\s+)*'
        r'(?:(?:a|an|one|1|simple|clear|small|compact|useful|well[- ]labelled|well[- ]labeled|labeled|labelled)\s+)*'
        +graphic+r'(?:\s+please)?|(?:[请請并並再]|附上|加上|提供|包括|[绘繪]制)*(?:一[张張个個幅])?[图圖]表',matches[0],re.I) is not None


def _kind(need, question):
    if _generic_chart(need,question):
        return 'chart'
    # In baseball "scatter" also describes the location of individual pitches.
    # Explicit axes for a statistical comparison belong to the relationship plot.
    if (need.kind=='scatter' and not any(m.zone for m in need.members)
            and not re.search(r'\b(?:plate|locations?|zone|field)\b|好球带|落点',need.quote,re.I)
            and re.search(r'\bhorizontal\b|\bx[- ]axis|横轴',need.quote,re.I)
            and re.search(r'\bvertical\b|\by[- ]axis|纵轴',need.quote,re.I)):
        return 'relationship'
    return need.kind


def record(run, question, needs, *, prior=(), continuing=False):
    """Only literal anchors can create a debt. Prior entries were checked on their own turn."""
    active = list(prior)
    sources = [question]
    if continuing and run.context.prior:
        sources.extend(run.context.prior[k] for k in ('question','subject_question','refinement') if run.context.prior.get(k))
    numbers = {v for source in sources for v in re.findall(r'\d+', source)}
    anchored=[v.model_copy(update={'quote':quote,'kind':_kind(v,question)}) for v in needs
              if (quote:=_visual_anchor(v.quote,question))]
    orders = [v for v in anchored if v.kind=='lineup']
    for need in anchored:
        if need.kind == 'chart' and _comparison_only(need.quote) and _comparison_only(question):
            continue
        if _order_subject(need, orders, question):
            continue
        members = []
        for member in need.members:
            scope = member.model_dump(exclude_none=True,exclude={'game_type_quote'})
            # A competition can identify the clubs without defining a
            # statistic on their dated badges. Keep measured scope intact.
            if need.kind=='team' and not need.measures_per_entry:
                scope.pop('game_type',None)
            if need.kind=='lineup' and member.game_type:
                if code:=_lineup_competition(member,sources):
                    scope['game_type']=code
                else:
                    scope.pop('game_type')
            if need.kind!='lineup':
                scope.pop('mode',None)
                scope.pop('vs',None)
            if member.subject and not (member.subject in numbers if member.subject.isdecimal() else
                                       member.subject.strip() and any(member.subject in s for s in sources)):
                scope.pop('subject')
            if member.year and str(member.year) not in numbers:
                scope.pop('year')
            if scope and scope not in members:
                members.append(scope)
        spec = dict(kind=need.kind, quote=need.quote, count=need.count)
        # A slot number, team score or duration is not a statistic per
        # player. Require a separate literal measurement anchor or an
        # explicit per-entry expression in the original request.
        if (need.kind in ('team','lineup') and need.measures_per_entry and (
                need.measure_quote and need.measure_quote.strip() and need.measure_quote in question
                or re.search(r'\b(?:per|each|every) (?:batter|hitter|player|club|team)\b|每(?:位|个|個|名|支)?(?:人|球员|球員|球隊|队|隊|打者)',question,re.I))):
            spec['measures_per_entry']=need.measures_per_entry
        if members and need.kind not in ('chart', 'python'):
            spec['members'] = members
            if need.kind not in ('trend','bars','relationship','lineup'):
                spec['count'] = max(need.count, len(members))
        if need.kind=='team' and re.search(r'\b(?:pair of|two) (?:club |team )?(?:badges|cards)\b',need.quote,re.I):
            spec['count']=max(spec['count'],2)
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


def _visible_measures(item):
    if item['spec']['kind'] not in ('team','lineup'):
        return 0
    return min((sum(metric.get('value') is not None
                    for metric in item['records'][ref].get('measurement',{}).get('metrics',{}).values())
                for ref in item['spec']['refs']),default=0)


def _units(run, *, scoped=False):
    """Distinct records in the final packet, not pre-checkpoint compiler events."""
    seen = set()
    plan = run.presentation or {}
    if plan.get('v') == 1 and plan.get('request') == run.id:
        # Prefer a complete measured version of a repeated card while
        # counting one identity or order only once.
        for index, item in sorted(enumerate(plan['items']),key=lambda pair:-_visible_measures(pair[1])):
            spec = item['spec']
            name = component(spec)
            separate = spec['kind'] in ('identity', 'players', 'locations')
            if spec['kind'] in ('team','lineup'):
                # Placement, editorial notes and metric changes do not make
                # a second order. Repeated team editions are one identity.
                signature = (name,tuple(spec['refs']),spec.get('mode')=='recorded',spec.get('vs'),
                             (spec.get('team') or {}).get('teamId'),spec.get('year'),
                             tuple(item['records'][r].get('year') for r in spec['refs']),
                             tuple(sorted((spec.get('game') or {}).items())))
                if signature in seen:
                    continue
                seen.add(signature)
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
            tab=memory['native_tables'][row['ref']]
            if tab.get('local_only'):continue
            if digest not in seen:
                from .artifacts import figure
                plot=None
                if tab.get('source')=='python':
                    if tab.get('version',{}).get('raster_bars'):plot='bars'
                    elif tab.get('raster_scatter'):plot='relationship'
                if plot and figure(tab)!=row['figure']:plot=None
                yield 'python', None, [dict(plot=plot,digest=digest)]
                seen.add(digest)


def delivered(run):
    return dict(Counter(name for name, _, _ in _units(run)))


FAMILIES = {'identity':('identity','team'), 'locations': ('heat', 'density', 'scatter'), 'board': ('field', 'zone'),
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
        elif key=='mode' and value in ('proposed','hypothetical'):
            # One editorial order can be both proposed and hypothetical.
            # Neither label substitutes for a recorded start.
            if scope.get(key) not in ('proposed','hypothetical'):
                return False
        elif key=='game_type' and value=='postseason':
            from .domain import COMPETITIONS
            if scope.get(key) not in COMPETITIONS['postseason']:
                return False
        elif scope.get(key) != value:
            return False
    return True


def _covered_member(kind,member,scopes):
    if kind!='lineup':
        return any(_matches(member,s) for s in scopes)
    # An individual batter can have a distinct split or season in a
    # cross-era order. A club-wide or unnamed constraint covers all nine.
    matched=[s for s in scopes if 'subject' not in member or _matches({'subject':member['subject']},s)]
    return bool(matched) and all(_matches(member,s) for s in matched)


def _explain(deficit, units, assigned, needs):
    """Classify only unmatched units. This pass cannot satisfy any request."""
    extra=[u for i,u in enumerate(units) if i not in assigned]
    absent=deficit.copy()
    scope,plot=Counter(),Counter()
    for kind in deficit:
        for unit in extra.copy():
            name,_,scopes=unit
            if not absent[kind]:break
            if name in FAMILIES.get(kind,(kind,)) or name=='python' and scopes[0]['plot']==kind:
                scope[kind]+=1
                absent[kind]-=1
                extra.remove(unit)
    for name,_,scopes in extra:
        if name=='python':
            kind=next((k for k in deficit if absent[k] and k in FAMILIES['chart']),None)
            if kind:
                plot[kind]+=1
                absent[kind]-=1
    figures={units[k][2][0]['digest']:needs[slot[0]]['kind'] for k,slot in assigned.items()
             if units[k][0]=='python' and units[k][2][0]['plot']==needs[slot[0]]['kind']}
    return dict(unconfirmed_scope=dict(scope),unconfirmed_plot=dict(plot),absent=dict(+absent),matched_figures=figures)


def _coverage(run, receipt=None):
    """One-to-one assignment: a broad request must not consume the only specific match."""
    needs = run.task.visuals
    if not needs:
        return missing(requested(run), delivered(run)), [], []
    units = list(_units(run, scoped=any(n.get('members') for n in needs)))
    measures={i:_visible_measures(run.presentation['items'][i]) for _,i,_ in units if i is not None}
    slots = []
    for i, need in enumerate(needs):
        members = need.get('members', [])
        # A single common scope applies across a requested quantity. Trend
        # points must occur together, not on unrelated charts.
        groups = [members] if need['kind'] in ('trend','bars','relationship','lineup') or len(members) <= 1 else [[m] for m in members]
        if need['kind']=='lineup' and need['count']>1:
            # Preserve explicit alternatives such as orders vs LHP and RHP.
            # Keep all specified batters for one order together.
            for key in ('vs','p_throws','mode','year','subject'):
                choices = {m.get(key) for m in members}
                if None not in choices and len(choices)==need['count']:
                    groups = [[m for m in members if m[key]==choice] for choice in sorted(choices)]
                    break
        if need['kind'] in ('trend','bars','relationship') and need['count'] > 1:
            # One request may enumerate all points for two distinct roles or
            # subjects. Never spread one series' required years across charts.
            by_series = {}
            for member in members:
                key = tuple(sorted((k,v) for k,v in member.items() if k != 'year'))
                by_series.setdefault(key, []).append(member)
            if len(by_series) == need['count']:
                groups = list(by_series.values())
        # A single shared constraint applies to every requested chart.
        # Distinct scopes need separate charts when explicitly enumerated.
        repeat = len(groups) == 1 and (need['kind'] in ('trend','lineup','bars','relationship')
                                       or not any('subject' in m for m in members))
        for j in range(max(len(groups), min(need['count'], len(units)))):
            group = groups[0] if repeat else groups[j] if j < len(groups) else []
            kinds = FAMILIES.get(need['kind'], (need['kind'],))
            minimum=need.get('measures_per_entry')
            # A raster can establish a plot type only. A statistical scatter
            # cannot verify a plate-location plot, subject, year or filter.
            candidates = [k for k, (kind, index, scopes) in enumerate(units)
                          if (kind in kinds or kind=='python' and not members and scopes[0]['plot']==need['kind']) and
                          (not minimum or measures.get(index,0)>=minimum) and
                          all(_covered_member(kind,m,scopes) for m in group)]
            slots.append((i, bool(group or minimum), candidates))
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
    if receipt is not None:receipt.update(_explain(deficit,units,assigned,needs))
    return dict(deficit), due, matched


def outstanding(run):
    """Private, explicitly anchored unfinished requests, never rendered records or prose."""
    return _coverage(run)[1]


def terminal(run):
    """Separate evidence closure (often before composition) from overall delivery."""
    result = next((e for e in reversed(run.events) if e['event'] == 'objective_terminal'), {})
    from .recovery import pending, with_obligation
    if issue:=pending(run):
        return with_obligation(result,issue)
    method = next((e.get('method') for e in reversed(run.events) if e['event']=='final'),None)
    if method in ('native fallback','assessed fallback') and result.get('status') in ('supported','measured','explained'):
        return {**result, 'status':'unanswered' if result['status']=='explained' else 'partial',
                'reason':'composition_incomplete'}
    if (result.get('status') in ('supported','measured','explained')
            and any(e['event']=='composition' and e.get('comparison_incomplete') for e in run.events)):
        return {**result,'status':'partial','reason':'comparison_incomplete'}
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
    if 'bars' in accepts and any(v['kind']=='bars' and not v.get('members') for v in run.task.visuals):
        accepts['bars'].append('python bar plot')
    if 'relationship' in accepts and any(v['kind']=='relationship' and not v.get('members') for v in run.task.visuals):
        accepts['relationship'].append('python scatter plot')
    detail={}
    deficit, _, matched = _coverage(run,detail)
    return dict(requested=required, accepts=accepts, available=list(dict.fromkeys(available)), catalog=catalog,
                selector_options=selectors,
                acquired=acquired, judge=reviewed, admitted=admitted,
                composer=offered, selected=selected, compiled=compiled, rejected=rejected,
                normalized=normalized, repair_attempted=attempted, repaired=repaired,
                delivered=sent, missing=deficit, matched_items=matched, **detail)
