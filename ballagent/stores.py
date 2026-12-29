"""Bounded process-local working context and conversation memory (single local operator).

Native evidence selected for retention travels with its request-qualified reference. The
archive is a projection of assessed artifacts, not a transcript or a Composer output.
"""
from dataclasses import dataclass, field
from time import monotonic
import math
import re

from .domain import Collection, Observation, Scope, mentioned


@dataclass
class WorkingContext:
    revisions: list[dict] = field(default_factory=list)
    direction: str | None = None
    deliverable: str | None = None  # current Planner expectation, never evidence or memory
    assistance: list[dict] = field(default_factory=list)  # turn-only proposals, never evidence or memory
    logical_fields: dict = field(default_factory=dict)
    analysis_feedback: list[str] = field(default_factory=list)
    research_gap: str | None = None
    navigation: set[tuple] = field(default_factory=set,repr=False)  # across assignments, not conversation memory
    viewed: set[tuple[int,int]] = field(default_factory=set,repr=False)  # document, block
    search_modes: dict[int,bool] = field(default_factory=dict)  # actual need_content, not requested intent
    fetch_attempts: set[str] = field(default_factory=set,repr=False)  # includes unsuccessful preflights
    source_addresses: dict[str,str] = field(default_factory=dict,repr=False)  # exact TLS name, this request only
    research_feedback: list[dict] = field(default_factory=list)
    navigation_targets: list[dict] = field(default_factory=list,repr=False)
    prior: dict | None = None
    history: list[dict] = field(default_factory=list,repr=False)  # local archive, never serialized into role data
    editorial_decision: dict | None = field(default=None,repr=False)
    delivered_proposal: dict | None = field(default=None,repr=False)
    prior_lineup: dict | None = field(default=None,repr=False)  # private IDs only, never facts or labels
    focus_question: str | None = None  # user scope only; not evidence or prior prose
    focus_goal: str | None = None  # a later user refinement, not a generated summary
    verify_prior: bool = False
    previous_discovery: dict | None = None  # strategy feedback for Web Research only
    # Request-local locators, not copies of source text, measurements or verdicts.
    acquisitions: dict[str,str] = field(default_factory=dict)
    corpus_editions: dict[str,str] = field(default_factory=dict)  # acquired revision -> originating corpus, not role input
    retrieval_fit: dict[str,str] = field(default_factory=dict)  # last retrieval path, not support
    required_collection: Collection | None = None
    local_material_excluded: bool = False
    # A request for Daily Logs still rules out a general Wiki substitution.
    named_logs: bool = False
    exclude_logs: bool = False
    publisher_only: bool = False
    local_source: str | None = None  # exclusive logical source, intersected across continuations
    publisher_scope: tuple[str,...] | None = None  # () = named source, no verified host
    guidance_refs: dict[tuple,tuple[str,...]] = field(default_factory=dict,repr=False)  # bounded, versioned lookup cache; no source bodies

    def view(self,run):
        admitted=set(run.assessment.refs) if run.assessment else set()
        return {ref:('assessed' if ref in admitted else kind) for ref,kind in list(self.acquisitions.items())[-16:]}

    def request_help(self,run,caller,objective,selected=()):
        """Yield to the coordinator, not a recursive specialist call or a new user goal."""
        from .workspace import accessible, invalid
        target={'analytics':'web_research','web_research':'analytics'}[caller]
        objective=' '.join(objective.split())
        if not objective:return False
        blocked=invalid(run)
        if selected:
            # An assignment may depend on an older measurement, not any of
            # the most recent tables. Never carry the result body as a hint.
            refs=[k for k in dict.fromkeys(selected) if k not in blocked and
                  (accessible(run,k) or run.workspace.read(run,target,k,blocked=blocked))][:12]
        else:
            refs=[k for k in run.tables if k not in blocked and accessible(run,k)][-6:]
            refs.extend(k for i in range(max(0,len(run.passages)-6),len(run.passages))
                        if (k:=f'p{i}') not in blocked and accessible(run,k))
        request={'from':caller,'to':target,'objective':objective,'available_refs':refs}
        if any(all(item[k]==v for k,v in request.items()) for item in self.assistance):return False
        self.assistance.append({**request,'state':'proposed'})
        run.event('tool_request',caller=caller,target=target,refs=refs)
        return True

    def delegate(self,run,role):
        refs=[]
        for item in self.assistance:
            if item['to']==role and item['state']=='proposed':
                item['state']='delegated, not verified'
                refs.extend(item['available_refs'])
                run.event('assistance_delegated',target=role,refs=item['available_refs'])
        return tuple(dict.fromkeys(refs[-12:]))

    def revise(self, summary):
        if target:=summary.get('proposal',{}).get('deliverable'):self.deliverable=target
        self.revisions.append(summary)
        del self.revisions[:-3]


class MemoryService:
    @staticmethod
    def automatic(memo):
        """Bound automatic reuse separately from the session's research archive."""
        from .artifacts import fit_closures, AUTOMATIC_BYTES
        focus=memo.get('analytical_focus')
        if not focus:return memo
        source=memo['native_tables']
        selected={v['ref'] for v in focus['tables']}
        # The worker orders entries by delivery priority. Preserve the original
        # citation order among the bundles that fit.
        tables=fit_closures(source,(k for k in source if k in selected),AUTOMATIC_BYTES,automatic=True)
        if tables.keys()==source.keys():return memo
        result={k:v for k,v in memo.items() if k not in ('analytical_focus','native_tables')}
        if tables:
            result.update(native_tables=tables, analytical_focus={**focus,
                'tables':[view for view in focus['tables'] if view['ref'] in tables],
                'usage':{k:v for k,v in focus.get('usage',{}).items() if k in tables}})
        return result

    @staticmethod
    def continue_measurements(run, previous):
        """Keep bounded operands separately from the latest conversational referent.

        Only admitted table handles with their input closures can outlive a
        successful refinement. Do not carry old passages, prompts or verdicts.
        Requiring a live import also drops inputs excluded by a tighter scope.
        """
        from .artifacts import size
        old=MemoryService.retrieve(previous)
        rejected={origin for e in run.events if e['event'] in ('invalid_prior_tables','invalid_prior_columns') for origin in e['origins']}
        if not run.memory and not rejected:return old
        latest=MemoryService.automatic(run.next_turn())
        active={e['prior'] for e in run.events if e['event']=='reuse_table'}-rejected
        if not active:return latest
        seen={t['version'].get('retained_from') for t in latest.get('native_tables',{}).values()}
        history=[]
        for packet in (old,*old.get('earlier_measurements',())):
            focus=packet.get('analytical_focus',{})
            if not focus.get('assessment'):continue
            saved=packet['native_tables']
            def origin(ref):
                return saved[ref]['version'].get('retained_from',focus['request']+':'+ref)
            refs=[v['ref'] for v in focus['tables'] if v['ref'] in saved and origin(v['ref']) in active-seen]
            if not refs:continue
            needed=set(refs)
            for ref in sorted(saved,key=lambda k:int(k[1:]),reverse=True):
                if ref in needed:needed.update(saved[ref]['inputs'])
            tables={k:t for k,t in saved.items() if k in needed}
            if any(t.get('local_only') or origin(k) not in active for k,t in tables.items()):continue
            extra={'analytical_focus':dict(request=focus['request'],assessment=focus['assessment'],
                                            tables=[{'ref':ref} for ref in refs]),
                   'native_tables':tables}
            if sum(len(p['native_tables']) for p in history)+len(tables)>12 or size([*history,extra])>1_000_000:continue
            history.append(extra)
            seen.update(origin(k) for k in refs)
            if len(history)==2:break
        return {**latest,'earlier_measurements':history} if history else latest

    @staticmethod
    def nominate(run, proposals):
        """Coordinator can nominate existing useful evidence; never manufacture a focus.
        Reorder only eligible excerpts within an unambiguous cited document, keeping
        the establishing passage first. Proposals cannot promote or discard rows.
        """
        memo=run.memory or {};provenance=memo.get('provenance',{});ps=provenance.get('passages',[])
        valid={*(f'p{i}' for i in ps),*(f'r{i}' for i in provenance.get('rows',[]))}
        refs=list(dict.fromkeys(ref for ref in proposals if ref in valid))
        if refs:
            memo['nominated_refs']=refs
            if memo.get('document_count')==1 and ps:
                order=list(dict.fromkeys(([ps[0]] if memo.get('cited_name') else [])+[int(ref[1:]) for ref in refs if ref[0]=='p']+ps))
                quotes=dict(zip(ps,memo['citations'],strict=True));memo['citations']=[quotes[i] for i in order];provenance['passages']=order
        run.event('memory_nominations',accepted=refs,rejected=len(proposals)-len(refs))

    @staticmethod
    def retain(run,question,results,indices,passages,cited,subject,focus,conditional,operands=(),direction=None):
        observed=[i for i in indices if isinstance(results[i],Observation)]
        if run.product_meter is not None:
            from .source_http import PROVIDERS,document_rights
            from urllib.parse import urlsplit
            transient={i for i in cited if passages[i].fetched_from and (passages[i].fetched_from in PROVIDERS or not document_rights(urlsplit(passages[i].fetched_from).hostname,run)['conversation'])}
            cited=[i for i in cited if i not in transient]
            observed=[i for i in observed if not transient.intersection(run.origins.get(i,[]))]
        retained=observed
        if conditional:
            retained=[i for i in observed if focus is not None and results[i].player_id==results[focus].player_id]
        profiles=(len(observed)>1 and all(results[i].breakdown for i in observed) and run.task.status=='supported'
                  and not run.selection and not operands and not direction and not run.rank_links and not run.origins)
        if profiles:retained=observed  # retain an admitted comparison, never designate a winner
        elif len({results[i].player_id for i in retained})!=1:
            retained=[i for i in observed if results[i].ranking] if not conditional or all(results[i].ranking for i in observed) and not run.selection else []
        # An independently established original survives a failed statistical sibling.
        eligible=(subject and subject.passage in cited and mentioned(subject.name,passages[subject.passage].text))
        if eligible:cited=list(dict.fromkeys([subject.passage,*cited]))
        # Keep the actual evidence needed for a derived subject, even outside the small citation sample.
        support=set(retained)
        if focus is not None and retained:support.update(operands)
        for i in retained:
            if i in run.rank_links:support.add(run.rank_links[i])
        ps=list(dict.fromkeys([*cited[:3],*(p for i in support for p in run.origins.get(i,[]) if p in cited)]))
        if not retained and not ps:return None
        archived={*(f'r{i}' for i in support),*(f'p{i}' for i in ps)}
        latest=run.task.assessments[-1]
        assessment={'id':latest['id'],'projection':[
            {'outcome':req.quote,'status_at_retention':req.status,'refs':sorted(archived.intersection(req.refs)),'limitation':req.reason}
            for req in run.task.requirements if archived.intersection(req.refs)]}
        memo={'question':question,'observations':[results[i].native() for i in retained],
              'provenance':{'request':run.id,'assessment':assessment,
                            'rows':retained,'passages':ps,'basis':{f'r{i}':results[i].native() for i in support-set(retained)},
                            'origins':{f'r{i}':[f'p{p}' for p in run.origins.get(i,[]) if p in ps] for i in support},
                            'research_inputs':{f'p{i}':f'r{run.research_links[i]}' for i in ps if i in run.research_links and run.research_links[i] in support},
                            'rank_inputs':{f'r{i}':f'r{run.rank_links[i]}' for i in retained if i in run.rank_links},
                            'selection':({'operands':list(operands),'direction':direction,'subject':focus} if operands and retained and focus is not None else None)}}
        editions={m['ref']:run.context.corpus_editions[m['ref']] for i in ps if (m:=passages[i].knowledge) and m['ref'] in run.context.corpus_editions}
        if editions:memo['provenance']['corpus_editions']=editions
        if ps:
            memo['citations']=[passages[i].native() for i in ps]
            memo['document_count']=len({(passages[i].knowledge or {}).get('ref',passages[i].url) for i in cited})
        if eligible:memo['cited_name']=subject.name
        return memo

    @staticmethod
    def retrieve(memo):
        """Validate request-qualified edges against the retained native projection, not the expired Run."""
        empty={'question':'','observations':[]}
        if not isinstance(memo,dict) or not memo:return empty
        if not memo.get('provenance'):
            return empty if memo.get('observations') or memo.get('citations') or memo.get('cited_name') else memo
        try:
            p=memo['provenance'];rows=p['rows'];ps=p['passages']
            if (not p['request'] or len(set(rows))!=len(memo['observations']) or len(rows)!=len(memo['observations'])
                    or len(set(ps))!=len(memo.get('citations',[])) or len(ps)!=len(memo.get('citations',[]))):return empty
            if any(type(i) is not int or i<0 for i in [*rows,*ps]):return empty
            observed={f'r{i}':row for i,row in zip(rows,memo['observations'],strict=True)}
            if observed.keys() & p['basis'].keys():return empty
            observed.update(p['basis']);passages={f'p{i}':body for i,body in zip(ps,memo.get('citations',[]),strict=True)}
            for ref,row in observed.items():
                if (not re.fullmatch(r'r\d+',ref) or type(row['player_id']) is not int or row['player_id']<1 or
                        type(row['samples']) is not int or row['samples']<1 or type(row['value']) not in (float,int) or
                        not math.isfinite(row['value']) or not isinstance(row['source'],str) or not row['source']):return empty
                Scope.model_validate(row['scope'])  # resolve a native row, not just a key
            for body in passages.values():
                if body.get('knowledge'):
                    from .knowledge_runtime import intact
                    if not intact(body,active=True):return empty
                    continue
                if (type(body['paragraph']) is not int or body['paragraph']<0 or not isinstance(body['url'],str) or
                        not body['url'].startswith('https://') or not body['title'] or not body['text']):return empty
            refs=observed.keys() | passages.keys()
            if any(k not in observed or not set(links)<=passages.keys() for k,links in p['origins'].items()):return empty
            if any(k not in observed or v not in observed for k,v in p['rank_inputs'].items()):return empty
            if any(k not in passages or v not in observed for k,v in p['research_inputs'].items()):return empty
            if not p['assessment']['id'] or {ref for item in p['assessment']['projection'] for ref in item['refs']}!=refs:return empty
            for item in p['assessment']['projection']:
                for ref,(offset,size) in item.get('witnesses',{}).items():
                    if (ref not in item['refs'] or ref not in passages or type(offset)!=int or type(size)!=int or
                            offset<0 or size<1 or offset+size>len(passages[ref]['text'])):return empty
            if (s:=p['selection']):
                a,b=(observed[f'r{i}'] for i in s['operands']);focus=observed[f"r{s['subject']}"]
                if (s['subject'] not in s['operands'] or s['subject'] not in rows or s['direction'] not in ('higher','lower')
                        or a['scope']['metric']!=b['scope']['metric'] or a['value']==b['value']):return empty
                expected=(max if s['direction']=='higher' else min)((a,b),key=lambda row:row['value'])
                if focus!=expected or any(row['player_id']!=focus['player_id'] for row in memo['observations']):return empty
            if not set(memo.get('nominated_refs',[]))<=refs:return empty
            if memo.get('cited_name') and not mentioned(memo['cited_name'],memo['citations'][0]['text']):return empty
        except (AttributeError,IndexError,KeyError,OverflowError,TypeError,ValueError):return empty
        return memo


class ConversationStore:
    """The conversation archive owns retained tables. Memo and browser store pointers only."""
    def __init__(self,clock=monotonic,*,busy=()):
        # The API owns this live set. Every access can trigger expiration,
        # including a page request in a different conversation.
        self.busy=busy
        self.clock=clock;self.expiry={};self.context={};self.memory={};self.preferences={};self.pages={};self.archives={}

    def forget(self,k):
        for store in (self.expiry,self.context,self.memory,self.preferences,self.pages,self.archives):store.pop(k,None)

    def expire(self,busy=()):
        for k,until in list(self.expiry.items()):
            if k not in busy and k not in self.busy and until<=self.clock():self.forget(k)

    def get(self,k):
        self.expire()
        if k not in self.expiry:return None
        return {**self._memo(k), 'conversation_context':self.context[k],
                'preferences':self.preferences.get(k,[]),
                **({'research_archive':self.archives[k]} if self.archives.get(k) else {})}

    def _packet(self,k,request):
        return next((p for p in self.archives.get(k,())
                     if p['analytical_focus']['request']==request),None)

    def artifact(self,k,request,ref):
        self.expire()
        if ref not in self.pages.get(k,{}).get(request,()):return None
        if packet:=self._packet(k,request):
            from .continuity import origin
            from .contributions import closures
            if ref not in packet['native_tables']:return None
            if origin(packet,ref) in packet['invalid'] or ref in closures(packet['native_tables'])[0]:return None
            return packet['native_tables'][ref]

    def _memo(self,k):
        """Materialize only the automatically nominated subset of surviving packets."""
        from .continuity import origin
        from .contributions import closures
        def resolve(index):
            memo={key:value for key,value in index.items() if key not in
                  ('table_refs','analytical_focus','earlier_measurements')}
            focus=index.get('analytical_focus')
            if focus and (packet:=self._packet(k,focus['request'])):
                tables=packet['native_tables']
                quarantined=closures(tables)[0]
                selected={ref:tables[ref] for ref in index['table_refs']
                          if ref in tables and origin(packet,ref) not in packet['invalid']}
                views=[v for v in focus['tables'] if v['ref'] in selected and v['ref'] not in quarantined]
                if views:
                    from .artifacts import fit_closures, AUTOMATIC_BYTES
                    native=fit_closures(selected,[v['ref'] for v in views],AUTOMATIC_BYTES,automatic=True)
                    views=[v for v in views if v['ref'] in native]
                    if views:memo.update(native_tables=native,analytical_focus={**focus,'tables':views})
            earlier=[p for old in index.get('earlier_measurements',()) if (p:=resolve(old))]
            if earlier:memo['earlier_measurements']=earlier
            return memo
        return MemoryService.retrieve(resolve(self.memory.get(k) or {}))

    @staticmethod
    def _index(memo):
        index={k:v for k,v in memo.items() if k not in ('native_tables','earlier_measurements','research_archive','research_content')}
        if focus:=memo.get('analytical_focus'):
            index['table_refs']=tuple(memo['native_tables'])
            index['analytical_focus']={**focus,'tables':[{'ref':v['ref']} for v in focus['tables']]}
        if earlier:=memo.get('earlier_measurements'):
            index['earlier_measurements']=[ConversationStore._index(p) for p in earlier]
        return index

    def commit(self,k,q,run):
        self.expire();self.expiry[k]=self.clock()+900
        # Fresh turn replaces the factual focus; never resurrect an older ambiguous selection.
        # A failed follow-up is not a retraction. A successful new focus or
        # an explicit change of subject supersedes the conversational referent.
        focus=next((e for e in run.events if e['event']=='conversation_focus'),None)
        prior=self.context.get(k,{})
        from .visual_delivery import terminal, outstanding
        term=terminal(run)
        # Keep a user-supplied anchor separately from the last utterance and
        # separately from reusable, assessed evidence. A clarification or a
        # worker interruption must not evict an unfinished investigation.
        pending=not focus or focus.get('action')=='clarify'
        continuing=bool(run.product_meter and prior and not (focus or {}).get('changed') and
                        not any(e['event']=='prior_scope_excluded' for e in run.events) and
                        (pending or focus.get('reuse') or focus.get('resumed')))
        memo=(MemoryService.continue_measurements(run,self._memo(k))
                        if continuing and k in self.memory else MemoryService.automatic(run.next_turn()))
        originals={**prior.get('originals',{}),run.id:q};due=[];unresolved=[]
        for item in term.get('requirements',[]):
            if item['status'] in ('supported','context','measured'):continue
            src=item['source'] or run.id;a,n=item['anchor'];text=originals.get(src,'')[a:a+n]
            if not text:continue
            kinds=set(item['needs'])
            need=('both' if {'p','r'}<=kinds else 'original' if 'p' in kinds else 'document' if 'd' in kinds else
                  'measurement' if 'r' in kinds else 'finding')
            temporal=({'temporal':item['temporal'],'clock_year':run.requested_at.year} if item.get('temporal') else {})
            if item.get('external_prerequisite'):temporal['external_prerequisite']=True
            if need=='document' and 'r' in kinds:temporal['also_measure']=True
            if (reason:=item.get('reason') or '').startswith('unassigned '):
                # Two mappings used the same operands without identifying the
                # derived outcome. Retain the unpaid *operation* and original
                # constraints, not an arbitrary operand list as the user's debt.
                relation=reason.split()[1];record={'source':src,'anchor':(0,len(originals[src])),'evidence':'measurement','relations':[relation],**temporal}
                if record not in due:due.append(record);unresolved.append(relation+' not verified')
            else:
                due.append({'source':src,'anchor':(a,n),'evidence':need,'relations':item.get('relations',[]),**temporal});unresolved.append(text)
        self.context[k]={'request':run.id,'question':q,'status':term.get('status','unanswered'),
                         'unresolved':unresolved,'obligations':due,'originals':{d['source']:originals[d['source']] for d in due}}
        constrained=(run.context.local_source or run.context.publisher_scope is not None
                     or run.context.local_material_excluded or run.context.exclude_logs or run.required_publishers)
        from .providers import shared, processing
        if shared():self.context[k]['processing']=processing()
        if due or run.product_meter and (run.task.visuals or constrained):
            self.context[k]['source_scope']={'local_material_excluded':run.context.local_material_excluded,
                                             **({'local_source':run.context.local_source} if run.context.local_source else {}),
                                             **({'named_logs':True} if run.context.named_logs else {}),
                                             **({'exclude_logs':True} if run.context.exclude_logs else {}),
                                             **({'publisher_only':True} if run.context.publisher_only else {}),
                                             'collection':run.context.required_collection,'publishers':run.required_publishers,
                                             'publisher_scope':run.context.publisher_scope,
                                             **({'verify_online':True} if focus and focus.get('verify_prior') else {})}
        if run.product_meter:
            from . import continuity
            continuity.capture(run)
            self.archives[k]=continuity.archive(self.archives.get(k,[]),run,q,prior if continuing else {})
            # The three most recent analytical packets supply browser addresses.
            # Eviction and retraction remove access from every dependent view.
            self.pages[k]={f['request']:frozenset(v['ref'] for v in f['tables'])
                           for f in [p['analytical_focus'] for p in self.archives[k]
                                     if p['analytical_focus']['tables']][:3]}
            ctx=self.context[k]
            ctx['subject_request']=prior.get('subject_request',run.id) if continuing else run.id
            order=(run.context.editorial_decision or {}).get('ordered_selection')
            if order:
                ctx['editorial_order']={'entry_request':run.id,'vs':order.get('vs')}
                if not (run.memory or {}).get('native_tables'):
                    ctx['editorial_order']['picks']=[(s['player'],s.get('position')) for s in order['slots']]
            elif (term.get('status')=='explained' or
                    run.explanation and term.get('reason')=='presentation_incomplete'):
                from .lineups import proposal_context
                # An unmet display detail such as a matchup label does not
                # erase a resolved nine. Keep the missing receipt below.
                if not prior.get('editorial_order',{}).get('entry_request') and (proposal:=proposal_context(run)):
                    ctx['editorial_order']=proposal
            # A tactical explanation between the proposal and a later edit
            # need not render the nine again. Do not revive an old order
            # across a replacement request or an ambiguous new set of cards.
            if (continuing and prior.get('editorial_order') and 'editorial_order' not in ctx
                    and (pending or not any(v['kind']=='lineup' for v in run.task.visuals)
                         and not any(i['spec']['kind']=='lineup' for i in (run.presentation or {}).get('items',())))):
                ctx['editorial_order']=prior['editorial_order']
            if run.task.visuals:
                missing=outstanding(run)
                ctx['visuals']=run.task.visuals
                ctx['missing_visuals']=[i for i,v in enumerate(run.task.visuals) if v in missing]
            elif continuing and pending and prior.get('visuals'):
                for field in ('visuals','missing_visuals','source_scope'):
                    if field in prior:ctx[field]=prior[field]
            ctx['subject_question']=prior.get('subject_question',prior.get('question')) if continuing else q
            # Carry just discovery feedback and canonical vocabulary from the
            # first public query, never arbitrary model text, hits or bodies.
            searches=[e for e in run.events if e['event']=='discovery_filter']
            if searches:
                from .teams import vocabulary
                query=next((e['query'] for e in run.events if e['event']=='search_proposal'),'')
                ctx['previous_discovery']={'hits':sum(e['hits'] for e in searches),'eligible':sum(e['eligible'] for e in searches),
                    'club_search_hypotheses_not_facts':vocabulary(query).get('possible_MLB_clubs',{})}
            elif continuing and prior.get('previous_discovery'):ctx['previous_discovery']=prior['previous_discovery']
            if continuing:
                # Only one refinement, even after many attempts. The ledger
                # retains the exact user spans and their original source IDs.
                if pending or focus.get('resumed'):
                    if prior.get('refinement'):ctx['refinement']=prior['refinement']
                else:ctx['refinement']=q
                if prior.get('obligations') and pending:
                    for field in ('obligations','originals','unresolved','source_scope'):ctx[field]=prior[field]
        if memo.get('analytical_focus') and 'request' not in memo['analytical_focus']:
            memo={**memo,'analytical_focus':dict(memo['analytical_focus'],request=run.id)}
        self.memory[k]=self._index(memo)
        # Only an explicit user-directed preference is retained as such, never a model inference.
        match=re.match(r'(?i)^(?:my preference is|for future turns[:,])\s*(.{1,240}?)(?:[.!?](?:\s|$)|$)',q)
        if match:self.preferences[k]=[match[0]]
        if len(self.expiry)>48:
            idle=[key for key in self.expiry if key not in self.busy]
            if idle:self.forget(min(idle,key=self.expiry.get))
