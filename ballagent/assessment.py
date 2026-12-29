"""Mechanical admission checks on native evidence. Judge assesses entailment."""
from .knowledge_query import GAME_ID, PLAYER_ID, literal_ids


def review_notes(run, verdict, labels, passages):
    """Associate a delta with actual outcomes/artifacts. Never interpret prose as control."""
    from .knowledge_runtime import source_allowed
    def visible(ref):
        if ref is None:return True
        if ref.startswith('t'):return ref in run.tables and not run.tables[ref].get('local_only')
        i=int(ref[1:])
        if ref!=f'{ref[0]}{i}':return False
        if ref.startswith('r'):return i<len(run.results)
        return i<len(passages) and source_allowed(run,passages[i])
    new=[]
    for n in getattr(verdict,'notes',()):
        if n.outcome not in labels or not n.ref and n.status not in ('supported','incomplete'):continue
        ref=f'{n.ref[0]}{int(n.ref[1:])}' if n.ref else None  # same canonical handles as findings
        if not visible(ref):continue
        if ref and n.status=='supported':
            # A positive note alone cannot lift a previous limitation.
            attached=verdict.findings.get(n.outcome,()) or verdict.findings.get(labels[n.outcome],())
            if ref not in attached:continue
        note=n.model_dump(exclude_none=True)
        if ref:note['ref']=ref
        if n.status!='incorrect':
            note.pop('defect',None)
            note.pop('columns',None)
        elif note.get('columns'):
            from .contributions import isolated_outputs, restrict
            table=run.tables.get(ref,{})
            if positions:=isolated_outputs(table,note):
                run.tables[ref]=restrict(table,positions)
            else:
                # A malformed target or unproven independence can never reduce
                # the ordinary reach of an incorrect verdict.
                note.pop('columns')
        new.append(note)
    revised={n['outcome'] for n in new}
    replaced={(n['outcome'],n.get('ref')) for n in new}
    prior=run.task.assessments[-1] if run.task.assessments else {}
    retained=[]
    for note in prior.get('notes',()):
        label,ref=note['outcome'],note.get('ref')
        if label in verdict.withdraw or label not in labels or not visible(ref):continue
        # A later finding for the same outcome doesn't change what an earlier
        # proxy measured. Its scope follows that association, not every use of
        # the artifact. Only an explicit replacement can revise the caveat.
        scoped=(ref and (label,ref) not in replaced and
                (ref in prior['requirements'][label]['refs'] or note['status'] in ('incorrect','irrelevant')))
        if scoped or (label not in revised and not verdict.findings.get(label) and not verdict.findings.get(labels[label])):
            retained.append(note)
    return new+retained


def defects(run, notes=(), *, disputed=()):
    """Prior artifact-wide judgments always dominate later scoped defects."""
    from .contributions import closures
    prior=(n for item in run.task.assessments for n in item.get('notes',()))
    whole={n['ref'] for group in (prior, notes) for n in group if n['status']=='incorrect' and
           not (n.get('columns') and run.tables.get(n['ref'],{}).get('version',{}).get('withdrawn_outputs'))}
    return closures(run.tables,whole,disputed)


def defective_refs(run, notes=(), *, disputed=()):
    return defects(run,notes,disputed=disputed)[0]


def measurement_identity(table, fallback=None):
    """Equal values can come from different populations or different operands.

    Only a progress key. Exact tool replay and publication use their own checks.
    """
    return table.get('digest',fallback),table.get('code'),tuple(table.get('inputs',()))


def contributions(run, review):
    """What was admitted for *which* outcome and in what capacity, not activity."""
    qualified={(n['outcome'],n.get('ref')) for n in review.get('notes',()) if n['status']=='incomplete'}
    for label,item in review.get('requirements',{}).items():
        for ref in item['refs']:
            # Use the producing method too: equal numbers may have different
            # populations. This is a progress hint, never a substitute ref.
            if ref in run.tables:
                t=run.tables[ref]
                identity=measurement_identity(t,ref)
            elif ref.startswith('p'):
                p=run.passages[int(ref[1:])]
                identity=(p.url,p.fetched_from,p.paragraph,p.text)
            else:identity=repr(run.results[int(ref[1:])].native())
            # Reclassifying a direct result as provisional or narrower is
            # not a gain. Keep the facts of admission and stronger support
            # separate so a later upgrade counts once, without counting loss.
            yield ref,(label,identity,'admitted')
            if (label,ref) not in qualified:
                yield ref,(label,identity,'direct')
                if item['status']=='supported':yield ref,(label,identity,'supported')


def review_tables(run, *, revisit=False):
    """Read new results with their actual input chain. Old results are
    inspectable by handle; revisit open associations when specifically asked.
    """
    if not run.task.assessments:return run.tables
    prior=run.task.assessments[-1]
    seen=prior.get('tables_seen',0)
    wanted=set(list(run.tables)[seen:])
    wanted.update(run.workspace.pending_basis(run))
    for req in run.task.requirements:
        if req.status not in ('supported','context'):wanted.update(req.refs)
    # A new user anchor or source constraint may change applicability; a
    # requested correction can concern a result omitted from findings entirely.
    if (revisit or not wanted and prior.get('passages_seen',0)==len(run.passages)
            or len(prior['requirements'])!=len(run.task.requirements)):
        wanted.update(k for k,state in prior.get('table_use',{}).items()
                      if state not in ('incorrect','defective or disputed lineage','local only','empty result'))
    for ref,t in reversed(run.tables.items()):
        if ref in wanted:wanted.update(t['inputs'])
    return {k:t for k,t in run.tables.items() if k in wanted}


def table_dispositions(run, *, rejected=()):
    """Explain projection loss without replaying values, generated methods or notes."""
    if not run.tables:return {}
    last=run.task.assessments[-1] if run.task.assessments else {}
    notes=last.get('notes',())
    bad=defective_refs(run,disputed=last.get('conflicts',()))
    admitted=set(last.get('admitted',()))
    direct={ref for req in run.task.requirements for ref in run.task.supporting_refs(req)}
    status={}
    for ref,t in run.tables.items():
        labels={n['status'] for n in notes if n.get('ref')==ref}
        if t.get('local_only'):reason='local only'
        elif not t['rows']:reason='empty result'
        elif ref in bad:reason='incorrect' if 'incorrect' in labels else 'defective or disputed lineage'
        elif ref in admitted:reason='direct' if ref in direct else 'scoped contribution'
        elif ref in rejected:reason='scope or source rejected'
        elif 'incomplete' in labels:reason='qualified but not in findings'
        elif 'provisional' in labels:reason='review incomplete'
        elif 'irrelevant' in labels:reason='off scope for reviewed outcome'
        else:reason='not selected by Judge'
        status[ref]=reason
    return status


def check_local_identities(findings, passages):
    problems={}
    for part,ptrs in findings.items():
        games=literal_ids(GAME_ID,part);people=literal_ids(PLAYER_ID,part)
        local={ref:passages[i].knowledge for ref in ptrs if ref[0]=='p' and (i:=int(ref[1:]))<len(passages) and passages[i].knowledge}
        if not local:continue
        # A single matching season must not pay a multi-year comparison. Leave
        # mixed-source findings to assessment: a table or article can fill gaps.
        if len(local)==len(ptrs):
            from .knowledge import award_types, day_bound, season_literals
            years=season_literals(part,day_bound(part))
            if len(years)>1 and years.difference(*(p.get('years',[]) for p in local.values())):
                problems[part]='not all requested seasons covered by local evidence'
            awards=award_types(part)
            if len(awards)>1 and awards.difference(p['scope'].get('award') for p in local.values()):
                problems[part]='not all requested award types covered by local evidence'
        if not (games or people):continue
        # A union of player IDs and a union of game IDs cannot establish
        # which player pitched in which game. Require separate scoped findings.
        if len(games)>1 and len(people)>1:
            problems[part]='person/game relationships need separately scoped findings'
            findings[part]=[ref for ref in ptrs if ref not in local];continue
        seen_games=set();seen_people=set();rejected=set()
        for ref,meta in local.items():
            game=meta['scope'].get('game_pk');participants={pid for pid,_ in meta['people']}
            if (games and game not in games) or (people and people.isdisjoint(participants)):
                rejected.add(ref);continue
            seen_games.add(game);seen_people.update(participants)
        if games-seen_games or people-seen_people:problems[part]='requested identity binding not established'
        findings[part]=[ref for ref in ptrs if ref not in rejected]
    return problems


def citation_targets(verdict, labels, task):
    """Only concrete, same-request outcomes; never a second source of admission."""
    sources={r.quote:r.source for r in task.requirements}
    result={r.quote:[] for r in task.requirements if 'citations' in r.relations}
    for label,targets in verdict.source_coverage.items():
        if labels.get(label) not in result:continue
        part=labels[label]
        valid=all(t in labels and labels[t] not in result and sources[labels[t]]==sources[part] for t in targets)
        result[part]=[labels[t] for t in targets] if valid else []
    return result
