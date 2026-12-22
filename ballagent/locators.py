"""Public index locators. Passing this syntax check never authorizes a network request."""
import re
from urllib.parse import urlsplit


HOST = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}')
# Bound *values* as well as keys. No arbitrary strings, redirect targets, signed
# URLs or tracking IDs. Preserve the entire query, spelling and order or decline it.
NUMBER = re.compile(r'(?:id|p|page|(?:story|article|game|player|team|sport)_?id|game_?pk|year|season|month|day)=[0-9]{1,12}',re.I|re.ASCII)
LABEL = re.compile(r'(?:date|startdate|enddate)=\d{4}-\d{2}-\d{2}|(?:team|league|lang|type|rosterType|gameType|amp)=[a-z0-9_-]{1,16}',re.I|re.ASCII)


def public_query(raw):
    pairs=raw.split('&')
    return (len(pairs)<=8 and all(NUMBER.fullmatch(p) or LABEL.fullmatch(p) for p in pairs)
            and len({p.partition('=')[0].lower() for p in pairs})==len(pairs))


def issue(url):
    if not isinstance(url,str):return 'missing URL'
    if not url.startswith(('https://','http://')):return 'unsupported URL scheme or prefix'
    # Reject before urlsplit can strip controls or normalize Unicode lookalikes.
    page,fragment,_=url.partition('#')
    base,query,params=page.partition('?')
    host,_,path=base.partition('://')[2].partition('/')
    if (len(host)>200 or not host.isascii() or not HOST.fullmatch(host.lower()) or
            host.lower().endswith(('.local','.localhost','.internal','.home.arpa','.onion','.lan'))):
        return 'invalid or unsupported URL authority'
    if len(path)>400:return 'URL path too long'
    if '%' in path:
        if re.search(r'%(?![0-9a-fA-F]{2})',path):return 'malformed URL path escape'
        return 'encoded URL path withheld'
    if not re.fullmatch(r'[A-Za-z0-9._~/-]*',path):return 'URL outside safe metadata shape'
    if query and not public_query(params):return 'URL parameters withheld'
    if fragment:return 'unsupported URL fragment'
    return None


def normalized(url):
    """Call only after issue(). Never fold or re-encode the path or query."""
    parts=urlsplit(url)
    return parts._replace(netloc=parts.hostname).geturl()


def article_path(path,query=''):
    if path in ('','/'):return bool(query) and public_query(query)
    extensions=('.htm','.html') + (('.php','.aspx') if query else ())
    return ('//' not in path and not {'.','..'}.intersection(path.split('/')) and
            (not re.search(r'\.[a-z0-9]{1,6}$',path,re.I) or path.lower().endswith(extensions)))
