"""One explicitly selected foreground synthetic check. No corpus, trace or key output."""
import argparse
import asyncio
import base64
from io import BytesIO
import os

from ballagent import model, product, providers, telemetry
from ballagent.domain import Strict
from ballagent.product_composer import Article
from ballagent.runtime import Stop


class Check(Strict):
    answer: str


class MappingCheck(Check):
    details: dict[str, int]


def run_one(name, kind):
    if any(k.startswith('BASEBALL_PRODUCT_') for k in os.environ):
        raise Stop('use a clean process for smoke checks')
    os.environ.update(BASEBALL_PRODUCT_PROCESSING='common', BASEBALL_PRODUCT_MODEL=name,
                      BASEBALL_PRODUCT_OUTPUT_COMPOSER='512', BASEBALL_PRODUCT_OUTPUT_ANALYTICS='512')
    product.credentials()
    run=product.Limits.configured().run()
    prompt='Reply only with the word ready.'
    data={'question':'Readiness check.'}
    role, schema='composer',Article
    if kind=='stream':
        run.live=lambda _:None
    elif kind=='decision':
        prompt='Give the sum in digits as a string.'
        role,schema='analytics',Check
        data={'question':'2+3'}
    elif kind=='mapping':
        prompt='Give the sum in digits as a string. Use an empty details map.'
        role,schema='analytics',MappingCheck
        data={'question':'3+4'}
    elif kind=='image':
        from PIL import Image
        from ballagent import sandbox
        image=BytesIO()
        Image.new('RGB',(96,96),'blue').save(image,format='PNG')
        png=sandbox.raster(base64.b64encode(image.getvalue()).decode())
        # Synthetic fixture only. The real product must obtain handles from Analytics.
        from unittest.mock import patch
        content=[{'type':'text','text':'What color?'},{'type':'image_url',
            'image_url':{'url':'data:image/png;base64,'+png,'detail':'original'}}]
        with patch.object(model,'user_content',return_value=(content,[{'synthetic':True}])):
            return execute(run,'analytics','Answer with the dominant color in one English word.',{},Check,kind)
    return execute(run,role,prompt,data,schema,kind)


def execute(run,role,prompt,data,schema,kind):
    try:
        result=asyncio.run(model.complete(role,prompt,data,schema,run))
        expected={'decision':'5','mapping':'7','image':'blue'}.get(kind,'ready')
        ok=result.answer.strip().lower().rstrip('.')==expected
    finally:
        product.record_turn(run)
        for item in telemetry.summary(run)['model_sends']:
            print({k:item.get(k) for k in ('model','response_model','input_tokens','output_tokens',
                'reasoning_tokens','cache_hit_tokens','cache_write_tokens','estimated_nano_usd',
                'settled','failure','finish_reason','latency_ms')},flush=True)
    if not ok:raise Stop('unexpected synthetic result')
    print(kind,'passed')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model',choices=providers.OPENAI)
    parser.add_argument('kind',choices=('text','decision','mapping','stream','image'))
    parser.add_argument('--live',action='store_true',required=True)
    args=parser.parse_args()
    try:run_one(args.model,args.kind)
    except Stop as exc:raise SystemExit(str(exc)) from None
