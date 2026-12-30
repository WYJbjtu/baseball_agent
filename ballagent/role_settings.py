"""Operator policy for fresh product invocations, never a client-selected endpoint."""
from dataclasses import asdict, dataclass
from contextvars import ContextVar
import json
import math
import os

from .runtime import Stop
from . import providers

# Base generation limit, user projection bytes, visual slots.
DEFAULTS = {
    'semantic_interpreter': (2048, 24000, 0),
    'orchestrator': (2048, 48000, 0),
    'planner': (3072, 64000, 0),
    'analytics': (8192, 80000, 1),
    'web_research': (3072, 64000, 0),
    'judge': (8192, 112000, 1),
    'composer': (8192, 112000, 2),
}


# Chat Completions counts reasoning and final content against one limit.
# Both DeepSeek models expose these three distinct enabled effort levels.
DEEPSEEK_EFFORT = {'Low': 'low', 'Medium': 'high', 'High': 'max'}
LOCAL_DEEPSEEK_OUTPUT = {
    'semantic_interpreter': 8192,
    'orchestrator': 8192,
    'planner': 16384,
    'analytics': 24576,
    'web_research': 16384,
    'judge': 24576,
    'composer': 32768,
}


@dataclass(frozen=True)
class RoleSettings:
    model: str
    thinking: str
    effort: str | None
    output: int
    context_bytes: int
    images: int
    sampling: dict
    recovery: str
    adaptive: bool
    provider: str = "deepseek"

    def parameters(self):
        if self.provider == 'openai':
            return {'reasoning': {'effort': self.effort}}
        params = {'thinking': {'type': self.thinking}, **self.sampling}
        if self.effort:
            params['reasoning_effort'] = self.effort
        return params


PROFILES = ('Light', 'Standard', 'Expert')
EFFORTS = tuple(DEEPSEEK_EFFORT)


def operator_pinned():
    # Never claim an ordinary allocation for a custom experiment.
    keys = ('MODEL', 'PROVIDER', 'THINKING', 'EFFORT', 'TEMPERATURE', 'TOP_P')
    return any('BASEBALL_PRODUCT_'+key+suffix in os.environ for key in keys
               for suffix in ('', *('_'+role.upper() for role in DEFAULTS)))


@dataclass(frozen=True)
class Selection:
    profile: str | None
    effort: str | None
    processing: str
    # Immutable, picklable, contains no secrets. Decode only inside the worker.
    roles: str

    def view(self):
        return dict(profile=self.profile, effort=self.effort, processing=self.processing,
                    roles=json.loads(self.roles))


_active = ContextVar('active_roles', default=None)


def snapshot(profile='Standard', effort='Medium'):
    if profile not in PROFILES or effort not in EFFORTS:
        raise Stop('Unknown research profile or thinking effort.')
    if operator_pinned():
        profile = effort = None
    if profile == 'Expert' and not providers.shared():
        raise Stop('Expert needs local research permission. Run ./start-local --setup and restart.')
    roles = {role: asdict(resolve(role, profile, effort)) for role in DEFAULTS}
    return Selection(profile, effort, providers.processing(), json.dumps(roles))


def activate(selection):
    """Called once in the single-turn spawn worker. No changes to the serving process."""
    if providers.processing() != selection.processing:
        raise Stop('Processing permission changed before launch.')
    _active.set((selection, {role: RoleSettings(**raw) for role, raw in json.loads(selection.roles).items()}))


def settings(role):
    if current := _active.get():
        if role not in current[1]:
            raise Stop('unauthorized model role')
        return current[1][role]
    return resolve(role)


def resolve(role, profile=None, preference=None):
    if role not in DEFAULTS:
        raise Stop('unauthorized model role')
    output, context, images = DEFAULTS[role]
    local = os.getenv('BASEBALL_PRODUCT_PROFILE','local')=='local'
    if local:
        # Complex analysis can include a complete program as well as reasoning.
        if role=='analytics':output=12288
        context={'planner':112000,'web_research':96000,'analytics':128000,
                 'judge':192000,'composer':192000}.get(role,context)
    def option(key, default):
        return os.getenv(f'BASEBALL_PRODUCT_{key}_{role.upper()}', str(default))
    def number(key, default, lo, hi):
        s = option(key, default)
        if not s.isascii() or not s.isdecimal() or len(s)>6 or not lo <= int(s) <= hi:
            raise Stop(f'invalid {role} {key} limit')
        return int(s)
    # Local research experiment. A shared operator pin still overrides the
    # profile; a role-specific pin wins over both. Pro is text only.
    default_model = 'deepseek-v4-pro' if local and role in ('semantic_interpreter','planner','web_research') else 'deepseek-flash'
    if profile == 'Light':
        default_model = 'deepseek-flash'
    elif profile == 'Expert':
        default_model = 'gpt-6.2-sol'
    name = option('MODEL', os.getenv('BASEBALL_PRODUCT_MODEL', default_model))
    selected = providers.provider(name)
    if option('PROVIDER', os.getenv('BASEBALL_PRODUCT_PROVIDER', selected)) != selected:
        raise Stop(f'inconsistent {role} model and provider')
    recovery = option('RECOVERY', 'off' if role=='semantic_interpreter' else 'same')
    if recovery not in ('same','off'):
        raise Stop(f'invalid {role} recovery configuration')
    if selected == 'openai':
        if not local or not providers.shared():
            raise Stop('OpenAI requires local processing permission (research or common)')
        adaptive = preference is not None and role in ('analytics', 'judge', 'composer')
        effort = option('EFFORT', preference.lower() if adaptive else 'low')
        supported = {'low','medium','high','xhigh','max'}
        if name in ('gpt-6.1-terra','gpt-6-luna'):
            supported.add('none')
        if (effort not in supported
                or any(option(k, '') for k in ('THINKING','TEMPERATURE','TOP_P'))):
            raise Stop(f'unsupported {role} OpenAI generation configuration')
        slots = number('IMAGES', images, 1 if images else 0, 4 if images else 0)
        vision = number('VISION', int(bool(images)), 0, int(bool(images)))
        return RoleSettings(name, 'native', effort, number('OUTPUT',output,128,32768),
                            number('CONTEXT',context,8192,256000), slots if vision else 0,
                            {}, recovery, adaptive, selected)
    thinking = option('THINKING', 'enabled')
    effort = option('EFFORT', DEEPSEEK_EFFORT[preference or 'Medium'])
    if thinking not in ('enabled','disabled') or effort not in DEEPSEEK_EFFORT.values():
        raise Stop(f'invalid {role} model or thinking configuration')
    if local and thinking == 'enabled':
        output = LOCAL_DEEPSEEK_OUTPUT[role]
    capable = bool(images and name=='deepseek-flash')
    vision = number('VISION', int(capable), 0, int(capable))
    slots = number('IMAGES', images, 1 if images else 0, 4 if images else 0)
    sampling = {}
    # Flash fixes top_p in direct mode; Pro fixes it in thinking mode.
    top_p_supported = thinking==('enabled' if name=='deepseek-flash' else 'disabled')
    for key, enabled, lo, hi in [('TEMPERATURE', thinking=='disabled', 0., 2.),
            ('TOP_P', top_p_supported, .95 if name=='deepseek-flash' else 0., 1.)]:
        raw = option(key, '')
        if raw:
            try:
                value = float(raw)
                if not enabled or not math.isfinite(value) or not lo <= value <= hi:raise ValueError
            except ValueError:raise Stop(f'invalid or ineffective {role} {key}') from None
            sampling[key.lower()] = value
    return RoleSettings(name, thinking, effort if thinking=='enabled' else None,
                        number('OUTPUT',output,128,32768), number('CONTEXT',context,8192,256000),
                        slots if vision else 0, sampling, recovery, False)


def invocation(config, role, run, data):
    """DeepSeek always uses the frozen role parameters. Only OpenAI adapts per operation."""
    params = config.parameters()
    if (config.provider != 'openai' or not config.adaptive or run.limits.profile != 'local'
            or run.recovering_role == role):
        return params
    if (run.finishing() or run.acquisition_stop or run.finalizing_for_capacity
            or any(data.get(k) for k in ('format_errors','failed_selections','article_only',
                                         'editorial_retry','selecting_order','counts_to_trace'))
            or role == 'analytics' and run.analytical_feedback):
        return {'reasoning': {'effort': 'low'}}
    return params


def catalog():
    return {role: asdict(settings(role)) for role in DEFAULTS}
