"""Foreground Responses protocol. The caller owns dispatch, cancellation and settlement."""
from dataclasses import asdict
from hashlib import sha256
import json

from .runtime import Stop
from .providers import cost, matches_response, processing

URL = 'https://api.openai.com/v1/responses'


def strict_format(contract):
    """Constrain closed records natively. Keep dynamic maps on JSON mode.

    Null is the wire spelling of omission for optional fields. Only those
    sentinels are removed before application validation. Keep constraints in
    Pydantic even if they aren't in the provider schema subset.
    """
    def project(node):
        if node.get('type') == 'object' and ('properties' not in node or
                node.get('patternProperties') or node.get('additionalProperties', False) is not False):
            raise ValueError
        out = {key:node[key] for key in ('type','enum','$ref') if key in node}
        if 'const' in node:
            out['enum'] = [node['const']]
        if 'anyOf' in node:
            out['anyOf'] = [project(v) for v in node['anyOf']]
        if 'items' in node:
            out['items'] = project(node['items'])
        if '$defs' in node:
            out['$defs'] = {k:project(v) for k,v in node['$defs'].items()}
        if 'properties' in node:
            props = {}
            for k,v in node['properties'].items():
                child = project(v)
                if k not in node.get('required',[]) and {'type':'null'} not in child.get('anyOf',[]):
                    child = {'anyOf':[child,{'type':'null'}]}
                props[k] = child
            out.update(properties=props, required=list(props), additionalProperties=False)
        if not out or not any(k in out for k in ('type','anyOf','$ref')):
            raise ValueError
        return out
    try:
        schema = project(json.loads(contract))
    except ValueError:
        return {'type':'json_object'}
    return {'type':'json_schema','name':'decision','schema':schema,'strict':True}


def restore(value, contract):
    root = json.loads(contract)
    def visit(v, spec):
        if '$ref' in spec:
            spec = root['$defs'][spec['$ref'].split('/')[-1]]
        if 'anyOf' in spec and v is not None:
            choices = [s for s in spec['anyOf'] if s.get('type')!='null']
            if len(choices)==1:
                return visit(v,choices[0])
        if isinstance(v,dict) and 'properties' in spec:
            return {k:visit(x,spec['properties'].get(k,{})) for k,x in v.items()
                    if x is not None or k in spec.get('required',[]) or k not in spec['properties']}
        if isinstance(v,list):
            return [visit(x,spec.get('items',{})) for x in v]
        return v
    return visit(value,root)


def analytics_key(run, config, parameters, instructions):
    """Isolate the approved static prefix per turn, policy and effective configuration."""
    scope = [run.id, processing(), asdict(config), parameters, instructions]
    return sha256(json.dumps(scope, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def request(config, instructions, content, fmt, stream, *, parameters=None, cache_key=None):
    if isinstance(content,list):
        content = [{'type':'input_text','text':content[0]['text']}] + [
            {'type':'input_image','image_url':b['image_url']['url'],'detail':'auto'}
            for b in content[1:]]
    messages = [dict(role='user',content=content)]
    # Responses checks JSON-mode instructions inside input messages. Top-level
    # instructions alone do not satisfy that preflight on every deployment.
    options = {'mode':'explicit'}
    if cache_key is not None:
        # Sol bills top-level instructions as uncached. Only the project-owned
        # tool contract goes before this boundary. Never mark the user block.
        options['ttl'] = '30m'
        messages.insert(0,dict(role='developer',content=[
            dict(type='input_text',text=instructions,prompt_cache_breakpoint={'mode':'explicit'})]))
        header = dict(prompt_cache_key=cache_key)
    else:
        header = dict(instructions=instructions)
    if cache_key is None and fmt['type']=='json_object':
        messages.insert(0,dict(role='developer',content='Return only the requested JSON object.'))
    return json.dumps(dict(model=config.model, store=False, stream=stream,
        service_tier='default', prompt_cache_options=options, **header, input=messages,
        text={'format':fmt}, max_output_tokens=config.output, **(parameters or config.parameters())),
        ensure_ascii=False,separators=(',',':')).encode()


async def stream_response(response, run, output):
    """Process SSE incrementally. Defer prose until guarded rendering, even across split markers."""
    from .model import unique_object
    left = max(1_000_000, output*1024)
    pending = b''
    final = None
    draft = ''
    async for block in response.aiter_raw():
        left -= len(block)
        if left<0:
            raise Stop('model_response_limit')
        lines = (pending+block).split(b'\n')
        pending = lines.pop()
        for line in lines:
            line = line.rstrip(b'\r')
            if not line or line.startswith((b':',b'event:')):
                continue
            if final is not None or not line.startswith(b'data:'):
                raise Stop('invalid_model_stream')
            event = json.loads(line[5:].strip(), object_pairs_hook=unique_object)
            kind = event['type']
            if kind == 'response.output_text.delta':
                if not draft:
                    run.event('answer_token')
                draft += event['delta']
                if len(draft)>48000:
                    raise Stop('model_response_limit')
            elif kind in ('response.completed','response.incomplete','response.failed'):
                final = event['response']
                if kind != 'response.'+final['status']:
                    raise Stop('invalid_model_stream')
            elif kind == 'error':
                raise Stop('openai_stream_error')
    if pending.strip() or final is None:
        raise Stop('incomplete_model_stream')
    return final


def envelope(result, model, *, cache_enabled=False):
    """Normalize final assistant text only. No tool output or reasoning crosses this boundary."""
    if not matches_response(model, result.get('model')):
        raise Stop('unexpected_response_model')
    if result.get('service_tier','default') != 'default':
        raise Stop('unexpected_service_tier')
    usage = result['usage']
    inp, out = usage['input_tokens'],usage['output_tokens']
    details = usage.get('input_tokens_details') or {}
    cached = details.get('cached_tokens')
    # No implicit writes. A missing write count on an eligible request is
    # unknown usage. Preserve the full monetary hold, even with a usable result.
    written = details.get('cache_write_tokens',None if cache_enabled else 0)
    if 'cache_write_tokens_details' in details:
        split = details['cache_write_tokens_details']
        if (not isinstance(split,dict) or type(split.get('ttl_30m_tokens')) is not int
                or type(split.get('ttl_12h_tokens')) is not int or split['ttl_12h_tokens'] != 0
                or split['ttl_30m_tokens'] != written):
            raise Stop('invalid_model_usage')
    if any(n is not None and (type(n) is not int or not 0 <= n <= inp) for n in (written,cached)):
        raise Stop('invalid_model_usage')
    if cached is not None and written is not None:
        cost(model,inp,out,cached,written)
    status = result['status']
    if result.get('error') or status == 'failed':
        raise Stop('openai_response_failed')
    if status not in ('completed','incomplete'):
        raise Stop('invalid_model_envelope')
    cause = (result.get('incomplete_details') or {}).get('reason')
    reason = 'stop' if status=='completed' else 'length' if cause=='max_output_tokens' else 'incomplete'
    text = []
    for item in result['output']:
        if item['type']=='reasoning':
            continue
        if item['type']!='message' or item['role']!='assistant':
            raise Stop('invalid_model_output')
        if status=='completed' and item.get('status','completed')!='completed':
            raise Stop('invalid_model_output')
        for part in item['content']:
            if part['type']=='refusal':
                reason='refusal'
            elif part['type']=='output_text' and isinstance(part['text'],str):
                text.append(part['text'])
            else:
                raise Stop('invalid_model_output')
    return dict(model=result['model'],choices=[dict(finish_reason=reason,message=dict(content=''.join(text)))],
                usage=dict(prompt_tokens=inp,completion_tokens=out,total_tokens=usage['total_tokens'],
                           prompt_cache_hit_tokens=cached,cache_write_tokens=written,
                           completion_tokens_details=usage.get('output_tokens_details')))


async def failure(response):
    """Log only closed error codes. The body can echo user inputs or key fragments."""
    raw = bytearray()
    async for block in response.aiter_raw(8192):
        if len(raw)+len(block)>32768:
            break
        raw.extend(block)
    try:
        error = json.loads(raw)['error']
        code = error.get('code') or error.get('type')
        if code in ('invalid_api_key','insufficient_quota','rate_limit_exceeded','unsupported_country_region_territory'):
            return 'api_'+code
        if 'json' in str(error.get('message','')).lower() and 'input' in str(error.get('message','')).lower():
            return 'api_json_input_error'
        if code in ('model_not_found','invalid_json_schema','unsupported_parameter',
                    'unsupported_value','invalid_request_error','context_length_exceeded'):
            return 'api_'+code
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return 'http_'+str(response.status_code)
