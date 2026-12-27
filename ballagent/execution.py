"""Register in dependency order. Only ready, bound native reads may overlap."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Lock
from time import monotonic

from . import archive
from .answer import extreme, operand_pair
from .domain import Lookup, Observation, Scope, mentioned, normal
from .model import FinalizationReserve



def record(run, result):
    fields=result.native(); fields['scope'].pop('player')
    i=len(run.results);run.results.append(result);run.event('result',index=i,**fields)
    run.acquired(f'r{i}','unassessed observation' if isinstance(result,Observation) else 'acquisition limitation')
    return i


@dataclass
class Work:
    lookup: Lookup
    state: str = 'waiting'
    ref: int | None = None
    reason: str = 'inputs'


class Execution:
    def __init__(self, run, root, question, prior_ids, prior_rank):
        self.run,self.root,self.question=run,root,question
        self.prior_ids,self.prior_rank=prior_ids,prior_rank
        self.jobs={};self.handles={};self.scanned={};self.pick=None;self.source_jobs=set();self.ranked=set();self.followups=set()
        self.research=None;self.research_spec=None;self.groups={}
        self.metadata={}  # scoped to this request's guarded catalog, never conversation evidence
        self.independent_measurement=None  # exact user outcome for one scoped assignment
        self.fact_dependency=None  # a selected current prerequisite for this assignment only

    def ready(self, jobs):
        """Run at most two ready reads; callers commit in proposal order.

        No speculative inputs or concurrent registration, provider calls or
        shared DB cursors. Each read still passes normal guards and charges.
        """
        run=self.run
        width=2 if run.limits and run.limits.profile=='local' and run.limits.native_parallelism==2 else 1
        def execute(lane,fn):
            with run.timing(lane):return fn()
        results=[]
        while jobs:
            batch=jobs[:width]
            if len(batch)==2 and (run.tools_left<2 or all(lane=='postgres' for lane,_ in batch)):
                batch=batch[:1]
            jobs=jobs[len(batch):]
            if len(batch)==1:
                results.append(execute(*batch[0]))
                continue
            start=monotonic()
            # Construct only after spawn; discard before handing control back.
            run.native_lock=Lock()
            try:
                with ThreadPoolExecutor(max_workers=2,thread_name_prefix='ready') as pool:
                    futures=[pool.submit(execute,*job) for job in batch]
                    results.extend(f.result() for f in futures)
            finally:
                run.native_lock=None
                run.event('ready_wave',width=2,elapsed_us=round((monotonic()-start)*1_000_000))
        return results

    @property
    def rejected_pick(self):
        return bool(self.run.selection and self.run.selection.get('rejected'))

    def register(self,plan):
        run=self.run
        conflict=bool(plan.pick and self.pick and plan.pick!=self.pick and not self.rejected_pick and run.selection and run.selection['subject'] is not None)
        if conflict:run.event('action_rejected',reason='conflicting selection; bound work not rebound')
        claimed=dict(self.handles);proposals=[(j.key,Lookup(**j.model_dump(exclude={'key'}))) for j in plan.lookups]
        if any(key and claimed.setdefault(key,spec)!=spec for key,spec in proposals):
            run.event('action_rejected',reason='handle already assigned');return False
        for key,spec in proposals:
            if conflict and spec.player is None:continue
            if not spec.player and (plan.knowledge or plan.research or plan.search or plan.read is not None) and not self.pick and not plan.pick:self.source_jobs.add(spec)
            if key:self.handles[key]=spec
            if spec not in self.jobs:
                self.jobs[spec]=Work(spec);run.event('action',id=len(self.jobs)-1,key=key,state='waiting',metric=spec.metric,year=spec.year)
        if plan.pick and plan.pick!=self.pick and (self.pick is None or run.selection is None or run.selection['subject'] is None or self.rejected_pick):
            # No integer forward references. They cannot become valid just because
            # another (possibly unrelated) job subsequently appends a row.
            if self.rejected_pick:
                run.retired_dependents.update(run.selection['lookups'])
                for job in self.jobs.values():
                    if job.lookup.player is None and job.ref in run.retired_dependents:job.ref=None;job.state='waiting'
            self.pick=plan.pick
            self.bad_pick=any(isinstance(i,int) and not 0<=i<len(run.results) for i in plan.pick.operands)
            run.selection=None
        if not conflict and plan.after_pick:
            # The directive itself requests research conditional on the selected
            # row. A missing optional paraphrase cannot silently drop the job.
            self.research=plan.research or plan.search or self.question;self.research_spec=plan.knowledge
        if plan.rank and not self.prior_rank and plan.rank not in self.ranked and run.tools_left:
            self.ranked.add(plan.rank);run.event('rank',**plan.rank.model_dump());rows,run.rank_gap=archive.rank(self.root,plan.rank,run)
            for row in rows:record(run,row)
        return True

    def resolve_pick(self):
        run=self.run
        if not self.pick or run.selection:return
        refs=[]
        for op in self.pick.operands:
            if isinstance(op,int):refs.append(op);continue
            job=self.jobs.get(self.handles.get(op))
            if not job or job.ref is None:return
            refs.append(job.ref)
        pair=() if self.bad_pick else operand_pair(run.results,refs,range(len(run.results)))
        subject=extreme(run.results,pair,self.pick.direction)
        run.selection={'operands':refs,'direction':self.pick.direction,'subject':subject,'lookups':[],'invalid_operands':self.bad_pick}
        run.event('pick',operands=refs,direction=self.pick.direction,subject=subject)

    def binding(self,s):
        run=self.run;rows=run.results;sel=run.selection;ids=self.prior_ids
        if s.player is None:
            if sel and not self.rejected_pick and sel['subject'] is not None:
                i=sel['subject'];row=rows[i];return row.scope.player,row.player_id,'picked observation',i
            if not self.pick and run.established_subject:
                name,i=run.established_subject;return name,run.passages[i].identity(name),'retrieved passage',[i]
            if s in self.source_jobs:return None
            if not self.pick and run.cited_name and not ids:
                return run.cited_name,run.passages[0].identity(run.cited_name),'retrieved passage',[0]
            if not self.pick and len(ids)==1:
                name,pid=next(iter(ids.items()));return name,pid,'previous turn',None
            return None
        name=s.player;key=normal(name)
        # A later proposal may spell out the actual selected name. Bind and
        # re-check its canonical ID exactly as for a null-player consumer.
        if sel and not self.rejected_pick and sel['subject'] is not None:
            i=sel['subject'];row=rows[i]
            if normal(row.scope.player)==key:return row.scope.player,row.player_id,'picked observation',i
        # A model may spell out the just-established person. Do not drop the
        # archived MLBAM ID or its actual passage edge just because the spelling
        # occurs somewhere in the question too.
        subject=run.established_subject or ((run.cited_name,0) if run.cited_name and run.passages else None)
        if subject and normal(subject[0])==key and (pid:=run.passages[subject[1]].identity(name)):
            return name,pid,'retrieved passage',[subject[1]]
        if mentioned(name,self.question):return name,ids.get(key),'question',None
        if any(mentioned(name,text) for text in run.task.originals.values()):return name,ids.get(key),'resumed user request',None
        if key in ids:return name,ids[key],'previous ranked observation' if self.prior_rank else 'previous turn',None
        if self.prior_rank:return None
        ranked=[(i,r) for i,r in enumerate(rows) if getattr(r,'ranking',None) and normal(r.scope.player)==key and r.ranking['tied']==1]
        if len(ranked)==1:
            i,row=ranked[0];return name,row.player_id,'ranked observation',i
        if run.established_subject and normal(run.established_subject[0])==key:
            i=run.established_subject[1];return name,run.passages[i].identity(name),'retrieved passage',[i]
        if run.cited_name and normal(run.cited_name)==key:return name,run.passages[0].identity(name),'retrieved passage',[0]
        return None

    def refresh_sources(self):
        for spec,job in self.jobs.items():
            if spec.player is None and job.ref in self.run.invalid_origins:
                job.ref=None;job.state='waiting';job.reason='source identity revised'

    def drain(self, *, staged=False):
        run=self.run
        while run.acquiring():
            self.resolve_pick();progress=False
            ready=[];bindings=[];indices={}
            start=monotonic()
            for j,job in enumerate(self.jobs.values()):
                if job.state!='waiting':continue
                s=job.lookup;b=self.binding(s)
                if not b:
                    job.reason='no grounded subject' if s.player else 'selection not ready'
                    continue
                name,pid,origin,parent=b;scope=Scope(**(s.model_dump()|{'player':name}))
                cache_key=(scope,pid)
                cached=self.scanned.get(cache_key)
                if cached in run.invalid_origins:cached=None
                if cached is None and cache_key not in indices:
                    if len(ready)>=run.tools_left:job.reason='acquisition budget';continue
                    run.event('action',id=j,state='ready',origin=origin,input_refs=[f'p{p}' for p in parent] if isinstance(parent,list) else [f'r{parent}'] if parent is not None else [])
                    indices[cache_key]=len(ready)
                    def lookup(scope=scope,pid=pid,j=j,origin=origin):
                        run.event('action',id=j,state='running')
                        run.event('lookup',origin=origin,**scope.model_dump(exclude={'player'}))
                        try:return archive.lookup(self.root,scope,run,expected_id=pid)
                        except FinalizationReserve:return None  # declined before charge; keep completed siblings
                    years=(run.source_catalog or {}).get('archive',{}).get('listed_partition_years')
                    # Avoid even enqueueing two known PG readers. The real
                    # reader lock also covers a partition disappearing later.
                    pg_only=not self.root or years is not None and scope.year not in years
                    ready.append(('postgres' if pg_only else 'lookup',lookup))
                bindings.append((j,job,cache_key,cached,origin,parent))
            if ready and run.limits:run.event('timing',stage='dependency_binding',elapsed_us=round((monotonic()-start)*1_000_000))
            values=self.ready(ready)
            for j,job,cache_key,i,origin,parent in bindings:
                if i is None:
                    i=self.scanned.get(cache_key)
                    if i is None or i in run.invalid_origins:
                        value=values[indices[cache_key]]
                        if value is None:continue
                        i=record(run,value);self.scanned[cache_key]=i
                        if isinstance(run.results[i],Observation):self.scanned[(cache_key[0],run.results[i].player_id)]=i
                        if staged:self.followups.add(i)
                if origin=='picked observation':
                    if i not in run.selection['lookups']:run.selection['lookups'].append(i)
                    if parent in run.origins:run.origins[i]=run.origins[parent]
                elif origin=='ranked observation':run.rank_links[i]=parent
                elif origin=='retrieved passage':run.origins[i]=parent
                job.ref=i;job.state='completed' if isinstance(run.results[i],Observation) else 'failed'
                run.event('action',id=j,state=job.state,result=i);progress=True
            if not progress:break
        for j,job in enumerate(self.jobs.values()):
            if job.state=='waiting':run.event('action',id=j,state='waiting',reason=job.reason)

    def summary(self):
        return [{'id':f'j{i}','state':job.state,'key':[k for k,v in self.handles.items() if v==spec],
                 'input':spec.model_dump(exclude_none=True),'ref':None if job.ref is None else f'r{job.ref}',
                 'reason':job.reason if job.state=='waiting' else None} for i,(spec,job) in enumerate(self.jobs.items())]

    def pending(self):
        waits=[{'action':i,'reason':j.reason} for i,j in enumerate(self.jobs.values()) if j.state=='waiting']
        waits.extend({'group':i,'reason':'waiting for grounded subject'} for i,done in enumerate(self.groups.values()) if not done)
        if self.pick and self.run.selection is None:waits.append({'selection':'unresolved operand handles'})
        if self.research:waits.append({'research':'requested branch not independently supported' if self.rejected_pick else 'waiting for selected observation'})
        return waits
