"""Confirm public addresses for startup routes or a selected document, never a synthetic IP."""
import ipaddress
import json
import os
from pathlib import Path
import socket
import tempfile
import time

import httpx

from . import access, product, search
from .runtime import Stop
from .source_http import PINS, publishers

FAKE = ipaddress.IPv4Network('198.18.0.0/15')


def reviewed_hosts(closed=()):
    sites=publishers();index=search.index()
    if os.getenv('BASEBALL_WEB_ENABLED')!='1' or not index or 'web' in closed:return []
    if index=='brave' and not os.getenv('BASEBALL_BRAVE_API_KEY'):return []
    endpoint=search.ENDPOINTS[index]
    def permitted(h):return h not in closed and not access.receipt(h).get('held')
    hosts=[h for h in product.REVIEWED if h in sites and permitted(h)]
    if index=='deepseek':hosts.extend(h for h in search.deepseek_web.content_hosts(preflight=True) if permitted(h))
    return [endpoint,*hosts] if permitted(endpoint) else []


def public_answer(data, host):
    if data.get('Status')!=0 or data.get('TC'):raise ValueError('incomplete DNS answer')
    name=host;records=data['Answer']
    for _ in range(8):
        rows=[r for r in records if r['name'].lower().rstrip('.')==name]
        ips=[ipaddress.IPv4Address(r['data']) for r in rows if r['type']==1]
        if ips and all(ip.is_global and not ip.is_multicast and not ip.is_reserved for ip in ips):return str(ips[0])
        aliases=[r['data'].lower().rstrip('.') for r in rows if r['type']==5]
        if ips or len(aliases)!=1:break
        name=aliases[0]
    raise ValueError('no verified public IPv4 answer for exact name')


def confirm_name(host):
    """One fixed TLS resolver, no alternate endpoint, retries or local address exception."""
    with httpx.Client(trust_env=False,follow_redirects=False,timeout=5) as client:
        with client.stream('GET','https://1.1.1.1/dns-query',params={'name':host,'type':'A'},
                           headers={'Accept':'application/dns-json','Accept-Encoding':'identity'}) as r:
            r.raise_for_status();raw=bytearray()
            if 'retry-after' in r.headers or r.headers.get('content-encoding','identity')!='identity':raise ValueError('unexpected resolver response')
            for chunk in r.iter_raw(2048):
                if len(raw)+len(chunk)>20000:raise ValueError('oversized DNS response')
                raw.extend(chunk)
            return public_answer(json.loads(raw),host)


def confirm(hosts):
    addresses={}
    for host in hosts:
        if host not in reviewed_hosts():raise Stop('origin no longer eligible for confirmation')
        addresses[host]=confirm_name(host)
    return addresses


def save(addresses, drop=()):
    try:previous=product.address_file()
    except FileNotFoundError:previous={}
    expiry=time.time()+3600
    merged={h:v for h,v in previous.get('addresses',{}).items() if h not in drop}
    expiries={h:previous.get('expiries',{}).get(h,previous.get('expires',0)) for h in merged}
    merged.update(addresses);expiries.update(dict.fromkeys(addresses,expiry))
    root=product.directory();fd,path=tempfile.mkstemp(dir=root,prefix='.addresses-')
    try:
        with os.fdopen(fd,'w') as f:json.dump({'expires':min(expiries.values(),default=expiry),'expiries':expiries,'addresses':merged},f)
        os.replace(path,root/'verified-addresses.json')
    finally:Path(path).unlink(missing_ok=True)


def prepare(closed):
    """Preflight before source traffic, never a retry/fallback after source failure."""
    if os.getenv('BASEBALL_CONFIRM_FAKE_IP','1')!='1':return
    sites=publishers()
    hosts=[h for h in reviewed_hosts(closed) if not sites.get(h) and not os.getenv(PINS.get(h,''))]
    if not hosts:return
    needed=[];public=[]
    try:
        for h in hosts:
            stale=False
            try:
                if product.verified_pin(h,min_validity=360):continue
            except Stop as exc:
                if 'expired' not in str(exc):raise
                stale=True
            ips=[ipaddress.ip_address(i[4][0]) for i in socket.getaddrinfo(h,443,type=socket.SOCK_STREAM)]
            if ips and all(ip in FAKE for ip in ips):needed.append(h)
            elif ips and stale and all(ip.is_global and not ip.is_multicast and not ip.is_reserved for ip in ips):public.append(h)
            elif not ips or not all(ip.is_global and not ip.is_multicast and not ip.is_reserved for ip in ips):closed.add(h)
        if needed or public:save(confirm(needed) if needed else {},public)
        if needed:
            print(f'Confirmed public TLS addresses for {len(needed)} reviewed Fake-IP names (one hour).',flush=True)
    except (Stop,OSError,httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError):
        # No connection to an unconfirmed address, no resolver retry in this service.
        closed.update(hosts)
        print('Address confirmation unavailable; affected research origins closed for this session.',flush=True)
