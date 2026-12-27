"""DeepSeek research. Standalone is the default; optional native discovery, never autonomous page opens."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import re
from time import monotonic
from urllib.parse import urlsplit

from . import access, locators, model, product, source_http, tool_policy
from .locators import HOST
from .model import unique_object
from .runtime import Document, Stop
from .providers import research
from .artifacts import document_text
from .source_http import DEEPSEEK, DS_SEARCH, DS_FETCH, RESTRICTED, SourceRefusal, under


def enabled():
    return (os.getenv('BASEBALL_SEARCH_INDEX')=='deepseek' and os.getenv('BASEBALL_WEB_ENABLED')=='1'
            and os.getenv('BASEBALL_DEEPSEEK_TOOLS')=='1' and bool(os.getenv('DEEPSEEK_API_KEY')))


def separate_rules():
    # Dedicated readers and explicit operator decisions take precedence over a provider copy.
    return (*product.REVIEWED,*source_http.publishers(),*source_http.SPECIAL,*source_http.document_policy())


def search_use():
    """Independent of Fetch. No destination permission, storage or quotation."""
    if research():return None  # standalone discovery, no automatic page or snippet grant
    mode=os.getenv('BASEBALL_DEEPSEEK_SEARCH_USE')
    if mode is None and not any(k in os.environ for k in ('BASEBALL_DEEPSEEK_FETCH_PATHS','BASEBALL_DEEPSEEK_CONTENT_HOSTS','BASEBALL_DEEPSEEK_EXCERPT_HOSTS')):
        mode='pages'
    if (enabled() and mode in ('facts','pages') and os.getenv('BASEBALL_DISCOVERY_ONLY')!='1'
            and fetch_paths()!={}):return mode
    return None


def validate_paths(paths):
    if not isinstance(paths,dict) or len(paths)>12:raise ValueError
    for host,p in paths.items():
        if not HOST.fullmatch(host) or locators.issue('https://'+host+'/'):raise ValueError
        if not isinstance(p,str) or len(p)>200 or not re.fullmatch(r'/(?:[A-Za-z0-9_-]+/)+',p):raise ValueError
    return paths


def fetch_paths():
    """Listed origins are metadata-only followed by a directory-limited Fetch.
    An explicitly empty or malformed mapping fails closed.
    """
    raw=os.getenv('BASEBALL_DEEPSEEK_FETCH_PATHS')
    if raw is None:return None
    try:
        return validate_paths(json.loads(raw,object_pairs_hook=unique_object))
    except (ValueError,RecursionError,Stop):return {}


def content_hosts(*,excerpts=False,preflight=False):
    """Explicit content/quotation exceptions, not the general reader.

    Startup can also refresh existing directory-specific robots addresses;
    this does not grant quotation rights or enumerate interactive targets.
    """
    if not enabled() or os.getenv('BASEBALL_DISCOVERY_ONLY')=='1':return ()
    try:
        if excerpts and fetch_paths() is not None:return ()
        key='BASEBALL_DEEPSEEK_EXCERPT_HOSTS' if excerpts else 'BASEBALL_DEEPSEEK_CONTENT_HOSTS'
        paths=fetch_paths()
        hosts=json.loads(os.getenv(key,'[]'))
        if research():
            # Jointly reviewed public press releases, subject to the operator's
            # path list and all ordinary checks including robots and refusals.
            reviewed={'www.padilla.senate.gov':'/newsroom/press-releases/',
                      'www.schiff.senate.gov':'/news/press-releases/'}
            if not paths or excerpts:return ()
            candidates=paths if key not in os.environ else hosts
            if not isinstance(candidates,(dict,list)):return ()
            hosts=[h for h in candidates if isinstance(h,str) and h in reviewed and
                   h in paths and paths[h].startswith(reviewed[h])]
        elif preflight and paths and key not in os.environ and search_use()=='pages':hosts=list(paths)
        if not isinstance(hosts,list) or len(hosts)>12:return ()
        excluded=(*RESTRICTED,*separate_rules())
        safe=[]
        for host in hosts:
            if not isinstance(host,str) or not HOST.fullmatch(host) or locators.issue('https://'+host+'/'):return ()
            if under(host,excluded):continue
            if paths is not None and host not in paths:continue
            if not access.receipt(host).get('held'):safe.append(host)
        return tuple(safe)
    except (ValueError,RecursionError,Stop):return ()


def interactive_fetch(run):
    """The standalone route permits temporary reading, not quotation or storage.

    Preserve explicit host lists (including empty lists), Search-only settings
    and the separate licensed excerpt configuration.
    """
    return (run.inspect_research and search_use()=='pages' and page_hosts() is None and
            'BASEBALL_DEEPSEEK_CONTENT_HOSTS' not in os.environ and
            'BASEBALL_DEEPSEEK_EXCERPT_HOSTS' not in os.environ)


def page_hosts():
    """Optional additional restriction on interactive pages, never a Fetch grant."""
    raw=os.getenv('BASEBALL_DEEPSEEK_SEARCH_PAGE_HOSTS')
    if raw is None:return None
    try:
        hosts=json.loads(raw)
        if isinstance(hosts,list) and len(hosts)<=12 and all(isinstance(h,str) and len(h)<=200 and HOST.fullmatch(h) for h in hosts):
            return tuple(hosts)
    except (ValueError,RecursionError):pass
    return ()


def pages_allowed(run,host):
    hosts=page_hosts()
    return (run.inspect_research and search_use()=='pages' and (hosts is None or host in hosts))


def page_query(run,query,domains,intent):
    """Narrow an explicit site filter to its granted www host, never the reverse."""
    if intent is False or domains or run.context.publisher_scope is not None or run.required_publishers:return query
    def narrow(m):
        host=m[1].lower();exact='www.'+host
        if (page_hosts() and host not in page_hosts() and pages_allowed(run,exact) and
                discovery_site(run,host) and discovery_site(run,exact)):
            return 'site:'+exact
        return m[0]
    scoped=re.sub(r'(?i)(?<!\S)site:(\S+)',narrow,query)
    if (intent is True and page_hosts() and not re.search(r'(?i)\bsite:',query) and
            not content_request(run,query,domains,intent)):
        # Opting into the scoped page channel is itself a selection of this
        # reader set. Ordinary discovery is never implicitly narrowed.
        sites=[h for h in page_hosts() if discovery_site(run,h) and content_request(run,'site:'+h,domains,True)]
        if sites:scoped=query+' '+' OR '.join('site:'+h for h in sites)
    return scoped if len(scoped)<=128 and content_request(run,scoped,domains,intent) else query


def content_request(run,query,domains,intent=None):
    """Resolve the role's preference against the *server* ceiling before deduplication."""
    if (intent is False or domains or run.required_publishers or run.context.publisher_scope is not None or
            run.context.local_source or run.context.required_collection or run.rag_campaign or run.strict_campaign or not run.product_meter):return False
    targets=[h.lower() for h in re.findall(r'(?i)(?<!\S)site:([^\s]*)',query)]
    if len(targets)!=len(re.findall(r'(?i)\bsite:',query)):return False  # negative or ambiguous filter, not a page selection
    try:excluded=(*RESTRICTED,*(fetch_paths() or {}),*separate_rules())
    except (ValueError,RecursionError,Stop):return False
    full=content_hosts() if fetch_paths() is None else ()
    if not targets:return bool(full or pages_allowed(run,None))
    return all(discovery_site(run,h) and not under(h,excluded) and (h in full or pages_allowed(run,h)) for h in targets)


def fetch_available(run):
    return DS_FETCH not in run.web_closed and not access.receipt(DEEPSEEK,'fetch').get('held')


def restricted_path(host,path):
    return under(host,('retrosheet.org',)) and path.startswith(('/boxesetc/','/gamelogs/'))


def denial(run,url,*,excerpts=False,interactive=False):
    if (not run.product_meter or run.rag_campaign is not None or run.strict_campaign or run.required_publishers or
            run.context.publisher_scope is not None or run.context.local_source or run.context.required_collection or
            DEEPSEEK in run.web_closed or 'web' in run.web_closed):return 'provider content outside request scope'
    # Temporary backpressure on new requests does not invalidate an already
    # authorized excerpt. Preserve legacy, account and explicit content stops.
    for op in ('search','fetch'):
        state=access.receipt(DEEPSEEK,op)
        if state.get('held') and state.get('kind') not in ('rate_limit','transient','pending','transport','representation'):
            return 'provider access held'
    if locators.issue(url) or not interactive and not url.startswith('https://'):return 'URL outside safe provider article shape'
    parts=urlsplit(url);host,path=parts.hostname,parts.path;paths=fetch_paths()
    if not discovery_site(run,host):return 'held or closed origin'
    if restricted_path(host,path):return 'restricted archive path'
    if interactive or not excerpts and interactive_fetch(run):
        if not search_use() or not run.inspect_research:return 'interactive Search processing disabled'
        if under(host,RESTRICTED):return 'restricted source; metadata only'
        try:
            if under(host,separate_rules()):return 'separate source restrictions apply'
        except (ValueError,RecursionError,Stop):return 'invalid source policy'
    elif host not in content_hosts(excerpts=excerpts):return 'discovery only; no original or provider content permission'
    if paths and under(host,paths):
        if interactive or host not in paths:return 'separate source restrictions apply'
        if not path.startswith(paths[host]) or path==paths[host]:return 'outside granted Fetch directory'
    if not locators.article_path(path,parts.query):return 'unsafe or non-article path'
    if product.blocked_input(fingerprint('fetch',{'url':url})):return 'previous provider rejection of this URL'
    return None


def allowed(run,url,*,excerpts=False):
    return denial(run,url,excerpts=excerpts) is None


def exclusion(run,url,domains):
    if domains:return 'restricted to independent publisher reader'
    if why:=denial(run,url):
        if allowed(run,url,excerpts=True):return 'no usable licensed snippet'
        if search_use() and why=='discovery only; no original or provider content permission':
            return denial(run,url,interactive=True) or 'no usable Search text'
        return why
    if not fetch_available(run):return 'Fetch stopped or paused'
    from importlib.util import find_spec
    if find_spec('protego') is None:return 'robots reader unavailable'
    return 'document catalog full'


def restricted_notice(hit):
    return any(re.search(r'(?i)\(AP\)|\b(?:noai|nosnippet|subscribers? only|subscribe to (?:continue|read|unlock)|'
                         r'(?:sign|log) in to (?:continue|read)|associated press|ai-input\s*=\s*no)\b',s)
               for field in ('title','snippet','summary','content','description') if isinstance(s:=hit.get(field),str))


def representation(run,url,hit,meta,*,native=False):
    """Bind the text, title, URL and date to ONE result row. Discovery is not a visit."""
    if restricted_notice(hit):return None
    can_fetch=not native and allowed(run,url)
    doc=Document(meta['title'],url,provider_fetch=can_fetch and url not in run.context.fetch_attempts,
                 index_published=meta.get('published'),origin=(meta['search'],meta['rank']))
    if can_fetch and meta['host'] in (fetch_paths() or {}):return doc  # preflight required
    full=can_fetch and meta['host'] in content_hosts()
    interactive=search_use() and not denial(run,url,interactive=True)
    requested=run.context.search_modes.get(meta['search'],False)
    if not native and requested and (full or interactive and pages_allowed(run,meta['host'])):
        blocks,sections,details=document_text(hit.get('content'))
        if blocks:
            doc.blocks,doc.sections,doc.details=blocks,sections,details
            doc.fetched_from=DS_SEARCH if full else source_http.DS_FACT_PAGE
            # A long Search result is not proof of completeness. Web Research
            # can select a separate Markdown read if necessary.
            abstracts=[' '.join(v.split()) for k in ('summary','snippet') if isinstance(v:=hit.get(k),str) and v.strip()]
            same=' '.join(blocks) in abstracts
            doc.details['matches_abstract']=same
            if abstracts and run.inspect_research:
                # Compare normalized text while permitted, retain only block IDs.
                doc.abstract_overlap=frozenset(i for i,b in enumerate(blocks) if any(b in a for a in abstracts))
            if not interactive_fetch(run):
                doc.provider_fetch&=same or details['retained_chars']<50 or blocks[-1].endswith(('…','...'))
            return doc
    raw=hit.get('snippet')
    snippet=' '.join(raw.split()) if isinstance(raw,str) else ''
    if not (20<=len(snippet)<=650 and snippet.isprintable() and not re.search('[<>]',snippet)):snippet=None
    if not native and snippet and allowed(run,url,excerpts=True):
        doc.fetched_from=source_http.DS_SNIPPET
    elif interactive:
        if native:doc.fetched_from=source_http.DS_NATIVE
        else:
            blocks,_,details=document_text(hit.get('summary'))
            if details['retained_chars']>=30:
                doc.blocks,doc.details=blocks,details;doc.fetched_from=source_http.DS_SUMMARY
                return doc
            doc.fetched_from=source_http.DS_FACT_SNIPPET
    else:return doc if can_fetch else None
    if not snippet:
        doc.fetched_from=None
        return doc if can_fetch else None
    doc.blocks,_,doc.details=document_text(snippet)
    return doc if doc.blocks else None


def publication(value):
    try:
        if not isinstance(value,str) or len(value)>40 or 'T' not in value:return None
        stamp=datetime.fromisoformat(value)
        if stamp.tzinfo:return stamp.astimezone(timezone.utc).isoformat()
    except (ValueError,OverflowError):pass
    return None


class ApplicationError(SourceRefusal):
    """An explicit error envelope within HTTP 200, not a zero-hit success."""


def parsed(body,operation):
    try:
        result=json.loads(body,object_pairs_hook=unique_object)
        if isinstance(result,dict) and 'error' in result:raise ApplicationError('provider error envelope')
        if not isinstance(result,dict):raise ValueError
        if operation=='search':
            rows=result['results']
            if not isinstance(rows,list) or len(rows)>50 or not all(isinstance(r,dict) for r in rows):raise ValueError
            return result,bool(rows)
        if not isinstance(result['content'],str) or not isinstance(result['title'],str):raise ValueError
        return result,bool(result['content'].strip())
    except ApplicationError:raise
    except (ValueError,KeyError,Stop,RecursionError):
        raise Stop('invalid DeepSeek tool representation') from None


class ToolFailure(Stop):
    """A scoped tool failure, not a publisher or process-wide refusal."""


def fingerprint(operation,payload):
    return sha256(json.dumps([operation,payload],sort_keys=True).encode()).hexdigest()


async def _post(run,operation,payload):
    from .providers import common
    if (common() or not enabled() or not run.product_meter or run.strict_campaign or run.rag_campaign is not None or
            DEEPSEEK in run.web_closed or 'web' in run.web_closed or run.web_left<=0):raise Stop('DeepSeek tools not enabled or unavailable')
    run.outbound()
    run.acquisition_time()
    pin=os.getenv(source_http.PINS[DEEPSEEK]) or product.verified_pin(DEEPSEEK)
    path={'search':'/v1/tools/search','fetch':'/v1/tools/fetch'}[operation]
    stage='discovery' if operation=='search' else 'provider_fetch'
    key=fingerprint(operation,payload)
    endpoint=DS_SEARCH if operation=='search' else DS_FETCH
    if endpoint in run.web_closed:raise ToolFailure('tool stopped for this request')
    if product.blocked_input(key):raise QueryError('previously rejected input; choose a different request')
    ua=source_http.identity(DEEPSEEK)
    receipt=None
    def reserve():
        nonlocal receipt
        from .interactive import InteractiveLimit
        try:
            receipt=product.reserve_tool(run.id,operation,key,run=run,
                interactive_turn=getattr(run.product_meter,'selection',None) is not None)
        except InteractiveLimit as exc:
            run.web_closed.add(endpoint)
            run.event('tool_budget_stop',operation=operation)
            raise ToolFailure('Standalone tool limit reached. Use other eligible evidence.') from exc
    try:
        async with access.allocation(DEEPSEEK,run,operation=operation,reserve=reserve) as observe:
            start=monotonic();status=None;cost=None;state='unknown';info={};headers={};body=None
            if receipt is None:raise Stop('missing tool reservation')
            def record(http,response_headers,*,code=None,kind=None):
                nonlocal status,info,headers
                status=http;headers=response_headers
                info=observe(status,headers,kind=kind,code=code)
                # A killed worker may leave a known status but unknown body/cost.
                product.note_tool(receipt,info,key)
            try:
                body=await source_http._get(DEEPSEEK,path,{},stage,run,('application/json',),1_000_000,
                                            payload,{DEEPSEEK:pin},ua,record)
                result,nonempty=parsed(body,operation)
                state='result' if nonempty else 'empty'
                cost=750 if nonempty else 0  # micro USD, per nonempty successful request
                record(status,headers,kind=state)
                return result
            except Stop as exc:
                state='failed'
                if status is None:record(None,{},kind='transport')
                elif status!=200:cost=0
                elif info.get('kind')=='pending':
                    code=tool_policy.error_code(body)
                    kind='application_error' if isinstance(exc,ApplicationError) else 'representation'
                    record(status,headers,kind=kind,code=code)
                if info['scope'] not in ('document','request'):run.web_closed.add(endpoint)
                if info['scope']=='account':run.web_closed.add(DEEPSEEK)
                why=access.receipt(DEEPSEEK,operation).get('reason') or tool_policy.REASONS[info['kind']]
                error=QueryError if info['scope']=='request' else ToolFailure
                raise error(f'DeepSeek {operation}: {why}'+(f' (HTTP {status})' if status else '')) from None
            finally:
                latency=round((monotonic()-start)*1000)
                product.settle_tool(receipt,status,state,latency,cost)
                run.event('research_tool',operation=operation,status=status,state=state,latency_ms=latency,
                          disposition=info.get('kind'),scope=info.get('scope'),provider_code=info.get('code'),estimated_micro_usd=cost)
    except OSError:raise Stop('shared source allocation unavailable') from None


class QueryError(Stop):
    """A rejected input, not an origin failure. Never resend it unchanged."""


def discovery_site(run,host):
    # An index filter causes NO DNS, robots or article request to this host.
    if not HOST.fullmatch(host) or locators.issue('https://'+host+'/'):return False
    if any(h==host or h.endswith('.'+host) for h in (access.HELD_ORIGIN,access.EXA_HELD,*run.web_closed)):return False
    if any(h.endswith('.'+host) and access.receipt(h).get('held') for h in product.REVIEWED):return False
    parts=host.split('.')
    return not any(access.receipt('.'.join(parts[i:])).get('held') or '.'.join(parts[i:]) in run.web_closed
                   for i in range(len(parts)-1))


def native_available(run):
    # Only the non-thinking Flash index. No page reads, deep search, fallback
    # after an error, model override or transfer of the role's working context.
    from .role_settings import settings
    from .providers import common
    if common() or research():return False
    if not (os.getenv('BASEBALL_DEEPSEEK_NATIVE_SEARCH')=='1' and run.inspect_research and search_use()
            and not run.required_publishers and run.context.publisher_scope is None and not run.context.local_source and not run.context.required_collection
            and not run.discoveries and not run.web_closed and run.web_left>0 and not run.restricted):return False
    config=settings('web_research')
    return (config.model=='deepseek-flash' and config.thinking=='disabled' and
            not any(access.receipt(DEEPSEEK,op).get('held') for op in ('search','fetch')))


def native_hits(message,usage,run):
    """Return only inspectable source fields, never generated prose or tool signatures."""
    counts=usage.get('server_tool_use',{})
    if not isinstance(counts,dict) or any(type(n) is not int or n<0 for n in counts.values()):raise Stop('invalid native tool counts')
    steps=message.get('server_tool_calls') or []
    if counts.get('tool_fetch') or counts.get('tool_image_search') or not isinstance(steps,list):raise Stop('unexpected native tool')
    hits=[]
    for step in steps:
        for call in step['calls']:
            if (call.get('type')!='deepseek_web_search' or call.get('kind')!='search' or call.get('status')!='completed'
                    or call.get('error') or call['action']['type']!='search'):raise Stop('native search incomplete or refused')
            for item in call['sources']:
                if item.get('type')=='url' and len(hits)<50:
                    hits.append({'url':item.get('url'),'date':item.get('published_at'),'title':item.get('title'),'snippet':item.get('snippet')})
    if hits and not counts.get('tool_search'):raise Stop('missing native usage')
    annotations=message.get('annotations') or []
    urls={h['url'] for h in hits if isinstance(h['url'],str)}
    matched=sum(isinstance(a,dict) and a.get('type')=='url_citation' and isinstance(c:=a.get('url_citation'),dict)
                and isinstance(c.get('url'),str) and c['url'] in urls for a in annotations)
    run.event('native_search',searches=counts.get('tool_search',0),hits=len(hits),annotations=len(annotations),
              citations_matching_source_url=matched,plaintext_pages=0)
    return hits


async def search(query,run,domains,*,native=False,need_content=None):
    if not query.strip() or len(query)>128 or not re.fullmatch(r'[\w .,:’\'"-]+',query) or not all(discovery_site(run,h) for h in domains):
        raise QueryError('invalid DeepSeek public query or scope')
    targets=[h.lower() for h in re.findall(r'(?i)\bsite:([^\s]*)',query)]
    for host in targets:
        if not discovery_site(run,host) or domains and host not in domains:
            raise QueryError('invalid, held or out-of-scope search filter; reformulate without it')
    scoped=' OR '.join('site:'+h for h in domains if h not in run.web_closed and not access.receipt(h).get('held'))
    if domains and not scoped:raise QueryError('no eligible discovery origin')
    if scoped and targets and len(targets)!=len(re.findall(r'(?i)(?<!\S)site:',query)):
        raise QueryError('ambiguous site filter for required publisher')
    if scoped and not targets:
        if len(query)+len(scoped)>=128:raise QueryError('scoped query exceeds DeepSeek search limit')
        query+=' '+scoped
    unrestricted=not (domains or run.required_publishers or run.context.publisher_scope is not None or run.context.required_collection)
    paths=fetch_paths()
    # Do not silently rewrite the first search to target the Fetch allowlist.
    try:scoped_out=any(under(h,(*RESTRICTED,*(paths or {}),*separate_rules())) for h in targets)
    except (ValueError,RecursionError,Stop):scoped_out=True
    if native:
        if (not native_available(run) or not unrestricted or scoped_out
                or any(product.blocked_input(fingerprint('search',{'query':query,'count':6,'need_content':flag})) for flag in (True,False))):
            raise QueryError('native discovery outside scope or previously rejected')
        return await model.native_search(query,run)
    body=content_request(run,query,domains,need_content)
    payload={'query':query,'count':6,'need_content':body}
    if run.diagnostics or run.inspect_research:
        run.event('deepseek_query',**payload,domains=list(domains),preference=need_content,
                  content_decision='requested if available' if body else 'summaries selected' if need_content is False else 'outside page policy or scope',
                  operators=re.findall(r'(?i)(?:^|\s)(-?(?:lang|after|before|site):\S+)',query))
    rows=(await _post(run,'search',payload))['results']
    run.context.search_modes[len(run.discoveries)]=body
    return rows


async def fetch(run,url):
    """Only a previously selected safe index lead can cause an outbound Fetch."""
    from .web import check_robots
    ref=run.provider_refs.get(url)
    doc=list(run.documents.values())[ref] if ref is not None else None
    if (not fetch_available(run) or not allowed(run,url) or run.index_leads.get(url,{}).get('provider')!='deepseek' or
            run.index_leads[url].get('restricted') or url in run.context.fetch_attempts or
            not doc or not doc.provider_fetch or doc.failure or run.web_left<2):
        raise Stop('not an eligible DeepSeek Fetch lead')
    run.context.fetch_attempts.add(url)
    await check_robots(url,run)  # public address, TLS, policy, holds and rate window
    async with access.reserve_target(url,run):
        response=await _post(run,'fetch',{'url':url})
    if any(response.get(key,url)!=url for key in ('url','final_url','finalUrl')):
        raise SourceRefusal('provider returned a different document URL')
    run.event('fetch_response',returned_chars=len(response['content']),returned_bytes=len(response['content'].encode()),
              title_available=bool(response['title']),title_changed=bool(response['title'] and response['title']!=doc.title))
    if restricted_notice(response):raise SourceRefusal('provider page carries a use restriction or restricted byline')
    return response['title'],document_text(response['content'])
