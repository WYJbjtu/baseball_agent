from dataclasses import dataclass
from datetime import date
from typing import Any, Annotated, Literal, get_args
import unicodedata
import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True, allow_inf_nan=False)


def normal(name: str) -> str:
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD', name.casefold())
                            if not unicodedata.combining(c)).split())


def mentioned(name,text):
    target=normal(name);haystack=normal(text)
    if re.search('[a-z]',target) and not re.search(r'[\u3400-\u9fff]',target):
        haystack=re.sub(r'[\u3400-\u9fff]', ' ',haystack)  # script boundary, not part of an adjacent Latin name
    return re.search(r'(?<!\w)' + re.escape(target) + r'(?!\w)',haystack) is not None


class SeasonFilters(Strict):
    year: int = Field(ge=1876, le=2100)
    competition: Literal['regular', 'postseason']
    batter_side: Literal['L','R'] | None = None
    pitcher_hand: Literal['L','R'] | None = None
    start: str | None = None
    end: str | None = None
    pitch: Literal['FF','FT','SI','FC','SL','ST','SV','CU','KC','CS','CH','FS','FO','SC','KN','EP','FA'] | None = None

    @model_validator(mode='after')
    def check_dates(self):
        for raw in (self.start, self.end):
            if raw is not None:
                d = date.fromisoformat(raw)
                if d.year != self.year or raw != d.isoformat():
                    raise ValueError('dates must be YYYY-MM-DD within season')
        if self.start and self.end and self.end < self.start:
            raise ValueError('end before start')
        return self


class Lookup(SeasonFilters):
    player: str | None = Field(min_length=2, max_length=70)
    role: Literal['pitcher','batter'] = 'pitcher'
    metric: Literal['pitch_rows','pitch_speed','pitch_spin','exit_velocity','singles','doubles','triples','home_runs','walks','strikeouts','hits']

    @field_validator('player')
    @classmethod
    def name_only(cls, v):
        if v is None:return None
        if len(v.strip()) < 2 or not all(c.isalpha() or c in " .-'’" for c in v) or not any(c.isalpha() for c in v):
            raise ValueError('expected a player name')
        return v.strip()


class Scope(Lookup):
    player: str = Field(min_length=2, max_length=70)


# Source column, human label, units. A measurement's denominator is non-null records.
MEASURES = {'pitch_speed': ('release_speed', 'mean pitch speed', 'mph'),
            'pitch_spin': ('release_spin_rate', 'mean spin rate', 'rpm'),
            'exit_velocity': ('launch_speed', 'mean measured exit velocity', 'mph')}
EVENTS = {'singles': ('single',), 'doubles': ('double',), 'triples': ('triple',),
          'home_runs': ('home_run',), 'walks': ('walk','intent_walk'),
          'strikeouts': ('strikeout','strikeout_double_play'), 'hits': ('single','double','triple','home_run')}


def filters(s: Scope) -> dict:
    return {key: val for key, val in [('pitch_type',s.pitch),('stand',s.batter_side),('p_throws',s.pitcher_hand)] if val is not None}

COMPETITIONS = {'regular': ('R',), 'postseason': ('F','D','L','W')}


@dataclass(frozen=True)
class Observation:
    scope: Scope
    player_id: int
    source: str
    value: float | int
    samples: int
    ranking: dict | None = None  # archive population, threshold and tie semantics on this row

    breakdown: tuple[dict,...] = ()  # measured cells within this player's exact scope

    def native(self) -> dict:
        return {'scope': self.scope.model_dump(), 'player_id': self.player_id, 'source': self.source,
                'value': self.value, 'samples': self.samples, **({'ranking':self.ranking} if self.ranking else {}),
                **({'breakdown':list(self.breakdown)} if self.breakdown else {})}


@dataclass(frozen=True)
class Missing:
    scope: Scope
    reason: str

    def native(self) -> dict:
        return {'scope': self.scope.model_dump(), 'missing': self.reason}


Result = Observation | Missing


Handle = Annotated[str, Field(pattern=r'^[a-z][a-z0-9_]{0,19}$')]
Part = Annotated[str, Field(min_length=1, max_length=2400)]  # may quote the full bounded request


class Job(Lookup):
    key: Handle | None = None


class Pick(Strict):
    # Integers refer ONLY to existing rN. Strings refer to immutable named jobs.
    operands: tuple[int | Handle, int | Handle]
    direction: Literal['higher','lower']


class BranchCheck(Strict):
    direction: Literal['higher','lower'] | None  # null if the pair doesn't support this branch


class Ranking(Strict):
    scope: Lookup
    minimum: int = Field(ge=1,le=1500000)
    direction: Literal['highest','lowest']
    limit: int = Field(ge=1,le=5)

    @model_validator(mode='after')
    def pitcher_population(self):
        if self.scope.role!='pitcher' or self.scope.player is not None or self.scope.metric not in MEASURES:
            raise ValueError('archive pitcher measurement population required')
        return self


TemporalBasis = Literal['historical','timeless','current_state','current_utc_year','previous_year','latest_archive','latest_entity_season','unresolved']


class Understanding(Strict):
    """A reading of the request, not facts, obligations or a research strategy."""
    intent: str = Field(min_length=1,max_length=1200)
    outcome: str = Field(min_length=1,max_length=600)
    depth: str = Field(min_length=1,max_length=320)
    # Optional editorial scope. Neither the categories nor the research
    # dependencies can create a ledger entry or authorize a source.
    deliverables: list[Annotated[str,Field(min_length=1,max_length=160)]] | None = Field(default=None,max_length=8)
    support: str | None = Field(default=None,max_length=480)
    fielding: Literal['specified','alignment','experience'] | None = None
    batting_rule: Literal['dh','no_dh'] | None = None
    change_hitters: bool | None = None
    # Advisory comparison axes, not extra requirements, tool choices or findings.
    objectives: list[Annotated[str, Field(min_length=1,max_length=200)]] | None = Field(default=None,max_length=8)
    delegated: str | None = Field(default=None,max_length=480)
    assumptions: str | None = Field(default=None,max_length=480)

class Need(Strict):
    temporal: TemporalBasis | None = None
    quote: Part  # verbatim user-facing outcome, not an action description
    evidence: Literal['finding','measurement','document','original','both'] = 'finding'
    relation: Literal['difference','selection','citations'] | None = None  # derived outcome, not the independent evidence/operand list


Collection = Literal['metric','schema','history','player','domain','team','league','park','source','membership']


class KnowledgeQuery(Strict):
    query: Annotated[str,Field(min_length=1,max_length=320)]
    collection: Collection | None = None
    collection_quote: Annotated[str,Field(min_length=1,max_length=320)] | None = None  # verbatim explicit request-wide restriction; otherwise collection is a preference
    year: Annotated[int,Field(ge=1800,le=2100)] | None = None
    as_of: str | None = Field(default=None,pattern=r'^\d{4}-\d{2}-\d{2}$')
    entity: Annotated[int,Field(gt=0)] | None = None
    club: Annotated[str,Field(pattern=r'^[A-Z]{2,3}$')] | None = None  # tagged Wiki club, not an inferred roster

    @model_validator(mode='before')
    @classmethod
    def search_request(cls,value):
        # All material and scouting entry points use the same preference
        # semantics. Never select one of several queries, discard filters,
        # or relax an anchored source lock.
        if isinstance(value,list) and len(value)==1:value=value[0]
        if isinstance(value,str) and value.strip() and not value.lstrip().startswith(('{','[')):
            return {'query':value}
        if (isinstance(value,dict) and value.get('collection_quote') is None
                and isinstance(value.get('collection'),str) and value['collection'] not in get_args(Collection)):
            return {k:v for k,v in value.items() if k!='collection'}
        return value


class Acquisitions(Strict):
    research_first: bool = False  # the statistical objective depends on a discovered fact
    strategy: Literal['read','page_content','official_record','new_source','new_entity','change_scope','structured'] | None = None
    knowledge: KnowledgeQuery | None = None  # acquired local evidence, distinct from planning hints
    no_alternative: bool = False  # proposal only; runtime still checks ready work
    analysis: Part | Literal[True] | None = None
    research: Part | Literal[True] | None = None  # true delegates original request, not raw search terms
    publishers: list[Annotated[str,Field(max_length=200)]] = Field(default_factory=list,max_length=12)
    after_pick: bool = False  # bind the local investigation to the actual selected row
    rank: Ranking | None = None
    lookups: list[Job] = Field(default_factory=list,max_length=4)
    pick: Pick | None = None
    search: str | None = Field(default=None,max_length=160)
    source: Literal['web','wiki','crossref','nps'] | None = None
    read: int | None = Field(default=None,ge=0,lt=144)
    focus: str | None = Field(default=None,max_length=2400)  # optional local passage selection
    revisit: bool = False

    @field_validator('analysis','research',mode='before')
    @classmethod
    def internal_assignment(cls,value):
        # Overlong internal prose is unnecessary: use the authoritative request.
        # Do not truncate scope or relax the separate actual tool parameters.
        if value is False:return None  # explicit non-delegation is the same as omission
        return True if isinstance(value,str) and len(value)>2400 else value

    @field_validator('lookups',mode='before')
    @classmethod
    def typed_lookups(cls,items):
        if isinstance(items,list):return [v.model_dump() if isinstance(v,Lookup) else v for v in items]
        return items


class PlanningContext(Strict):
    """A focused, read-only request. No tool programs, URLs or cross-request IDs."""
    wiki: KnowledgeQuery | None = None
    method: str | None = Field(default=None,min_length=1,max_length=320)
    dataset: Literal['parquet','postgres'] | None = None
    years: list[Annotated[int,Field(ge=1876,le=2100)]] = Field(default_factory=list,max_length=12)
    fields: list[Annotated[str,Field(pattern=r'^(?:[a-z][a-z0-9_]{0,62}\.)?[a-z][a-z0-9_]{0,62}$')]] = Field(default_factory=list,max_length=12)
    artifacts: dict[Annotated[str,Field(pattern=r'^[kfhptr][0-9]{1,3}$')],Annotated[int,Field(ge=0,le=9999)]] = Field(default_factory=dict,max_length=4)
    assessments: list[Annotated[str,Field(pattern=r'^[faoptr][0-9]{1,3}$')]] = Field(default_factory=list,max_length=3)
    conversation: bool = False


class SupportingGoal(Strict):
    outcome: Annotated[str,Field(pattern=r'^o(?:[0-9]|1[0-5])$')]
    need: str = Field(min_length=1,max_length=180)


ResearchPath = list[Annotated[str,Field(max_length=128)] | Annotated[int,Field(ge=0,le=8191)]]


class Contribution(Strict):
    """Plain authored content only. Each revision addresses one prior version."""
    op: Literal['add','append','set','merge','remove','link','extend','qualify','correct','supersede','withdraw']='add'
    target: str | None = Field(default=None,pattern=r'^f[0-9]{1,3}$')
    base: int | None = Field(default=None,ge=1,le=256)
    topic: str = Field(default='',max_length=120)
    text: str = Field(default='',max_length=2400)
    content: Any = Field(default=None,description='Any inert JSON value. Only this tree is path-editable.')
    path: ResearchPath = Field(default_factory=list,max_length=16)
    links: list[Annotated[str,Field(pattern=r'^f[0-9]{1,3}$')]]=Field(default_factory=list,max_length=16)
    tasks: list[Annotated[str,Field(pattern=r'^j[0-9]{1,3}$')]]=Field(default_factory=list,max_length=16)
    requirements: list[Annotated[str,Field(pattern=r'^[og][0-9]{1,3}$')]]=Field(default_factory=list,max_length=24)
    evidence: list[Annotated[str,Field(pattern=r'^[trpw][0-9]{1,3}$')]]=Field(default_factory=list,max_length=48)
    details: dict[str,Any]=Field(default_factory=dict,max_length=32)
    basis: str = Field(default='',max_length=600)

    @field_validator('content','details',mode='before')
    @classmethod
    def inert(cls,value):
        from .research_content import validate
        return validate(value)

    @model_validator(mode='after')
    def description_only(self):
        # Legacy flat decorations cannot override metadata. New content is namespaced.
        if self.details.keys() & {'id','revision','author','verified','access','origin','source','evidence',
                                  'inputs','digest','provenance','processing','local_only','permission','png'}:
            raise ValueError('reserved metadata')
        return self


class ResearchReview(Strict):
    id: str = Field(pattern=r'^f[0-9]{1,3}$')
    revision: int = Field(ge=1,le=256)
    path: ResearchPath = Field(default_factory=list,max_length=16)
    status: Literal['supported','partial','qualified','tentative','unsupported','incorrect','unresolved','superseded']
    basis: str = Field(min_length=1,max_length=480)


def independent(items,model):
    """Malformed optional changes cannot poison a valid tool request or verdict."""
    valid=[]
    if isinstance(items,list):
        for item in items[:8]:
            try:valid.append(model.model_validate(item))
            except ValidationError:continue
    return valid


class Contributor(Strict):
    updates: list[Contribution] = Field(default_factory=list,max_length=8)

    @model_validator(mode='wrap')
    @classmethod
    def valid_updates(cls,value,handler):
        if not isinstance(value,dict) or 'updates' not in value:return handler(value)
        updates=value['updates']
        good=[];errors=[]
        if not isinstance(updates,list):
            errors.append(dict(error='updates must be a list'))
        else:
            for i,item in enumerate(updates[:8]):
                try:good.append(Contribution.model_validate(item))
                except ValidationError as exc:
                    issue=exc.errors(include_input=False,include_context=False)[0]
                    field=next(iter(issue['loc']),None)
                    errors.append(dict(index=i,error=issue['type'],field=field if field in Contribution.model_fields else 'update'))
            if len(updates)>8:errors.append(dict(error='batch limit 8'))
        result=handler({**value,'updates':good})
        object.__setattr__(result,'_update_errors',errors)
        return result


class Assignment(Acquisitions,Contributor):
    # Current assignment only; these are never user requirements or evidence.
    use_history: list[Annotated[str,Field(pattern=r'^h[0-9]{1,3}$')]]=Field(default_factory=list,max_length=12)
    independent_outcome: Annotated[str,Field(pattern=r'^o[0-9]{1,2}$')] | None = None
    supporting: list[SupportingGoal] = Field(default_factory=list,max_length=4)
    retire_goals: list[Annotated[str,Field(pattern=r'^g[0-9]{1,2}$')]] = Field(default_factory=list,max_length=8)
    approach: str | None = Field(default=None,max_length=320)
    deliverable: str | None = Field(default=None,max_length=600)

    @field_validator('analysis','research',mode='before')
    @classmethod
    def single_objective(cls,value):
        # Unwrap only the lossless form. Extra conditions (especially a
        # source, scope or executable tool request) must never disappear.
        if isinstance(value,list) and len(value)==1:value=value[0]
        if isinstance(value,dict) and len(value)==1:
            key,item=next(iter(value.items()))
            if key in ('objective','task','goal','assignment') and isinstance(item,str):
                return item
        return value

    @field_validator('publishers','lookups',mode='before')
    @classmethod
    def unused_list(cls,value):
        # Planner sometimes emits null for unused arrays. Never drop a
        # malformed restriction or coerce a string to a publisher list.
        return [] if value is None else value

    @field_validator('approach',mode='before')
    @classmethod
    def short_label(cls,value):
        # Internal plan label only. Never shorten a user's objective or an acquisition.
        return value[:319]+'…' if isinstance(value,str) and len(value)>320 else value


class Strategy(Assignment):
    retrieve: PlanningContext | None = None
    reinterpret: str | None = Field(default=None,min_length=1,max_length=240)


class Plan(Acquisitions):
    requirements: list[Need] = Field(default_factory=list,max_length=8)
    outcome_ids: list[Annotated[int,Field(ge=0,lt=12)]] = Field(default_factory=list,max_length=8)
    outcomes: list[Part] = Field(default_factory=list,max_length=8)


class CitedSubject(Strict):
    name: Annotated[str,Field(min_length=2,max_length=70)]
    passage: Annotated[int,Field(ge=0,lt=100)]


FindingLabel = Annotated[str,Field(min_length=1,max_length=600)]
OutcomeRef = Annotated[str,Field(pattern=r'^o(?:[0-9]|1[0-5])$')]


Inspection = dict[Annotated[str,Field(pattern=r'^[kfpt][0-9]{1,3}$')],Annotated[int,Field(ge=0,le=9999)]]


class AssessmentNote(Strict):
    outcome: OutcomeRef
    ref: Annotated[str,Field(pattern=r'^[rpt][0-9]{1,3}$')] | None = None
    status: Literal['supported','incomplete','incorrect','irrelevant','provisional']
    defect: Literal['measurement','interpretation','population','method','identity','permission','artifact'] | None = None
    columns: list[Annotated[str,Field(min_length=1,max_length=128)]] | None = Field(default=None,max_length=40)
    summary: Annotated[str,Field(min_length=1,max_length=300)]


class Reviewer(Strict):
    inspect: dict[Annotated[str,Field(pattern=r'^[kfhpt][0-9]{1,3}$')],Annotated[int,Field(ge=0,le=9999)]] = Field(default_factory=dict,max_length=2)
    @model_validator(mode='before')
    @classmethod
    def inspection_first(cls, value):
        # A page request need not pre-judge an unseen result. A final verdict
        # still requires an explicit findings object.
        if isinstance(value,dict) and value.get('inspect') and 'findings' not in value:
            return {'findings':{}, **value}
        return value

    reviews: list[ResearchReview] = Field(default_factory=list,max_length=8)

    @field_validator('reviews',mode='before')
    @classmethod
    def valid_reviews(cls,items):
        return independent(items,ResearchReview)


class Annotation(Strict):
    ref: Annotated[str,Field(pattern=r'^[rpt][0-9]{1,3}$')]
    topic: Annotated[str,Field(pattern=r'^[a-z][a-z_]{0,31}$')]
    description: str = Field(min_length=1,max_length=240)
    evidence: list[Annotated[str,Field(pattern=r'^[rpt][0-9]{1,3}$')]] = Field(default_factory=list,max_length=6)
    replace: bool = False

    @field_validator('topic','description')
    @classmethod
    def plain_text(cls,value,info):
        if info.field_name=='topic' and value in {'id','origin','version','digest','access','permission',
                'source','provenance','processing','revision','verified','local_only','author','inputs'}:
            raise ValueError('reserved runtime metadata')
        if not value.strip() or not value.isprintable() or re.search(r'[<>{}`]|://',value):
            raise ValueError('plain description only')
        return value


class TableReview(Reviewer):
    annotations: list[Annotation] = Field(default_factory=list,max_length=6)
    notes: list[AssessmentNote] = Field(default_factory=list,max_length=16)
    repair: str | None = Field(default=None,max_length=480)  # concrete missing computation, not a new user requirement
    temporal: dict[OutcomeRef,TemporalBasis] = Field(default_factory=dict,max_length=16)
    referent: CitedSubject | None = None
    disputed: list[int] = Field(default_factory=list,max_length=4)
    findings: dict[OutcomeRef,Annotated[list[Annotated[str,Field(pattern=r'^[pt]\d{1,3}$')]],Field(max_length=128)]] = Field(max_length=16)
    partial: list[OutcomeRef] = Field(default_factory=list,max_length=16)
    withdraw: list[OutcomeRef] = Field(default_factory=list,max_length=16)
    context_only: list[Annotated[int,Field(ge=0,lt=16)]] = Field(default_factory=list,max_length=16)


class Verdict(Strict):
    partial: list[OutcomeRef] = Field(default_factory=list,max_length=16)
    temporal: dict[Part,TemporalBasis] = Field(default_factory=dict,max_length=16)
    context_only: list[Annotated[int,Field(ge=0,lt=16)]] = Field(default_factory=list,max_length=16)  # proposed labels that are instructions/context, not due facts
    referent: CitedSubject | None = None  # only a unique passage-established subject of this request
    # One assessment per requested part. Empty pointers mean that part is missing.
    withdraw: list[OutcomeRef] = Field(default_factory=list,max_length=16)  # deliberately revise prior support, not an omitted finding
    findings: dict[FindingLabel,Annotated[list[Annotated[str,Field(pattern=r'^[rpt][0-9]{1,3}$')]],Field(max_length=128)]] = Field(max_length=16)
    source_coverage: dict[OutcomeRef,Annotated[list[OutcomeRef],Field(min_length=1,max_length=16)]] = Field(default_factory=dict,max_length=16)
    group_only: list[OutcomeRef] = Field(default_factory=list,max_length=16)  # breakdown, not an extreme
    relation_outcome: Annotated[int,Field(ge=0,lt=16)] | None = None  # oN requiring the reported difference/selection
    difference: list[int] | None = Field(default_factory=list, max_length=2)
    select: Literal['higher','lower'] | None = None
    verified_pick: bool = False
    independent_extras: list[int] = Field(default_factory=list,max_length=4)
    disputed: list[int] = Field(default_factory=list,max_length=4)

    @field_validator('difference',mode='wrap')
    @classmethod
    def independent_operands(cls,value,validate):
        # Invalid comparison pointers cannot license arithmetic or invalidate independent rows.
        if value is None:
            return []
        try:
            return validate(value)
        except ValidationError:
            return None


class ProductVerdict(Verdict,Reviewer):
    annotations: list[Annotation] = Field(default_factory=list,max_length=6)
    notes: list[AssessmentNote] = Field(default_factory=list,max_length=16)
    repair: str | None = Field(default=None,max_length=480)
