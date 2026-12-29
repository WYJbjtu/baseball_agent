"""Discovery, independent readers and attributed provider representations."""
from collections import Counter
import json
from importlib.util import find_spec
import os
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .domain import normal
from .runtime import Discovery, Document, Passage, Run, Stop
from .providers import common, research as research_policy
from .source_http import (BRAVE, BRAVE_ENDPOINT, DS_SEARCH, DS_SNIPPET, DS_FETCH, PROVIDERS, FACTS_ONLY, DS_FACT_PAGE, DS_NATIVE, PAGE_TEXT,
                          RESTRICTED, SPECIAL, SourceRefusal, document_policy, document_rights, get, identity,
                          publishers, restricts_quotation, under)
from . import access, deepseek_web, locators, retrosheet, search

WIKI = 'en.wikipedia.org'
CROSSREF = 'api.crossref.org'
NPS = 'www.nps.gov'
JSON = ('application/json',)
# Native search on already reviewed editorial sites. No model-chosen URL or endpoint.
ARCHIVES = {'archives_history':'prologue.blogs.archives.gov', 'archives_media':'unwritten-record.blogs.archives.gov'}


def host_limitation(host,run):
    from .product import verified_pin
    from .source_http import PINS
    if host in run.web_closed:return 'source access stopped'
    if host==BRAVE and not os.getenv('BASEBALL_BRAVE_API_KEY'):return 'operator Brave subscription key not configured'
    if host==deepseek_web.DEEPSEEK and DS_SEARCH in run.web_closed:return 'Search stopped for this request'
    state=access.receipt(host)
    if held:=state.get('held'):return state.get('reason') or (held if isinstance(held,str) else 'source allocation held or in use')
    try:
        identity(host)
        if not publishers().get(host) and not os.getenv(PINS.get(host,'')):verified_pin(host)
    except Stop as exc:return str(exc)
    return None


def available(run):
    if common() or run.context.local_source or run.context.required_collection:return []
    if run.rag_campaign is not None or (run.product_meter is not None and os.getenv('BASEBALL_WEB_ENABLED') != '1'):
        return []
    if os.environ.get('BASEBALL_WEB_ENABLED','1')=='0':
        return []
    sources = ['web'] if search.index() and (search.index()!='deepseek' or run.product_meter) else []
    if (os.environ.get('BASEBALL_WIKI_CONTACT') or os.environ.get('BASEBALL_WEB_CONTACT')) and os.environ.get('BASEBALL_WIKI_ENABLED','1')!='0':
        sources.append('wiki')
    if access.HELD_ORIGIN!=CROSSREF and os.environ.get('BASEBALL_CROSSREF_ENABLED','1')!='0':
        sources.append('crossref')
    if os.environ.get('BASEBALL_NPS_API_KEY'):
        sources.append('nps')
    if run.product_meter is not None:
        hosts={'web':search.ENDPOINTS.get(search.index()),'wiki':WIKI,'crossref':CROSSREF,'nps':'developer.nps.gov'}
        def permitted(host):return not host_limitation(host,run)
        sources=[s for s in sources if (s=='web' or document_rights(NPS if s=='nps' else hosts[s],run)['process']) and (s not in ('web','nps') or s=='web' and search.index()=='deepseek' or find_spec('protego') is not None) and permitted(hosts[s]) and (s!='nps' or permitted(NPS)) and
                 (s!='web' or search.index()!='exa' or any(permitted(h) for h in publishers()))]
        # Discovery is not a route to a user-mandated source unless there
        # is also a reader. The structured channel is offered separately.
        scope=run.context.publisher_scope
        if scope is None and run.required_publishers:scope=run.required_publishers
        if scope is not None:
            sources=[s for s in sources if (bool(readers(run)) if s=='web' else
                     (NPS if s=='nps' else hosts[s]) in scope)]
    return [s for s in sources if s not in run.web_closed]


def clean(text, limit):
    return isinstance(text,str) and 0 < len(text) <= limit and text.isprintable()


def excerpts(title,url,blocks,focus,*,abstract=False,seen=(),fetched_from=None):
    terms = set(re.findall(r'\w+',focus.casefold()))
    choices = []
    for i,block in enumerate(blocks):
        block = ' '.join(block.split())
        # Keep whole paragraphs or whole sentences, not arbitrary cut-off prefixes.
        parts = [block] if len(block)<=650 else re.split(r'(?<=[.!?])\s+(?=[A-Z0-9])',block)
        for text in parts:
            if clean(text,650):
                choices.append(Passage(title,url,i,text,fetched_from=fetched_from))
    # A short abstract already fits the observation budget. Keep its original
    # order and let Judge select the supporting paragraph, not a title-word rank.
    if abstract and len(choices)<=8 and sum(len(p.text.encode()) for p in choices)<=2400:
        return choices
    matches = [terms.intersection(re.findall(r'\w+',p.text.casefold())) for p in choices]
    freq = Counter(t for overlap in matches for t in overlap)
    ranked = sorted(zip(choices,matches),key=lambda pair:-sum(1/freq[t] for t in sorted(pair[1])))
    return [p for p,_ in ranked if p not in seen][:2]


async def api(host,path,params,stage,run):
    raw = await get(host,path,params,stage,run,JSON)
    try:
        value = json.loads(raw)
        if isinstance(value,dict):
            return value
    except (ValueError,RecursionError):
        pass
    raise Stop('invalid '+stage+' response')


async def wiki(query,run,focus):
    async def mw(params,stage):
        obj = await api(WIKI,'/w/api.php',{'action':'query','format':'json','formatversion':2,**params},stage,run)
        if not isinstance(obj.get('query'),dict) or 'error' in obj:
            raise Stop('Wikimedia '+stage+' API failure')
        return obj['query']
    hits = (await mw({'list':'search','srsearch':query,'srnamespace':0,'srlimit':2,'srprop':''},'discovery')).get('search')
    if not isinstance(hits,list):
        raise Stop('invalid discovery response')
    titles = {h['pageid']:h['title'] for h in hits[:2] if isinstance(h,dict) and h.get('ns')==0
              and type(h.get('pageid')) is int and 0<h['pageid']<2**31 and clean(h.get('title'),180)}
    run.event('discovered',provider=WIKI,page_ids=list(titles))
    urls = {pid:f'https://{WIKI}/?curid={pid}' for pid in titles}
    fresh = [pid for pid,url in urls.items() if url not in run.documents]
    leads = store(run,((titles[pid],url) for pid,url in urls.items()),api_only=True)
    record_search(run,'wiki',query,len(hits),leads)
    fresh = [pid for pid in fresh if urls[pid] in run.documents]
    out = [p for pid,url in urls.items() if pid not in fresh and url in run.documents
           for p in local_passages(run.documents[url],focus)]
    if not fresh:
        return out,None if out else 'no matching article discovered' if not hits else 'no usable discovery ID'
    pages = (await mw({'pageids':'|'.join(map(str,fresh)),'prop':'extracts|info|pageprops','exintro':1,
                       'explaintext':1,'exlimit':2,'ppprop':'disambiguation'},'article')).get('pages')
    if not isinstance(pages,list):
        raise Stop('invalid article response')
    for p in pages[:2]:
        if not isinstance(p,dict): continue
        pid,rev,text = p.get('pageid'),p.get('lastrevid'),p.get('extract')
        if (type(pid) is int and pid in fresh and p.get('title')==titles[pid] and p.get('ns')==0
                and type(rev) is int and 0<rev<2**63 and isinstance(text,str)
                and isinstance(p.get('pageprops',{}),dict) and 'disambiguation' not in p.get('pageprops',{})):
            url = f'https://{WIKI}/w/index.php?oldid={rev}'
            doc = run.documents[urls[pid]]
            doc.url,doc.blocks,doc.failure = url,text.splitlines(),None if text.strip() else 'empty original extract'
            doc.fetched_from=f'https://{WIKI}/w/api.php'
            if run.product_meter:address_blocks(doc)
            out.extend(local_passages(doc,focus))
    return out,None


def paragraphs(markup):
    soup = BeautifulSoup(markup,'html.parser')
    for tag in soup(['script','style']): tag.decompose()
    return [p.get_text(' ',strip=True) for p in soup.find_all(['p','jats:p']) or [soup]]


async def crossref(query,run,focus):
    listing = await api(CROSSREF,'/works',{'query.bibliographic':query,'filter':'has-abstract:true','rows':1,'select':'DOI'},'discovery',run)
    msg = listing.get('message')
    if listing.get('status')!='ok' or listing.get('message-type')!='work-list' or not isinstance(msg,dict) or not isinstance(msg.get('items'),list):
        raise Stop('invalid discovery response')
    if not msg['items']:
        record_search(run,'crossref',query,0,{})
        return [],'no matching works discovered'
    hit = msg['items'][0]
    doi = hit.get('DOI') if isinstance(hit,dict) else None
    if not clean(doi,180) or not re.fullmatch(r'10\.[0-9]{4,9}/[A-Za-z0-9_()./-]+',doi) or any(s in ('','.','..') for s in doi.split('/')):
        record_search(run,'crossref',query,len(msg['items']),{})
        return [],'no usable discovery ID'
    # No DOI redirect to a publisher or claim to have read a paywalled paper.
    path = '/works/'+doi
    url = f'https://{CROSSREF}'+path
    fresh = url not in run.documents
    leads = store(run,[(doi,url)],api_only=True)
    record_search(run,'crossref',query,len(msg['items']),leads)
    if not leads: return [],'document limit reached'
    doc = run.documents[url]
    if not fresh: return local_passages(doc,focus,abstract=True),None
    obj = await api(CROSSREF,path,{},'article',run)
    work = obj.get('message')
    if obj.get('message-type')!='work' or obj.get('status')!='ok' or not isinstance(work,dict) or str(work.get('DOI')).casefold()!=doi.casefold():
        raise Stop('unmatched work record')
    titles,abstract = work.get('title'),work.get('abstract')
    if not isinstance(titles,list) or not titles or not clean(titles[0],300) or not isinstance(abstract,str):
        return [],None
    doc.title,doc.blocks = titles[0]+' (Crossref abstract)',paragraphs(abstract)
    doc.fetched_from=url
    doc.failure = None if any(doc.blocks) else 'empty original abstract'
    if run.product_meter:address_blocks(doc)
    return local_passages(doc,focus,abstract=True),None


def local_passages(doc,focus,**opts):
    ps = excerpts(doc.title,doc.url,doc.blocks or [],focus,fetched_from=doc.fetched_from,**opts)
    if not ps and doc.blocks and not opts.get('seen') and not doc.failure:
        doc.failure='no usable original passage'
    return ps


def store(run,pairs,*,api_only=False,linked_from=None):
    leads = {}
    for label,url in pairs:
        if url not in run.documents:
            if len(run.documents)>=(144 if run.limits and run.limits.profile=='local' else 16): continue
            # An API ID must never become an unopened HTML target.
            run.documents[url] = Document(label,url,[] if api_only else None,linked_from,
                                          'no usable matching original' if api_only else None)
        elif linked_from is None and run.documents[url].blocks is None:
            run.documents[url].title = label
        ref = list(run.documents).index(url)
        leads[ref] = label
        if len(leads)==6: break
    return leads


def record_search(run,source,query,hits,leads,domains=()):
    run.discoveries.append(Discovery(source,query,hits,leads,tuple(sorted(set(domains)))))
    run.event('candidates',provider=source,index=search.index() if source in ('web','native_search') else None,**({'query':query} if run.diagnostics or run.inspect_research else {}),search=len(run.discoveries)-1,hits=hits,
              refs=list(leads),urls=[list(run.documents.values())[i].url for i in leads])


def archive_index(url):
    """Known WordPress listing paths are not original articles."""
    return any(url.startswith('https://'+h+'/') for h in ARCHIVES.values()) and bool(re.search(
        r'/(?:tag|category|author|page)/|/\d{4}(?:/\d{2}){0,2}/?$',url))


def reader_allowed(run,host):
    """Is this an eligible HTML origin? The status menu is not an access list."""
    if common() or run.context.local_source:return False
    if not run.product_meter:return host==NPS or host in publishers()
    if not host or not locators.HOST.fullmatch(host) or find_spec('protego') is None:return False
    if (os.getenv('BASEBALL_WEB_ENABLED')!='1' or os.getenv('BASEBALL_DISCOVERY_ONLY')=='1' or
            run.strict_campaign or run.rag_campaign is not None or run.context.required_collection or
            run.context.publisher_scope is not None and host not in run.context.publisher_scope or
            run.required_publishers and host not in run.required_publishers):return False
    # A dedicated API or a Fetch-only rule cannot turn into an HTML reader.
    if under(host,deepseek_web.fetch_paths() or {}):return False
    if host not in publishers() and (not run.inspect_research or under(host,SPECIAL)):return False
    return (document_rights(host,run)['process'] and deepseek_web.discovery_site(run,host)
            and not host_limitation(host,run))


def original_allowed(run,url):
    if locators.issue(url) or not url.startswith('https://'):return False
    parts=urlsplit(url)
    if not reader_allowed(run,parts.hostname) or not locators.article_path(parts.path,parts.query):return False
    if not run.product_meter:return True
    if (archive_index(url.partition('?')[0]) or run.index_leads.get(url,{}).get('restricted') or
            deepseek_web.restricted_path(parts.hostname,parts.path)):return False
    from .product import blocked_input
    return not blocked_input(deepseek_web.fingerprint('fetch',{'url':url}))


def remember(run,hits,sites=None,*,people=False,linked_from=None):
    approved = []
    for label,url in hits:
        if not clean(label,200) or not clean(url,500): continue
        if not url.startswith('https://') or locators.issue(url):continue
        url=locators.normalized(url);parts=urlsplit(url);host=parts.hostname
        if (sites is not None and host not in sites or host in run.web_closed or not original_allowed(run,url) or
                (parts.query and (people or not run.product_meter)) or
                (people and not re.fullmatch(r'/people/[\w-]+\.htm',parts.path))):continue
        approved.append((label,url))
    return store(run,approved,linked_from=linked_from)


def user_links(run,text):
    if run.product_meter is None or os.environ.get('BASEBALL_WEB_ENABLED')!='1':return
    urls=[u.rstrip('.,;:!') for u in re.findall(r'https://[^\s<>"（）()]+',text)]
    remember(run,[('User-supplied original',u) for u in urls])


def candidates(run):
    out=[]
    fetch_ready=bool(run.tools_left and run.web_left>=2 and find_spec('protego') and deepseek_web.fetch_available(run)) if run.provider_refs else False
    for i,doc in enumerate(run.documents.values()):
        provider=doc.fetched_from in PROVIDERS
        can_fetch=doc.provider_fetch and fetch_ready and provider_allowed(run,doc.url,DS_FETCH)
        unavailable=(doc.failure or doc.blocks==[] or urlsplit(doc.url).hostname in run.web_closed or
                     run.index_leads.get(doc.url,{}).get('restricted') or
                     doc.provider_fetch and not doc.blocks and not can_fetch or provider and not provider_allowed(run,doc.url,doc.fetched_from))
        state=('unavailable' if unavailable else 'unopened' if doc.blocks is None else
               'page_available' if doc.fetched_from in PAGE_TEXT else 'abstract_available' if provider else 'opened')
        actions=[] if unavailable else (['inspect'] if doc.blocks else [])+(['fetch'] if can_fetch else ['open'] if not doc.blocks else [])
        item={'read':i,'url':doc.url[:200],'title':doc.title,'state':state,'actions':actions}
        if doc.records:item['representation']='Retrosheet structured rows (packaged historical edition)'
        elif provider:item['representation']=PROVIDERS[doc.fetched_from]+'; not an independently opened original'
        elif doc.provider_fetch:item['representation']='DeepSeek Fetch lead; policy preflight required'
        if doc.blocks and not unavailable:
            item['blocks']=len(doc.blocks)
            if doc.details:item['characters']=doc.details['retained_chars']
        if doc.index_published:item['index_published']=doc.index_published
        if doc.failure:item['failure']=doc.failure
        if doc.linked_from is not None:item['linked_from']=doc.linked_from
        if run.index_leads.get(doc.url,{}).get('title_variants'):item['warning']='different index titles for this URL; verify identity in text'
        out.append(item)
    return out


def readers(run):
    """Examples and explicitly requested origins, not the universe of eligible sites."""
    sites=run.context.publisher_scope if run.context.publisher_scope is not None else run.required_publishers or publishers()
    return [h for h in sites if reader_allowed(run,h)]


def channels(run):
    if 'web' not in available(run):return retrosheet.channel(run)
    options={**retrosheet.channel(run),'index':search.index() + (' with licensed supporting excerpts' if search.licensed() else ' general discovery; open eligible result IDs for original text')}
    if (not research_policy() and run.inspect_research and 'BASEBALL_WEB_PUBLISHERS' not in os.environ and
            os.getenv('BASEBALL_DISCOVERY_ONLY')!='1' and find_spec('protego') is not None):
        options['originals']='Public HTTPS articles subject to source, robots and safety checks. publisher_origins are examples, not a whitelist.'
    if search.index()=='deepseek':
        options['index']='DeepSeek general discovery, not restricted to readers. 128 characters; site: for public index scope only, lang:, after: and before: publication filters'
    if search.index()=='deepseek' and run.context.publisher_scope is None and not run.required_publishers:
        if deepseek_web.native_available(run):options['native_search']='Optional first discovery: Flash server search, permitted attributed snippets only; model token billing'
        if run.limits and run.limits.profile=='local' and (mode:=deepseek_web.search_use()):
            options['interactive_search']='Inspect attributed summaries and snippets for scoped facts, no quotation or original visit.'
            if mode=='pages':
                hosts=deepseek_web.page_hosts()
                if hosts is None:options['search_pages']='need_content:true for permitted searches, not guaranteed'
                elif sites:=[h for h in hosts if deepseek_web.discovery_site(run,h) and deepseek_web.content_request(run,'site:'+h,(),True)]:
                    options['search_pages']={'need_content':True,'scope':'selects these sites unless you narrow to one with site:', 'sites':sites}
        if deepseek_web.interactive_fetch(run) and find_spec('protego') is not None and deepseek_web.fetch_available(run):
            options['fetch']='Selected eligible HTTPS result IDs after robots checks; transient Markdown, no independent visit.'
            if paths:=deepseek_web.fetch_paths():options['fetch_path_limits']=paths
        if snippets:=[h for h in deepseek_web.content_hosts(excerpts=True) if h not in run.web_closed]:options['licensed_provider_snippets']=snippets
        if origins:=[h for h in deepseek_web.content_hosts() if h not in run.web_closed]:
            paths=deepseek_web.fetch_paths()
            if paths is None:options['provider_content_only']=origins
            elif find_spec('protego') is not None and deepseek_web.fetch_available(run):options['provider_fetch_only']={h:paths[h] for h in origins}
    if run.product_meter:
        readable=readers(run)
        if research_policy():
            # The shared processor grant is narrower than general discovery.
            # Reflect origin holds and user scope before a specialist plans a read.
            options['index']=search.index()+' metadata discovery only. Check document actions for separately permitted reads.'
            options['reviewed_originals']={'eligible_hosts':readable,
                                          'scope':'Only these HTML readers, subject to path, robots and source checks. No media inspection.'}
        for name,host in ARCHIVES.items():
            if host in readable:options[name]=host
    return options


def provider_allowed(run,url,endpoint=BRAVE_ENDPOINT):
    if research_policy() and endpoint!=DS_FETCH:return False
    if common() or run.context.local_source or run.index_leads.get(url,{}).get('restricted'):return False
    if endpoint in FACTS_ONLY:
        if endpoint==DS_NATIVE and os.getenv('BASEBALL_DEEPSEEK_NATIVE_SEARCH')!='1':return False
        return (endpoint!=DS_FACT_PAGE or deepseek_web.pages_allowed(run,urlsplit(url).hostname)) and not deepseek_web.denial(run,url,interactive=True)
    if endpoint==DS_SNIPPET:return deepseek_web.allowed(run,url,excerpts=True)
    if endpoint==DS_FETCH and find_spec('protego') is None:return False
    if endpoint==DS_FETCH:return deepseek_web.allowed(run,url)
    if endpoint==DS_SEARCH:
        return (deepseek_web.fetch_paths() is None and urlsplit(url).hostname in deepseek_web.content_hosts()
                and deepseek_web.allowed(run,url))
    if endpoint!=BRAVE_ENDPOINT:return False
    if (not run.product_meter or not search.licensed() or run.context.publisher_scope is not None or
            run.required_publishers or run.context.required_collection or os.getenv('BASEBALL_DISCOVERY_ONLY')=='1'):return False
    if os.getenv('BASEBALL_WEB_ENABLED')!='1' or BRAVE in run.web_closed or 'web' in run.web_closed or access.receipt(BRAVE).get('held'):return False
    if not re.fullmatch(r'https://(?:[a-z0-9-]+\.)+[a-z]{2,63}/[A-Za-z0-9._~/-]{1,400}',url):return False
    host=urlsplit(url).hostname
    if (not locators.article_path(urlsplit(url).path) or deepseek_web.restricted_path(host,urlsplit(url).path) or
            under(host,(*SPECIAL,*RESTRICTED,*publishers())) or not deepseek_web.discovery_site(run,host) or host_limitation(host,run)):return False
    # Explicit document restrictions also preclude using an excerpt as a workaround.
    try:return not under(host,document_policy())
    except (ValueError,RecursionError,Stop):return False


def provider_slot(run,doc):
    """A richer representation gets a new handle if the old text could be cited."""
    ref=run.provider_refs.get(doc.url)
    old=list(run.documents.values())[ref] if ref is not None else None
    if old and old.failure:return None
    if old and (doc.quality()<=old.quality() or old.fetched_from==DS_FETCH):return ref
    if old and not old.blocks:
        run.documents[doc.url]=doc  # same URL and slot; previously only a lead
    else:
        if len(run.documents)>=(144 if run.inspect_research else 16):return ref
        if old:old.provider_fetch=False
        ref=len(run.documents)
        run.documents[doc.url if not old else f'provider:{ref}']=doc
    run.provider_refs[doc.url]=ref
    if run.inspect_research and doc.blocks:
        run.event('document_available',document=ref,representation=PROVIDERS[doc.fetched_from],
                  origin=doc.origin,**doc.details)
    return ref


def register_provider(run,approved):
    for url,doc in run.provider_candidates.items():
        if len(approved)>=6:break
        if url in run.documents and url not in run.provider_refs:continue
        if not doc.blocks and (not doc.provider_fetch or not deepseek_web.fetch_available(run)):continue
        if url not in run.index_leads or not provider_allowed(run,url,doc.fetched_from or DS_FETCH):continue
        ref=provider_slot(run,doc)
        if ref is not None:approved[ref]=list(run.documents.values())[ref].title
    run.provider_candidates.clear()


async def discovery(query,run,source,domains=(),*,native=False,need_content=None):
    if common():return [],'external discovery outside processing permission'
    if source=='nps':
        listing = await api('developer.nps.gov','/api/v1/people',{'q':query,'limit':4},'discovery',run)
        rows = listing.get('data')
        if not isinstance(rows,list): raise Stop('invalid discovery response')
        hits = [(h.get('title'),h.get('url')) for h in rows[:4] if isinstance(h,dict)]
        approved = remember(run,hits,{NPS},people=True)
    else:
        if not all(reader_allowed(run,h) for h in domains):return [],'publisher outside requested collection'
        start=len(run.documents)
        run.provider_candidates.clear()
        hits = await search.discover(query,run,domains,native=native,need_content=need_content)
        # Provider text and independent originals are different acquisitions.
        # Never fall back to a direct GET on a rejected provider lead.
        independent=bool(domains) or any('p' in r.kinds and r.status!='supported' for r in run.task.requirements)
        provider=search.index()=='deepseek' or search.licensed()
        sites=domains or None
        if not sites and provider and not independent:
            # Dedicated readers and explicit document policies take precedence
            # over provider copies. A process-only policy need not be repeated
            # in the optional HTML origin filter.
            try:sites=set(readers(run)).union(document_policy())
            except (ValueError,RecursionError,Stop):sites=set()
        approved=remember(run,hits,sites)
        if run.product_meter:
            register_provider(run,approved)
            # Discovery can repeat a document which already failed a read.
            # Keep its ID and failure in the catalog, not a fresh open credit.
            if approved:
                unavailable={d['read'] for d in candidates(run) if d['state']=='unavailable'}
                approved={i:t for i,t in approved.items() if i not in unavailable}
            safe=[];policies=[]
            for rank,(label,url) in enumerate(hits,1):
                if search.metadata_issue(label,url,domains) or url not in run.index_leads:continue
                meta=run.index_leads[url];host=meta['host']
                ref=run.provider_refs.get(url)
                doc=list(run.documents.values())[ref] if ref is not None else run.documents.get(url)
                if meta.get('restricted'):meta['access']='restricted notice or byline; metadata only'
                elif host in run.web_closed or access.receipt(host).get('held'):
                    meta['access']='held or closed origin'
                elif doc and (doc.blocks is not None or not doc.provider_fetch or deepseek_web.fetch_available(run)):
                    meta['read']=ref if ref is not None else list(run.documents).index(url)
                    meta['access']=(doc.failure or (PROVIDERS[doc.fetched_from]+'; inspect' if doc.fetched_from in PROVIDERS else
                                    'provider Fetch eligible; policy checks pending' if doc.provider_fetch else 'eligible original; robots and page checks pending'))
                elif archive_index(url):
                    meta['access']='archive listing, not an article; try the native archive channel'
                elif host in publishers():
                    rights=document_rights(host,run)
                    meta['access']=host_limitation(host,run) or ('no processing permission' if not rights['process'] else
                                    'reader unavailable' if not reader_allowed(run,host) else 'unsafe article path or catalog full')
                elif search.index()=='deepseek':
                    meta['access']=('native snippets only; no eligible source text' if native else deepseek_web.exclusion(run,url,domains))
                safe.append(meta)
                if run.inspect_research and rank<=search.MAX_INSPECTED_HITS:
                    policies.append({'rank':rank,'access':meta['access'],'document':meta.get('read'),
                                     'eligible':meta.get('read') in approved,'origin':doc.origin if doc else None,
                                     'title_variants':bool(meta.get('title_variants')),
                                     'fetch_eligible':bool(doc and doc.provider_fetch and meta.get('read') in approved and deepseek_web.fetch_available(run)),
                                     'description_chars':len(meta.get('description') or '')})
            run.event('discovery_filter',index=search.index(),hits=len(hits),eligible=len(approved),metadata=len(safe),
                      **({'policies':policies} if run.inspect_research else {}),
                      new_documents=len(run.documents)-start,fetch_leads=sum(list(run.documents.values())[i].provider_fetch for i in approved),
                      **({'candidates':[{k:v for k,v in item.items() if k!='description'} for item in safe[:12]]} if run.diagnostics else {}))
    record_search(run,'native_search' if native else source,query,len(hits),approved,domains)
    if source=='web' and run.product_meter and hits and not approved and search.index()=='deepseek':
        if any(isinstance(u,str) and archive_index(u) for _,u in hits):
            return [],'no eligible article; index includes archive listings. Try the native archive channel with short literal keywords'
        return [],'search returned leads but no eligible document or usable provider text; not proof of absence'
    return [],None if approved else 'no eligible article link' if hits else 'no search results'


async def check_robots(url,run):
    try:from protego import Protego
    except ImportError:raise Stop('publisher robots reader unavailable; install the declared protego dependency') from None
    host,path = urlsplit(url).hostname,urlsplit(url).path
    raw = await get(host,'/robots.txt',{},'robots',run,('text/plain',),target=url if url in run.documents else None)
    rules = raw.decode('utf-8-sig',errors='strict')
    if not re.search(r'^\s*user-agent\s*:',rules,re.I|re.M):
        raise Stop('unrecognized publisher robots policy')
    policy = Protego.parse(rules)
    product = identity(host).partition('/')[0]
    # Workers do not share a site-wide clock. Decline scheduled access rather
    # than sleeping within one worker and violating it from another.
    if (re.search(r'^\s*Content-Signal:.*ai-input\s*=\s*no',rules,re.I|re.M)
            or not policy.can_fetch(url,product) or policy.request_rate(product)
            or policy.visit_time(product) or policy.crawl_delay(product)):
        raise SourceRefusal('publisher robots policy restricts acquisition')
    return product


async def archive_search(query,run,channel,domains):
    """Navigate followed links only. Never quote, index or send the results page text."""
    import httpx
    host=ARCHIVES[channel]
    if channel not in channels(run) or domains and host not in domains:return [],'archive channel outside assigned scope'
    params={'s':query}
    target=str(httpx.URL(scheme='https',host=host,path='/',params=params))
    try:
        product=await check_robots(target,run)
        raw=await get(host,'/',params,'article',run,('text/html',),250_000)
        page=BeautifulSoup(raw,'html.parser')
        for meta in page.select('meta[name][content]'):
            if meta['name'].casefold() not in ('robots',product.casefold()):continue
            if re.search(r'\b(?:nofollow|noai|none|unavailable_after)\b',meta['content'],re.I):
                raise SourceRefusal('publisher disallows discovery navigation')
        links=[]
        for a in page.select('article h1 a[href], article h2 a[href]'):
            if 'nofollow' in [rel.casefold() for rel in a.get('rel',[])]:continue
            # noindex,follow: do not retain search result text, even as a title
            url=a['href']
            if not isinstance(url,str) or not url.startswith('https://'+host+'/'):continue
            slug=url.rstrip('/').rsplit('/',1)[-1].replace('-',' ')
            links.append((slug,url))
        leads=remember(run,links,[host]);record_search(run,channel,query,len(links),leads,[host])
        return [],None if leads else 'no usable article links in publisher search'
    except Stop as exc:
        run.web_closed.add(host)
        run.event('web_stop',provider=host,reason=str(exc),stage='discovery',refused=isinstance(exc,SourceRefusal))
        return [],str(exc)


async def original(url,run):
    host,path=urlsplit(url).hostname,urlsplit(url).path
    product=await check_robots(url,run)
    # Modern pages bundle large inert script/style payloads. Check the
    # complete response for policy flags before discarding any markup.
    # Keep the original text allowance and never parse a truncated prefix.
    wire_limit=1_048_576 if run.inspect_research else 250_000
    raw = await get(host,path,urlsplit(url).query or {},'article',run,('text/html',),wire_limit,target=url)
    page = BeautifulSoup(raw,'html.parser')
    canonical = page.select_one('link[rel~=canonical]') or page.select_one('meta[property="og:url"]')
    identity_url = canonical and (canonical.get('href') or canonical.get('content'))
    if any(restricts_quotation(m.get('content','')) for m in page.select('meta[name][content]')
           if m['name'].casefold() in ('robots',product.casefold())):
        raise SourceRefusal('page policy restricts acquisition')
    if (re.search(rb'"isAccessibleForFree"\s*:\s*"?false',raw,re.I)
            or page.select_one('[itemprop~="isAccessibleForFree" i][content="false" i]')):
        raise SourceRefusal('article indicates restricted content')
    if not identity_url or urljoin(url,identity_url)!=url:
        raise Stop('unmatched article page')
    for tag in page.select('script,style,noscript,template,nav,aside,footer,form,[hidden],[inert],[data-nosnippet],[aria-hidden=true],[style],.comments,#comments'):
        tag.decompose()
    if len(raw)>250_000 and len(page.get_text(' ',strip=True).encode())>250_000:
        raise Stop('source body too large')
    title = page.select_one('main h1,article h1,#main h1') or page.select_one('h1')
    links = title.select('a[href]') if title else []
    enclosing_link = title and title.find_parent('a',href=True)
    if enclosing_link: links.append(enclosing_link)
    if any(urljoin(url,a['href'])!=url for a in links):
        raise Stop('headline refers to a different document')
    root = title.find_parent('article') if title else None
    paragraphs_selector = 'p'
    if host==NPS and path.startswith('/places/') and page.select_one('#main .Place'):
        # Known place-record layout (og:type=website). Only the primary content
        # slot, not an identically named body inside a card, facts inset or article.
        root = None
        places = page.select('#main > .Place')
        if len(places)==1 and places[0].select(':scope > header.Place__Header h1')==[title]:
            bodies = places[0].select(':scope > div.clearfix > div.Place__Content, :scope > div.cs_control > div.clearfix > div.Place__Content')
            if len(bodies)==1 and places[0].select('.Place__Content')==bodies:
                body = bodies[0]
                secondary = 'article *, .Place__Inset, .Place__Inset *, .Place__Facts, .Place__Facts *, [role=complementary] *'
                if not body.css.match(secondary) and not body.select_one('article,h1,h2 a,h3 a'):
                    root,paragraphs_selector = body,':scope > p'
    elif host==NPS and path.startswith('/people/'):
        root = page.select_one('.Person__Content')
    elif host==NPS and page.select_one('#main .ArticleTextGroup'):
        root,paragraphs_selector = page.select_one('#main'),'.ArticleTextGroup p'
    elif not root and not page.select_one('article') and page.select_one('meta[property="og:type"][content="article" i]'):
        root = page.select_one('main,[role=main],#main')
    if not root or not title or not clean(title.get_text(' ',strip=True),200):
        raise Stop('no identifiable original article body')
    for secondary in root.select('article'): secondary.decompose()
    ps = root.select(paragraphs_selector)
    if run.inspect_research and deepseek_web.restricted_notice({'content':root.get_text(' ',strip=True)}):
        raise SourceRefusal('article carries a use restriction or restricted byline')
    links = []
    follow=not any(re.search(r'\bnofollow\b',m['content'],re.I) for m in page.select('meta[name][content]')
                   if m['name'].casefold() in ('robots',product.casefold()))
    for a in (a for p in ps if follow for a in p.select('a[href]')):
        if 'nofollow' in [rel.casefold() for rel in a.get('rel',[])]:continue
        href = a.get('href')
        if isinstance(href,str) and (href.startswith('https://') or re.fullmatch('/[a-zA-Z0-9._~/-]+',href)):
            try: links.append((a.get_text(' ',strip=True),urljoin(url,href)))
            except ValueError: continue
    remember(run,links,linked_from=list(run.documents).index(url))  # unvisited references, never evidence
    return title.get_text(' ',strip=True),[p.get_text(' ',strip=True) for p in ps]


def address_blocks(doc):
    """Give each normalized piece a stable local offset before inspection.

    One publisher paragraph can span many windows. Jumping past its paragraph
    number after seeing the first piece used to make the tail unreachable.
    """
    from .artifacts import text_blocks
    original=len(doc.blocks)
    doc.blocks=[piece for block in doc.blocks for piece in text_blocks(' '.join(block.split()))
                if piece and piece.isprintable()]
    doc.details={'paragraphs_in_original':original,'retained_chars':sum(map(len,doc.blocks)),
                 'offset_unit':'local text block'}
    if not doc.blocks:doc.failure='no usable original passage'


async def read_document(number,run,focus,seen,*,fetch=False,inspect_only=False):
    if not 0<=number<len(run.documents) or os.environ.get('BASEBALL_WEB_ENABLED')=='0':
        return [],'no such discovered document'
    doc=list(run.documents.values())[number];url=doc.url;host=urlsplit(url).hostname
    if fetch and not doc.provider_fetch:return [],'no authorized Fetch for this document'
    if not in_publishers(run,number,()):return [],'document outside requested publisher scope'
    if doc.records:return [],'select structured records by window ID'
    if doc.fetched_from in PROVIDERS and not fetch:
        if not provider_allowed(run,url,doc.fetched_from):return [],'provider evidence outside requested scope'
        return [],'select relevant provider excerpts by window ID'
    if doc.provider_fetch:
        if doc.failure:return [],doc.failure
        if not provider_allowed(run,url,DS_FETCH) or not deepseek_web.fetch_available(run):return [],'Fetch not permitted or paused'
        if doc.blocks and len(run.documents)>=(144 if run.inspect_research else 16):return [],'document catalog full'
        try:
            run.acquire()
            run.event('provider_selected',index=number,url=url)
            title,(blocks,sections,details)=await deepseek_web.fetch(run,url)
            if not blocks:raise Stop('no readable provider content')
            page=Document(title if clean(title,200) else doc.title,url,blocks,fetched_from=DS_FETCH,
                          index_published=doc.index_published,origin=doc.origin,sections=sections,details=details)
            ref=provider_slot(run,page)
            if run.inspect_research:run.event('read_result',index=number,result_document=ref,paragraphs=len(blocks),**details)
            return [],None  # only inspected window IDs may become passages
        except (Stop,OSError,ValueError) as exc:
            reason=str(exc) if isinstance(exc,Stop) else 'invalid or unavailable provider representation'
            # A failed escalation is not a fresh read, nor permission to retry.
            if doc.blocks:doc.provider_fetch=False
            else:doc.failure=reason
            if isinstance(exc,SourceRefusal) or reason=='unrecognized publisher robots policy':run.web_closed.add(host)
            run.event('read_stop',provider=host,index=number,reason=reason,refused=isinstance(exc,SourceRefusal))
            return [],reason
    if run.product_meter is not None and not original_allowed(run,url):
        return [],'original unavailable under source or processing policy'
    if doc.failure: return [],doc.failure
    if host in run.web_closed: return [],'publisher unavailable'
    if doc.blocks==[]: return [],'document unavailable'
    try:
        if doc.blocks is None or run.product_meter is None:run.acquire()
        run.event('document_selected',index=number,url=doc.url,cached=doc.blocks is not None)
        unopened = doc.blocks is None
        if unopened:
            doc.blocks=[]  # no repeated fetch of a failed/refused page
            doc.title,doc.blocks = await original(url,run)
            doc.fetched_from=url
            if inspect_only:address_blocks(doc)
        ps=[] if inspect_only else local_passages(doc,focus,seen=seen)
        if unopened and not inspect_only and not ps:doc.failure='no usable original passage'
        if run.inspect_research:run.event('read_result',index=number,paragraphs=doc.details.get('paragraphs_in_original',len(doc.blocks)),reason=doc.failure,
                                         retained_chars=sum(map(len,doc.blocks)),retained_bytes=sum(len(p.encode()) for p in doc.blocks),
                                         completeness='unknown')
        if inspect_only:return [],doc.failure
        run.event('passages',sources=[{'url':p.url,'paragraph':p.paragraph,'chars':len(p.text)} for p in ps])
        return run.retain(ps),None if ps else doc.failure or 'no additional usable article passage'
    except (Stop,ValueError) as exc:
        reason = str(exc) if isinstance(exc,Stop) else 'invalid source representation'
        if doc.blocks==[]: doc.failure = reason
        if isinstance(exc,SourceRefusal) or reason=='unrecognized publisher robots policy':
            run.web_closed.add(host)  # don't keep selecting siblings after a policy stop
        run.event('read_stop',provider=host,index=number,reason=reason,refused=isinstance(exc,SourceRefusal))
        return [],reason


def public_terms(query,native):
    return clean(query,128 if native else 160) and bool(query.strip()) and all(c.isalnum() or c in ' -.,:’\'' or native and c=='"' for c in query)


async def search_collection(query: str, run: Run, source: str, *, focus: str | None = None,domains=(),channel='index',need_content=None,inspect_only=False) -> tuple[list[Passage],str | None]:
    if source not in available(run):
        return [], 'source unavailable or disabled'
    if domains and (not all(reader_allowed(run,h) for h in domains) or source not in ('web','nps') or source=='nps' and NPS not in domains):
        return [],'publisher outside requested collection'
    selected=run.context.publisher_scope
    if selected is None and run.required_publishers:selected=run.required_publishers
    if selected is not None:
        # Restrict the original(s), not the index host. Never broaden an
        # empty intersection into the default unrestricted HTML search.
        if source=='web':
            domains=tuple(h for h in selected if (not domains or h in domains) and reader_allowed(run,h))
            if not domains:return [],'no eligible reader for the requested publisher'
        elif {'wiki':WIKI,'crossref':CROSSREF,'nps':NPS}.get(source) not in selected:
            return [],'outside requested publisher scope'
    if channel=='native_search' and (source!='web' or domains or not deepseek_web.native_available(run)):
        return [],'native discovery unavailable'
    native=source=='web' and channel in ('index','native_search') and search.index()=='deepseek'
    if not public_terms(query,native):
        if run.inspect_research:run.event('search_skipped',reason='invalid public search terms')
        return [], 'invalid public search terms'
    start,prior_searches = len(run.events),len(run.discoveries)
    try:
        run.acquire()
        if run.diagnostics or run.inspect_research:run.event('search_proposal',source=source,query=query,domains=domains,channel=channel)
        if source=='web' and channel in ARCHIVES:return await archive_search(query,run,channel,domains)
        if channel=='native_search':return await discovery(query,run,source,native=True)
        if source in ('web','nps'):
            return await discovery(query,run,source,domains,need_content=need_content)
        passages,reason = await {'wiki':wiki,'crossref':crossref}[source](query,run,focus or query)
        if inspect_only:return [],reason
        run.event('passages',sources=[{'url':p.url,'paragraph':p.paragraph,'chars':len(p.text)} for p in passages])
        return run.retain(passages),reason if passages or reason else 'retrieved document had no usable passage'
    except deepseek_web.QueryError as exc:
        run.event('query_rejected',source=source,reason=str(exc))
        return [],str(exc)
    except deepseek_web.ToolFailure as exc:
        run.event('web_stop',provider=deepseek_web.DEEPSEEK,reason=str(exc),stage='discovery',refused=False)
        return [],str(exc)
    except (Stop,UnicodeError) as exc:
        # Don't try another query/representation to get around this source's error.
        run.web_closed.add(source)
        reason = str(exc) if isinstance(exc,Stop) else 'invalid source encoding'
        stage = next((e['stage'] for e in reversed(run.events[start:]) if e['event']=='web_end'),'discovery')
        run.event('web_stop',provider=source,reason=reason,stage=stage,refused=isinstance(exc,SourceRefusal))
        for d in run.discoveries[prior_searches:]:
            for i in d.leads:
                doc = list(run.documents.values())[i]
                if doc.blocks==[]: doc.failure=stage+': '+reason
        return [],stage+': '+reason


# Navigation only. Neither scores nor index text enter semantic assessment.
_STOP = set('a an and are as at be by did do does for from how in is it of on or s that the their to was what when where which who with'.split())

def terms(text):
    return set(re.findall(r'[^\W_]+',normal(text)))


def prioritize(query,leads,run,focus,*,include_readable=False):
    """Order navigable leads, without asserting what an article establishes."""
    wanted,context = terms(query)-_STOP,terms(focus)-_STOP
    def years(text): return set(re.findall(r'\b(?:18|19|20)\d{2}\b',text))
    period = years(query) or years(focus)
    candidates = []
    for ref,label in leads.items():
        doc = list(run.documents.values())[ref]
        if (doc.blocks is not None and not include_readable) or doc.failure or urlsplit(doc.url).hostname in run.web_closed: continue
        if period and years(label) and period.isdisjoint(years(label)): continue
        # Use the slug, not the host, publication-date directory or a path like /tag/.
        path = urlsplit(doc.url).path
        if re.search(r'/(tag|category|author|page)/|/\d{4}/\d{2}/?$',path): continue
        slug = path.rstrip('/').rsplit('/',1)[-1].split('.')[0]
        words = (terms(label)|terms(slug))-_STOP
        overlap = words & wanted
        if overlap and len(overlap)>=min(2,len(wanted)):
            candidates.append((ref,overlap,words & context))
    # Terms shared by every candidate (often just the sport) discriminate poorly.
    freq=Counter(t for _,overlap,_ in candidates for t in overlap)
    return [ref for ref,*_ in sorted(candidates,key=lambda c:(-sum(1/freq[t] for t in sorted(c[1])), -len(c[2])))]


def in_publishers(run,ref,domains):
    if not 0<=ref<len(run.documents):return False
    doc=list(run.documents.values())[ref]
    if doc.records:return not domains and retrosheet.available(run)
    host=urlsplit(doc.url).hostname
    selected=run.context.publisher_scope
    return ((selected is None or host in selected) and (not run.required_publishers or host in run.required_publishers)
            and (not domains or host in domains and all(reader_allowed(run,h) for h in domains)))


async def research(query,run,source,*,focus=None,domains=()):
    """One public objective: discover, then inspect a ranked eligible original if possible."""
    focus = focus or query
    if source not in available(run): return [],'source unavailable or disabled'
    if domains and (not all(reader_allowed(run,h) for h in domains) or source not in ('web','nps') or source=='nps' and NPS not in domains):return [],'publisher outside requested collection'
    prior = next((i for i,d in enumerate(run.discoveries) if d.source==source and set(d.domains)==set(domains) and terms(d.query)==terms(query)),None)
    discovery_cost = 4 if source=='web' and search.index()=='exa' and not run.search_session else 1
    if prior is not None:
        leads = run.discoveries[prior].leads
        run.event('search_skipped',reason='already retained',search=prior)
    elif source in ('web','nps') and (run.tools_left<2 or run.web_left<discovery_cost+2):
        # Can't afford both search and open. Use the current objective against known leads.
        leads = {i:t for d in run.discoveries if d.source==source for i,t in d.leads.items()}
        run.event('search_skipped',reason='reserve original retrieval')
        if not leads: return [],'insufficient budget for discovery and original retrieval'
    else:
        ps,gap = await search_collection(query,run,source,focus=focus,domains=domains)
        if ps or gap or source not in ('web','nps'): return ps,gap
        leads = run.discoveries[-1].leads
    ranked = prioritize(query,{i:t for i,t in leads.items() if in_publishers(run,i,domains)},run,focus)
    run.event('research_selection',ranked=ranked)
    ps,gap = [],'no promising unopened article for this objective'
    for ref in ranked[:2]:
        if run.tools_left<1 or run.web_left<2: return [],'insufficient budget for original retrieval'
        ps,gap = await read_document(ref,run,focus,run.passages)
        # Only an empty/unidentifiable original merits an automatic alternative.
        # Never follow a refusal, redirect, policy stop or transport failure with a retry.
        if ps or gap not in ('no usable original passage','no identifiable original article body'): break
    return ps,gap
