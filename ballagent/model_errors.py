"""Safe model diagnostics. Provider messages, headers and exception text stay off the trace."""
import asyncio
import json

import httpx

from .runtime import Stop


# Even a short, well-formed identifier can be an echoed key, prompt or evidence.
# Keep code and type distinct. Never derive a provider code from a status or message.
_IDENTIFIERS = frozenset("""
    authentication_error invalid_api_key insufficient_balance insufficient_quota
    permission_denied permission_error unsupported_country_region_territory
    invalid_request invalid_request_error invalid_parameter invalid_parameters bad_request
    invalid_json invalid_json_schema invalid_request_body invalid_format
    unsupported_parameter unsupported_value model_not_found context_length_exceeded
    content_filter content_policy_violation rate_limit_exceeded rate_limit_error
    rate_limit_reached too_many_requests server_error internal_error internal_server_error
    service_unavailable overloaded_error engine_overloaded model_overloaded server_busy
    api_error timeout request_timeout
""".split())


def provider_fields(error):
    if not isinstance(error, dict):
        return {}
    return {'provider_'+key: value for key in ('code', 'type')
            if isinstance(value := error.get(key), str) and value in _IDENTIFIERS}


async def _read_error(response):
    from .model import unique_object
    if response.status_code == 200 or response.headers.get('content-encoding', 'identity') != 'identity':
        return {}
    raw = bytearray()
    if response.is_stream_consumed:
        raw = response.content
    else:
        async for block in response.aiter_raw(8192):
            if len(raw) + len(block) > 32768:
                return {}
            raw.extend(block)
    if len(raw) <= 32768:
        body = json.loads(raw, object_pairs_hook=unique_object)
        if isinstance(body, dict) and isinstance(body.get('error'), dict):
            return body['error']
    return {}


async def record_http(run, role, response, *, classify=None):
    """A missing, malformed or interrupted error body cannot undo a known HTTP status."""
    run.restricted = True
    error = {}
    try:
        # DeepSeek previously stopped at headers. Bound the optional diagnostics
        # independently, inside the original request deadline. No second send.
        async with asyncio.timeout(None if classify else 1):
            error = await _read_error(response)
    except (Stop, ValueError, RecursionError, httpx.HTTPError, httpx.StreamError, OSError):
        pass
    finally:
        fields = provider_fields(error)
        if classify:
            fields['code'] = classify(response.status_code, error)
        run.event('http_status', role=role, status=response.status_code, **fields)
    return fields.get('code')


def transport_kind(exc):
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return 'timeout'
    if isinstance(exc, (httpx.NetworkError, httpx.ProxyError, ConnectionError)):
        return 'connection'
    return 'transport'


def diagnostic(event):
    """The same fixed fields for the accounting summary and the browser."""
    status = event.get('status')
    if event['event'] == 'transport_error':
        reason = event.get('reason')
        result = {'kind': reason if reason in ('connection', 'timeout') else 'transport'}
    elif event['event'] in ('http_status', 'provider_error'):
        result = {'kind': 'provider' if event['event'] == 'provider_error' or status == 200 else 'http'}
        result.update(provider_fields(dict(code=event.get('provider_code'), type=event.get('provider_type'))))
    else:
        return None
    if type(status) is int and 100 <= status <= 599:
        result['http_status'] = status
    return result
