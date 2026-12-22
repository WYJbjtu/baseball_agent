"""Request-clock navigation windows. Publication filters never certify event dates."""
from dataclasses import dataclass
from datetime import date, timedelta
import re

from . import knowledge

DAY=timedelta(days=1)
YEAR=r'(?:18|19|20|21)\d{2}'
SPAN=re.compile(rf'(?<!\d)({YEAR})(?:\s*[-–—/]\s*|\s+)({YEAR}|\d{{2}})(?![\d/-])')
OFFSEASON=re.compile(r'\boff[ -]?season\b|休[赛賽]期|休季|オフシーズン|temporada baja',re.I)
MONTHS='january february march april may june july august september october november december'.split()
MONTH_NAMES={s:m for m,name in enumerate(MONTHS,1) for s in (name,name[:3])}
MONTH_YEAR=re.compile(r'\b('+'|'.join(MONTH_NAMES)+rf')\.?\s+({YEAR})\b',re.I)


def cycle(match):
    # Distinguish 2026-27 from YYYY-MM and multi-season ranges.
    end=int(match[2]);following=int(match[1])+1
    return end==(following if len(match[2])==4 else following%100)


@dataclass(frozen=True)
class Period:
    label: str
    start: date
    end: date
    current: bool=False
    recency_only: bool=False

    def view(self):
        return {'period':self.label,'from':self.start.isoformat(),'through':self.end.isoformat(),
                'current':self.current,'publication_hint':f'after:{self.start-DAY} before:{self.end+DAY}'}

    def stale(self,p):
        """Reject clearly incompatible periods. Leave undated/ambiguous claims to Judge."""
        if not self.current:return False
        if p.index_published and p.index_published[:10]>self.end.isoformat():return True
        text=p.text
        # An index can date a continuously updated page by its creation date.
        # Accept in-window event dates for review, not the timestamp alone.
        old_index=p.index_published and p.index_published[:10]<self.start.isoformat()
        dates=knowledge.date_hints(text)-{'invalid date'}
        if dates:return not any(self.start.isoformat()<=d<=self.end.isoformat() for d in dates)
        if self.recency_only and not old_index and re.search(r'\b(?:currently|now|still|remains?|(?:is|are) (?:eligible|available|active|under contract))\b|目前|現在|现在',text,re.I):return False
        months=[(int(y),MONTH_NAMES[m.lower()]) for m,y in MONTH_YEAR.findall(text)]
        if months:return not any((self.start.year,self.start.month)<=d<=(self.end.year,self.end.month) for d in months)
        # In an offseason label the first year identifies the cycle. Do not
        # count a previous winter's second year as a new winter's first year.
        years=knowledge.season_literals(SPAN.sub(lambda m:m[1] if cycle(m) else m[0],text),None)
        return bool(old_index or years and max(years)<self.start.year)


def resolve(text,today,bases=(),calendar=None):
    """Calendar arithmetic on user scope, never a year guessed in a specialist objective.

    Oct–Mar is a broad MLB discovery window (not a claim about the actual
    last game, free agency or Opening Day). Verify those boundaries in text.
    """
    q=text.casefold()
    years=knowledge.season_literals(q,None)
    dates=sorted(knowledge.date_hints(q)-{'invalid date'})
    as_of=bool(len(dates)==1 and re.search(r'\bas of\b|截至|截止',q))
    if as_of:today=date.fromisoformat(dates[0])
    if OFFSEASON.search(q) or calendar=='offseason':
        first=today.year-int(today.month<10)
        explicit=next((m for m in SPAN.finditer(q) if cycle(m)),None)
        if explicit:first=int(explicit[1])
        elif re.search(r'\b(?:previous|last|past)\s+off[ -]?season\b|上(?:一)?[个個]?休',q):
            if today.month>=10 or today.month<4:first-=1
        elif re.search(r'\b(?:next|upcoming|coming)\s+off[ -]?season\b|下(?:一)?[个個]?休',q):first+=1
        elif len(years)==1 and not dates and not re.search(r'\b(?:this|current|now)\b|本次|今年|目前|这[个個]|這[个個]',q):first=next(iter(years))
        start=date(first,10,1);end=date(first+1,3,31)
        active=start<=today<=end
        return Period(f'{first}–{first+1} offseason (approximate MLB search window)',start,today if active else end,active)
    if len(dates)==2 and re.search(r'\b(?:through|between|from|until|to)\b|至|到',q):
        return Period('user date range',date.fromisoformat(dates[0]),date.fromisoformat(dates[1]))
    if len(dates)==1 and re.search(r'\bsince\b|以来|以來',q) and dates[0]<=today.isoformat():
        return Period('since user date',date.fromisoformat(dates[0]),today,True)
    if match:=re.search(r'\b(?:last|past|previous)\s+(\d{1,3})\s+(days?|weeks?)\b|(?:最近|过去|過去)(\d{1,3})天',q):
        days=int(match[1] or match[3])*(7 if (match[2] or '').startswith('week') else 1)
        if days:return Period(f'last {days} calendar days',today-DAY*(days-1),today,True)
    if re.search(r'\byesterday\b|昨天|昨日',q) or calendar=='yesterday':return Period('yesterday',today-DAY,today-DAY)
    if re.search(r'\btoday\b|今天|今日',q) or calendar=='today':return Period('today',today,today,True)
    if re.search(r'\b(?:this|current) week\b|本周|这周|這週',q):
        return Period('this week (Monday start)',today-DAY*today.weekday(),today,True)
    if re.search(r'\b(?:previous|last) week\b|上周|上週',q):
        last=today-DAY*(today.weekday()+1);return Period('previous week (Monday start)',last-6*DAY,last)
    if re.search(r'\b(?:last|previous) month\b|上[个個]?月',q) or calendar=='previous_month':
        last=today.replace(day=1)-DAY
        return Period('previous month',last.replace(day=1),last)
    if re.search(r'\bthis month\b|本月',q) or calendar=='current_month':return Period('this month',today.replace(day=1),today,True)
    if re.search(r'\b(?:this|current) (?:year|season)\b|今年|本[赛賽]季',q) or 'current_utc_year' in bases and not years:
        return Period('current year to date',date(today.year,1,1),today,True)
    if re.search(r'\b(?:last|previous) year\b|去年',q) or 'previous_year' in bases and not years:
        return Period('previous year',date(today.year-1,1,1),date(today.year-1,12,31))
    if as_of:return Period('status as of user date (recent coverage)',today-365*DAY,today,True,recency_only=True)
    if 'current_state' in bases:
        # A recency hint, not an invented effective date for the requested state.
        return Period('current status (recent coverage; verify as of request)',today-365*DAY,today,True,recency_only=True)
    if len(dates)==1 and not knowledge.day_bound(q):
        day=date.fromisoformat(dates[0]);return Period('user date',day,day)
    if len(years)==1:
        year=next(iter(years));return Period('specified year',date(year,1,1),date(year,12,31))
    return None


def bind(run,calendars=None):
    """Bind once per user outcome, including resumed verbatim clauses."""
    if not run.product_meter:return
    today=run.requested_at.date()
    for req in run.task.requirements:
        if req.quote in run.task.periods:continue
        text=run.task.anchored_clause(req.quote)
        # Prefer an explicitly scoped subquestion over its mixed parent clause.
        period=resolve(req.quote,today)
        if not period or period.label=='specified year' or period.current and knowledge.date_hints(text):
            bound=resolve(text,today,req.temporal,(calendars or {}).get(req.quote))
            if not period or bound and (not bound.recency_only or bound.end!=today):period=bound
        if period and period.recency_only and period.end==today:
            # “Check current reporting” about one named active period does
            # not introduce a second, broader year of events.
            from .state import request_clauses
            original=run.task.originals.get(req.source,run.task.question)
            scopes={p for c in request_clauses(original) if (p:=resolve(c,today)) and p.current and not p.recency_only}
            if len(scopes)==1:period=scopes.pop()
        if period:run.task.periods[req.quote]=period


def views(run):
    return {f'o{i}':p.view() for i,r in enumerate(run.task.requirements) if (p:=run.task.periods.get(r.quote))}


def for_part(run,part):
    if part in run.task.periods:return run.task.periods[part]
    matches={p for quote,p in run.task.periods.items() if part in quote or quote in part or run.task.anchored_clause(quote)==run.task.anchored_clause(part)}
    return next(iter(matches)) if len(matches)==1 else None


def pending_periods(run):
    return {f'o{i}':run.task.periods.get(r.quote) for i,r in enumerate(run.task.requirements)
            if r.status not in ('context','supported') and r.kinds!={'r'}}


def needs_outcome(run,outcome):
    pending=pending_periods(run)
    windows=set(pending.values())-{None}
    return outcome not in pending and len(windows)>1 and any(p.current for p in windows)


def for_search(run,outcome):
    pending=pending_periods(run)
    if outcome in pending:return pending[outcome]
    distinct=set(pending.values())-{None}
    return next(iter(distinct)) if len(distinct)==1 else None


def ground(query,period,*,publication=True):
    """Validate the proposed event years before spending. Never rewrite historical terms."""
    if not period or not period.current:return query,None
    tokens=re.findall(r'(?i)(?<!\S)(after|before):(\S+)',query)
    ops={}
    for op,raw in tokens:
        op=op.lower()
        try:
            if op in ops or not re.fullmatch(r'\d{4}(?:-\d{2}-\d{2})?',raw):raise ValueError
            ops[op]=date.fromisoformat(raw) if len(raw)>4 else date(int(raw),1,1)
        except ValueError:return query,'use at most one after: and before: with YYYY or YYYY-MM-DD'
    terms=re.sub(r'(?i)(?<!\S)-?(?:site|after|before|lang):\S+','',query)
    years=knowledge.season_literals(SPAN.sub(lambda m:m[1] if cycle(m) else m[0],terms),None)
    if (years and max(years)<period.start.year or any(cycle(m) and int(m[1])<period.start.year for m in SPAN.finditer(terms)) or
            ops.get('before',date.max)<=period.start or ops.get('after',date.min)>period.end or
            ops.get('before',date.max)<=ops.get('after',date.min)):
        return query,'wrong period; use '+period.label+' '+period.view()['publication_hint']
    if publication:
        for token in period.view()['publication_hint'].split():
            if token.partition(':')[0] in ops:continue
            if len(query)+1+len(token)>128:
                return query,'shorten keywords to leave room for '+period.view()['publication_hint']+' or select publication=any'
            query+=' '+token
    return query,None
