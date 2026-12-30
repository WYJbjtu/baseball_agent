"""Read-only source transport. No caller URL, ambient proxy, redirects or retries."""
import asyncio
import ipaddress
import json
import os
import re
import socket
from time import monotonic
from urllib.parse import urlsplit

import httpx

from .runtime import Stop
from .access import allocation
from . import locators, tool_policy

# A process-local public DNS answer, independently supplied for that exact TLS name.
BRAVE='api.search.brave.com'
BRAVE_ENDPOINT=f'https://{BRAVE}/res/v1/web/search'
DEEPSEEK=tool_policy.HOST
DS_SEARCH=f'https://{DEEPSEEK}/v1/tools/search'
DS_FETCH=f'https://{DEEPSEEK}/v1/tools/fetch'
DS_SNIPPET=DS_SEARCH+'#snippet'  # provenance within this response; never an HTTP destination
# These fields can inform a scoped paraphrase, NOT the public quotation appendix.
DS_SUMMARY=DS_SEARCH+'#summary'
DS_FACT_SNIPPET=DS_SEARCH+'#display-snippet'
DS_FACT_PAGE=DS_SEARCH+'#page'
DS_NATIVE=f'https://{DEEPSEEK}/chat/completions#deepseek_web_search'
PAGE_TEXT=frozenset((DS_SEARCH,DS_FACT_PAGE,DS_FETCH))
FACTS_ONLY={DS_NATIVE:'DeepSeek native search snippet',DS_SUMMARY:'DeepSeek Search summary',DS_FACT_SNIPPET:'DeepSeek Search snippet',DS_FACT_PAGE:'DeepSeek Search page content'}
PROVIDERS={BRAVE_ENDPOINT:'Brave Search',DS_SEARCH:'DeepSeek Search content',DS_FETCH:'DeepSeek Fetch Markdown',
           DS_SNIPPET:'DeepSeek Search provider snippet (not page text)',**FACTS_ONLY}
PINS = {DEEPSEEK:'BASEBALL_DEEPSEEK_IPV4',BRAVE:'BASEBALL_BRAVE_IPV4','en.wikipedia.org':'BASEBALL_WIKI_IPV4', 'api.crossref.org':'BASEBALL_CROSSREF_IPV4',
        'developer.nps.gov':'BASEBALL_NPS_API_IPV4', 'www.nps.gov':'BASEBALL_NPS_PAGE_IPV4',
        'api.mwmbl.org':'BASEBALL_MWMBL_IPV4','mcp.exa.ai':'BASEBALL_EXA_IPV4'}


# Known automation / restricted-use notices, not a source-quality ranking.
RESTRICTED=('nytimes.com','theathletic.com','nypost.com','usatoday.com','apnews.com','ap.org',
            'mlb.com','milb.com','baseball-reference.com','sports-reference.com','fangraphs.com',
            'yahoo.com','espn.com','foxsports.com','si.com','fansided.com','bosoxinjection.com','nbcsports.com','congress.gov')
SPECIAL=(*PINS,'wikipedia.org','wikimedia.org','crossref.org','exa.ai','deepseek.com')


def under(host,roots):
    return any(host==h or host.endswith('.'+h) for h in roots)


def publishers():
    """Configured original-reader filters/pins, or the built-in examples for status and startup."""
    from .product import REVIEWED
    from .model import unique_object
    if 'BASEBALL_WEB_PUBLISHERS' not in os.environ:
        return dict.fromkeys(REVIEWED) if os.getenv('BASEBALL_WEB_ENABLED')=='1' else {}
    try:
        sites = json.loads(os.environ['BASEBALL_WEB_PUBLISHERS'],object_pairs_hook=unique_object)
        if (isinstance(sites,dict) and len(sites)<=12 and all(
                locators.HOST.fullmatch(h) and not locators.issue('https://'+h+'/')
                and (h not in PINS or h=='www.nps.gov') and h!='api.deepseek.com'
                and h not in ('wikipedia.org','wikimedia.org') and not h.endswith(('.wikipedia.org','.wikimedia.org'))
                and (v is None or isinstance(v,str) and ipaddress.IPv4Address(v).is_global)
                for h,v in sites.items())):
            return sites
    except (ValueError,RecursionError,Stop):
        pass
    return {}  # malformed config authorizes no destination


def document_policy():
    from .model import unique_object
    config=json.loads(os.getenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{}'),object_pairs_hook=unique_object)
    if not isinstance(config,dict):raise ValueError
    for host,spec in config.items():
        if (not locators.HOST.fullmatch(host) or not isinstance(spec,dict) or
                not spec.keys()<={'process','quote','conversation'} or not all(type(v) is bool for v in spec.values())):
            raise ValueError
    return config


def document_rights(host,run=None):
    """Ordinary local reading is transient. Quotation and reuse remain separate."""
    from .product import REVIEWED
    from .providers import common, research
    if common() or research() and host not in REVIEWED:
        return dict(process=False,quote=False,conversation=False)
    sites=publishers()
    dedicated=host in ('www.nps.gov','en.wikipedia.org','api.crossref.org')
    default=dedicated or host in REVIEWED and host in sites
    rights=dict(process=default,quote=default,conversation=default)
    try:
        config=document_policy()
        if run and run.inspect_research and host and not locators.issue('https://'+host+'/'):
            if os.getenv('BASEBALL_DISCOVERY_ONLY')=='1' or os.getenv('BASEBALL_WEB_ENABLED')!='1':
                return dict.fromkeys(rights,False)
            if ('BASEBALL_WEB_PUBLISHERS' not in os.environ or host in sites) and not under(host,(*RESTRICTED,*SPECIAL)):
                rights['process']=True
        if host in config:
            eligible=rights['process'] or host in sites
            rights={k:eligible and config[host].get(k,False) for k in rights}
        elif host and under(host,(h for h,spec in config.items() if not spec.get('process'))):
            return dict.fromkeys(rights,False)
    except (ValueError,RecursionError,Stop):return dict.fromkeys(rights,False)
    return rights


def facts_only(run, passage):
    """Apply the same publication rights to inspected windows and citations."""
    from .deepseek_web import content_hosts
    from .retrosheet import SOURCE
    source=passage.fetched_from
    if passage.knowledge or not source or source==SOURCE:return False
    if source in FACTS_ONLY:return True
    if source==DS_FETCH:return urlsplit(passage.url).hostname not in content_hosts()
    if source in PROVIDERS or not run.product_meter:return False
    return not document_rights(urlsplit(source).hostname,run)['quote']


def restricts_quotation(value):
    # Do not try to allocate a publisher's snippet allowance across model turns.
    return re.search(r'\b(?:noai|noindex|nosnippet|none|unavailable_after)\b|\bmax-snippet\s*:\s*\d+',value,re.I)


class SourceRefusal(Stop):
    """Explicit restriction, not an empty search or bad representation."""


def identity(host):
    product = os.environ.get('BASEBALL_WEB_APP','BaseballAgentBot/0.2')
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{1,49}/[0-9][A-Za-z0-9.~-]{0,19}', product):
        raise Stop('invalid public application name/version')
    contact = os.environ.get('BASEBALL_WEB_CONTACT')
    if host == 'en.wikipedia.org':
        contact = os.environ.get('BASEBALL_WIKI_CONTACT',contact)
        if not contact:
            raise Stop('Wikimedia needs a configured public operator contact')
    if contact is None:
        return product
    if len(contact)>180 or not re.fullmatch(r'(?:[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/[\w./~-]*)?)', contact, re.ASCII):
        raise Stop('invalid public operator contact')
    return f'{product} ({contact})'


def selected_target(run,host,target,path,params,stage):
    """Bind dynamic HTTPS requests to an exact, already selected document.

    A Fetch lead permits only the robots GET, never a direct article GET.
    """
    from . import deepseek_web, web
    if not run.product_meter or locators.issue(target) or not target.startswith('https://'):return False
    if run.index_leads.get(target,{}).get('restricted'):return False
    parts=urlsplit(target)
    if parts.hostname!=host or not locators.article_path(parts.path,parts.query):return False
    robots=stage=='robots' and path=='/robots.txt' and not params
    if target in run.provider_refs:
        doc=list(run.documents.values())[run.provider_refs[target]]
        return (robots and doc.url==target and doc.provider_fetch and not doc.failure and
                target in run.context.fetch_attempts and deepseek_web.allowed(run,target))
    doc=run.documents.get(target)
    return (doc is not None and doc.url==target and not doc.provider_fetch and not doc.failure and
            web.original_allowed(run,target) and
            (robots or stage=='article' and path==parts.path and params==(parts.query or {})))


async def get(host, path, params, stage, run, types, cap=100_000, *, rpc=None, target=None):
    from .providers import common
    if common() or run.rag_campaign is not None:
        raise Stop('local campaign source disabled')
    sites = publishers()
    if host==DEEPSEEK:raise Stop('use the authorized DeepSeek research tools')
    if host in run.web_closed:raise Stop('source unavailable')
    if target is not None and run.product_meter:
        if not selected_target(run,host,target,path,params,stage):raise Stop('outside selected research document')
        sites.setdefault(host,None)
    if host not in PINS and (host not in sites or stage not in ('article','robots')):
        raise Stop('source unavailable or not approved')
    if host==BRAVE and (run.product_meter is None or os.getenv('BASEBALL_SEARCH_INDEX')!='brave' or
                        path!='/res/v1/web/search' or stage!='discovery' or not re.fullmatch('[a-zA-Z0-9._-]{1,256}',os.getenv('BASEBALL_BRAVE_API_KEY',''))):
        raise Stop('Brave Web Search needs an operator-configured subscription key and selected route')
    if rpc is not None and (host!='mcp.exa.ai' or path!='/mcp'):
        raise Stop('unexpected search destination')
    ua = identity(host)
    if run.product_meter is not None and not sites.get(host) and not os.environ.get(PINS.get(host,'')):
        from .product import verified_pin
        # Expired local configuration isn't an interrupted provider attempt. Still
        # resolve/validate the actual connection address at the existing wire boundary.
        pin=verified_pin(host)
        if pin:sites={**sites,host:pin}
    run.outbound()
    run.acquisition_time()
    if run.web_left <= 0:
        raise Stop('web budget exhausted')
    try:
        async with allocation(host,run) as observe:
            body=await _get(host,path,params,stage,run,types,cap,rpc,sites,ua,observe)
            if host==BRAVE:
                # A success status carrying a provider rejection is not a zero-hit
                # search. Keep the hold in the same per-origin allocation.
                try:result=json.loads(body)
                except (ValueError,RecursionError):result=None
                if not isinstance(result,dict) or result.get('type')=='ErrorResponse' or 'error' in result:
                    observe(200,{},application_hold=True)
                    raise SourceRefusal('invalid provider response; operator review required')
            return body
    except OSError:raise Stop('shared source allocation unavailable') from None


async def _get(host,path,params,stage,run,types,cap,rpc,sites,ua,observe):
    from .providers import common
    if common() or run.rag_campaign is not None:
        raise Stop('local campaign source disabled')
    run.outbound()
    run.web_left -= 1  # includes a failed resolution; never refund or retry
    t = monotonic()
    run.event('web_resolve',provider=host,stage=stage)
    try:
        async with asyncio.timeout(min(25. if host==DEEPSEEK else 7., run.acquisition_time())):
            pin = os.environ.get(PINS[host]) if host in PINS else None
            if pin is None:pin=sites.get(host)
            if pin is None and host in run.context.source_addresses:
                ips=[ipaddress.ip_address(run.context.source_addresses[host])]
                run.event('web_pin',provider=host,stage=stage)
            elif pin is None:
                infos = await asyncio.get_running_loop().getaddrinfo(host,443,type=socket.SOCK_STREAM)
                ips = [ipaddress.ip_address(i[4][0]) for i in infos]
                # Same pre-connection check as startup, only on a selected local
                # article's robots request. Never resolve an entire search result set.
                if (stage=='robots' and run.inspect_research and host in sites
                        and os.getenv('BASEBALL_CONFIRM_FAKE_IP','1')=='1' and ips):
                    from .addresses import FAKE, confirm_name
                    if all(ip in FAKE for ip in ips):
                        try:ips=[ipaddress.IPv4Address(await asyncio.to_thread(confirm_name,host))]
                        except (ValueError,KeyError,TypeError,AttributeError,RecursionError,httpx.HTTPError,OSError):
                            raise Stop('public address confirmation unavailable') from None
                        run.event('web_confirmation',provider=host,stage=stage)
            else:
                try:
                    ips = [ipaddress.IPv4Address(pin)]
                except ValueError:
                    raise Stop('invalid source IPv4 pin') from None
                run.event('web_pin',provider=host,stage=stage)
            if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved or
                              (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo)) for ip in ips):
                raise Stop('source address not permitted')
            if stage=='robots' and run.inspect_research and host in sites:
                run.context.source_addresses[host]=str(ips[0])
            if isinstance(params,str):
                from .locators import public_query
                if stage!='article' or host not in sites or not public_query(params):raise Stop('unsupported article query')
                url=httpx.URL(scheme='https',host=str(ips[0]),path=path,query=params.encode('ascii'))
            else:url = httpx.URL(scheme='https',host=str(ips[0]),path=path,params=params)
            headers = {'Host':host,'User-Agent':ua,'Accept':', '.join(types),'Accept-Encoding':'identity'}
            if host==BRAVE:
                headers['X-Subscription-Token']=os.environ['BASEBALL_BRAVE_API_KEY']
            if host == 'developer.nps.gov':
                key = os.environ.get('BASEBALL_NPS_API_KEY','')
                if not re.fullmatch('[a-zA-Z0-9_-]{1,128}',key):
                    raise Stop('NPS requires a configured API key')
                headers['X-Api-Key'] = key
            if host==DEEPSEEK:
                from .deepseek_web import enabled
                if (not enabled() or not run.product_meter or run.strict_campaign or not rpc or params or
                        (path,stage) not in (('/v1/tools/search','discovery'),('/v1/tools/fetch','provider_fetch'))):
                    raise Stop('unauthorized DeepSeek research request')
                headers.update({'Content-Type':'application/json','Authorization':'Bearer '+os.environ['DEEPSEEK_API_KEY']})
            elif rpc is not None:
                headers.update({'Content-Type':'application/json','MCP-Protocol-Version':'2025-03-26'})
                if run.search_session:
                    headers['Mcp-Session-Id'] = run.search_session
            async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=22. if host==DEEPSEEK else 5.) as http:
                run.outbound()
                run.event('web_send',stage=stage,provider=host)
                async with http.stream('POST' if rpc else 'GET',url,json=rpc,extensions={'sni_hostname':host},headers=headers) as r:
                    observe(r.status_code,r.headers)
                    run.event('web_status',stage=stage,provider=host,status=r.status_code)
                    if host==DEEPSEEK and r.status_code!=200:
                        # The status/hold is already durable. Read *only* a bounded
                        # JSON error code, never propagate the message or raw body.
                        if (r.headers.get('content-type','').partition(';')[0].strip().lower()=='application/json'
                                and r.headers.get('content-encoding','identity')=='identity'):
                            data=bytearray()
                            async for part in r.aiter_raw(2048):
                                if len(data)+len(part)>8192:break
                                data.extend(part)
                            else:
                                if code:=tool_policy.error_code(data):observe(r.status_code,r.headers,code=code)
                        raise Stop('DeepSeek tool HTTP failure')
                    if r.status_code==200 and 'retry-after' in r.headers:raise SourceRefusal('provider requested pause')
                    if rpc and rpc.get('method')=='notifications/initialized' and r.status_code in (200,202):
                        # A notification has no RPC result. Only an empty 202
                        # acknowledges it. An unexpected body could be a denial.
                        if r.status_code==202:
                            if r.is_stream_consumed:
                                if not r.content:return b''
                            else:
                                async for part in r.aiter_raw(1024):
                                    if part:break
                                else:return b''
                        raise SourceRefusal('unexpected index acknowledgement; held pending operator check')
                    if r.status_code != 200:
                        reason = {401:'authentication required',402:'billing restriction',403:'source refused access',
                                  429:'source rate limit',451:'unavailable for legal reasons'}.get(r.status_code,'redirect not followed' if r.is_redirect else 'source HTTP failure')
                        error = SourceRefusal if r.status_code in (401,402,403,407,429,451) or 'retry-after' in r.headers else Stop
                        if error is SourceRefusal:
                            run.web_closed.add(host)
                            run.event('web_stop',provider=host,reason=reason,stage=stage,refused=True)
                        raise error(f'{reason} (HTTP {r.status_code})')
                    if rpc and rpc.get('method')=='initialize':
                        sid = r.headers.get('mcp-session-id','')
                        if not re.fullmatch(r'[!-~]{1,256}',sid): raise Stop('invalid search session')
                        run.search_session = sid
                    if stage=='article' and (restricts_quotation(r.headers.get('X-Robots-Tag','')) or
                                             re.search(r'\bnofollow\b',r.headers.get('X-Robots-Tag',''),re.I)):
                        raise SourceRefusal('page policy restricts acquisition')
                    if r.headers.get('content-type','').partition(';')[0].strip().lower() not in types or r.headers.get('content-encoding','identity').lower()!='identity':
                        raise Stop('unexpected source representation')
                    data = bytearray()
                    async for part in r.aiter_raw(8192):
                        if len(data)+len(part)>cap:
                            raise Stop('source body too large')
                        data.extend(part)
                    return bytes(data)
    except socket.gaierror:
        raise Stop('source DNS unavailable') from None
    except (TimeoutError,httpx.HTTPError,OSError):
        raise Stop('source transport unavailable') from None
    finally:
        run.event('web_end',stage=stage,provider=host,latency_ms=round((monotonic()-t)*1000))
