"""One investigation's native collections, role-local working sets and authored changes.

The worker is a single writer. Parallel tool lanes return values to that writer in
proposal order. A finding ID never doubles as a table, executable input or citation.
"""
from dataclasses import dataclass, field
from copy import deepcopy
import re

from .domain import Observation


def size(value):
    from .artifacts import size as serialized
    return serialized(value)


@dataclass
class WorkingSet:
    # Private even from other invocations unless explicitly projected to this role.
    seen: dict = field(default_factory=dict)
    receipts: list = field(default_factory=list)
    pages: dict = field(default_factory=dict)
    tools: list = field(default_factory=list)
    guidance: dict = field(default_factory=dict)


def accessible(run, ref):
    from .lab import input_restriction
    from .knowledge_runtime import source_allowed
    if run.restricted or not re.fullmatch(r'[trp](?:0|[1-9][0-9]{0,2})',ref):return False
    if ref.startswith('t'):
        t=run.tables.get(ref)
        return bool(t and t.get('rows') and not t.get('local_only') and not run.context.required_collection
                    and not run.context.publisher_only and not input_restriction(run,t))
    i=int(ref[1:])
    if ref.startswith('p'):
        return i<len(run.passages) and source_allowed(run,run.passages[i])
    from .foundation_reader import analytical_sources
    return (i<len(run.results) and isinstance(run.results[i],Observation)
            and 'pitches' in analytical_sources(run) and not run.context.required_collection
            and not run.context.publisher_only
            and all(accessible(run,f'p{p}') for p in run.origins.get(i,())))


def invalid(run):
    from .assessment import defective_refs
    conflicts=set(run.task.assessments[-1]['conflicts']) if run.task.assessments else set()
    return conflicts | defective_refs(run,disputed=conflicts)


@dataclass
class Workspace:
    tables: dict = field(default_factory=dict)
    results: list = field(default_factory=list)
    passages: list = field(default_factory=list)
    entries: dict = field(default_factory=dict)
    serial: int = 0
    local: dict = field(default_factory=dict)
    reviews: dict = field(default_factory=dict)

    def lane(self, role):
        return self.local.setdefault(role,WorkingSet())

    def submit(self, run, role, changes, *, window=None):
        """Apply independent changes in order. A bad delta never discards a tool action."""
        if not run.product_meter or role not in ('analytics','web_research') or run.restricted:return
        for change in changes:
            result=self._apply(run,role,change,window or {})
            lane=self.lane(role)
            lane.receipts=(lane.receipts+[result])[-4:]
            run.event('research_update',role=role,**result)

    def _apply(self,run,role,change,window):
        op=change.op
        key=change.target or f'f{len(self.entries)}'
        log=self.entries.get(key,[])
        old=log[-1] if log else None
        if op=='add':
            if change.target or change.base is not None:return dict(error='unexpected revision target')
        elif not old or old['revision']!=change.base or old['op']=='withdraw':
            return dict(error='stale or unavailable finding')
        elif old['author']!=role or 'prior' in old:
            return dict(error='add a separate interpretation of the evidence')
        if op in ('correct','supersede','withdraw') and not change.basis.strip():
            return dict(error='give the correction basis')
        if op=='withdraw' and (change.text or change.evidence or change.details):
            return dict(error='withdraw with basis only')
        if self.serial>=64 or len(log)>=8:return dict(error='revision capacity')
        refs=[window.get(ref,ref) for ref in change.evidence]
        extend=op in ('extend','qualify','withdraw')
        if extend:refs=old['evidence']+refs
        refs=list(dict.fromkeys(refs))
        if len(refs)>12 or op!='withdraw' and (invalid(run).intersection(refs)
                or not all(accessible(run,k) for k in refs)):
            return dict(error='unavailable evidence')
        text=change.text.strip()
        details=dict(change.details)
        if op!='withdraw' and not (text or details or extend and change.evidence):
            return dict(error='empty finding')
        if extend:
            text=' '.join(filter(None,[old['text'],text]))
            details={**old['details'],**details}
        if len(text)>1200 or len(details)>8:return dict(error='start a separate finding')
        item=dict(id=key,revision=len(log)+1,author=role,op=op,
                  topic=change.topic or (old['topic'] if old else 'finding'),
                  text=text,details=details,evidence=refs,basis=change.basis)
        if size(item)>4096 or size(self.entries)+size(item)>65500:return dict(error='content capacity')
        if run.memory:
            run.memory.get('research_content',{}).pop(key,None)
        self.entries.setdefault(key,[]).append(item)
        self.serial+=1
        return dict(id=key,revision=item['revision'],op=op,refs=refs)

    def assess(self,run,reviews):
        """Assess the exact version Judge saw. Native support is resolved separately."""
        latest=run.task.assessments[-1]
        for review in reviews:
            key=review.id
            if (key not in self.entries or self.entries[key][-1]['revision']!=review.revision
                    or self.lane('judge').seen.get(key)!=review.revision):
                run.event('research_review_skipped',reason='unknown or stale revision')
                continue
            row=dict(review.model_dump(),assessment=latest['id'])
            latest.setdefault('research_reviews',[]).append(row)
            self.reviews[key,review.revision]=row
            run.event('research_review',ref=key,revision=review.revision,status=review.status)

    def read(self,run,role,key,*,blocked=None):
        if run.restricted or key not in self.entries or role not in (
                'judge','planner','orchestrator','analytics','web_research','composer'):return
        row=self.entries[key][-1]
        if row['op']=='withdraw':return
        refs=set(row['evidence'])
        if 'prior' in row:
            from .continuity import inventory
            from .providers import processing
            ctx=run.context
            if (ctx.local_material_excluded or ctx.publisher_only or ctx.verify_prior or ctx.required_collection
                    or ctx.publisher_scope is not None or run.required_publishers):return
            request=row['prior'].split(':')[0]
            packet=next((p for p in ctx.history if p['analytical_focus']['request']==request),None)
            if not packet or packet['processing']!=processing():return
            from .continuity import origin
            allowed=inventory(run)[0]
            if any(origin(packet,k) not in allowed for k in packet['native_tables']):return
        if not all(accessible(run,k) for k in refs):return
        if refs.intersection(invalid(run) if blocked is None else blocked):return
        review=self.reviews.get((key,row['revision']))
        status=review['status'] if review else 'unreviewed'
        admitted=set(run.assessment.refs) if run.assessment else set()
        if review and status!='unsupported' and (not refs or not refs<=admitted):
            status='unestablished'
        if role=='composer':
            if not refs or not refs<=admitted or status not in ('supported','partial'):return
            if any(k not in run.assessment.ref_citations for k in refs):return
        view={k:v for k,v in row.items() if v}
        view.update(assessment=status)
        if review:view['assessment_basis']=review['basis']
        if role=='composer':
            view['citations']=[run.assessment.ref_citations[k] for k in row['evidence']]
        return deepcopy(view)

    def project(self,run,role,data,room):
        """Read current state once, with smaller address-only entries for overflow."""
        if run.restricted or role=='semantic_interpreter':return {}
        lane=self.lane(role)
        blocked=invalid(run) if self.entries else set()
        packet={}
        if lane.receipts:packet['update_receipts']=lane.receipts
        views=[];index=[]
        room=min(7500,room)-size(packet)-100
        # New and changed findings precede earlier material. An explicit read
        # has already taken priority in the caller's fitted context.
        requested={v.get('id') for v in data.get('requested_pages',())}
        requested.update(data.get('requested_artifacts',{}))
        requested.update(data.get('requested_context',{}).get('artifacts_untrusted',{}))
        for key in reversed(self.entries):
            if key in requested:continue
            v=self.read(run,role,key,blocked=blocked)
            if not v:continue
            if role=='composer' and not set(v['citations'])<=set(data.get('basis_lines',())):
                index.append(key)
                continue
            if role in ('analytics','web_research') and lane.seen.get(key)==v['revision'] and v['author']!=role:
                index.append(key)
            elif size(v)+1<=room:
                room-=size(v)+1
                views.append(v)
            else:index.append(key)
        if views:packet['research_contributions']=views
        if index:
            # Overflow can still be inspected by stable handle.
            packet['other_finding_refs']=index[:max(0,(room+40)//6)]
            if len(packet['other_finding_refs'])<len(index):packet['additional_findings_omitted']=True
        return packet

    def authorized(self,run,role,data):
        """Recheck authored projections, including explicit reads, before reservation."""
        rows=list(data.get('research_contributions',()))
        candidates=list(data.get('requested_pages',()))
        for section in (data.get('requested_artifacts',{}),
                        data.get('requested_context',{}).get('artifacts_untrusted',{}),
                        data.get('requested_context',{}).get('assessments_not_evidence',{})):
            candidates.extend(section.values())
        for step in data.get('recent_tools',()):
            if step.get('tool')=='inspect_artifact' and isinstance(step.get('result'),list):
                candidates.extend(step['result'])
        for page in candidates:
            if isinstance(page,dict) and 'revision' in page and 'id' in page:
                rows.append({k:v for k,v in page.items() if k not in ('ref','unchanged')})
        for item in rows:
            if self.read(run,role,item.get('id'))!=item:return False
            if role=='composer' and not set(item['citations'])<=set(data.get('basis_lines',())):return False
        return True

    def projected(self,run,role,data):
        lane=self.lane(role)
        if role=='analytics':
            for step in data.get('recent_tools',()):
                result=step.get('result')
                views=result.get('separate_results',[result]) if isinstance(result,dict) else result
                for page in views if isinstance(views,list) else ():
                    if isinstance(page,dict) and page.get('rows') and page.get('ref') in self.tables:
                        lane.pages[page['ref']]=page.get('offset',0)
        rows=data.get('research_contributions',[])
        rows=[*rows,*(v for v in data.get('requested_pages',[]) if 'id' in v and 'revision' in v)]
        lane.seen={v['id']:v['revision'] for v in rows}
        if lane.seen:run.event('research_projection',role=role,revisions=lane.seen)

    def checkpoint(self,run):
        """No free-text carryover when any exposure cannot be reauthorized."""
        if not self.entries or not run.memory or not run.assessment:return
        saved=run.memory.get('native_tables',{})
        run.memory.pop('research_content',None)
        if (run.restricted or run.passages or run.results or run.documents or run.discoveries
                or run.context.focus_question or any(e['event'] in ('reuse_table','history_retrieval')
                    or e['event']=='artifact_projection' and (e.get('choices') or e.get('discoverable'))
                    for e in run.events)
                or (any(e['event']=='register_identity' for e in run.events)
                    and not any(t['version'].get('register_identity') for t in saved.values()))
                or run.assessment.disputed or run.assessment.private_lines
                or not set(run.tables)<=saved.keys() or not set(run.tables)<=set(run.assessment.refs)
                or any(not accessible(run,k) for k in run.tables)):return
        retained={}
        for key,log in reversed(self.entries.items()):
            if not self.read(run,'composer',key):continue
            record={'changes':log.copy(),'reviews':[self.reviews[key,v['revision']] for v in log
                                            if (key,v['revision']) in self.reviews]}
            if size(retained)+size(record)<16000:retained[key]=record
        if retained:run.memory['research_content']=retained

    def restore(self,run):
        """Rebind earlier findings only when the entire disclosure basis is present.

        An imported finding is a read-only hypothesis for fresh assessment. It
        cannot supersede a decision or carry its old citations into the new turn.
        """
        from .continuity import origin, invalid_origins, reviewed_packet
        from .providers import processing
        if not run.context.history or run.restricted:return
        live={t['version']['retained_from']:k for k,t in self.tables.items()
              if 'retained_from' in t['version']}
        known={log[-1].get('prior') for log in self.entries.values()}
        revoked=invalid_origins(run,run.context.history)
        for packet in run.context.history:
            if not packet.get('research_content') or packet['processing']!=processing():continue
            packet,bad=reviewed_packet(run,packet)
            if bad or packet['invalid']:continue
            origins={k:origin(packet,k) for k in packet['native_tables']}
            if not all(v in live and v not in revoked and accessible(run,live[v]) for v in origins.values()):continue
            for ref,record in packet['research_content'].items():
                source=packet['analytical_focus']['request']+':'+ref
                if source in known:continue
                old=record['changes'][-1]
                key=f'f{len(self.entries)}'
                if not all(k in origins for k in old['evidence']):continue
                item={**old,'prior':source,'id':key,'evidence':[live[origins[k]] for k in old['evidence']]}
                if self.serial>=64 or size(self.entries)+size(item)>65500:return
                self.entries[key]=[item]
                self.serial+=1
                run.event('research_import',ref=key,prior=source,revision=item['revision'])
