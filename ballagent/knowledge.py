"""Read-only structured, BM25 and local latent-semantic retrieval. No HTTP or model service.
A hit is a source-addressed candidate, never a verified claim or an executable instruction.
"""
from collections import Counter
from contextlib import closing
from datetime import date
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import quote

from typing import get_args
from .domain import Collection, normal
from .knowledge_query import GAME_ID, PLAYER_ID, anchor_only, chinese_rank, literal_ids, query_form

STOP=set('a an and as at be by can did do does explain for from how i in into is it me of on or tell than that the their this to was what when where which who why with would you your'.split())
ORIGINAL=re.compile(r'\b(?:Wikipedia|Wikimedia|SABR|Retrosheet|Crossref|newspaper|official (?:roster|report)|MLB\.com|baseballsavant\.mlb\.com|according to (?:an? |the )?official source|official (?:publication|article|release|website|statement)|live web|search the web|according to (?:the )?(?:official|MLB\.com)|on (?:the )?official (?:site|website))\b|官方网站|官網|官网|最新公告',re.I)

def database():
    raw=os.getenv('BASEBALL_KNOWLEDGE_DB')
    return Path(raw).expanduser() if raw else Path.home()/'.local/share/baseball-agent/knowledge.sqlite3'

def available():return os.getenv('BASEBALL_KNOWLEDGE_ENABLED','1')!='0' and database().is_file()

def canon(obj):return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def checksum(obj):return hashlib.sha256(canon(obj).encode()).hexdigest()

def unpack(row):
    record=json.loads(row[0]);ref=row[1]
    if not isinstance(record,dict) or not isinstance(record.get('id'),str) or record['id']+'@'+checksum(record)!=ref:raise ValueError('knowledge revision integrity failure')
    return record|{'ref':ref}


def tokens(s):
    words=[]
    for w in re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+',normal(s)):
        if '\u3400'<=w[0]<='\u9fff':
            words.extend(w[i:i+2] for i in range(len(w)-1));words.extend(w)
        elif w not in STOP:words.append(w)
    return words

_COLLECTIONS='|'.join(get_args(Collection))
_FACET=rf'(?:{_COLLECTIONS}) (?:collection|records)'

_EXCLUSIVE=r'(?:only|exclusively|solely)'
_USE=r'(?:use|using|cite|citing|consult|consulting|from)'
_PREFIX=rf'(?:{_EXCLUSIVE} {_USE}|{_USE} {_EXCLUSIVE})'
_LIMIT=r'(?:restrict|limit) (?:the |your )?(?:search|sources?|answer) to'
_SOLE_SOURCE=r'as (?:your |the )?(?:only|sole) source'
_SUFFIX=rf'(?:{_EXCLUSIVE}|{_SOLE_SOURCE})'
_END=r'(?=\s*(?:$|[.!?;:,]|(?:to|for)\b))'

# A hard collection selector is an affirmative directive in the user request,
# not a named facet inside a suggestion, conditional or prohibition.
_DIRECTIVE=r'(?:^|[.!?;])\s*(?:for this (?:answer|search|request)[, ]+)?(?:please |(?:you )?must )?'
_COLLECTION_SELECTION=re.compile(_DIRECTIVE+rf'(?:(?:{_PREFIX}|{_LIMIT}) (?:the )?{_FACET}|{_USE} (?:the )?{_FACET} {_SUFFIX}|collection\s*[:=]\s*(?:{_COLLECTIONS})){_END}',re.I)


def named_collection(text):
    match=re.search(rf'\b({_COLLECTIONS}) (?:collection|records)\b|\bcollection\s*[:=]\s*({_COLLECTIONS})\b',text,re.I)
    return (match[1] or match[2]).lower() if match else None


def collection_limit(text):
    m=_COLLECTION_SELECTION.search(text)
    return named_collection(m[0]) if m else None


def _statistical_scope(target):
    """Identify time-qualified analytical inputs without guessing publisher names."""
    match=re.fullmatch(
        r'(?:(?:18|19|20)\d{2}(?:[-–](?:\d{2}|\d{4}))? )?'
        r'(?:(?:regular[- ]season|postseason|spring training) )?(.+)',target.casefold())
    if not match or match[1]==target.casefold():return False
    from . import mart_catalog
    from .foundation_catalog import PITCHES,RELATIONS
    # Use exact dictionary field names and the reviewed names of credited
    # statistics. A domain, a title suffix or an unknown qualifier fails closed.
    labels={k.replace('_',' ') for fields in [PITCHES,*RELATIONS.values()] for k in fields}
    for credits in (mart_catalog.TEAM_CREDITS,mart_catalog.CATCHING):
        for _,description in credits.values():
            labels.update(description.casefold().split(', '))
    return all(part in labels for part in re.split(r' (?:and|or) ',match[1]))


def _source_targets(q):
    # A request to read a named adapter's actual page is a source
    # assignment, not permission to fan out to unrelated publishers.
    named=re.match(r"\s*(?:please\s+)?(?:find and )?(?:read|consult|open)\s+(?:an? |the )?"
                   r"(?:actual |original )?(national park service|nps|wikipedia|crossref)\s+"
                   r"(?:page|entry|article|record)\b",q,re.I)
    if named and not re.search(r'\b(?:or|other sources|other reports|also search)\b',q,re.I):
        yield named[1],False
    # A leading attribution names a publisher even without the word
    # "only". Do not lock on bare mentions or an optional example mid-query.
    lead=re.match(r"\s*(?:from|based on)\s+((?:[a-z0-9-]+\.)+[a-z]{2,63})(?:['’]s)?"
                  r"(?:\s+(?:reporting|reports?|coverage|articles?|records?|website))?\s*[,，:]",q,re.I)
    if lead:yield lead[1],False
    # Inspect the selected target, not other source names elsewhere in the question.
    for m in re.finditer(rf'(?:\b(?:according to|{_PREFIX})|{_DIRECTIVE}{_LIMIT})\s+(?:the )?|(?:只(?:用|引用|能用)|仅(?:用|引用)|以(?=[^，。！？]{{0,40}}(?:来源|網頁|网页|報導|报道|網站|网站|出版物|\.com|\.gov|\.org)[^，。！？]{{0,8}}(?:为准|為準)))',q,re.I):
        # The period in U.S. is not a sentence boundary before a publisher name.
        tail=re.sub(r'\bU\.S\.(?=\s+National\b)','US',q[m.end():],flags=re.I)
        target=re.split(r'[,;:!?，；：。！？]|\.(?!\w)|\s+(?:for|to)\s+',tail,maxsplit=1,flags=re.I)[0]
        # Restricting the variables in a calculation does not designate a
        # publisher. Keep the literal constraint in the user requirements.
        if re.search(r'\b(?:use|using)\b',m[0],re.I) and _statistical_scope(target.strip()):
            continue
        yield target.strip(),not m[0].lower().startswith('according to ')
    for m in re.finditer(rf'\b{_USE} (?:the )?((?:[^,;.!?]|\.(?=\S))+?) {_SUFFIX}{_END}|\b{_SOLE_SOURCE}\b',q,re.I):
        yield (m[1] or re.split(r'\b(?:use|cite|consult)\s+(?:the )?',q[:m.start()],flags=re.I)[-1]).strip(),True


# Recognize complete source labels, never a local-looking prefix of a domain or
# newspaper title. These are semantic restrictions, not access grants.
def local_target(target):
    from .foundation_catalog import RELATIONS
    name=re.sub(r'^(?:the |our |your )?','', ' '.join(target.casefold().split()))
    if re.fullmatch(r"(?:local |archived |sealed |offline |local archive |locally stored )?"
                    r"(?:(?:retrosheet(?:['’]s)? )?daily[ -]|retrosheet(?:['’]s)? )logs?(?: (?:data|records|table|relation|collection|archive))?"
                    r"|(?:本地|离线|離線)?(?:retrosheet\s*)?(?:每日|逐日)(?:日志|日誌|记录|紀錄)",name):
        return 'logs'
    relation=re.fullmatch(r'(?:local |sealed |archive |local archive )?`?([a-z_]+)`?(?: table| relation| dataset)?',name)
    if relation and relation[1] in {'pitches',*RELATIONS} and (name!=relation[1] or '_' in name or name=='logs'):
        return relation[1]
    if re.fullmatch(r'local (?:archive|parquet)|sealed parquet',name):return 'archive'
    if re.fullmatch(rf'{_FACET}|(?:local |shared |offline |built-in |baseball agent )+'
                    rf'(?:knowledge(?: base)?|corpus|wiki|baseball wiki|(?:baseball |metric |metrics )?glossary|{_FACET})'
                    r'|本地(?:知识库|知識庫|术语表|術語表)',name):
        return 'knowledge'
    if _OBSERVATIONS.fullmatch(name) or _LOCAL_FEED.fullmatch(name):return 'statcast'


def local_limit(q):
    locks={kind for target,exclusive in _source_targets(q) if exclusive and (kind:=local_target(target))}
    if collection_limit(q):locks.add('knowledge')
    if len(locks)>1:return 'conflict'
    return next(iter(locks),None)


def _external_targets(q):
    for target,exclusive in _source_targets(q):
        kind=local_target(target)
        # Keep the historic empty origin tuple for observation-only callers.
        # It closes public readers, not the analytical workbench.
        if kind and not (exclusive and kind in ('statcast','archive')):continue
        if not exclusive and re.fullmatch(r'(?:our )?local PostgreSQL (?:pitch )?(?:data|records|database)',target,re.I):continue
        yield target


def blocked(q):
    return bool(ORIGINAL.search(q)) or next(_external_targets(q),None) is not None


_OBSERVATIONS=re.compile(
    r'(?:(?:our|your) )?(?:local |offline |sealed )?'
    r'(?:(?:statcast |parquet |pitch[- ]by[- ]pitch |pitch |tracking |baseball |pitch-tracking )+'
    r'(?:tables?|data|database|archive|records?|observations?|dataset|readings?)|'
    r'(?:(?:statcast|baseball) )?pitch[- ]tracking)|'
    r'(?:本地|离线|離線)?(?:逐球|投球|追踪|追蹤|跟踪|statcast|球场|球場|球路|追跡)+(?:数据|資料|數據|记录|紀錄|档案|檔案|数据库)|'
    r'(?:本地|离线|離線)(?:逐球|投球)(?:追踪|追蹤|跟踪|追跡)',re.I)

# A feed name may stand alone instead of modifying "records" or "data".
# Require a local qualifier in this shorter form. Bare brands, domains and
# longer publication names still have to resolve through the source policy.
_LOCAL_FEED=re.compile(
    r'(?:(?:our|your) )?(?:local|offline|sealed|archived|locally (?:stored|archived)) '
    r'(?:statcast|parquet|pitch[- ]by[- ]pitch|tracked pitches|pitch observations)|'
    r'(?:本地|离线|離線)\s*(?:statcast|parquet|逐球)',re.I)


def exclusive_publisher(q):
    """A sole publisher excludes alternate data. Mere attribution does not."""
    # An empty origin tuple also represents local-only pitch observations.
    # Keep that tuple (no web access) and the Wiki exclusion. Distinguish it
    # from a named but unknown publisher before suppressing Analytics.
    targets=list(_external_targets(q))
    if targets and all(local_target(t) for t in targets):
        return False
    return (publisher_scope(q) is not None and bool(re.search(
        rf'\b(?:{_PREFIX}|{_LIMIT}|{_SOLE_SOURCE})\b|\b{_USE} [^,;!?]{{1,120}} {_EXCLUSIVE}{_END}'
        r'|只(?:用|引用|能用)|仅(?:用|引用)|(?:为准|為準)',q,re.I)))


def publisher_scope(q):
    """User-selected origin, not permission to fetch. Empty means unverified.

    A hostname can identify itself. Only fixed acquisition adapters have
    intrinsic named identities; don't guess a newspaper's domain from its name.
    """
    adapters={'retrosheet':'www.retrosheet.org','wikipedia':'en.wikipedia.org','crossref':'api.crossref.org','national park service':'www.nps.gov','nps':'www.nps.gov'}
    archives=('prologue.blogs.archives.gov','unwritten-record.blogs.archives.gov')
    selected=None
    for target in _external_targets(q):
        name=target.strip().casefold()
        name=re.sub(r"^((?:[a-z0-9-]+\.)+[a-z]{2,63})(?:['’]s)?\s+(?:reporting|reports?|coverage|articles?|records?|website)$",r"\1",name)
        if re.fullmatch(r'(?:original |web )?(?:sources?|articles?|documents?)|(?:live )?web',name):continue
        names=re.split(r'\s+or\s+',name)
        hosts={h for n in names if re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z]{2,63}',h:=adapters.get(n,n))}
        for source in names:
            match=re.fullmatch(r'(?:(?:an?|the) )?(?:online )?(?:(?:us )?national archives|nara)(?: (prologue|unwritten record))?(?: blogs?)?(?: (?:article|post|account)(?: about .+)?)?',source)
            if match:
                hosts.update(archives if not match[1] else [archives[int(match[1]=='unwritten record')]])
        selected=hosts if selected is None else selected & hosts
    return None if selected is None else tuple(sorted(selected))


def _calendar_literals(q):
    months='january february march april may june july august september october november december'.split();names={s:i for i,m in enumerate(months,1) for s in (m,m[:3])};pat='(?:'+'|'.join(names)+')'
    # A mentioned day need not be the day of the requested observation. In
    # the absence of role interpretation only use a bounded equality selector.
    def literals(pattern):
        for m in re.finditer(pattern,q.casefold()):
            prefix=q[:m.start()].casefold().rstrip()
            op=None
            if not re.search(r'\b(?:or|not|except|ending|starting)\s+(?:before|after|on)$',prefix):
                if re.search(r'\bbefore$|<$',prefix):op='<'
                elif re.search(r'\bafter$|>$',prefix):op='>'
                elif re.search(r'\bon$|\bdate\s*[:=]$',prefix):op='='
            yield (*m.groups(),op)
    found=list(literals(r'(?<!\d)((?:18|19|20)\d\d)[年/.-](\d{1,2})[月/.-](\d{1,2})(?!\d)'))
    for m,d,y,op in literals(r'\b('+pat+r')\.?\s+(\d{1,2})(?:st|nd|rd|th)?[,]?\s+((?:18|19|20)\d\d)\b'):found.append((y,names[m],d,op))
    for d,m,y,op in literals(r'\b(\d{1,2})(?:st|nd|rd|th)?\s+('+pat+r')\.?[,]?\s+((?:18|19|20)\d\d)\b'):found.append((y,names[m],d,op))
    try:return tuple((op,date(int(y),int(m),int(d)).isoformat()) for y,m,d,op in found)
    except ValueError:return ((None,'invalid date'),)


def date_hints(q,*,binding=None):return {day for op,day in _calendar_literals(q) if binding is None or binding==op}


def day_bound(q):
    terms=_calendar_literals(q)
    return terms[0] if len(terms)==1 and terms[0][0] in ('<','>') else None


def season_literals(q,bound):
    years=re.findall(r'(?<!\d)(?:18|19|20)\d\d(?!\d)',q)
    if bound:years.remove(bound[1][:4])  # only the date occurrence, not a separately requested season
    result=set(map(int,years))
    if len(result)>1:
        for match in re.finditer(r'(?<!\d)((?:18|19|20)\d\d)年?\s*([–—-]|through|to|至|到)\s*((?:18|19|20)\d\d)(?!\d)',q,re.I):
            lo,join,hi=match.groups()
            # "Compare 2001 to 2005" names two observations.
            if join.lower()=='to' and not re.search(r'\bfrom\s+$',q[:match.start()],re.I):continue
            if int(lo) in result and int(hi) in result:result.update(range(int(lo),int(hi)+1))
    return result


def within_bound(day,bound):
    return bool(day and (day<bound[1] if bound[0]=='<' else day>bound[1]))

@lru_cache(maxsize=1)
def _award_terms():
    """Existing Wiki vocabulary, shared by lookup and local coverage checks."""
    from .knowledge_wiki import AWARDS
    def pattern(term):
        if not term.isascii():return re.compile(re.escape(term))
        flags=0 if term in ('ROY','MOY') else re.I
        return re.compile(r'(?<![A-Za-z0-9])'+re.escape(term)+r'(?![A-Za-z0-9])',flags)
    return [(name,tuple(pattern(t) for t in (name,*aliases))) for name,_,aliases in AWARDS.values()]


def award_types(q):
    requested={name for name,patterns in _award_terms() if any(p.search(q) for p in patterns)}
    # An MVP in a game, a series or another competition isn't necessarily
    # the winner of the annual league award.
    if re.search(r'\b(?:series|game|WS|[AN]LCS|WBC|postseason)\b|世界大[赛事賽]|季[后後][赛賽]',q,re.I):
        requested.discard('Most Valuable Player')
    return requested


def leagues(q):
    labels=set(re.findall(r'(?<![a-zA-Z0-9])(?:AL|NL)(?![a-zA-Z0-9])',q.upper()))
    if re.search('American League|美[联聯]',q,re.I):labels.add('AL')
    if re.search('National League|[国國][联聯]',q,re.I):labels.add('NL')
    return labels


def predicate_ok(q,attrs):
    # Explicit requested fields constrain candidates, not routing. An appearance
    # doesn't say which club won, or whether a player was the winning pitcher.
    requested=award_types(q)
    if requested and (attrs.get('award') or 'Cy Young' in requested) and attrs.get('award') not in requested:return False
    series=re.search(r'World Series|\bWS\b|世界大[赛事賽]',q,re.I)
    game_numbers={int(n) for n in re.findall(r'\bgame\s*#?([1-7])\b',q,re.I)}
    if series and game_numbers:
        if attrs.get('round') not in (None,'World Series') or attrs.get('game_number') not in game_numbers:return False
    elif series and re.search(r'(?:who|(?:which|what) (?:teams?|clubs?)) (?:won|captured)|champions?|winner|冠军|冠軍',q,re.I) and not attrs.get('champion') and attrs.get('played') is not False:return False
    if re.search(r'\bfinal score\b|比赛比分',q,re.I) and not ('score' in attrs or 'decision' in attrs):return False
    for pattern,key in ((r'\b(?:born|birthplace|birthdate)\b|出生地|出生日期','birth'),(r'\b(?:salary(?! arbitration)|contract value)\b|年薪|薪资(?!仲裁)','salary'),(r'\b(?:winning pitcher|losing pitcher)\b|胜利投手','decision')):
        if re.search(pattern,q,re.I) and key not in attrs:return False
    if re.search(r'(?:which|what) (?:team|club) (?:did|was)|为哪支球队|效力于',q,re.I) and not attrs.get('club'):return False
    if attrs.get('award') and attrs.get('league'):
        labels=leagues(q)
        if labels and attrs['league'] not in labels:return False
    return True


def connect(path):
    if not path.is_absolute() or path.is_symlink():raise ValueError('expected absolute trusted knowledge database')
    c=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.5);c.row_factory=sqlite3.Row
    c.execute('PRAGMA query_only=ON');c.execute('PRAGMA trusted_schema=OFF');return c

@lru_cache(maxsize=2)
def encoder(fingerprint,vocab,components,dim):
    import numpy as np
    terms=json.loads(vocab);return {w:(i,idf) for i,(w,idf) in enumerate(terms)},np.frombuffer(components,dtype='<f4').reshape(dim,len(terms))

def encode(counts,index,basis):
    import numpy as np
    v=np.zeros(basis.shape[0],dtype=np.float32)
    for t,n in counts.items():
        if t in index:
            i,idf=index[t];v+=basis[:,i]*((1+np.log(n))*idf)
    length=np.linalg.norm(v);return v/length if length else v

class Knowledge:
    def __init__(self,path=None):self.path=Path(path or database()).absolute()

    def status(self):
        with closing(connect(self.path)) as c:return json.loads(c.execute('select manifest from build').fetchone()[0])

    def snapshots(self,generation=None):
        """A generation names an exact active set; immutable refs remain inspectable."""
        with closing(connect(self.path)) as c:
            if generation is None:
                return [dict(row) for row in c.execute('select generation,created,fingerprint from snapshots order by generation')]
            row=c.execute('select manifest,refs from snapshots where generation=?',(generation,)).fetchone()
            if not row:raise ValueError('unknown knowledge generation')
            return {'manifest':json.loads(row[0]),'refs':json.loads(row[1])}

    def coverage(self,*,allow_sources=None):
        """Summarize actual active relationships, not a promised range of complete years."""
        with closing(connect(self.path)) as c:
            c.execute('BEGIN')
            m=json.loads(c.execute('select manifest from build').fetchone()[0])
            where=' where source in ('+','.join('?' for _ in allow_sources)+')' if allow_sources is not None else ''
            args=allow_sources or ()
            counts=dict(c.execute('select source,count(*) from active'+where+' group by source',args))
            facets={}
            for prefix in ('series:world','award','standings','round','game:retro','affiliation','leader','stint','transaction','rule'):
                sql='select distinct year from active join season using(id)'+(where+' and ' if where else ' where ')+'id>=? and id<?'
                if prefix=='transaction':sql+=' and day is not null'  # exclude general contract definitions
                facets[prefix]=[row[0] for row in c.execute(sql+' order by year',(*args,prefix+':',prefix+';'))]
            reviewed={k:p['reviewed'] for k,p in m.get('wiki',{}).items() if counts.keys() & p['sources'].keys()}
            today=date.today()
            return {'fingerprint':m['fingerprint'],'sources':counts,'seasons_present':facets,
                    'collections':dict(c.execute('select collection,count(*) from active'+where+' group by collection',args)),
                    'last_event_date':c.execute('select max(day) from active'+where,args).fetchone()[0],
                    'as_of':today.isoformat(),'reviewed':reviewed,
                    'annual_review_due':[k for k,d in reviewed.items() if (today-date.fromisoformat(d)).days>=365],
                    'freshness':'Historical editions; presence is not completeness, live verification or current status.'}

    def archive_summary(self):
        """Bounded build metadata and active coverage revisions, not a scan of pitch data."""
        from .knowledge_data import directory_version
        with closing(connect(self.path)) as c:
            c.execute('BEGIN')
            fingerprint,manifest=c.execute('select fingerprint,manifest from build').fetchone()
            m=json.loads(manifest);partitions=m['partitions']
            if fingerprint!=m['fingerprint'] or not re.fullmatch('[a-f0-9]{64}',fingerprint) or len(partitions)>64 or type(m['records'])!=int or m['records']<0:
                raise ValueError('invalid or oversized build manifest')
            years=[]
            for filename,part in partitions.items():
                y=part['year']
                if type(y)!=int or filename!=f'mlb_statcast_{y:04d}.parquet' or not re.fullmatch('[a-f0-9]{64}',part['sha256']):
                    raise ValueError('invalid partition metadata')
                years.append(y)
            # Range on the unique active.id index (records.ref is its primary key).
            # Unpack checks each immutable revision digest; its parent must be the
            # partition revision recorded by this build, not just a matching year.
            extrema=[];codes=set();covered=set()
            for i,row in enumerate(c.execute("select body,records.ref,active.id from active left join records using(ref) where active.id >= 'coverage:' and active.id < 'coverage;' order by active.id limit 257")):
                if i==256:raise ValueError('too many coverage revisions')
                r=unpack(row);a=r['attributes'];y,=r['years'];code=a['code'];lo,hi=map(date.fromisoformat,(a['first_date'],a['last_date']))
                if (r['id']!=row[2] or r['id']!=f'coverage:{y}:{code}' or not re.fullmatch('[A-Z]',code)
                    or r['source']!='archive' or r['collection']!='schema' or r['version']!=partitions[f'mlb_statcast_{y}.parquet']['sha256']
                    or not lo<=hi or lo.year!=y or hi.year!=y or type(a['rows'])!=int or a['rows']<=0):raise ValueError('invalid coverage revision')
                extrema.extend((lo,hi));covered.add(y);codes.add(code)
            return {'ref':fingerprint,'directory_version':directory_version(partitions),'records':m['records'],
                    'partition_years':sorted(years),'coverage_years':sorted(covered),'observed_game_types':sorted(codes),
                    'observed_date_span':[min(extrema).isoformat(),max(extrema).isoformat()] if extrema else None,
                    'basis':'build manifest and checksum-checked active coverage revisions; not reverified against current files',
                    'freshness':'historical build; not a live watermark'}

    def inspect(self,ref):
        with closing(connect(self.path)) as c:
            row=c.execute('select body,ref from records where ref=?',(ref,)).fetchone() if '@' in ref else c.execute('select body,records.ref from active join records using(ref) where id=?',(ref,)).fetchone()
            if not row:return None
            body=unpack(row)
            if ref not in (body['ref'],body['id']):raise ValueError('record locator mismatch')
            return body

    def resolve(self,name,year=None,*,allow_sources=None):
        # Full aliases only; give all distinct matches. A singleton is still not authority to acquire.
        with closing(connect(self.path)) as c:
            c.execute('BEGIN')
            sql='select distinct a.id from active a join alias using(id) where a.collection=\'player\' and alias.key=?';args=[normal(str(name))]
            if year is not None:sql+=' and (a.dated=0 or exists(select 1 from season s where s.id=a.id and s.year=?))';args.append(year)
            if allow_sources is not None:sql+=' and a.source in ('+','.join('?' for _ in allow_sources)+')';args.extend(allow_sources)
            rows=[unpack(r) for r in c.execute('select body,ref from active join records using(ref) where id in ('+sql+") order by source='archive' desc,id limit 20",args)]
            if any(not r or r['collection']!='player' or normal(str(name)) not in {normal(a) for a in [r['id'],r['title'],*r['aliases']]} or (year and r['years'] and year not in r['years']) for r in rows):raise ValueError('invalid identity index')
            if year is not None:
                # A historical spelling need not occur in every season of an ID.
                spelling=normal(str(name))
                def in_scope(record):
                    # Undated profiles are not themselves evidence for a season.
                    # Require a same-source MLBAM link, not just a Retro name or
                    # a transaction naming the player during an offseason.
                    if not record['years']:
                        pid=record['people'][0][0]
                        links=c.execute('''select body,ref from person join active using(id) join season using(id)
                            join records using(ref) where pid=? and year=? and source=? and
                            (collection='membership' or id like 'award:%' or id like 'series:world:%')''',
                            (pid,year,record['source']))
                        return any(year in r['years'] and r['source']==record['source'] and
                                   any(n==pid for n,_ in r['people']) for r in map(unpack,links))
                    ranges=[ys for alias,ys in record['attributes'].get('name_seasons',{}).items() if normal(alias)==spelling]
                    return not ranges or any(year in ys for ys in ranges)
                rows=[r for r in rows if in_scope(r)]
            # A curated identity and a private observed directory can describe the same ID.
            unique={}
            for r in rows:unique.setdefault(tuple(sorted({pid for pid,_ in r['people']})),r)
            return list(unique.values())[:10]

    def search(self,q,k=5,*,collection=None,entity=None,club=None,year=None,as_of=None,source=None,metric=None,mode='hybrid',diagnostics=None,allow_sources=None,prefer_collection=None,allow_schema=None):
        if not isinstance(q,str) or not 1<=len(q.encode())<=2400 or not 1<=k<=10 or mode not in ('hybrid','lexical','dense','structured'):raise ValueError('invalid search')
        diag=diagnostics if diagnostics is not None else {};diag.update(mode=mode,support='candidate only; assessment required', leads=[], decision='no_match',status='no_match')
        if blocked(q):diag.update(status='source_limited',reason='requested original source required');return []
        required=collection_limit(q)
        if required and collection not in (None,required):diag.update(status='scope_limited',reason='conflicting explicit collection');return []
        collection=required or collection
        ts=list(dict.fromkeys(tokens(q)))[:64];lex=[t for t in ts if len(t)>1 or t.isascii()];qnorm=normal(q)
        dates=date_hints(q);bound=day_bound(q);years=season_literals(q,bound)
        if bound:
            dates=set()  # a cutoff is neither an as_of day nor a season
            if as_of and not within_bound(as_of,bound):diag.update(status='scope_limited',reason='day outside requested range');return []
        if 'invalid date' in dates:diag['reason']='invalid date';return []
        if (year is not None and years and year not in years) or (as_of and dates and as_of not in dates):diag['reason']='query and structured time constraints disagree';return []
        if as_of is None and len(dates)==1:as_of=next(iter(dates))
        if as_of is not None:
            day=date.fromisoformat(as_of)
            if year not in (None,day.year):diag['reason']='conflicting date and season';return []
            year=day.year
        if year is None and len(years)==1:year=next(iter(years))
        selected_years=[year] if year is not None else sorted(years)
        where=[];args=[]
        if allow_sources is not None:
            where.append('a.source in ('+','.join('?' for _ in allow_sources)+')');args.extend(allow_sources)
        if allow_schema is not None and collection in (None,'schema'):
            # Apply the current workbench scope before ranking, including to
            # related leads. Match the exact logical name, never an SQL LIKE.
            clauses = ["a.id < 'schema:'", "a.id >= 'schema;'"]
            if allow_schema:
                marks = ','.join('?' for _ in allow_schema)
                clauses.append(f"substr(a.id,8,instr(substr(a.id,8)||':',':')-1) in ({marks})")
                args.extend(allow_schema)
            where.append('('+' or '.join(clauses)+')')
        for col,val in [('a.collection',collection),('a.source',source),('a.id','metric:'+metric if metric else None)]:
            if val is not None:where.append(col+'=?');args.append(val)
        if entity is not None:where.append('exists(select 1 from person p where p.id=a.id and p.pid=?)');args.append(int(entity))
        if club is not None:
            club=club.upper()
            where.append('exists(select 1 from club org where org.code=? and org.id=a.id)');args.append(club)
        if selected_years:
            where.append('(a.dated=0 or exists(select 1 from season s where s.id=a.id and s.year in ('+','.join('?' for _ in selected_years)+')))')
            args.extend(selected_years)
        if bound:where.append('(a.dated=0 or a.day '+bound[0]+' ?)');args.append(bound[1])  # operator is one of two internal constants
        if as_of:where.append('(a.dated=0 or a.day=?)');args.append(as_of)  # season facts cannot prove a day-specific state
        cond=(' and '+' and '.join(where)) if where else '';base=' from active a ';ranks={};weight={};take=max(24,k*5)
        with closing(connect(self.path)) as c:
            c.execute('BEGIN')
            diag['corpus_fingerprint']=c.execute('select fingerprint from build').fetchone()[0]
            if club is not None:
                from .knowledge_wiki import club_codes
                if not c.execute("select 1 from sqlite_master where type='table' and name='club'").fetchone():
                    diag.update(status='scope_limited',reason='club index requires a Wiki edition');return []
            # Match contiguous aliases, including Chinese substrings and canonical IDs. Never accept a SQL/FTS expression from the caller.
            ws=re.findall(r"[a-z0-9]+(?:[._'’-][a-z0-9]+)*|[\u3400-\u9fff\u3040-\u30ff\u1100-\u11ff]+",qnorm)
            phrases={qnorm,query_form(q),*(' '.join(ws[i:j]) for i in range(min(len(ws),80)) for j in range(i+1,min(len(ws),i+6)+1))}
            # Native season exports also spell names 'Family, Given'. Look up
            # reversed pairs only across a literal comma, against full aliases.
            phrases.update(g+' '+f for f,g in re.findall(r"([a-z.'’-]+),\s*([a-z.'’-]+)",qnorm))
            # Editorial/source keys often separate words with a space while
            # prose joins the same phrase with a hyphen. Keep both spellings.
            phrases.update(s.replace('-',' ') for s in tuple(phrases) if '-' in s)
            symbols=set(re.findall(r'(?<![a-z0-9])[a-z]+(?:[-/][a-z0-9]+)*(?:%|\+)|\b[a-z]+/[a-z0-9]+\b',qnorm))
            phrases.update(symbols)
            # Include kana and NFKD Hangul jamo as well as Han. Exact aliases
            # remain useful even for scripts with no trained dense vocabulary.
            for part in re.findall(r'[\u3400-\u9fff\u3040-\u30ff\u1100-\u11ff·・]+',qnorm):
                phrases.update(part[i:j] for i in range(min(len(part),160)) for j in range(i+2,min(len(part),i+12)+1))
            phrases=sorted(phrases,key=lambda x:(-len(x),x))[:800];holders=','.join('?' for _ in phrases) or 'NULL'
            # IDs and complete directory names are constraints, not soft votes.
            # Never fill a missing person/game ID with a semantically similar row.
            inferred=set()
            if len(literal_ids(GAME_ID,q))>1 or len(literal_ids(PLAYER_ID,q))>1:
                diag.update(status='scope_limited',reason='multiple explicit identifiers; split into separately scoped lookups');return []
            game=GAME_ID.search(query_form(q));pid=PLAYER_ID.search(query_form(q))
            if game:cond+=' and exists(select 1 from alias g where g.id=a.id and g.key=?) and a.collection in (\'history\',\'membership\')';args.append(game[1])
            if pid:
                if entity is not None and int(entity)!=int(pid[1]):diag['reason']='conflicting entity constraints';return []
                cond+=' and exists(select 1 from person u where u.id=a.id and u.pid=?)';args.append(int(pid[1]))
            elif entity is None and phrases and collection not in ('metric','schema','domain','source'):
                visible='' if allow_sources is None else ' and a.source in ('+','.join('?' for _ in allow_sources)+')'
                found=list(c.execute('select t.key,p.pid from alias t join active a on t.id=a.id join person p on p.id=a.id where a.collection=\'player\' and t.key in ('+holders+')'+visible,[*phrases,*(allow_sources or ())]))
                named={(key,n) for key,n in found if ' ' in key or re.search('[\\u3400-\\u9fff]',key)}
                if named:
                    ids={n for _,n in named}
                    if len({key for key,_ in named})==1 and len(ids)>1 and not game:
                        candidates=self.resolve(next(iter(named))[0],year,allow_sources=allow_sources) if year else []
                        if len(candidates)!=1:diag['reason']='ambiguous full name; specify MLBAM ID';return []
                        ids={pid0 for pid0,_ in candidates[0]['people']}
                    inferred=ids;ids=sorted(ids)
                    cond+=' and (exists(select 1 from person u where u.id=a.id and u.pid in ('+','.join('?' for _ in ids)+'))'
                    args.extend(ids)
                    # Retro IDs are a separate namespace. A full-name alias is a candidate,
                    # never an ID join (and never enough under an explicit MLBAM constraint).
                    names=sorted({key for key,_ in named})
                    cond+=" or (a.source='retrosheet' and exists(select 1 from alias g where g.id=a.id and g.key in ("+','.join('?' for _ in names)+'))))'
                    args.extend(names)
            if mode in ('structured','hybrid'):
                sql='select a.id,max(length(t.key)) size'+base+'join alias t on t.id=a.id where t.key in ('+holders+')'+cond+' group by a.id order by (a.id=?) desc,size desc,a.id limit ?'
                ranks['structured']=[r[0] for r in c.execute(sql,[*phrases,*args,qnorm,take])];weight['structured']=.55
            if lex and mode in ('lexical','hybrid'):
                sql='select a.id'+base+'join chunks f on a.rowid=f.rowid where chunks match ?'+cond+' order by bm25(chunks,7,5,1),a.id limit ?'
                def bm25(terms):
                    match=' OR '.join('"'+t+'"' for t in terms)
                    return [r[0] for r in c.execute(sql,[match,*args,take])]
                # The season is already a hard facet. Do not let matches on
                # just the year outrank a relationship or a different era's rule.
                year_terms={str(y) for y in selected_years}
                terms=[t for t in lex if t not in year_terms]
                ranks['lexical']=bm25(terms or lex);weight['lexical']=3.
                if re.search('[\u3400-\u9fff]',q) and not (pid or game or inferred or entity):
                    # Parallel lexical field, not a new source of facts. Apply
                    # the same eligibility predicates before this rank too.
                    scope=" where a.collection in ('metric','domain','schema','league','team','park','source')"
                    eligible=c.execute('select body,ref from active a join records using(ref)'+scope+cond+' order by a.id limit 256',args)
                    ranks['parallel_text']=chinese_rank(q,(unpack(row) for row in eligible))[:take]
                    weight['parallel_text']=2.
            if mode in ('dense','hybrid') and ts:
                import numpy as np
                b=c.execute('select fingerprint,vocab,basis,dim from build').fetchone();idx,U=encoder(*tuple(b));vec=encode(Counter(tokens(q)),idx,U)
                if vec.any():
                    best=[];rows=c.execute('select a.id,a.vec'+base+' where a.vec is not null'+cond+' order by a.id',args)
                    while batch:=rows.fetchmany(512):
                        matrix=np.frombuffer(b''.join(r[1] for r in batch),dtype='<f4').reshape(len(batch),len(vec));scores=np.einsum('ij,j->i',matrix,vec)
                        best.extend((float(sc),r[0]) for r,sc in zip(batch,scores) if sc>.32);best=sorted(best,key=lambda x:(-x[0],x[1]))[:take]
                    ranks['dense']=[i for s,i in best];weight['dense']=.8
            fusion=Counter()
            for name,ids in ranks.items():
                for i,key in enumerate(ids):fusion[key]+=weight[name]/(3+i+1)
            exact=c.execute('select a.id'+base+'join alias t on t.id=a.id where t.key=?'+cond+' order by a.id limit 11',[qnorm,*args]).fetchall() if mode in ('hybrid','structured') else []
            if len(exact)==1:fusion[exact[0][0]]+=2.
            elif collection=='schema' and any(row[0]=='schema:'+qnorm for row in exact):
                # A relation name can also be a column alias (e.g. games).
                # Prefer the table to an arbitrary unqualified column.
                fusion['schema:'+qnorm]+=2.
            if mode in ('structured','hybrid'):
                # Distinctive multiword or non-Latin keys within this scope.
                # For example a series name and a numbered game have different
                # specificity even when hundreds of participants match both words.
                sql=('select json_group_array(a.id),t.key'+base+'join alias t on t.id=a.id where t.key in ('+holders+')'+cond+
                     ' group by t.key having count(*)<=? order by length(t.key) desc,t.key limit 32')
                anchors={}
                for encoded,label in c.execute(sql,[*phrases,*args,min(10,max(1,len(selected_years)))]):
                    if ' ' in label or not label.isascii():
                        for key in sorted(json.loads(encoded)):anchors.setdefault(key,label)
                for key,label in anchors.items():fusion[key]+=.8+min(len(label),40)/100
            # When several *distinct* section names are in a single question,
            # keep the less frequently repeated concept from losing every slot
            # to descriptions of the first. A shared alias is not a binding.
            if mode=='hybrid' and not (year or entity or inferred or pid or game):
                sql='select min(a.id)'+base+'join alias t on t.id=a.id where t.key in ('+holders+") and a.collection in ('metric','domain','schema')"+cond+' group by t.key having count(*)=1'
                mentions={r[0] for r in c.execute(sql,[*phrases,*args])}
                if len(mentions)>1:
                    for key in sorted(mentions):fusion[key]+=.25
            # A literal column/key is not a bag of its component words. A field
            # can occur in several tables and sources: preserve all exact alias
            # candidates, then let the existing ranks order them. No schema map.
            identifiers=sorted(symbols | {w for w in ws if '_' in w or '.' in w})
            exact_fields=set()
            if identifiers and mode in ('structured','hybrid'):
                marks=','.join('?' for _ in identifiers)
                exact_fields={r[0] for r in c.execute('select distinct a.id'+base+'join alias t on t.id=a.id where t.key in ('+marks+')'+cond+' order by a.id limit 32',[*identifiers,*args])}
                for key in sorted(exact_fields):fusion[key]+=1.
            if prefer_collection and not collection and fusion:
                # Navigation preference, never an eligibility constraint. Bound
                # its influence to breaking close ranks in the candidate pool.
                keys=list(fusion);marks=','.join('?' for _ in keys)
                for r in c.execute('select id from active where collection=? and id in ('+marks+')',[prefer_collection,*keys]):fusion[r[0]]+=.025
            diag['paths']={n:len(ids) for n,ids in ranks.items()};diag['reason']='ranked candidates' if fusion else 'no indexed candidate matched this search and scope'
            hits=[]
            for key,_ in fusion.most_common():
                if len(hits)>=k:break
                r=c.execute('select body,ref from active join records using(ref) where id=?',(key,)).fetchone();body=unpack(r);people={n for n,_ in body['people']};ys=body['years']
                if (body['id']!=key or (collection and body['collection']!=collection) or (selected_years and ys and not set(selected_years).intersection(ys)) or
                    (bound and ys and not within_bound(body['attributes'].get('date'),bound)) or
                    (as_of and ys and body['attributes'].get('date')!=as_of) or (entity is not None and int(entity) not in people) or
                    (pid and int(pid[1]) not in people) or (inferred and not people.intersection(inferred) and not (body['source']=='retrosheet' and set(names).intersection(map(normal,body['aliases'])))) or (game and body['attributes'].get('game_pk')!=int(game[1])) or
                    (club is not None and club not in club_codes(body)) or
                    (key.startswith('schema:') and allow_schema is not None and body['attributes']['table'] not in allow_schema) or
                    (source and body['source']!=source) or (allow_sources is not None and body['source'] not in allow_sources)):
                    raise ValueError('secondary index does not match source record')
                gap='matched identifiers only; requested property not matched' if anchor_only(q,body,game=game,pid=pid,tokens=tokens) else None
                if collection not in ('metric','schema') and not predicate_ok(q,body['attributes']):gap='requested relationship absent from this record'
                # A definition can explain a statistic but does not document
                # its value for a given year/day. Preserve it separately rather
                # than using an undated match as an observation of that period.
                if (selected_years or bound) and not ys and collection not in ('domain','metric','source','schema'):
                    gap='undated record; no evidence for the specified period'
                if gap:
                    if len(diag['leads'])<k:diag['leads'].append({'ref':body['ref'],'reason':gap})
                    continue
                # Matching an embedded column name is not matching the whole
                # request. Report the relation to the key without changing rank.
                match=('exact_key' if qnorm in {normal(v) for v in (key,body['title'],*body['aliases'])} else
                       'partial_key' if key in exact_fields else 'ranked')
                hits.append(body|{'match':match,'ranks':{n:ids.index(key)+1 for n,ids in ranks.items() if key in ids}})
            if hits:
                diag.update(decision='candidates_for_assessment',status={'exact_key':'exact_match','partial_key':'partial_match','ranked':'ranked_candidates'}[hits[0]['match']])
            elif fusion:diag.update(status='related_leads',reason='only related leads matched the indexed scope/property')
            return hits
