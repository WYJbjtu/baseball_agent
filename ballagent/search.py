"""General discovery. Only an explicitly licensed provider may return attributable evidence."""
import json
import os
import re
from urllib.parse import urlsplit

from .runtime import Document, Stop
from . import deepseek_web, locators
from .source_http import BRAVE, BRAVE_ENDPOINT, DEEPSEEK, SourceRefusal, get, publishers


ENDPOINTS={'mwmbl':'api.mwmbl.org','exa':'mcp.exa.ai','brave':BRAVE,'deepseek':DEEPSEEK}
MAX_INSPECTED_HITS=50  # per response; DeepSeek rejects larger envelopes outright


def licensed():
    return index()=='brave' and os.getenv('BASEBALL_BRAVE_EVIDENCE')=='1' and bool(os.getenv('BASEBALL_BRAVE_API_KEY'))


def index():
    name = os.environ.get('BASEBALL_SEARCH_INDEX','mwmbl')
    if name=='deepseek':
        # A separate HTML reader filter is not a prerequisite for standalone discovery.
        return name if deepseek_web.enabled() else None
    general=os.getenv('BASEBALL_WEB_ENABLED')=='1' and 'BASEBALL_WEB_PUBLISHERS' not in os.environ
    return name if name in ENDPOINTS and (general or publishers() or os.getenv('BASEBALL_DISCOVERY_ONLY')=='1') else None


async def exa(query,run,domains=()):
    # A fixed search method, not an MCP client/tool bridge exposed to Planner.
    tool = 'web_search_advanced_exa'
    async def rpc(method,params,seq):
        req = {'jsonrpc':'2.0','method':method,'params':params}
        if seq: req['id'] = seq
        raw = await get('mcp.exa.ai','/mcp',{'tools':tool},'discovery' if method=='tools/call' else 'index_session',
                        run,('application/json','text/event-stream'),rpc=req)
        if not seq: return
        # Stateless, bounded response, no reconnect or server-initiated methods.
        for part in ([raw] if raw.lstrip().startswith(b'{') else [l[5:] for l in raw.splitlines() if l.startswith(b'data:')]):
            obj = json.loads(part)
            if isinstance(obj,dict) and obj.get('jsonrpc')=='2.0' and obj.get('id')==seq:
                if 'error' in obj:
                    raise SourceRefusal('index returned a search RPC error; held pending operator check')
                if isinstance(obj.get('result'),dict): return obj['result']
        raise Stop('invalid search RPC response')
    if not run.search_session:
        info = await rpc('initialize',{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'BaseballAgent','version':'0.2'}},1)
        if info.get('protocolVersion')!='2025-03-26': raise Stop('unsupported search protocol')
        await rpc('notifications/initialized',{},None)
        tools = (await rpc('tools/list',{},2)).get('tools')
        if not isinstance(tools,list) or not any(isinstance(t,dict) and t.get('name')==tool for t in tools):
            raise Stop('search tool unavailable')
    reply = await rpc('tools/call',{'name':tool,'arguments':{'query':query,'numResults':6,
                      **({'includeDomains':list(domains)} if domains else {}),'textMaxCharacters':1,'enableHighlights':False,
                      'enableSummary':False,'maxAgeHours':-1}},3)
    blocks = reply.get('content')
    if reply.get('isError'):
        raise SourceRefusal('index reported a tool error; held pending operator check')
    if not isinstance(blocks,list) or len(blocks)!=1 or not isinstance(blocks[0],dict):
        raise Stop('general search failed')
    record = json.loads(blocks[0].get('text',''))
    return record.get('results') if isinstance(record,dict) else None


def metadata_issue(title,url,domains):
    if not isinstance(title,str) or not title.strip() or len(title)>200 or not title.isprintable():return 'missing, unsafe or long title'
    if issue:=locators.issue(url):return issue
    if domains and urlsplit(url).hostname not in domains:return 'outside requested publisher scope'
    return None


def ranking(hit,provider):
    published=hit.get('publishedDate')
    if provider!='deepseek':
        return {'published':published if re.fullmatch(r'\d{4}-\d{2}-\d{2}(T[0-9:.+Z-]{1,24})?',str(published)) else None}
    fields={'published':deepseek_web.publication(hit.get('date'))}
    for key,low,high in [('rerank_score',0,3),('authority',-1,4)]:
        value=hit.get(key)
        if type(value) in (int,float) and low<=value<=high:fields[key]=value
    return fields


async def discover(query,run,domains=(),*,native=False,need_content=None):
    try:
        if index()=='exa':
            hits = await exa(query,run,domains)
        elif index()=='mwmbl':
            hits = json.loads(await get('api.mwmbl.org','/api/v1/search/',{'s':query},'discovery',run,('application/json',)))
        elif index()=='deepseek':
            hits=await deepseek_web.search(query,run,domains,native=native,need_content=need_content)
        elif index()=='brave':
            params={'q':query,'count':8,'text_decorations':'false','result_filter':'web'}
            if licensed():params['extra_snippets']='true'
            response=json.loads(await get(BRAVE,'/res/v1/web/search',params,'discovery',run,('application/json',)))
            if not isinstance(response,dict) or response.get('type')=='ErrorResponse' or 'error' in response:
                raise SourceRefusal('search provider reported an error; operator review required')
            block=response.get('web') or {}
            hits=block.get('results',[]) if isinstance(block,dict) else None
        else: raise Stop('general search not configured')
        if not isinstance(hits,list): raise Stop('invalid discovery response')
        out = [];run.title_hints.clear();provider=index()
        for rank,hit in enumerate(hits,1):
            if not isinstance(hit,dict):
                if not run.product_meter:continue
                hit={}  # preserve provider rank, no usable metadata
            title = hit.get('title')
            if provider=='mwmbl' and isinstance(title,list):  # Mwmbl title segments; deliberately discard extract
                title = ''.join(t['value'] for t in title if isinstance(t,dict) and isinstance(t.get('value'),str))
            url=hit.get('url')
            if provider=='deepseek' and isinstance(url,str):
                # Observed DeepSeek passage locators: #1, #content#1, #17#19#17.
                # Only drop this inert suffix. The base still needs every usual
                # scheme, path, publisher, policy and permission check.
                root,_,fragment=url.partition('#')
                if re.fullmatch(r'(?:content#)?[0-9]{1,6}(?:#[0-9]{1,6}){0,7}',fragment):url=root
            if not locators.issue(url):url=locators.normalized(url)
            out.append((title,url))
            if run.product_meter is not None:
                issue=metadata_issue(title,url,domains)
                scores=ranking(hit,provider)
                if rank<=MAX_INSPECTED_HITS and (run.inspect_research or run.diagnostics):
                    from .research_inspector import record_hit
                    record_hit(run,rank,hit,title,url,issue,scores)
                if issue and provider=='deepseek' and not domains and run.context.publisher_scope is None and not run.required_publishers:
                    # Unsupported locator ≠ unusable search vocabulary. Keep
                    # only uncredentialed HTTPS title/domain hints, never a
                    # modified target. They cannot acquire a document ID.
                    host=re.match(r'https://([a-zA-Z0-9.-]{1,200})(?=/)',url) if isinstance(url,str) else None
                    if (host and deepseek_web.HOST.fullmatch(host[1].lower()) and isinstance(title,str)
                            and not metadata_issue(title,'https://'+host[1]+'/',()) and len(run.title_hints)<6):
                        from .research_inspector import scrub
                        run.title_hints.append(scrub({'host':host[1].lower(),'title':title,'search':len(run.discoveries),
                            'rank':rank,**scores,'access':'title only; '+issue}))
                if not issue:
                    # Order the navigation view by the most recent query, even
                    # for a repeat hit. Never evict the identity of a Fetch lead.
                    previous=run.index_leads.pop(url,None)
                    if len(run.index_leads)>=160:
                        old=next((u for u in run.index_leads if u not in run.documents),None)
                        if old:run.index_leads.pop(old)
                    run.index_leads[url]={'title':title,'url':url,'host':urlsplit(url).hostname,'provider':provider,
                        'search':len(run.discoveries),'rank':rank,**scores,
                        'description':None,'access':'discovery only; no eligible original'}
                    meta=run.index_leads[url]
                    if previous and (previous['title']!=title or previous.get('title_variants')):meta['title_variants']=True
                    if deepseek_web.restricted_notice(hit) or previous and previous.get('restricted'):
                        meta['restricted']=True;run.provider_candidates.pop(url,None)
                        continue
                    if provider=='deepseek' and not domains:
                        if candidate:=deepseek_web.representation(run,url,hit,meta,native=native):
                            if deepseek_web.fetch_paths() is None and meta['host'] in deepseek_web.content_hosts() and deepseek_web.allowed(run,url):
                                summary=hit.get('summary') or hit.get('snippet')
                                if isinstance(summary,str):
                                    description=' '.join(summary.split())[:800]
                                    if description.isprintable():meta['description']=description
                            prior=run.provider_candidates.get(url)
                            if not prior or candidate.quality()>=prior.quality():run.provider_candidates[url]=candidate
                    if licensed() and not domains:
                        # Transient only. Text may be read via its own matched source
                        # record, never as the body of an independently opened page.
                        extra=hit.get('extra_snippets')
                        snippets=[hit.get('description'),*(extra[:3] if isinstance(extra,list) else [])]
                        blocks=list(dict.fromkeys(t for t in snippets if isinstance(t,str) and t.isprintable() and 20<=len(t)<=650 and '<' not in t and '>' not in t))
                        if blocks:run.provider_candidates[url]=Document(title,url,blocks,fetched_from=BRAVE_ENDPOINT,
                            index_published=meta.get('published'),origin=(meta['search'],rank))
        return out
    except (ValueError,TypeError,RecursionError):
        raise Stop('invalid discovery response') from None
