"""A single request for reconsideration, never a source grant or a tool call."""
from dataclasses import dataclass


@dataclass
class Reconsider(Exception):
    outcome: int | None
    issue: str
    selection: dict | None = None

    def guidance(self, run):
        data={'issue':self.issue, 'handling':'Inspect available evidence first. Correct only this material dependency. Preserve independent work.'}
        if self.outcome is not None:
            data['outcome']=f'o{self.outcome}'
        if self.issue=='experience':
            from . import assignments
            data['coverage']=assignments.coverage(assignments.admitted_groups(run),assignments.ninth(run))
            data['local_option']='Use lookup_positions with the requested period and source if needed and permitted. Check candidate IDs against admitted evidence.'
        return data

    def snapshot(self, run):
        target=run.task.requirements[self.outcome] if self.outcome is not None else None
        return dict(guidance=self.guidance(run), refs=list(run.assessment.refs), selection=self.selection,
                    direct=run.task.supporting_refs(target) if target else (),
                    assessment=target.assessment if target else None)


def reconsidered(run, verdict, revisit):
    """Record support for the requested outcome only, after normal adjudication."""
    earlier=run.reconsideration
    if not earlier or not (label:=earlier['guidance'].get('outcome')):return
    target=run.task.requirements[int(label[1:])]
    direct=set(run.task.supporting_refs(target))
    explicit=verdict.findings.get(label,()) or verdict.findings.get(target.quote,())
    # A focused reassessment can correct an association on the same operands.
    # Otherwise require newly admitted direct support for this outcome.
    fresh=direct.intersection(explicit)
    if (target.assessment!=earlier['assessment'] and fresh
            and (revisit or fresh.difference(earlier['direct']))):
        earlier['confirmed']=target.assessment


def resolve_after_delivery(run):
    earlier=run.reconsideration
    if not earlier or run.restricted:return
    if label:=earlier['guidance'].get('outcome'):
        target=run.task.requirements[int(label[1:])]
        if not earlier.get('confirmed') or target.assessment!=earlier['confirmed']:return
    elif run.task.status!='supported' or not getattr(run,'delivered_order',None):return
    composition=next((e for e in reversed(run.events) if e['event']=='composition'),None)
    if (composition and not composition.get('comparison_incomplete')
            and not any(e['event']=='lineup_incomplete' for e in run.events)):
        run.event('decision_resolved')


def diagnostics(run):
    """Compact reasons and next actions for prior losses. Never infer source absence."""
    result={}
    for e in reversed(run.events):
        if e['event']=='result_unregistered' and 'normalization' not in result:
            from .sql_tools import ResultBoundary
            result['normalization']=ResultBoundary.remedies[e['remedy']]
        elif e['event'] in ('inspection_omitted','inspection_reduced'):
            result['context']='Retrieved but not fully projected. Inspect narrower pages before rerunning.'
        elif e['event']=='retention_omitted':
            result['worker_only']='Check current results. A whole closure did not fit the retained packet.'
        if len(result)==3:break
    return result


def unresolved(run, signal):
    """Keep decision obligations distinct from the original factual verdict."""
    if signal.outcome is None:
        anchor=(0,len(run.task.question))
        source=None
        if len(run.task.originals)==1:
            original,=run.task.originals
            if run.task.requirements and all(req.source==original for req in run.task.requirements):
                source=original
                anchor=(0,len(run.task.originals[source]))
    else:
        item=run.task.requirements[signal.outcome]
        anchor=(run.task.offset(item.quote),len(item.quote))
        source=item.source
    run.event('decision_need',issue=signal.issue,anchor=anchor,source=source)


def pending(run):
    event=next((e for e in reversed(run.events) if e['event'] in ('decision_need','decision_resolved')),None)
    if event and event['event']=='decision_need':return event


def with_obligation(result, event):
    requirements=list(result.get('requirements',()))
    anchor=event['anchor']
    matching=[r for r in requirements if r.get('anchor')==anchor and r.get('source')==event['source']]
    if anchor[1] and all(r['status'] in ('supported','measured','context') for r in matching):
        # A newly discovered decision gap cannot silently weaken the original
        # evidence, attribution or temporal obligations for a continuation.
        scope={k:v for r in matching for k,v in r.items() if k in ('temporal','external_prerequisite')}
        requirements.append(dict(id='decision',origin='decision',anchor=anchor,source=event['source'],
                                 relations=matching[0]['relations'] if matching else [],
                                 needs=matching[0]['needs'] if matching else [],**scope,
                                 status='partial',refs=(),assessment=None,reason=event['issue']))
    reason='lineup_incomplete' if event['issue'] in ('experience','assignment') else 'decision_incomplete'
    return dict(result,status='partial',reason=reason,requirements=requirements,
                open=list(dict.fromkeys(tuple(a) for a in [*result.get('open',()),anchor])))
