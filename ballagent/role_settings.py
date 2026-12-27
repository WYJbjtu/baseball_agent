"""Operator policy for fresh product invocations, never a client-selected endpoint."""
from dataclasses import asdict, dataclass
from contextvars import ContextVar
import json
import math
import os
import re

from .runtime import Stop
from . import providers

# Effort, generation (including thinking), user projection bytes, visual slots.
DEFAULTS = {
    'semantic_interpreter': ('low', 2048, 24000, 0),
    'orchestrator': ('low', 2048, 48000, 0),
    'planner': ('low', 3072, 64000, 0),
    'analytics': ('low', 8192, 80000, 1),
    'web_research': ('low', 3072, 64000, 0),
    'judge': ('low', 8192, 112000, 1),
    'composer': ('high', 8192, 112000, 2),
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
EFFORTS = ('Low', 'Medium', 'High')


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
    effort, output, context, images = DEFAULTS[role]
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
    if selected == 'openai':
        if not local or not providers.shared():
            raise Stop('OpenAI requires local processing permission (research or common)')
        adaptive = preference is not None and role in ('analytics', 'judge', 'composer')
        effort = option('EFFORT', preference.lower() if adaptive else 'low')
        supported = {'low','medium','high','xhigh','max'}
        if name in ('gpt-6.1-terra','gpt-6-luna'):
            supported.add('none')
        recovery = option('RECOVERY', 'off' if role=='semantic_interpreter' else 'same')
        if (effort not in supported or recovery not in ('off','same')
                or any(option(k, '') for k in ('THINKING','TEMPERATURE','TOP_P'))):
            raise Stop(f'unsupported {role} OpenAI generation configuration')
        slots = number('IMAGES', images, 1 if images else 0, 4 if images else 0)
        vision = number('VISION', int(bool(images)), 0, int(bool(images)))
        return RoleSettings(name, 'native', effort, number('OUTPUT',output,128,32768),
                            number('CONTEXT',context,8192,256000), slots if vision else 0,
                            {}, recovery, adaptive, selected)
    thinking = option('THINKING', 'disabled' if role in ('semantic_interpreter','orchestrator','planner','web_research') else 'enabled')
    if preference == 'Low':
        effort = 'low'
    elif preference == 'High' and role in ('analytics', 'judge', 'composer'):
        effort = 'high'
    effort = option('EFFORT', effort)
    if name not in ('deepseek-flash','deepseek-v4-pro') or thinking not in ('enabled','disabled') or effort not in ('low','high','max'):
        raise Stop(f'invalid {role} model or thinking configuration')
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
    pinned=any(f'BASEBALL_PRODUCT_{k}_{role.upper()}' in os.environ for k in ('THINKING','EFFORT','TOP_P'))
    adaptive=local and role in ('analytics','judge','composer') and not pinned
    # A short interpretation can fall back to the authoritative request without another send.
    recovery=option('RECOVERY','off' if role=='semantic_interpreter' else 'direct' if adaptive else 'same')
    if recovery not in ('direct','same','off'):raise Stop(f'invalid {role} recovery configuration')
    return RoleSettings(name, thinking, effort if thinking=='enabled' else None,
                        number('OUTPUT',output,128,32768), number('CONTEXT',context,8192,256000),
                        slots if vision else 0, sampling, recovery, adaptive)


def invocation(config, role, run, data):
    """Choose effort from the execution state, not words in the question."""
    params=config.parameters()
    if run.recovering_role==role:
        if config.recovery=='direct':
            if role=='composer' and config.model=='deepseek-flash':
                return {'thinking':{'type':'disabled'},'temperature':0.15}
            return {'thinking':{'type':'disabled'}}
        return params
    if not config.adaptive or run.limits.profile!='local':return params
    preference = _active.get()[0].effort if _active.get() else None
    if config.provider == 'openai':
        if (run.finishing() or run.acquisition_stop or run.finalizing_for_capacity
                or any(data.get(k) for k in ('format_errors','failed_selections','article_only',
                                              'editorial_retry','selecting_order','counts_to_trace'))
                or role == 'analytics' and run.analytical_feedback):
            return {'reasoning': {'effort': 'low'}}
        return params
    if role=='analytics':
        if preference == 'Low' and not (run.analytical_feedback or data.get('format_errors')):
            return {'thinking': {'type':'disabled'}}
        if data.get('format_errors'):return {'thinking':{'type':'disabled'}}
        if run.analytical_feedback:
            # A recovery call was itself direct; resume normal thinking for
            # one decision before returning to the lightweight feedback loop.
            prior=next((e for e in reversed(run.events) if e['event']=='model_send' and e['role']==role),None)
            if not prior or not prior.get('recovery'):return {'thinking':{'type':'disabled'}}
    # A second table, many rows or a long question do not imply difficult
    # synthesis. Escalate only on actual review work, not the tool count.
    if role in ('judge','composer'):
        direct={'thinking':{'type':'disabled'}}
        if config.model=='deepseek-flash' and (role=='judge' or data.get('analysis_tables') or data.get('selected_order')):
            direct['temperature']=0.2
        if (data.get('format_errors') or data.get('failed_selections') or data.get('article_only')
                or run.finishing() or run.acquisition_stop or run.finalizing_for_capacity):return direct
        if role=='judge':
            tables=data.get('analysis_tables',[])
            if (data.get('inspection_complete') or data.get('visual_refs') or tables and data.get('passages')
                    or any(v.get('checked_comparisons') or v.get('population_checks') or v.get('source')=='python' or v.get('inputs') for v in tables)
                    or data.get('pick') or len(data.get('passages',[]))>1):return params
            return direct
        if 'counts_to_trace' in data and 'within_card_only' in data:
            # A short edit response still competes with reasoning for
            # output. Avoid repeating an exhausted generation policy.
            if config.output<=1024 or any(e['event']=='generation_recovery' and e['role']==role
                                          for e in run.events):return direct
            return {**params,'reasoning_effort':'low'}
        if data.get('selected_order') or data.get('editorial_retry') or data.get('selecting_order'):
            return direct
        if data.get('conflicts_not_findings') or len(data.get('visual_refs',[]))>1:return params
        if preference == 'High' and (data.get('analysis_tables') or data.get('visual_refs')):
            return params
        if data.get('reading_not_evidence',{}).get('deliverables'):
            return {**params,'reasoning_effort':'low'}
        # Mapping several scopes into an article or a requested diagram needs
        # a consistency check even when no sandbox raster was attached.
        objectives=data.get('reading_not_evidence',{}).get('objectives') or ()
        # Check the direction of changes in supplied arithmetic and the
        # attribution of multi-grain results, including text-only turns.
        if run.explanation and data.get('reading_not_evidence'):
            return {**params,'reasoning_effort':'low'}
        exercise=run.explanation and len(re.findall(r'\d+(?:\.\d+)?',data.get('question','')))>=3
        if (exercise or (data.get('analysis_tables') and not run.simple_analysis)
                or data.get('visual_refs') or data.get('inspection_complete') or data.get('requested_graphics')
                or len(objectives)>1 or data.get('scope_caveats_not_evidence')):
            return {**params,'reasoning_effort':'low'}
        return direct
    return params


def catalog():
    return {role: asdict(settings(role)) for role in DEFAULTS}
