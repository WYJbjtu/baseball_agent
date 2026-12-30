"""Fixed, credential-scoped TLS destinations. No SDK retries or redirects."""
import asyncio
import json
import os
import re
from time import monotonic, time
from datetime import timedelta
from contextlib import asynccontextmanager
from functools import lru_cache

import httpx
from pydantic import ValidationError

from .runtime import Run, Stop
from . import model_errors, providers, responses
from .role_settings import invocation, settings

URL = 'https://api.deepseek.com/chat/completions'
MODEL = 'deepseek-flash'
OUTPUT = 650


class FinalizationReserve(Stop):
    """Local capacity stop, before sending or at a metered phase boundary."""


class ResponseSchemaError(Stop):
    """Completed response, unusable role decision (not a transport retry)."""


class GenerationExhausted(ResponseSchemaError):
    """A settled length or reasoning-only stop. Never execute partial content."""


def unique_object(pairs):
    obj = {}
    for name, value in pairs:
        if name in obj:
            raise Stop('ambiguous_model_json')
        obj[name] = value
    return obj


@asynccontextmanager
async def wire_window(timer, run, role):
    """Interrupt discretionary generation only. Never retry an ambiguous wire."""
    async def watch():
        while not run.finishing():await asyncio.sleep(.08)
        # A review in flight may finish in its protected portion of the window.
        # Acquisition, in contrast, must yield to finalization immediately.
        remaining=max(0,run.role_seconds('judge')) if role=='judge' else 0
        if not timer.expired():timer.reschedule(min(timer.when(),asyncio.get_running_loop().time()+remaining))
    async with timer:
        task=None
        if run.finish_signal is not None and role!='composer':
            task=asyncio.create_task(watch())
        try:yield
        finally:
            if task:task.cancel()


@lru_cache(maxsize=32)
def role_contract(schema, product):
    """Immutable wire schema and stable system prefix, never user data."""
    contract=schema.model_json_schema()
    if not product:
        # The historical bounded campaign has no workspace authoring or objective controls.
        for key in ('updates','reviews','unresolved','addressed'):
            contract.get('properties',{}).pop(key,None)
        for name in ('Contribution','ResearchReview'):
            contract.get('$defs',{}).pop(name,None)
    if product and schema.__name__ in ('Acquisitions','Strategy','Assignment'):
        for field in ('pick','lookups','rank','after_pick','focus','revisit','search','source'):
            contract['properties'].pop(field,None)
        contract['$defs']={k:v for k,v in contract.get('$defs',{}).items() if k in ('KnowledgeQuery','PlanningContext','SupportingGoal','Contribution')}
        if schema.__name__ in ('Strategy','Assignment'):
            props=contract['properties']
            contract['properties']={k:props[k] for k in ('approach','deliverable','updates','supporting','retire_goals','reinterpret','retrieve','use_history','analysis','independent_outcome','research','knowledge','research_first','strategy','read','publishers','no_alternative') if k in props}
    def compact(v):
        if isinstance(v,dict):return {k:compact(x) for k,x in v.items() if k!='title' or not isinstance(x,str)}
        if isinstance(v,list):return [compact(x) for x in v]
        return v
    contract=compact(contract)
    fields=set(schema.model_fields)
    for item in contract.get('$defs',{}).values():fields.update(item.get('properties',{}))
    return json.dumps(contract,separators=(',',':')),frozenset(fields)


def has_room(run, role, body_bytes):
    reserve={'judge':0,'composer':0,'orchestrator':1 if run.assessment else 2,
             'planner':2 if run.role_calls else 0}.get(role,3)
    if run.product_meter is not None:return True  # product is bounded by work, context size and wall clock
    return run.sends_left>reserve and body_bytes+512+OUTPUT+reserve*6900<=run.tokens_left


def revision_room(run):
    # A later Planner sees the evidence and state in addition to the request.
    # Don't propose an optional revision if even its last payload wouldn't fit.
    last=next((e['bytes'] for e in reversed(run.events) if e['event']=='model_send' and e.get('role')=='planner'),0)
    return not last or has_room(run,'planner',last)


def user_content(run, role, data, slots):
    """Keep raster bytes out of prompts, state events and text-token accounting."""
    from .knowledge_runtime import inspect_task
    images=[]; blocks=[]; seen=set()
    for ref in data.get('visual_refs',[]) if slots else ():
        if len(images)==slots:break
        item=inspect_task(run,ref,role,visual=True)
        if not item:continue
        meta,png=item
        if meta['sha256'] in seen:continue
        seen.add(meta['sha256']);images.append(meta)
        blocks.append({'type':'image_url','image_url':{'url':'data:image/png;base64,'+png,'detail':'original'}})
    if slots or 'visual_refs' in data:
        data={k:v for k,v in data.items() if k!='visual_refs'} | {'attached_images_in_order':images}
    text=json.dumps(data,ensure_ascii=False,separators=(',',':'))
    return ([{'type':'text','text':text},*blocks] if blocks else text),images


async def native_search(query,run):
    """One isolated server index request via the normal metered Web Research wire."""
    return await complete('web_research','Search once for these public keywords. Cite matching sources. Do not open links.',
                          {'query':query},native_search,run)


async def complete(role, instructions, data, schema, run: Run):
    from .knowledge_runtime import sources
    if run.knowledge_local or any(p.knowledge and p.knowledge['source'] not in sources(run) for p in run.passages):
        raise Stop('local knowledge not authorized for model transfer')
    if run.rag_campaign is not None and (not run.strict_campaign or any(not p.knowledge for p in run.passages)):
        raise Stop('invalid local campaign transport')
    product = run.product_meter
    if product is not None and (run.strict_campaign or run.rag_campaign is not None):
        raise Stop('incompatible execution policies')
    meter = product or run.rag_campaign
    construction=monotonic()
    config=settings(role) if product is not None else None
    provider = config.provider if config else 'deepseek'
    openai = provider == 'openai'
    original_instructions = instructions
    shared = product is not None and providers.shared()
    metered = shared or getattr(product, 'selection', None) is not None
    if product and not run.workspace.authorized(run,role,data):
        raise Stop('research projection no longer accessible')
    if shared:
        from .processing import authorize
        authorize(run,data,role=role)
    if product is not None:
        # Linked fielding measurements and retained selections can reach
        # either permitted product processor, including existing DeepSeek.
        from .retrosheet import CREDIT
        instructions = CREDIT+'\n'+instructions
        if not providers.common():
            from .foundation_names import CREDIT as register
            instructions = register+'\n'+instructions
        if role == 'composer':
            instructions += ' The app attaches the data notices above. Omit those notices from the article. Keep evidence citations.'
    if openai:
        from .product import openai_key
        key = openai_key()
    else:
        key = os.environ.get('DEEPSEEK_API_KEY')
        if not key:
            raise Stop('model_not_configured')
    output=config.output if config else OUTPUT
    model_name=config.model if config else MODEL
    parameters=invocation(config,role,run,data) if config else {'reasoning_effort':'none'}
    native=schema is native_search
    if native:
        from . import deepseek_web
        if openai or shared or role!='web_research' or not deepseek_web.native_available(run):raise Stop('native index disabled')
        output=min(512,output)
    else:contract,fields=role_contract(schema,product is not None)
    prose=bool(config and role=='composer' and schema.__name__=='Article')
    fmt = {'type':'text'}
    if not prose and not native:
        if product and schema.__name__ in ('TableReview','ProductVerdict'):
            spec=json.loads(contract)
            if schema.__name__=='TableReview' and not data.get('passages'):
                for k in ('referent','disputed'):spec['properties'].pop(k,None)
                spec.get('$defs',{}).pop('CitedSubject',None)
            if data.get('inspection_complete') or data.get('format_errors'):
                spec['properties'].pop('inspect',None)
                instructions+=' The inspection opportunity is closed. Return findings now.'
            contract=json.dumps(spec,separators=(',',':'))
        if product:
            instructions+=' Omit unused optional fields. Use only the property names and enum spellings below. No prose, comments or code fences outside the JSON object.'
            if schema.__name__ in ('Navigate','SelectPassages'):
                instructions+=' When you establish something material, publish it on this action in updates, e.g. [{"topic":"chronology","text":"The report establishes the order of events but leaves the reason open.","evidence":["w0"]}]. Write your actual finding, not the example. Distinguish corroboration from repetition, publication time from event date, a report from a link or a direct observation. Keep qualifiers and conflicts. No quotes. Reference retained pN, measured tN, or wN for window ID N kept now. To revise your finding set op, target fN, base revision and basis.'
            if schema.__name__=='Action':
                if data.get('format_errors'):
                    instructions+=' For multiline SQL or Python the sql or code value may also be a JSON array of up to 512 source lines, joined with newline. Keep each line a JSON string. Prefer one simple operation.'
                instructions+=' Example shape: {"tool":"execute_sql","source":"artifacts","input_artifacts":["t0"],"sql":"SELECT COUNT(*) AS n FROM t0"}. Put Python inside one JSON code string, escaping newlines and double quotes.'
        if openai:
            fmt = responses.strict_format(contract)
        if fmt['type']=='json_schema':
            instructions+=' Return JSON. Use null for unused optional properties where required by the wire schema.'
        else:
            instructions += '\nReturn one JSON object matching this schema exactly:\n' + contract
    content,images=user_content(run,role,data,config.images if config else 0)
    navigation={}
    if run.inspect_research and role=='web_research' and not native:
        from .research_inspector import view
        navigation['research_view']=view(data)
    if run.inspect_research and prose and data.get('evidence_lines'):
        # Count only citations actually serialized into the Composer message.
        navigation['composer_sources']=[line['citation'] for line in data['evidence_lines']]
    messages = [{'role':'system', 'content':instructions}, {'role':'user','content':content}]
    # Fresh decisions, not provider tool continuations. Never replay reasoning.
    stream=prose and run.live is not None
    cache_key = None
    if openai:
        # Only this repeated tool loop has a reviewed, evidence-free prefix.
        # Skip a direct one-shot calculation, repairs and any modified prompt.
        if (model_name=='gpt-6.2-sol' and role=='analytics' and fmt=={'type':'json_object'}
                and not data.get('format_errors') and not run.recovering_role
                and not (run.simple_analysis and not run.role_calls.get(role))):
            from .lab import Action, PROMPT
            from .workspace import GUIDE
            if schema is Action and original_instructions in (PROMPT,PROMPT+GUIDE):
                cache_key = responses.analytics_key(run,config,parameters,instructions)
        body = responses.request(config,instructions,content,fmt,stream,parameters=parameters,cache_key=cache_key)
    else:
        body = json.dumps({'model': model_name, 'messages': messages, 'max_tokens': output,
                       'response_format': {'type':'text' if prose or native else 'json_object'}, **parameters,
                       **({'tools':[{'type':'deepseek_web_search'}]} if native else {}),
                       'stream':stream, **({'stream_options':{'include_usage':True}} if stream else {})}, ensure_ascii=False).encode()
    if shared:
        from .processing import verify_wire
        verify_wire(run,role,body,openai,instructions,content,images,cache_key=cache_key)
    if len(body)>48*1024*1024:raise FinalizationReserve('request body capacity')
    # 1024 tokens per image is the provider's documented upper bound. Count all
    # wrapper bytes, but don't charge base64 characters as text to a demo budget.
    # Native search includes unobservable server input: initial inference plus
    # the answer after search. Reserve two full contexts, settle actual totals.
    bound=2*1_048_576 if native else len(body)
    if images:bound+=1024*len(images)-sum(len(b['image_url']['url']) for b in content[1:])
    if openai:
        # The independent projection stays unchanged. Reserve framing and image
        # overhead separately and refuse to cross the short-context price tier.
        bound += 4096 + len(images)*16384
        if bound+512>272000:raise FinalizationReserve('OpenAI short context ceiling')
    if product:
        from .telemetry import prompt_usage
        footprint,fingerprints=prompt_usage(run,schema.__name__,instructions,content,
                          '' if prose or native else contract,fmt,cache_key is not None)
        navigation.update(footprint)
        run.event('timing',stage='model_serialization',elapsed_us=round((monotonic()-construction)*1_000_000))
    start = monotonic()
    timeout=run.limits.model_seconds if config else 20.
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=timeout if config else 16.) as client:
        run.outbound()
        # Product roles have already passed settings(role). Keep the historical
        # evaluation allowlist and quotas separate from the live role catalog.
        quotas={'planner':3,'orchestrator':4,'analytics':2,'web_research':4,'judge':4,'composer':1}
        if product is None and role not in quotas:raise Stop('unauthorized model role')
        if product is None and run.role_calls.get(role,0)>=quotas[role]:
            # Like a byte reserve, this is a *request-local* preflight, not a
            # provider restriction, unsettled usage or campaign allocation.
            run.finalizing_for_capacity=True
            run.event('model_capacity_stop',role=role,reason='role_budget',sends_left=run.sends_left,reservation_units=run.tokens_left)
            raise FinalizationReserve('role_budget')
        # Reserve at the wire, not merely where a next step is proposed. Never
        # sacrifice assessment to an optional send; the native final costs zero.
        if not has_room(run,role,len(body)):
            run.finalizing_for_capacity=True
            run.event('model_capacity_stop', role=role, reason='finalization reserve', bytes=len(body),
                      sends_left=run.sends_left, reservation_units=run.tokens_left)
            raise FinalizationReserve('finalization reserve')
        window=run.role_seconds(role)
        if product and (window<=0 or role not in ('judge','composer') and not run.acquiring()):
            run.acquiring()
            raise FinalizationReserve('finalization reserve')
        timer=asyncio.timeout(min(timeout,window))
        try:
            if metered:
                product.dispatch = (provider,role,model_name)
            run.reserve_send(bound, output)
        except FinalizationReserve as exc:
            run.finalizing_for_capacity=True
            run.event('model_capacity_stop', role=role, reason=str(exc), bytes=len(body))
            raise
        if native:run.web_left-=1
        if product:run.prompt_fingerprints.update(fingerprints)
        run.role_calls[role]=run.role_calls.get(role,0)+1
        run.event('model_send', role=role, provider=provider, model=model_name, bytes=len(body), max_output=output,**navigation,
                  **({'parameters':parameters,'images':images,'input_bound':bound+512,'recovery':run.recovering_role==role} if config else {}))
        status = None
        paused = False
        try:
            async with wire_window(timer,run,role):
                async with client.stream('POST', responses.URL if openai else URL, content=body,
                                         headers={'Authorization': 'Bearer '+key,'Content-Type':'application/json','Accept-Encoding':'identity'}) as resp:
                    status = resp.status_code
                    if openai and status != 200:
                        run.restricted = True  # an interrupted error body must not look like Finish Now
                        pause = resp.status_code in (401,402,403,407,451)
                        until = None
                        if not pause and (resp.status_code==429 or 'retry-after' in resp.headers):
                            from .tool_policy import retry_at
                            now = time()
                            until = retry_at(resp.headers.get('retry-after','60'),now)
                            pause = until is None
                            if until is not None:until = max(now+1,until)
                        if pause or until is not None:
                            product.note_openai_pause(until)
                        code = await model_errors.record_http(run, role, resp, classify=responses.failure)
                        if code in ('api_insufficient_quota','api_invalid_api_key','api_unsupported_country_region_territory'):
                            pause = True
                        elif code=='api_rate_limit_exceeded' and until is None and not pause:
                            until = time()+60
                        product.failed(code,pause=pause,until=until)
                        raise Stop('openai_'+code)
                    if product and ('retry-after' in resp.headers or status in (401,402,403,407,429,451)):
                        from .tool_policy import retry_at
                        now=time()
                        until=(retry_at(resp.headers['retry-after'],now) if 'retry-after' in resp.headers else now+60)
                        if resp.status_code in (401,402,403,407,451) or until is None:
                            product.failed('provider_access_restriction',pause=True)
                        else:
                            # Model concurrency is not a standalone-tool quota. Never
                            # replay this send, or expire an explicit account stop.
                            product.failed('model_cooldown',until=max(now+1,until))
                        paused = True
                    if paused or status != 200:
                        await model_errors.record_http(run, role, resp)
                        raise Stop('provider access paused' if paused else 'model_http_error')
                    if run.rag_campaign is not None and 'retry-after' in resp.headers:
                        raise Stop('model_pause_requested')
                    if resp.headers.get('content-encoding','identity') != 'identity':
                        raise Stop('unexpected_encoding')
                    if stream and resp.headers.get('content-type','').partition(';')[0].strip().lower()=='text/event-stream':
                        if openai:
                            result=await responses.stream_response(resp,run,output)
                        else:
                            from .model_stream import article
                            result=await article(resp,run,{str(n) for n in data.get('basis_lines',[])},output,
                                                 expected=model_name if metered and not providers.common() else None)
                    else:
                        raw = bytearray()
                        async for chunk in resp.aiter_raw(8192):
                            if len(raw) + len(chunk) > (1_000_000 if native else max(64000,output*16) if config else 64000):
                                raise Stop('model_response_limit')
                            raw.extend(chunk)
                        # Last-key-wins could erase a refusal or select a smaller usage count.
                        result = json.loads(raw, object_pairs_hook=unique_object)
            if isinstance(result, dict) and (result.get('error') is not None or openai and result.get('status') == 'failed'):
                run.event('provider_error', role=role, status=200, **model_errors.provider_fields(result.get('error')))
            if openai:
                result = responses.envelope(result,model_name,cache_enabled=cache_key is not None)
            if not isinstance(result,dict) or result.get('error') is not None:
                raise Stop('invalid_model_envelope')
            if metered and not providers.common() and not openai and not providers.matches_response(model_name,result.get('model')):
                raise Stop('unexpected_response_model')
            if meter is not None and len(result['choices']) != 1:
                raise Stop('invalid_model_output')
            choice = result['choices'][0]
            if choice.get('finish_reason')=='content_filter' or (choice.get('message') or {}).get('refusal'):
                run.event('model_refusal',role=role)
                raise Stop('model_refusal')
            usage = result['usage']
            inp, out = usage['prompt_tokens'], usage['completion_tokens']
            if type(inp) is not int or type(out) is not int or not (0 < inp <= bound+512 and 0 <= out <= output):
                raise Stop('invalid_model_usage')
            if meter is not None and (out == 0 and not openai or ('total_tokens' in usage and
                    (type(usage['total_tokens']) is not int or usage['total_tokens'] != inp + out))):
                raise Stop('invalid_model_usage')
            counts={}
            if config:
                details=usage.get('completion_tokens_details')
                cache=usage.get('prompt_cache_hit_tokens')
                if type(cache) is int and 0<=cache<=inp:counts['cache_hit_tokens']=cache
                if isinstance(details,dict) and type(n:=details.get('reasoning_tokens')) is int and 0<=n<=out:
                    counts['reasoning_tokens']=n
                if re.fullmatch(r'[a-zA-Z0-9._-]{1,96}',str(result.get('model',''))):counts['response_model']=result['model']
            if openai and usage['cache_write_tokens'] is not None:
                counts['cache_write_tokens']=usage['cache_write_tokens']
            if 'cache_hit_tokens' in counts and (not openai or 'cache_write_tokens' in counts):
                counts['ordinary_input_tokens']=inp-counts['cache_hit_tokens']-counts.get('cache_write_tokens',0)
            run.event('model_usage', role=role, input_tokens=inp, output_tokens=out, **counts)
            # The successor charges transport independently of the role contract.
            # Don't settle on an unknown envelope, signaled refusal, or ambiguous usage.
            on_completion = getattr(meter, 'settle_on_completion', False)
            reason = choice['finish_reason']
            reasoning_only=False
            if product or run.diagnostics:
                final=(choice.get('message') or {}).get('content')
                reasoning_only=bool(out and counts.get('reasoning_tokens')==out and (final is None or isinstance(final,str) and not final.strip()))
                run.event('model_completion',role=role,contract=schema.__name__,finish_reason=reason if reason in ('stop','length','refusal','incomplete') else 'other',
                          final_characters=len(final.strip()) if isinstance(final,str) else None,reasoning_only=reasoning_only)
            if on_completion and (reason in ('stop','length') or openai and reason in ('refusal','incomplete')) and isinstance(choice.get('message'), dict):
                content = choice['message'].get('content')
                # In JSON-object mode free text (including refusals in any
                # language) is NOT a role decision. Do not retry an ambiguous
                # refusal. Known usage can be settled without authorizing more work.
                if metered:
                    from .telemetry import estimate
                    price = estimate(dict(model=model_name, settled=True, input_tokens=inp,
                        output_tokens=out, **counts), run.requested_at + timedelta(
                        milliseconds=next(e['ms'] for e in reversed(run.events) if e['event']=='model_send')))
                    meter.details = dict(**counts, price=price, status=reason)
                meter.settle(inp, out)
                run.event('model_settled', role=role)
                if openai and reason in ('refusal','incomplete'):
                    run.event('model_'+reason,role=role)
                    raise Stop('model_'+reason)
                if native:
                    if reason!='stop':raise Stop('native search incomplete')
                    return deepseek_web.native_hits(choice['message'],usage,run)
                if not openai and product and prose and reason=='length' and isinstance(content,str):
                    from .presentation import split
                    # A cut-off optional graphic must not cost a complete article.
                    body,suffix=split(content)
                    from .presentation import FENCE
                    from .product_composer import misplaced_prose
                    marker=FENCE.search(content)
                    if (marker and body.strip() and body==content[:marker.start()].rstrip()
                            and not misplaced_prose(suffix)):
                        # Keep preceding complete selectors; never parse a cut line as prose.
                        complete=suffix.rstrip()
                        if not complete.endswith('}'):complete=complete.rpartition('\n')[0].rstrip()
                        content=body+('\n:::visuals\n'+complete if complete else '')
                        reason='stop'
                        run.event('visual_skipped',reason='visual suffix reached output limit')
                if product and (reason=='length' or reasoning_only):
                    blank=content is None or isinstance(content,str) and not content.strip()
                    structured=isinstance(content,str) and re.match(r'\s*(?:```json\s*)?[{\[]',content) and not re.search(r'"(?:refusal|denied|error)"\s*:',content)
                    if not (prose and isinstance(content,str) or blank or structured):raise Stop('unrecognized_model_message')
                    issue='thinking_budget_exhausted' if blank and counts.get('reasoning_tokens')==out else 'truncated_output'
                    run.event('schema_error',role=role,issues=[{'field':[],'type':issue}])
                    raise GenerationExhausted('model_schema_mismatch')
                if prose:
                    # A Markdown answer isn't JSON. Only an entire, tightly scoped
                    # inspection directive has any control meaning. Never log content.
                    if reason!='stop' or not isinstance(content,str) or not content.strip():
                        raise ResponseSchemaError('model_output_incomplete')
                    if re.search(r'(?i)</?(?:think|reasoning)>',content):raise Stop('invalid_model_output')
                    if re.fullmatch(r'INSPECT(?: [kfpt][0-9]{1,3}:[0-9]{1,4}){1,2}',content.strip()):
                        request={k:int(v) for k,v in re.findall(r'([kfpt]\d+):(\d+)',content)}
                        run.event('model_operation',role=role,operation='inspect')
                        return schema(inspect=request)
                    if signal:=re.fullmatch(r'REVIEW (o(?:[0-9]|1[0-5])) (scope|identity|method|measurement|source)',content.strip()):
                        run.event('model_operation',role=role,operation='review')
                        return schema(review=signal[1]+' '+signal[2])
                    if run.diagnostics:
                        from hashlib import sha256
                        run.event('role_decision',role=role,decision={'answer_sha256':sha256(content.encode()).hexdigest(),'characters':len(content)})
                    return schema(answer=content)
                if product and isinstance(content,str):
                    # A settled empty string (including newlines or tabs) is
                    # not a decision. Never recover on prose or a refusal.
                    if not content.strip() and not any(choice['message'].get(k) for k in ('tool_calls','function_call','denied','error')):
                        run.event('schema_error',role=role,issues=[{'field':[],'type':'blank_json_output'}])
                        raise ResponseSchemaError('model_schema_mismatch')
                    fenced=re.fullmatch(r'\s*```(?:json)?\s*(\{.*\})\s*```\s*',content,re.S|re.I)
                    if fenced:content=fenced[1]
                try:
                    role_object = json.loads(content, object_pairs_hook=unique_object,strict=not product) if isinstance(content,str) else None
                except Stop as exc:
                    # Usage/envelope have already been independently validated. A
                    # duplicate in a recognizable proposal invalidates that decision,
                    # not the transport or prior evidence. Never choose a winning key.
                    if (product and str(exc)=='ambiguous_model_json' and isinstance(content,str)
                            and (prefix:=re.match(r'\s*\{\s*"([a-z_]+)"\s*:',content)) and prefix[1] in schema.model_fields
                            and not re.search(r'"(?:refusal|denied|error)"\s*:',content)):
                        run.event('schema_error',role=role,issues=[{'field':[],'type':'duplicate_role_field'}])
                        raise ResponseSchemaError('model_schema_mismatch') from None
                    raise
                except ValueError as exc:
                    # A token-capped, recognizable structured decision is not a transport retry.
                    prefix=re.match(r'\s*\{\s*"([a-z_]+)"\s*:',content) if isinstance(content,str) else None
                    if (product and isinstance(content,str) and not re.search(r'"(?:refusal|denied|error)"\s*:',content) and
                            (prefix or re.match(r'\s*(?:```json\s*)?[{\[]',content))):
                        field=[prefix[1]] if prefix and prefix[1] in schema.model_fields else []
                        run.event('schema_error',role=role,issues=[{'field':field,'type':'invalid_role_json','position':getattr(exc,'pos',None)}])
                        raise ResponseSchemaError('model_schema_mismatch') from None
                    if product:run.event('invalid_role_message',role=role,characters=len(content) if isinstance(content,str) else None,
                                         position=getattr(exc,'pos',None),blank=isinstance(content,str) and not content.strip())
                    raise Stop('unrecognized_model_message') from None
                if openai and fmt['type']=='json_schema':
                    role_object = responses.restore(role_object,contract)
                if product and schema.__name__=='Action' and isinstance(role_object,dict) and role_object.get('tool')=='finish' and not any(k in role_object for k in ('refusal','error','denied')):
                    refs=role_object.get('input_artifacts')
                    role_object={'tool':'finish','updates':role_object.get('updates',[])}
                    if isinstance(refs,list) and len(refs)<=12 and all(isinstance(v,str) and v in run.tables for v in refs):
                        role_object['input_artifacts']=refs  # optional focus only, never admission
                if product and isinstance(role_object,dict) and role_object.keys()-schema.model_fields.keys() and not any(k in role_object for k in ('refusal','error','denied')):
                    labels=[k for k in role_object if k not in schema.model_fields and re.fullmatch(r'[a-z_]{1,32}',k)][:12]
                    run.event('schema_error',role=role,issues=[{'type':'unexpected fields','field':labels}]);raise ResponseSchemaError('model_schema_mismatch')
                if not isinstance(role_object,dict) or not role_object.keys() <= schema.model_fields.keys():
                    raise Stop('unrecognized_model_message')
                if reason == 'length':
                    run.event('schema_error', role=role, issues=[{'field': [], 'type': 'incomplete_role_json'}])
                    raise ResponseSchemaError('model_schema_mismatch')
            elif reason != 'stop' or on_completion:
                raise Stop('model_output_incomplete')
            value = schema.model_validate_json(json.dumps(role_object,ensure_ascii=False) if product and on_completion else choice['message']['content'])
            if product:
                if role=='analytics':
                    from .lab import Action
                    if schema is Action:run.event('model_operation',role=role,operation=value.tool)
                elif role=='judge' and getattr(value,'inspect',None):
                    run.event('model_operation',role=role,operation='inspect')
                elif role=='planner' and getattr(value,'retrieve',None):
                    run.event('model_operation',role=role,operation='retrieve')
            if run.diagnostics:
                # Structured decisions only, never an envelope, hidden reasoning, or protected passage text.
                fields=value.model_dump(exclude_unset=True,exclude={'updates','reviews','annotations'})
                if role=='semantic_interpreter':
                    # Free-form understanding may repeat personal or prior-turn details.
                    fields={'present':sorted(fields)}
                if role=='judge' and 'notes' in fields:
                    fields['notes']=[{k:v for k,v in note.items() if k!='summary'} for note in fields['notes']]
                if role=='planner' and product:
                    for key in ('approach','deliverable','updates','supporting','reinterpret'):fields.pop(key,None)
                    if fields.get('retrieve'):fields['retrieve']=list(fields['retrieve'])
                if role=='composer':fields={'lead_count':len(fields.get('lead',[])),'order':fields.get('order',[])}
                run.event('role_decision',role=role,decision=fields)
            if run.rag_campaign is not None and not on_completion:
                run.rag_campaign.settle(inp, out)
            return value
        except ResponseSchemaError:
            if stream:run.live({'type':'draft','text':''})
            raise
        except Stop as exc:
            if product:
                run.restricted = True
                if product.pending is not None and str(exc) != 'provider access paused' and not str(exc).startswith('openai_http_') and not str(exc).startswith('openai_api_'):
                    product.failed(str(exc))
            raise
        except asyncio.CancelledError:
            if product and product.pending is not None:
                product.failed('cancelled')
                run.restricted=True
            raise
        except (TimeoutError, ConnectionError, httpx.HTTPError) as failure:
            if product and role not in ('judge','composer') and timer.expired() and run.finishing() and not run.restricted:
                product.failed('finish_now')
                run.event('model_interrupted',role=role)
                raise FinalizationReserve('finish_now') from None
            if product and (window<timeout or run.finishing()) and timer.expired() and role!='composer' and not run.restricted:
                # Only our own phase timer, not a provider error/refusal or HTTP
                # timeout. Keep the full reservation. Never repeat this send.
                product.failed('phase_deadline')
                run.acquiring()
                run.event('phase_deadline',role=role)
                raise FinalizationReserve('finalization reserve') from None
            # A wire deadline during the optional error read must not replace
            # the HTTP error already recorded for this send.
            if paused:
                raise Stop('provider access paused') from None
            if status in (None,200):
                run.event('transport_error', role=role, reason=model_errors.transport_kind(failure), status=status)
            reason = 'model_http_error' if status not in (None,200) and not openai else 'model_transport_failure'
            if product:
                run.restricted = True
                product.failed(reason)
            raise Stop(reason) from None
        except ValidationError as exc:
            # Only schema-defined labels, never a raw draft, unknown key, input or secret.
            issues = [{'field': [v if v in fields or type(v) is int else '?' for v in e['loc']][:4],
                       'type': e['type']} for e in exc.errors(include_input=False,include_context=False,include_url=False)[:4]]
            run.event('schema_error',role=role,issues=issues)
            raise ResponseSchemaError('model_schema_mismatch') from None
        except (ValueError, IndexError, KeyError, TypeError, AttributeError, RecursionError):
            if product:
                run.restricted = True
                product.failed('invalid_model_output')
            raise Stop('invalid_model_output') from None
        finally:
            elapsed=round((monotonic()-start)*1000)
            run.event('model_end',role=role,latency_ms=elapsed)
            if metered:
                try:product.timing(elapsed)
                except Stop:run.event('model_timing_unavailable',role=role)
