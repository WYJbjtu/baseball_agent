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
    new=[n.model_dump(exclude_none=True) for n in getattr(verdict,'notes',())
         if n.outcome in labels and visible(n.ref) and (n.ref or n.status in ('supported','incomplete'))]
    revised={n['outcome'] for n in new} | set(verdict.withdraw)
    prior=run.task.assessments[-1].get('notes',[]) if run.task.assessments else []
    retained=[n for n in prior if n['outcome'] not in revised and visible(n.get('ref')) and
              not verdict.findings.get(n['outcome']) and not verdict.findings.get(labels[n['outcome']])]
    return new+retained


def defective_refs(run, notes=(), *, disputed=()):
    """A defect follows immutable inputs. A dispute only blocks derivatives while open."""
    bad={n['ref'] for item in run.task.assessments for n in item.get('notes',()) if n['status']=='incorrect'}
    bad.update(n['ref'] for n in notes if n['status']=='incorrect')
    # Registration is topological. Irrelevance or incomplete coverage is NOT a defect.
    for ref,tab in run.tables.items():
        inputs=tab.get('inputs',())
        if bad.intersection(inputs) or any(k in disputed for k in inputs):bad.add(ref)
    return bad


def check_local_identities(findings, passages):
    problems={}
    for part,ptrs in findings.items():
        games=literal_ids(GAME_ID,part);people=literal_ids(PLAYER_ID,part)
        local={ref:passages[i].knowledge for ref in ptrs if ref[0]=='p' and (i:=int(ref[1:]))<len(passages) and passages[i].knowledge}
        if not local:continue
        # A single matching season must not pay a multi-year comparison. Leave
        # mixed-source findings to assessment: a table or article can fill gaps.
        if len(local)==len(ptrs):
            from .knowledge import day_bound, season_literals
            years=season_literals(part,day_bound(part))
            if len(years)>1 and years.difference(*(p.get('years',[]) for p in local.values())):
                problems[part]='not all requested seasons covered by local evidence'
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
