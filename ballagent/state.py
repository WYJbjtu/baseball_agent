"""Request-owned objective ledger. Strings proposed by agents must anchor in the user input."""
from dataclasses import dataclass, field
import re

from .domain import Understanding


def request_clauses(question):
    return [p.strip() for p in re.split(r'(?<=[?!;])\s+|(?<=\.)\s+(?=[A-Z])|(?<=[。！？；])\s*',question) if p.strip()]


def key(text):
    return text.casefold().strip(' ?.!,;').removeprefix('and ').strip()


@dataclass
class Requirement:
    quote: str
    origin: str
    source: str | None = None  # None means current request; otherwise prior user-message ID
    temporal: set[str] = field(default_factory=set)
    relations: set[str] = field(default_factory=set)
    kinds: set[str] = field(default_factory=set)
    status: str = 'open'
    refs: tuple[str, ...] = ()
    assessment: str | None = None
    reason: str | None = None


@dataclass
class Task:
    question: str = ''
    requirements: list[Requirement] = field(default_factory=list)
    assessments: list[dict] = field(default_factory=list)
    status: str = 'open'
    terminal: str | None = None
    overflow: bool = False
    originals: dict[str,str] = field(default_factory=dict)
    periods: dict = field(default_factory=dict)  # immutable UTC navigation windows keyed by verbatim outcome
    unassigned: dict[str,tuple[str,...]] = field(default_factory=dict)  # unresolved relationship, ambiguous outcome mapping
    understanding: Understanding | None = None  # advisory; never replaces user anchors
    visuals: list[dict] = field(default_factory=list)  # private user requests, not compiled selectors
    # Planner's optional research needs and Orchestrator's unpaid deliverables
    # have different owners and lifetimes. Neither edits a factual assessment.
    supporting_goals: dict[str,dict] = field(default_factory=dict)
    pending_objectives: dict[str,dict] = field(default_factory=dict)

    jobs: dict[str,dict] = field(default_factory=lambda:{'j0':{'role':'investigation'}})

    def assign(self,plan):
        for role,active in [('analytics',plan.analysis),('web_research',plan.research or plan.read is not None),
                            ('knowledge',plan.knowledge)]:
            if active:
                self.jobs[f'j{len(self.jobs)}']=dict(role=role,objective=active if isinstance(active,str) else self.question)

    def current_job(self,role):
        return next((ref for ref in reversed(self.jobs) if self.jobs[ref]['role']==role),'j0')

    def references(self):
        return dict(tasks={ref:row['role'] for ref,row in self.jobs.items()},
                    requirements=[f'o{i}' for i in range(len(self.requirements))],
                    goals=[k for k,v in self.supporting_goals.items() if 'retired' not in v])

    def revise_goals(self, proposal, revision):
        """Stable gN handles cannot retire user requirements or be reassigned."""
        retired=[]
        for ref in getattr(proposal,'retire_goals',()):
            goal=self.supporting_goals.get(ref)
            if goal and 'retired' not in goal:
                goal['retired']=revision
                retired.append(ref)
        added=[]
        active={(g['outcome'],key(g['need'])) for g in self.supporting_goals.values() if 'retired' not in g}
        for item in getattr(proposal,'supporting',()):
            need=' '.join(item.need.split())
            target=(item.outcome,key(need))
            if (not key(need) or int(item.outcome[1:])>=len(self.requirements)
                    or target in active or len(active)>=8 or len(self.supporting_goals)>=80):
                continue
            ref=f'g{len(self.supporting_goals)}'
            self.supporting_goals[ref]=dict(outcome=item.outcome,need=need,proposed=revision)
            added.append(ref)
            active.add(target)
        return added,retired

    def coordinate_objectives(self, unresolved, addressed, focus=None):
        """Only a later, explicit direct association can clear a material gap."""
        for i,req in enumerate(self.requirements):
            label=f'o{i}'
            if label in unresolved and req.status!='context':
                prior=self.pending_objectives.get(label,{})
                issue=' '.join((focus or prior.get('focus','')).split())
                if len(issue)>250:issue=issue[:249]+'…'
                self.pending_objectives[label]=dict(assessment=req.assessment,direct=self.supporting_refs(req),focus=issue)
            elif label in addressed and (gap:=self.pending_objectives.get(label)):
                if gap.get('confirmed') and gap['basis']<=set(self.supporting_refs(req)):
                    del self.pending_objectives[label]

    def review_objectives(self, verdict, revisit):
        for label,gap in self.pending_objectives.items():
            req=self.requirements[int(label[1:])]
            explicit=verdict.findings.get(label,()) or verdict.findings.get(req.quote,())
            direct=set(self.supporting_refs(req))
            if gap.get('confirmed') and not gap['basis']<=direct:
                gap.pop('confirmed')
                gap.pop('basis')
            fresh=direct.intersection(explicit)
            if fresh and req.assessment!=gap['assessment'] and (revisit or fresh.difference(gap['direct'])):
                gap.update(confirmed=req.assessment,basis=fresh)

    @property
    def objective_status(self):
        return 'partial' if self.pending_objectives and self.status=='supported' else self.status

    def objective_view(self):
        view={}
        if active:={k:v.copy() for k,v in self.supporting_goals.items() if 'retired' not in v}:
            view['supporting_goals']=active
        if self.pending_objectives:
            view['unresolved_deliverables']={label:{k:v for k,v in gap.items() if k in ('assessment','confirmed')}
                                             for label,gap in self.pending_objectives.items()}
            issues={}
            for label,gap in self.pending_objectives.items():
                if issue:=gap.get('focus'):
                    issues.setdefault(issue,[]).append(label)
            if issues:
                view['material_gaps']=[dict(outcomes=labels,focus=issue) for issue,labels in list(issues.items())[-4:]]
        return view

    @property
    def labels(self):
        return [item.quote for item in self.requirements]

    def add(self, quote, origin, evidence='finding',source=None,relation=None,temporal=None):
        item=next((r for r in self.requirements if key(r.quote)==key(quote)),None)
        if not quote.strip() or item is None and quote not in self.originals.get(source,self.question):return False
        if item is None:
            if len(self.requirements)>=16:
                self.overflow=True;return False
            item=Requirement(quote,origin,source);self.requirements.append(item)
        elif origin in ('coordinator','planner') and item.origin=='request clause':
            item.origin=origin;item.assessment=None;item.status='open'
        needed={'measurement':{'r'},'document':{'d'},'original':{'p'},'both':{'p','r'}}.get(evidence,set())
        if temporal and temporal not in item.temporal:item.temporal.add(temporal);item.status='open'
        if relation and relation not in item.relations:
            item.relations.add(relation);item.status='open'
            # Coverage is checked against the same admitted passages as its
            # targets. Only the requested evidence kind can require an original.
            if relation!='citations':needed.add('r')
        if needed-item.kinds:item.kinds.update(needed);item.status='open'
        return True

    def reading_for(self,part):
        # Judge may split a claim, but may not relax the required kind of read.
        return {kind for r in self.requirements if key(part) in key(r.quote) or key(r.quote) in key(part)
                for kind in r.kinds & {'d','p'}}

    def temporal_for(self,part):
        # A narrower Judge label cannot drop a previously established constraint.
        return {b for r in self.requirements if key(part) in key(r.quote) or key(r.quote) in key(part) for b in r.temporal}

    def anchored_clause(self,part):
        req=next((r for r in self.requirements if r.quote==part),None)
        original=self.originals.get(req.source,self.question) if req else self.question
        matches=[c for c in request_clauses(original) if part in c]
        return matches[0] if len(matches)==1 else part

    def offset(self,label):
        item=next(r for r in self.requirements if r.quote==label)
        return self.originals.get(item.source,self.question).index(label)

    def view(self, *, diagnostic=False):
        # A ref can be direct for one question but only context for another.
        # Keep that distinction in the existing compact outcome list.
        qualified={}
        if self.assessments and not diagnostic:
            for n in self.assessments[-1].get('notes',()):
                if n['status']=='incomplete' and n.get('ref'):
                    qualified.setdefault(n['outcome'],set()).add(n['ref'])
        return [{'id':f'o{i}',**({'anchor':(self.offset(r.quote),len(r.quote)),'source':r.source} if diagnostic else {'quote':r.quote}),
                 **({'context_only_refs':sorted(scoped)} if (scoped:=qualified.get(f'o{i}',set()).intersection(r.refs)) else {}),
                 **({'temporal':sorted(r.temporal)} if r.temporal else {}),'origin':r.origin,'relations':sorted(r.relations),'needs':sorted(r.kinds),'status':r.status,'refs':r.refs,'assessment':r.assessment,'reason':r.reason}
                for i,r in enumerate(self.requirements)]

    def terminal_view(self,external_prerequisite):
        requirements=self.view(diagnostic=True)
        for view in requirements:
            if view['id'] in self.pending_objectives and view['status'] in ('supported','context'):
                # Retain the original temporal, relation and evidence obligations.
                view.update(status='partial',reason='material dependency unresolved')
        if external_prerequisite:
            for req,view in zip(self.requirements,requirements):
                if key(req.quote)==key(external_prerequisite):view['external_prerequisite']=True
        return requirements

    def evaluate(self, findings, measured, disputed, partial, context_only, failed, problems=None, source_targets=None,
                 *, notes=(), repair=None, contextual=None):
        """Use *admitted* references, never a successful acquisition as a semantic verdict."""
        for quote in findings:self.add(quote,'judge')
        aid=f'a{len(self.assessments)}';mapping={};direct={}
        for i,r in enumerate(self.requirements):
            ptrs={p for label,refs in findings.items() if key(label)==key(r.quote) for p in refs}
            accepted=sorted(ptrs & measured);r.refs=tuple(accepted);r.assessment=aid;r.reason=None
            # Keep all useful references for synthesis, but don't use an
            # indirect result to meet a measurement or citation obligation.
            basis=direct[r.quote]=set(accepted)-(contextual or {}).get(r.quote,set())
            if disputed & ptrs:r.status='disputed';r.reason='conflicting evidence'
            elif basis and {'p' if k=='d' else k for k in r.kinds}<={('r' if p[0]=='t' else p[0]) for p in basis} and not partial.intersection(ptrs):r.status='supported'
            elif accepted:r.status='partial';r.reason='additional supporting evidence required'
            elif ptrs & failed:r.status='blocked';r.reason='requested observation unavailable'
            elif i in context_only and not r.kinds and not r.relations and (r.origin=='request clause' or r.temporal<={'historical','timeless'}):r.status='context';r.reason='assessed as instruction, not independent outcome'
            else:r.status='open';r.reason='not established by this batch'
            problem=next((why for label,why in (problems or {}).items() if key(label)==key(r.quote)),None)
            if problem and r.status!='disputed':r.status='partial' if accepted else 'open';r.reason=problem
            mapping[f'o{i}']={'status':r.status,'refs':r.refs,'disputed':sorted(ptrs & disputed),'failed':sorted(ptrs & failed)}
        by_quote={r.quote:r for r in self.requirements}
        for i,r in enumerate(self.requirements):
            targets=[by_quote[t] for t in (source_targets or {}).get(r.quote,[]) if by_quote[t].status!='context']
            if r.status=='supported' and any(t.status!='supported' or not direct[r.quote].intersection(direct[t.quote]) for t in targets):
                r.status='partial';r.reason='source not established for every requested outcome'
                mapping[f'o{i}']['status']=r.status
        assessment={'id':aid,'requirements':mapping,'admitted':sorted(measured),'conflicts':sorted(disputed)}
        if notes:
            # Narrative annotations never establish a reference. Preserve the validated
            # outcome separately, including when it disagrees with the suggested support.
            assessment['notes']=[n for n in notes if n['status']!='supported' or
                (n.get('ref') in mapping[n['outcome']]['refs'] if n.get('ref') else mapping[n['outcome']]['status']=='supported')]
        if repair:assessment['repair_suggestion']=repair
        self.assessments.append(assessment)
        self.progress()

    def supporting_refs(self, requirement):
        """Only direct support can supply a dependent assignment's prerequisite."""
        if requirement.status!='supported':return ()
        if not self.assessments:return requirement.refs
        label=f'o{self.requirements.index(requirement)}'
        indirect={n.get('ref') for n in self.assessments[-1].get('notes',())
                  if n['outcome']==label and n['status']=='incomplete'}
        return tuple(ref for ref in requirement.refs if ref not in indirect)

    def inspect_assessment(self, ref):
        """Latest matching assessment, or an explicitly named revision. No artifact bodies."""
        for item in reversed(self.assessments):
            if ref==item['id']:
                # Authored text has its own dependency and access checks.
                # A historical assessment ID must never bypass those checks.
                return {k:v for k,v in item.items() if k not in ('research_reviews','annotations')}
            notes=[n for n in item.get('notes',()) if ref in (n['outcome'],n.get('ref'))]
            findings={k:v for k,v in item['requirements'].items() if k==ref or ref in v['refs'] or
                      ref in v['failed'] or ref in v['disputed'] or any(n['outcome']==k for n in notes)}
            # A withdrawn derivative has no new positive attachment. Returning
            # its previous supported finding here would conceal the retraction.
            disposition=item.get('table_use',{}).get(ref)
            if findings or disposition:
                return {'id':item['id'],'requirements':findings,'notes':notes,
                        **({'table_use':{ref:disposition}} if disposition else {}),
                        'repair_suggestion':item.get('repair_suggestion')}
        return None

    def progress(self):
        due=[r for r in self.requirements if r.status!='context']
        useful=any(r.refs for r in due) or bool(self.assessments and self.assessments[-1]['admitted'])
        self.status=('supported' if due and not self.overflow and all(r.status=='supported' for r in due) else
                     'partial' if useful else 'blocked' if any(r.status in ('blocked','disputed') for r in due) else 'open')
        return self.status

    @property
    def gaps(self):return [r.quote for r in self.requirements if r.status not in ('supported','context','measured')]

    def close(self,reason):
        self.progress();self.terminal=reason
        self.status=self.objective_status
        if self.status=='open':self.status='blocked' if reason in ('needs_user_input','dependency_unavailable') else 'unanswered'
