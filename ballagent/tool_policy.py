"""Standalone DeepSeek tools only. Publisher and model stops are independent."""
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import json
import math
import re

from .runtime import Stop

HOST = 'api.deepseek.com'
OPERATIONS = ('search', 'fetch')
# The provider's documented account-level limits are independent. Never retry a
# send in place. A cooldown only admits a later, separately authorized operation.
REASONS = {
    'authentication': 'check the operator credential and obtain access review',
    'balance': 'operator must resolve account availability before access review',
    'restriction': 'provider restriction; operator/provider review required',
    'application_error': 'unexpected provider error; operator/provider review required',
    'rate_limit': 'rate limited', 'pause': 'provider requested a pause',
    'transient': 'temporary service failure', 'transport': 'no complete response',
    'pending': 'in flight or interrupted; usage unknown', 'representation': 'unusable representation',
    'invalid_request': 'change the request', 'document_denied': 'document rejected by Fetch security policy',
    'document_unavailable': 'no retrievable page; site policy may apply',
    'redirect': 'redirect not followed', 'empty': 'empty result', 'result': 'result',
}


def error_code(body):
    """Never retain a message, URL, arbitrary JSON or headers from an error."""
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):raise ValueError
        return obj
    try:
        error = json.loads(body, object_pairs_hook=unique)['error']
        code = error.get('code') or error.get('type')
        if isinstance(code, str) and re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_]{0,47}', code):return code
        if type(code) is int and 0 <= code < 10**8:return str(code)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):pass
    return None


def retry_at(value, now):
    value = value.strip()
    if re.fullmatch(r'[0-9]{1,9}', value):return now + int(value)
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo:return date.timestamp()
    except (ValueError, TypeError, OverflowError, OSError):pass
    return None  # an unrecognized explicit pause requires review, never a guessed expiry


def disposition(operation, status, headers, now, *, kind=None, code=None):
    # https://api-docs.deepseek.com/guides/search/ (not the chat API).
    effective = status
    # An explicit account error cannot be downgraded to a document failure.
    if kind == 'application_error' or status and status >= 400:
        account = {'authentication_error':401, 'invalid_api_key':401, 'insufficient_balance':402}
        if kind == 'application_error':
            effective = {'rate_limit_exceeded':429, 'rate_limit_error':429, 'invalid_request_error':400,
                         'internal_server_error':500}.get((code or '').lower(), status)
        if status not in (401,402,407,451):effective = account.get((code or '').lower(), effective)
    scope = operation
    if effective in (401,402,407,451):
        scope = 'account'
        kind = {401:'authentication',402:'balance'}.get(effective,'restriction')
    elif effective == 429:kind = 'rate_limit'
    elif effective == 408 or effective and effective >= 500:kind = 'transient'
    elif effective in (403,404) and operation == 'fetch':
        scope = 'document'
        kind = 'document_denied' if effective == 403 else 'document_unavailable'
    elif effective == 403:kind = 'restriction'
    elif effective and 400 <= effective < 500:scope,kind = 'request','invalid_request'
    elif effective and 300 <= effective < 400:kind = 'redirect'
    elif kind is None:kind = 'pending'
    info = dict(status=status, kind=kind, scope=scope, utc=datetime.fromtimestamp(now,UTC).isoformat(timespec='seconds'))
    if code:info['code'] = code
    if scope == 'account' or kind in ('restriction','application_error'):info['review'] = True
    wait = {'pending':60,'transport':60,'transient':30,'rate_limit':60,'representation':30}.get(kind,0)
    if wait:info['until'] = now + wait
    if 'retry-after' in headers:
        until = retry_at(headers['retry-after'],now)
        if until is None:info['review'] = True
        else:info['until'] = max(info.get('until',0),now+1,until)
        if kind == 'pending':info['kind'] = 'pause'
    return info


def limitation(info, now):
    if not info:return None
    if info.get('kind') not in REASONS:raise ValueError
    reason = REASONS[info['kind']]
    if info.get('review'):return reason if 'review' in reason else reason+'; operator review required'
    if info.get('until',0)>now:
        return reason+' until '+datetime.fromtimestamp(info['until'],UTC).isoformat(timespec='seconds')
    return None


def selected(state, operation):
    if operation not in OPERATIONS:raise Stop('invalid tool operation')
    tools = state.get('tools',{})
    # Check the entire record before writing a sibling receipt. In particular
    # a damaged account restriction must never look like an expired cooldown.
    for op,info in tools.items():
        if (op not in OPERATIONS or info.get('kind') not in REASONS
                or info.get('scope') not in (op,'account','document','request')
                or info.get('status') is not None and not 100 <= info['status'] < 600
                or not math.isfinite(info.get('until',0))):raise ValueError
        if info['kind'] in ('authentication','balance','restriction','application_error') or info['scope']=='account':
            if info.get('review') is not True:raise ValueError
        if info['kind'] in ('rate_limit','transient','pending','representation','transport','pause'):
            if not info.get('review') and 'until' not in info:raise ValueError
    return next((v for v in tools.values() if v['scope']=='account'),tools.get(operation,{}))
