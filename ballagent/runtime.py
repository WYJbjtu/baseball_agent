from dataclasses import asdict, dataclass, field
from contextlib import contextmanager, nullcontext
from time import monotonic
from datetime import UTC, datetime
from .domain import Result
from .state import Task
from .workspace import Workspace
from .stores import WorkingContext
from uuid import uuid4
from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from .product import Limits


class CampaignMeter(Protocol):
    def reserve(self, input_bound: int, output_bound: int) -> None: ...
    def settle(self, used_input: int, used_output: int) -> None: ...


class ProductMeter(CampaignMeter, Protocol):
    def reserve(self, input_bound: int, output_bound: int, *, run: 'Run | None' = None) -> None: ...
    pending: int | None
    limits: 'Limits'
    def failed(self, reason: str, *, pause: bool = False) -> None: ...


class Stop(Exception):
    """A bounded, expected stop. Only internal literal reason codes allowed."""


@dataclass(frozen=True)
class Passage:
    title: str
    url: str
    paragraph: int
    text: str

    knowledge: dict | None = field(default=None,hash=False)
    fetched_from: str | None = None  # actual web reader endpoint, never a model field
    index_published: str | None = None  # provider metadata; NOT the event date
    document: int | None = None  # provider version handle in this request only

    def native(self):
        d=asdict(self)
        if self.knowledge is None:d.pop('knowledge')
        if self.fetched_from is None:d.pop('fetched_from')
        if self.index_published is None:d.pop('index_published')
        if self.document is None:d.pop('document')
        return d

    def identity(self,name):
        if self.knowledge is None:return None
        from .domain import normal
        ids={i for i,n in self.knowledge.get('people',[]) if normal(n)==normal(name)}
        return next(iter(ids)) if len(ids)==1 else None


@dataclass
class Document:
    title: str
    url: str  # citation URL, including the revision for Wikimedia
    blocks: list[str] | None = None  # None: unopened HTML lead; []: unavailable
    linked_from: int | None = None
    failure: str | None = None
    fetched_from: str | None = None  # actual original or provider reader endpoint
    provider_fetch: bool = False
    index_published: str | None = None
    records: list[list[dict]] | None = None  # historical source rows grouped by window paragraph
    origin: tuple[int,int] | None = None  # exact (discovery, provider rank), not a URL join
    details: dict = field(default_factory=dict)  # size/coverage only, no prose
    sections: list[tuple[int,str]] = field(default_factory=list,repr=False)
    abstract_overlap: frozenset[int] | None = field(default=None,repr=False)

    def quality(self):
        """Rank representations for one URL, never evidence credibility or completeness."""
        from .source_http import DS_FETCH,DS_SEARCH,DS_FACT_PAGE,DS_SUMMARY
        return ({DS_FETCH:4,DS_SEARCH:3,DS_FACT_PAGE:3,DS_SUMMARY:2}.get(self.fetched_from,1 if self.blocks else 0),
                self.details.get('retained_chars',0))

    def contains(self,p):
        return (not self.failure and self.url==p.url and self.title==p.title and self.index_published==p.index_published and self.blocks is not None and
                0<=p.paragraph<len(self.blocks) and bool(p.text) and (p.text==self.blocks[p.paragraph] if self.records else p.text in ' '.join(self.blocks[p.paragraph].split())))


@dataclass(frozen=True)
class Discovery:
    source: str
    query: str
    hits: int
    leads: dict[int,str]  # stable document reference -> label at discovery time
    domains: tuple[str,...] = ()


@dataclass
class Run:
    id: str = field(default_factory=lambda: uuid4().hex)
    started: float = field(default_factory=monotonic)
    seconds: float = 80.0
    tools_left: int = 6
    web_left: int = 8  # includes index handshake, failed DNS, robots and documents
    # Request-local acquisition artifacts. Never reorder or recycle document slots.
    workspace: Workspace = field(default_factory=Workspace,repr=False)
    origins: dict[int,list[int]] = field(default_factory=dict, repr=False)
    selection: dict | None = None
    rank_gap: str | None = None
    rank_links: dict[int,int] = field(default_factory=dict)
    documents: dict[str,Document] = field(default_factory=dict, repr=False)
    # Request-local document version and window offset only. These handles
    # protect publication without creating evidence or copying source text.
    private_windows: set[tuple[int,int]] = field(default_factory=set,repr=False)
    index_leads: dict = field(default_factory=dict,repr=False)
    title_hints: list[dict] = field(default_factory=list,repr=False)  # latest discovery, never a URL or document
    provider_candidates: dict[str,Document] = field(default_factory=dict,repr=False)
    provider_refs: dict[str,int] = field(default_factory=dict,repr=False)  # newest version; older refs remain valid
    discoveries: list[Discovery] = field(default_factory=list, repr=False)
    prior_originals: frozenset[Passage] = field(default_factory=frozenset, repr=False)  # accepted memory imports, not fresh fetches
    search_session: str | None = field(default=None, repr=False)
    web_closed: set[str] = field(default_factory=set)
    analysis_attempts: dict = field(default_factory=dict,repr=False)  # request-local receipt or error, not repeated scans
    entity_candidates: dict = field(default_factory=dict,repr=False)  # directory facts, not proof of an external relationship
    team_candidates: dict = field(default_factory=dict,repr=False)  # terminology, never player IDs or roster facts
    pg_inventory: dict | None = field(default=None, repr=False)
    diagnostics: bool = False
    last_pg: dict | None = None
    db_left: int = 20
    sends_left: int = 11  # shared; role quotas below prevent a specialist consuming the run
    tokens_left: int = 100_000  # conservative wire-byte reservations, not billed tokens
    finalizing_for_capacity: bool = False  # a wire preflight declined; no more discretionary work
    role_calls: dict[str,int] = field(default_factory=dict)
    prompt_fingerprints: set[bytes] = field(default_factory=set, repr=False)  # turn only, never exported
    recovering_role: str | None = None
    explanation: bool = False  # conceptual guidance, not a factual finding
    simple_analysis: bool = False
    analysis_focus: tuple[str,...] = ()  # specialist's nominated outputs, never admission
    external_prerequisite: str | None = None  # user-anchored dependency, not an optional search
    analytical_feedback: bool = False
    acquisition_stop: str | None = None
    requested_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    source_catalog: dict | None = None
    task: Task = field(default_factory=Task)
    context: WorkingContext = field(default_factory=WorkingContext)
    established_subject: tuple[str,int] | None = None  # current independently assessed passage binding
    calculations: list[dict] = field(default_factory=list)
    cited_name: str | None = None  # eligible prior cited subject, not yet an archive identity
    group_refs: list[list[int]] = field(default_factory=list)
    invalid_origins: set[int] = field(default_factory=set)
    retired_dependents: set[int] = field(default_factory=set)
    assessed_branch: tuple | None = None  # pre-acquisition Judge direction + actual operand refs
    required_publishers: tuple[str,...] = ()  # request-wide explicit HTML source constraint, never transport authorization
    research_links: dict[int,int] = field(default_factory=dict)  # passage -> selected result
    assessment: object | None = field(default=None,repr=False)
    knowledge_local: bool = False  # trusted offline consumer; disables the remote model transport
    strict_campaign: bool = False
    rag_campaign: CampaignMeter | None = field(default=None,repr=False)  # launcher-owned, never request input
    product_meter: ProductMeter | None = field(default=None,repr=False)  # independent operator product policy
    research_rounds: int = 0
    research_stalled: bool = False
    restricted: bool = False
    memory: dict | None = None
    published: list[dict] = field(default_factory=list)
    reconsideration_open: bool = False
    reconsideration: dict | None = field(default=None,repr=False)
    presentation: dict | None = field(default=None, repr=False)  # this terminal only, never memory
    answer_links: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    emit: Callable[[dict],None] | None = field(default=None, repr=False)
    # Private worker→parent delivery channel, never an event or model input.
    terminal_snapshot: Callable | None = field(default=None,repr=False)
    # Only the parent can install the shared stop signal. The live sink is
    # constructed inside the spawned worker; neither is part of memory.
    native_lock: object | None = field(default=None,repr=False)
    finish_signal: object | None = field(default=None,repr=False)
    finish_started: float | None = None
    live: Callable | None = field(default=None,repr=False)

    # Native executors and legacy readers share the same objects. No second registry.
    @property
    def tables(self):return self.workspace.tables

    @tables.setter
    def tables(self,value):self.workspace.tables=value

    @property
    def results(self) -> list[Result]:return self.workspace.results

    @property
    def passages(self) -> list[Passage]:return self.workspace.passages

    @passages.setter
    def passages(self,value):self.workspace.passages=value

    @property
    def copy_protected(self):
        return bool(self.private_windows or self.assessment and self.assessment.private_lines)

    @contextmanager
    def timing(self, stage):
        if not self.product_meter:
            yield
            return
        start=monotonic()
        try:yield
        finally:
            self.event('timing',stage=stage,elapsed_us=round((monotonic()-start)*1_000_000))

    def finishing(self):
        if self.finish_started is None and self.finish_signal is not None and self.finish_signal.is_set():
            self.finish_started=monotonic()
            self.acquisition_stop='finish_now'
            self.event('acquisition_stop',reason='finish_now')
        return self.finish_started is not None

    @property
    def outcomes(self):return self.task.labels

    def next_turn(self):
        # Distinguish a fresh session from an existing turn with no admitted rows.
        # Do not carry unassessed names, free text or evidence into that empty slot.
        return self.memory or {'question':'','observations':[]}

    def acquired(self,ref,kind):
        self.context.acquisitions[ref]=kind
        self.event('context_update',ref=ref,state=kind)

    def document_for(self,p):
        """Match the version as well as the locator; never re-parent an old passage."""
        return next((i for i,d in enumerate(self.documents.values()) if (p.document is None or p.document==i)
                     and d.fetched_from==p.fetched_from and d.contains(p)),None)

    def retain(self, passages):
        for p in passages:
            if p not in self.passages:
                self.passages.append(p)
                from .source_http import PROVIDERS
                from .retrosheet import SOURCE
                kind=('knowledge record' if p.knowledge else 'structured record' if p.fetched_from==SOURCE else
                      'provider excerpt' if p.fetched_from in PROVIDERS else 'original passage')
                provenance={}
                if self.inspect_research and not p.knowledge:
                    ref=self.document_for(p)
                    provenance={'document':ref,
                                'representation':'Retrosheet Daily Logs' if p.fetched_from==SOURCE else PROVIDERS.get(p.fetched_from,'original' if p.fetched_from else 'unattributed')}
                    if ref is not None and (overlap:=list(self.documents.values())[ref].abstract_overlap) is not None:
                        provenance['block_in_abstract']=p.paragraph in overlap
                self.event('artifact',ref=f'p{len(self.passages)-1}',artifact_type=kind,paragraph=p.paragraph,**provenance,**({'knowledge_ref':p.knowledge['ref']} if p.knowledge else {}))
                self.acquired(f'p{len(self.passages)-1}','unassessed passage')
        return passages

    def remaining(self) -> float:
        left = self.seconds - (monotonic() - self.started)
        if left <= 0:
            raise Stop('deadline')
        return left

    def can_send(self, needed):
        """Legacy reservation check only. Product admission is at the wire."""
        return self.product_meter is not None or self.sends_left >= needed

    @property
    def inspect_research(self):
        return bool(self.limits and self.limits.profile=='local' and not self.strict_campaign and not self.rag_campaign)

    @property
    def limits(self):
        return self.product_meter.limits if self.product_meter is not None else None

    @property
    def finalization_seconds(self):
        # An operator may also configure a very short turn. Keep both phases usable.
        return min(self.seconds * .4, self.limits.finalization_seconds) if self.limits else 0

    def role_seconds(self, role):
        """Remaining wall time for this phase, including any in-flight generation."""
        left=self.remaining()
        if not self.limits:return left
        if self.finishing():
            # Finish Now opens at most the protected window, never extends the wall.
            left=min(left,self.finalization_seconds-(monotonic()-self.finish_started))
        # Judge may use the first part of the reserve, never Composer's share.
        share={'judge':.6,'composer':0}.get(role,1)
        return left - self.finalization_seconds*share - min(1.,self.seconds*.02)

    def acquiring(self):
        if not self.limits:return True
        if self.finishing():return False
        if not self.acquisition_stop and self.role_seconds('acquisition')<=0:
            self.acquisition_stop='acquisition_deadline'
            self.event('acquisition_stop',reason=self.acquisition_stop,seconds_left=round(self.remaining(),2))
        return not self.acquisition_stop

    def research_stop(self):
        if self.limits and self.research_rounds >= self.limits.research_rounds:return 'research_limit'
        if self.research_stalled:return 'no_progress'
        return None

    def begin_research(self, action):
        if self.limits:
            if self.research_stop() or not self.acquiring():return False
            self.research_rounds += 1
            self.event('research_round',round=self.research_rounds,action=action)
        return True

    def progress_marker(self, *, navigation=False):
        # A newly readable lead can advance navigation. It cannot by itself
        # advance the research answer. Count validated associations, not new
        # handles, repeat verdicts, or losing and regaining the same support.
        if self.product_meter and not navigation:
            from .assessment import contributions
            return frozenset(c for review in self.task.assessments for _,c in contributions(self,review)), self.established_subject
        from .domain import Observation
        return (frozenset(repr(r.native()) for r in self.results if isinstance(r,Observation)), frozenset(t['digest'] for t in self.tables.values() if t['rows'] and not t.get('local_only')), len(self.passages), len(self.documents),
                sum(bool(d.blocks) for d in self.documents.values()),self.established_subject,
                frozenset(r.quote for r in self.task.requirements if r.status=='supported'))

    def budget(self):
        if self.limits:
            return dict(research_rounds_left=self.limits.research_rounds-self.research_rounds,
                        acquisitions=self.tools_left,source_attempts=self.web_left,db_calls=self.db_left,
                        seconds=round(self.remaining(),1),acquisition_seconds=max(0,round(self.role_seconds('acquisition'),1)))
        return dict(model_calls=self.sends_left, spent_by_role=self.role_calls.copy(), reservation_units=self.tokens_left, acquisitions=self.tools_left,
                    source_attempts=self.web_left, db_calls=self.db_left, seconds=round(self.remaining(),1))

    def outbound(self):
        self.remaining()
        if self.product_meter is not None and self.restricted:
            raise Stop('request access stopped')
        if self.strict_campaign and self.restricted:
            raise Stop('evaluation_restriction')

    def event(self, kind: str, **fields) -> None:
        # Product source stops close that source; they are not a DeepSeek refusal.
        if kind in ('model_refusal','http_status') or (self.product_meter is None and
                (fields.get('refused') or kind=='read_stop' and 'policy' in fields.get('reason',''))):
            self.restricted=True
        if self.diagnostics or self.inspect_research and kind in ('deepseek_query','provider_hit','candidates','search_proposal','discovery_filter','search_skipped','provider_selected','document_selected','read_stop','research_stop','web_stop'):
            from .research_inspector import scrub
            fields=scrub(fields)
        event = {'request': self.id, 'ms': round((monotonic()-self.started)*1000), 'event': kind, **fields}
        self.events.append(event)
        if self.emit is not None:
            self.emit(event)

    def acquisition_time(self):
        """Bound native work as well as decisions by the acquisition window."""
        if not self.acquiring():
            from .model import FinalizationReserve
            raise FinalizationReserve('finalization reserve')
        return max(.001,self.role_seconds('acquisition'))

    def acquire(self) -> None:
        with self.native_lock or nullcontext():
            self.acquisition_time()
            if self.tools_left < 1:
                raise Stop('acquisition_budget')
            self.tools_left -= 1
            if self.product_meter is not None:
                self.event('tool_charge', remaining=self.tools_left)

    def db_call(self, stage):
        self.acquisition_time()
        if self.db_left < 1:
            raise Stop('database budget exhausted')
        self.outbound()
        self.db_left -= 1
        self.event('db_call', stage=stage)

    def reserve_send(self, size: int, max_output: int) -> None:
        self.remaining()
        # Conservative byte-based reservation, incl. chat framing. No refunds/retries.
        cost = size + 512 + max_output
        if self.product_meter is not None:
            self.product_meter.reserve(size + 512, max_output, run=self)
            return
        if self.sends_left < 1 or cost > self.tokens_left:
            raise Stop('model_budget')
        if self.rag_campaign is not None:
            self.rag_campaign.reserve(size + 512, max_output)
        self.tokens_left -= cost
        self.sends_left -= 1
