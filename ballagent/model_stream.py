"""DeepSeek text SSE -> one envelope, subject to the normal settlement checks."""
import json
import re
from time import monotonic

from .runtime import Stop
from .model_errors import provider_fields


async def events(response, limit):
    # aiter_lines may buffer a whole hostile response before the first newline.
    # Bound the wire first, including keepalives and discarded reasoning deltas.
    pending=b'';done=False
    async for block in response.aiter_raw():
        limit-=len(block)
        if limit<0:raise Stop('model_response_limit')
        lines=(pending+block).split(b'\n');pending=lines.pop()
        if len(pending)>262144:raise Stop('model_response_limit')
        for line in lines:
            line=line.rstrip(b'\r')
            if not line or line.startswith(b':'):continue
            if done or not line.startswith(b'data:'):raise Stop('invalid_model_stream')
            payload=line[5:].strip()
            if payload==b'[DONE]':done=True
            else:yield payload
    if pending.strip() or not done:raise Stop('incomplete_model_stream')


async def article(response, run, allowed, output, *, expected=None):
    from .model import unique_object
    from .product_composer import publishable, render
    from .presentation import stream_text
    from .editorial import defer_preview
    delayed=defer_preview(run)
    usage=reason=name=None
    text='';last='';sent=0;first=True
    async for payload in events(response, max(1_000_000,output*1024)):
        chunk=json.loads(payload,object_pairs_hook=unique_object)
        if not isinstance(chunk,dict):raise Stop('invalid_model_envelope')
        if chunk.get('error') is not None:
            run.event('provider_error', role='composer', status=200, **provider_fields(chunk['error']))
            raise Stop('invalid_model_envelope')
        # Bind the stream before showing any preview. A later chunk may omit
        # the name, but cannot change or retract the original identity.
        if expected and chunk.get('model',name)!=expected:raise Stop('unexpected_response_model')
        if chunk.get('model'):name=chunk['model']
        if chunk.get('usage') is not None:
            if usage is not None or not isinstance(chunk['usage'],dict):raise Stop('invalid_model_usage')
            usage=chunk['usage']
        choices=chunk['choices']
        if choices==[] and usage is not None and reason:continue
        if not isinstance(choices,list) or len(choices)!=1 or reason:raise Stop('invalid_model_stream')
        choice=choices[0];delta=choice['delta']
        if choice.get('index')!=0 or not isinstance(delta,dict) or delta.get('role','assistant')!='assistant':
            raise Stop('invalid_model_stream')
        reason=choice.get('finish_reason')
        if delta.get('refusal') or reason=='content_filter':
            run.event('model_refusal',role='composer');raise Stop('model_refusal')
        if reason not in (None,'stop','length') or delta.get('tool_calls'):raise Stop('invalid_model_output')
        # Never expose reasoning_content, message JSON, control directives or
        # unfiltered URLs/citations, including across arbitrary TCP boundaries.
        part=delta.get('content')
        if part is None or part=='':continue
        if not isinstance(part,str) or len(text)+len(part)>48000:raise Stop('invalid_model_output')
        text+=part
        if sent and monotonic()-sent<.08:continue
        # A provisional selection or replacement may be superseded. Maintain
        # SSE progress but delay those previews until the composed packet.
        if delayed or '{{' in text:
            if first and part.strip():
                run.event('answer_token');first=False
            continue
        prose=stream_text(text)
        stripped=prose.lstrip()
        if not stripped or any(marker.startswith(stripped) or stripped.startswith(marker) for marker in ('INSPECT','REVIEW')):continue
        if re.search(r'(?i)</?(?:think|reasoning)>',text):raise Stop('invalid_model_output')
        if first:
            run.event('answer_token');first=False
        # Wait for a word boundary (also works for CJK punctuation). Hold a
        # possibly split Markdown link, citation or tag until it is complete.
        end=max(prose.rfind(c) for c in ' \t\n，。；！？')
        if end<1:continue
        if run.assessment and run.assessment.private_lines:
            # Examine ahead of display so a streamed copy does not expose its
            # first nine words before the final-response overlap check trips.
            if not publishable(run,render(prose,allowed)):continue
            words=list(re.finditer(r'[\u3400-\u9fff]|[^\W_\u3400-\u9fff]+',prose))
            if len(words)<11:continue
            end=min(end,words[-10].start())
        prefix=prose[:end]
        if prefix.rfind('[')>prefix.rfind(']') or prefix.rfind('<')>prefix.rfind('>'):continue
        clean=render(prefix,allowed)
        if not clean or clean==last or not publishable(run,clean):continue
        if not sent:run.event('answer_preview')
        run.live({'type':'draft','text':clean});last=clean;sent=monotonic()
    if not reason or usage is None:raise Stop('incomplete_model_stream')
    return {'choices':[{'finish_reason':reason,'message':{'content':text}}], 'usage':usage, 'model':name or ''}
