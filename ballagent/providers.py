"""Closed model catalog. No URL, tools or credential choice in cognitive payloads."""
import os
import re
from .runtime import Stop

# Standard service, short context. Nano-USD per token, including the 30-minute
# write category. See the linked pricing snapshot in the engineering report.
VERSION = '2026-12-27'
OPENAI = {
    'gpt-6.3-astra': (8000, 400, 10000, 40000),
    'gpt-6.2-sol': (2000, 100, 2500, 10000),
    'gpt-6.1-terra': (1000, 50, 1250, 5000),
    'gpt-6-luna': (100, 10, 125, 500),
}
DEEPSEEK = ('deepseek-flash', 'deepseek-v4-pro')


def provider(model):
    if model in OPENAI:
        return 'openai'
    if model in DEEPSEEK:
        return 'deepseek'
    raise Stop('unsupported model selection')


def matches_response(requested, returned):
    """DeepSeek must echo the pin. Responses may identify its dated snapshot."""
    if not isinstance(returned,str):return False
    if requested in DEEPSEEK:return returned==requested
    return requested in OPENAI and bool(re.fullmatch(re.escape(requested)+r'(?:-\d{4}-\d{2}-\d{2})?',returned))


def processing():
    value = os.getenv('BASEBALL_PRODUCT_PROCESSING', 'existing')
    if value not in ('existing', 'common', 'research'):
        raise Stop('unknown processing policy')
    return value


def common():
    return processing() == 'common'


def research():
    return processing() == 'research'


def shared():
    return processing() in ('common', 'research')


def cost(model, inp, out, cached, written):
    """Standard Responses, explicit caching without breakpoints. Never add reasoning twice."""
    if (any(type(n) is not int or n < 0 for n in (inp, out, cached, written))
            or cached + written > inp or inp > 922000 or out > 128000):
        raise Stop('invalid_model_usage')
    base, read, write, output = OPENAI[model]
    inputs = (inp - cached - written)*base + cached*read + written*write
    return (2*inputs + out*output*3//2 if inp > 272000 else inputs + out*output)


def ceiling():
    raw = os.getenv('BASEBALL_OPENAI_LIMIT_CENTS', '900')
    if not raw.isascii() or not raw.isdecimal() or len(raw)>4 or int(raw)>900:
        raise Stop('BASEBALL_OPENAI_LIMIT_CENTS must be 0 through 900')
    return int(raw)*10_000_000
