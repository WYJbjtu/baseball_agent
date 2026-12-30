"""Editorial pointers into a final article, separate from the evidence and display."""
import json
import re

from . import assignments, identity, lineups


GUIDE = '''
For a selection, strategy, definition or material assumption worth carrying forward, you may add one control under :::visuals even without a graphic: {"kind":"decision","type":"selection","quote":"exact short sentence or contiguous Markdown rows"}. Use selection only for affirmative picks, naming only those chosen, in order. Use recommendation for advice involving alternatives or exclusions. Also supported: definition, hypothesis, assumption. Copy the final wording verbatim with qualifications. This records no facts.
'''


def anchor(text, suffix):
    """No generated list of winners. Only point to delivered wording.

    An editorial rewrite can change the choice. Never match loosely or
    accept multiple competing annotations.
    """
    from .presentation import MAX_VIEWS, unique
    found=[]
    for line in suffix.splitlines()[:MAX_VIEWS+1]:
        if len(line)>2200:continue
        try:raw=json.loads(line,object_pairs_hook=unique)
        except (ValueError,RecursionError):continue
        if not isinstance(raw,dict) or raw.get('kind')!='decision':continue
        quote=raw.get('quote')
        if (raw.keys()!={'kind','type','quote'} or not isinstance(quote,str)
                or not 1<=len(quote.strip())<=960 or text.count(quote)!=1
                or raw['type'] not in ('selection','recommendation','definition','hypothesis','assumption')):
            return
        # A substring alone can omit a negation or a qualification. Carry
        # its full lines, including every cell in the selected table rows.
        i=text.index(quote)
        start=text.rfind('\n',0,i)+1
        end=text.find('\n',i+len(quote))
        block=text[start:end if end>=0 else None].strip()
        if len(block)<=1200:found.append((raw['type'],block))
    if len(found)==1:return found[0]


def markdown_order(run,text):
    """Only a single explicit numbered nine in a proposed-order answer.

    No inference from a leaderboard, a positional pool, bare row order or
    the first nine names in a paragraph. Never use private register labels.
    """
    from .domain import normal
    from .editorial import scope
    if (not (assignments.playable(run) or 'batting_order' in scope(run)) or 'recorded_order' in scope(run)
            or sum(v.get('count',1) for v in run.task.visuals if v['kind']=='lineup')>1):
        return
    rows=[]
    for line in text.splitlines():
        if '|' not in line:continue
        cells=[s.strip(' *_\t') for s in line.strip().strip('|').split('|')]
        if cells and re.fullmatch('[1-9]',cells[0]):rows.append(cells)
    if [r[0] for r in rows]!=list('123456789'):return
    labels={}
    for ref,name in identity.options(run,limit=None).items():
        if ref.startswith('player:'):labels.setdefault(normal(name),set()).add(int(ref[7:]))
    public,index,_=identity.directory()
    positions=assignments.ROLES
    picks=[]
    for n,cells in enumerate(rows,1):
        matches=[]
        for cell in cells[1:]:
            ids=set(labels.get(normal(cell),()))
            ref=index.get(normal(cell).rstrip('.'))
            if ref and ref.startswith('player:') and normal(public[ref][0])==normal(cell):
                ids.add(int(ref[7:]))
            if len(ids)>1:return
            if ids:matches.append((ids.pop(),cell))
        pos=[c for c in cells[1:] if c in positions]
        if len(matches)!=1 or len(pos)>1:return
        pid,name=matches[0]
        picks.append(dict(slot=n,player=pid,name=name,**({'position':pos[0]} if pos else {})))
    complete=assignments.playable(run)
    experience=complete and run.task.understanding.fielding=='experience'
    try:
        assignments.validate(picks,complete=complete,rule=assignments.ninth(run) if complete else None,
                             experience=assignments.admitted_groups(run) if experience else None)
    except assignments.IncompleteOrder:
        return
    return dict(mode='proposed',slots=picks)


def assignment_conflict(run,text):
    """Diagnose explicit assignments only. An unparsed answer stays prose.

    Never interpret a leaderboard, partial list or narrative as nine slots.
    This checks rule conflicts, not quality or empirical eligibility.
    """
    if not assignments.playable(run):return
    picks=[]
    for line in text.splitlines():
        match=re.match(r'^\s*\|?\s*[*]*([1-9])[*]*\s*[.)、|]\s*(.*)',line)
        if not match:continue
        rest=match[2].strip(' *|')
        roles=re.findall(r'(?:^|[|(（])\s*[*]*(P|C|[123]B|SS|[LCR]F|DH)[*]*\s*(?=[|)）]|$)',rest)
        if len(roles)!=1:continue
        label=rest.partition('|')[0].partition('(')[0].partition('（')[0].strip(' *')
        identity=label.casefold() if label and label not in assignments.ROLES else int(match[1])
        picks.append(dict(slot=int(match[1]),position=roles[0],player=identity))
    if [row['slot'] for row in picks]!=list(range(1,10)):return
    try:assignments.validate(picks,complete=True,rule=assignments.ninth(run))
    except assignments.IncompleteOrder as error:return str(error)


def ordered_selection(run,item):
    """Strip rendering, tactical captions and measurements from an assignment.

    Keep only the exact row pointers. The originating table owns every
    definition, value and population. Recorded starts remain observations.
    """
    spec=item['spec']
    if spec['mode'] not in ('proposed','hypothetical'):return
    slots=[]
    prior={}
    if (run.context.prior_lineup or {}).get('entry_request'):
        prior={r['player']:r['name'] for r in lineups.prior_order(run).values()}
    for key in spec['refs']:
        r=item['records'][key]
        if type(r.get('player')) is not int:return
        s={k:r[k] for k in ('slot','player','name','position') if k in r}
        if m:=r.get('measurement'):
            ref,_,row=m['sourceRow'].partition(':')
            s['operand']=dict(original_ref=ref,row=int(row),columns=[v['column'] for v in m['metrics'].values()])
        elif prior.get(r['player'])!=r['name'] and (
                key not in identity.directory()[0] or r['name']!=identity.directory()[0][key][0]):
            # Names matched only for local display must never travel.
            return
        slots.append(s)
    return dict(mode=spec['mode'],slots=slots,vs=spec.get('vs'))


def remember_order(run,item,text):
    """Commit only a finished order in the article or the single delivered view."""
    from .editorial import order_text
    if item and text.startswith(order_text(item)):
        run.delivered_order=item
        run.context.delivered_proposal=lineups.proposal_ids(item)
    elif not item:
        try:run.delivered_slots=markdown_order(run,text)
        except (ValueError,KeyError,TypeError,AttributeError,IndexError,OSError):
            run.event('decision_capture_unavailable')
            return
        if not run.delivered_slots:return
        # A separately authored selector can disagree with the final table.
        # Preserve the actual table, citations and all independent visuals.
        views=(run.presentation or {}).get('items',[])
        orders=[v for v in views if v['spec']['kind']=='lineup']
        if len(orders)==1:
            order=orders[0]
            presented=[order['records'][key] for key in order['spec']['refs']]
            if order['spec']['mode']=='recorded' or any(
                    a['player']!=b['player'] or a.get('position')!=b.get('position')
                    for a,b in zip(presented,run.delivered_slots['slots'],strict=True)):
                views.remove(order)
                run.event('visual_skipped',reason='lineup disagreed with delivered order')
            elif bound:=ordered_selection(run,order):
                run.delivered_slots=bound


def chosen_order(run,text):
    if order:=getattr(run,'delivered_order',None):
        return ordered_selection(run,order)
    if markdown:=getattr(run,'delivered_slots',None):return markdown
    if not hasattr(run,'delivered_slots') and (markdown:=markdown_order(run,text)):return markdown
    views=[v for v in (run.presentation or {}).get('items',()) if v['spec']['kind']=='lineup']
    if len(views)==1:return ordered_selection(run,views[0])


def named_choices(candidates,quote):
    """Match unique, complete labels in delivered order, never table order."""
    from collections import Counter
    from .domain import normal,mentioned
    labels=Counter(normal(s) for s in candidates.values())
    text=normal(quote)
    matches=[(text.find(normal(label)),ref,label) for ref,label in candidates.items()
             if labels[normal(label)]==1 and normal(label) in text and mentioned(label,quote)]
    return {ref:label for _,ref,label in sorted(matches)}


def measured_choice(run,question):
    """Bind the exact cited selection once, without reselecting its winners."""
    from . import presentation
    annotation=getattr(run,'editorial_quote',None)
    if (not annotation or annotation[0]!='selection'
            or run.presentation['items'] or run.finishing() or run.restricted
            or run.assessment.private_lines or run.assessment.disputed
            or any(v['kind']!='players' for v in run.task.visuals)):return
    quote=annotation[1]
    citations={int(n) for group in re.findall(r'\[([0-9, ]+)\]',quote)
               for n in re.findall('[0-9]{1,3}',group)}
    refs=[ref for ref,n in run.assessment.table_lines if n in citations]
    if len(refs)!=1 or len(citations)!=1:return
    try:
        names=named_choices(identity.options(run,limit=None),quote)
        if not 1<=len(names)<=4 or any(not k.startswith('player:') for k in names):return
        ids=[int(k[7:]) for k in names]
        selector=dict(kind='players',ref=refs[0],player_ids=ids,after=1)
        batch=presentation.compile_views(run,json.dumps(selector),question)
        if batch['items']:
            run.presentation['items'].extend(batch['items'])
            run.event('decision_visual',component='players',ref=refs[0],subjects=len(ids))
    except (ValueError,KeyError,TypeError,AttributeError,IndexError,OSError,OverflowError):
        run.event('visual_skipped',reason='selected card unavailable')
