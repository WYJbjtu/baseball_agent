"""Local interactive authorization. No browser or model interface can write this file."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
from typing import Literal

from . import product, providers, role_settings
from .model import FinalizationReserve, unique_object
from .runtime import Stop


@dataclass(frozen=True)
class Policy:
    research: bool
    deepseek_cents: int | Literal['legacy-uncapped']
    openai_cents: int

    def __post_init__(self):
        limits = [self.openai_cents]
        if self.deepseek_cents != 'legacy-uncapped':
            limits.append(self.deepseek_cents)
        if type(self.research) is not bool or any(type(n) is not int or not 0 <= n <= 100_000_000 for n in limits):
            raise ValueError


def policy():
    try:
        with os.fdopen(product.private_fd(product.directory()/'interactive.json', os.O_RDONLY), 'rb') as f:
            raw = f.read(1025)
        if len(raw) > 1024:
            raise ValueError
        return Policy(**json.loads(raw, object_pairs_hook=unique_object))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError, RecursionError, Stop):
        raise Stop('Invalid private interactive.json. Check permissions and run ./start-local --setup.') from None


def configure():
    if os.getenv('BASEBALL_PRODUCT_PROFILE', 'local') != 'local':
        return
    chosen = policy()
    if chosen and chosen.research:
        os.environ.setdefault('BASEBALL_PRODUCT_PROCESSING', 'research')
    if os.getenv('BASEBALL_PRODUCT_STUDY'):
        raise Stop('Study budgets cannot authorize interactive use. Unset BASEBALL_PRODUCT_STUDY.')


def setup():
    """Only a local CLI can grant permission, separately from serving/data selection."""
    from dataclasses import asdict
    before = policy()
    print_usage()
    print('Current interactive policy:', asdict(before) if before else 'No shared research allowance')
    print('Allow DeepSeek and OpenAI to process questions, methods, detailed baseball observations,')
    print('statistics, public identities, approved knowledge and scoped research evidence? Source files stay local.')
    print('See docs/engineering/DETAILED_DATA_PROCESSING_POLICY.md for evidence permissions.')
    answer = input('Authorize shared research (yes/no)? ').strip().lower()
    if answer not in ('yes', 'no'):
        raise ValueError
    print('Cumulative interactive limits in US cents include outstanding bounds across studies.')
    print('Zero blocks spending. DeepSeek includes separately authorized Search and Fetch.')
    # An operator granting research processing may leave existing limits intact.
    # Never infer an increase from the grant or use a study's headroom.
    def limit(name, current):
        label = 'uncapped' if current == 'legacy-uncapped' else f'{current} cents'
        raw = input(f'{name} limit in cents or "keep" to retain {label}: ').strip()
        if raw == 'keep':
            return current
        if not raw.isascii() or not raw.isdecimal() or len(raw)>9:
            raise ValueError
        return int(raw)
    chosen = Policy(answer == 'yes',
                    limit('DeepSeek', before.deepseek_cents if before else 0 if providers.shared() else 'legacy-uncapped'),
                    limit('OpenAI', before.openai_cents if before else 0))
    root = product.directory()
    fd, name = tempfile.mkstemp(dir=root, prefix='.interactive-')
    try:
        with os.fdopen(fd, 'w') as out:
            json.dump(asdict(chosen), out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, root/'interactive.json')
        parent = os.open(root, os.O_DIRECTORY)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)
    finally:
        Path(name).unlink(missing_ok=True)
    print('Saved. Restart ./start-local to use this configuration.')


def balance(c, provider, chosen):
    """Interactive priced sends plus all outstanding bounds, including prior campaigns."""
    cap = None
    if chosen:
        cents = getattr(chosen, provider+'_cents')
        if cents != 'legacy-uncapped':
            cap = cents * 10_000_000
    elif provider == 'openai' or providers.shared():
        cap = 0  # a processing grant alone is never a study budget
    priced, held, previous = c.execute("""
        SELECT sum(CASE WHEN i.request IS NOT NULL THEN estimated_nano END),
               sum(CASE WHEN estimated_nano IS NULL THEN bound_nano END),
               sum(CASE WHEN estimated_nano IS NULL AND i.request IS NULL THEN bound_nano END)
        FROM campaign JOIN sends ON send=id LEFT JOIN interactive_requests i USING(request)
        WHERE provider=?""", (provider,)).fetchone()
    priced, held, previous = priced or 0, held or 0, previous or 0
    legacy = {}
    if provider == 'deepseek':
        # Pre-catalog sends were DeepSeek-only. No billing or settlement inferred.
        # Charge the larger peak rate per token until the old bounds are resolved.
        from .telemetry import RATES
        count, inp, out = c.execute('''
            SELECT count(*),coalesce(sum(input),0),coalesce(sum(output),0)
            FROM sends LEFT JOIN campaign ON id=send WHERE send IS NULL AND state!='settled' ''').fetchone()
        if count:
            bound = 2*(inp*max(r[1] for r in RATES.values())+out*max(r[2] for r in RATES.values()))
            legacy = dict(legacy_unpriced=count, legacy_input=inp, legacy_output=out, legacy_bound_nano=bound)
            held += bound
            previous += bound
        cost, unknown, prior = c.execute("""
            SELECT sum(CASE WHEN i.request IS NOT NULL THEN micro_usd END),
                   count(*)-count(micro_usd),
                   count(CASE WHEN micro_usd IS NULL AND i.request IS NULL THEN 1 END)
            FROM web_tools LEFT JOIN interactive_requests i USING(request)""").fetchone()
        priced += (cost or 0)*1000
        held += unknown*750_000
        previous += prior*750_000
    remaining = None if cap is None else cap-priced-held
    account = None
    if provider == 'openai' and 'BASEBALL_OPENAI_LIMIT_CENTS' in os.environ:
        account = product.campaign(c, provider)['remaining_nano']
        remaining = min(remaining, account)
    return dict(limit_nano=cap, estimated_nano=priced, held_nano=held, prior_held_nano=previous,
                remaining_nano=remaining, account_remaining_nano=account, **legacy)


def summary(c):
    chosen = policy()
    return {p:balance(c, p, chosen) for p in ('deepseek','openai')}


def inspect_usage():
    """Read-only CLI inspection also works before the interactive ledger migration."""
    from contextlib import closing
    import sqlite3
    path = product.ledger_path()
    if path is None or path.lstat().st_size == 0:
        return product.status(product.Limits())['interactive']
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as c:
            c.execute("BEGIN")
            if not c.execute("SELECT 1 FROM sqlite_master WHERE name='interactive_requests'").fetchone():
                c.execute("CREATE TEMP VIEW interactive_requests AS SELECT request FROM sends WHERE 0")
            return summary(c)
    except sqlite3.Error:
        raise Stop('Cannot read the existing usage ledger.') from None


def print_usage():
    def usd(value):
        return 'uncapped' if value is None else f'${value/1e9:.9f}'
    for provider,item in inspect_usage().items():
        print(provider, '· interactive estimate', usd(item['estimated_nano']),
              '· unresolved including earlier holds', usd(item['held_nano']),
              '· limit', usd(item['limit_nano']),
              '· remaining after holds', usd(item['remaining_nano']))
        if item.get('legacy_unpriced'):
            print('  Includes', item['legacy_unpriced'], 'unpriced legacy sends bounded at',
                  usd(item['legacy_bound_nano']), 'using peak DeepSeek rates.')
        if item['account_remaining_nano'] is not None:
            print('  Explicit cumulative account allowance remaining', usd(item['account_remaining_nano']))
    print('USD estimates use the local price catalog. Account credit is unknown.')


class InteractiveLimit(FinalizationReserve):
    """The local spending limit precluded an operation before dispatch."""


def check(c, provider, amount, chosen):
    totals = balance(c, provider, chosen)
    remaining = totals['remaining_nano']
    if remaining is not None and remaining < amount:
        if totals['account_remaining_nano'] == remaining:
            raise InteractiveLimit('OpenAI cumulative BASEBALL_OPENAI_LIMIT_CENTS reached, including prior usage and holds.')
        name = 'OpenAI' if provider == 'openai' else 'DeepSeek'
        raise InteractiveLimit(name+' interactive limit insufficient including reservations. Review ./start-local --setup.')


OPENAI_MINIMUM = 800_000_001


def deepseek_headroom(roles, role):
    """Keep room for review and writing. Only actual sends enter the ledger."""
    from .telemetry import deepseek_bound
    if role == 'composer':
        return 0
    remaining = ('composer',) if role == 'judge' else ('judge', 'composer')
    # Each stage gets its own allowance for instructions, schema and JSON
    # framing. The exact wire bound replaces the estimate at that stage.
    projected = 0
    for name in remaining:
        cfg = roles[name]
        if cfg['provider'] == 'deepseek':
            inputs = cfg['context_bytes'] + 32768 + 512 + 1024 * cfg['images']
            projected += deepseek_bound(cfg['model'], inputs, cfg['output'])
    return projected


def deepseek_minimum(roles):
    # The full wire size is unknown at admission, but even an empty prompt
    # needs framing and the first role's entire completion allowance.
    from .telemetry import deepseek_bound
    first = roles['semantic_interpreter']
    if first['provider'] != 'deepseek':
        return 1
    return deepseek_headroom(roles, 'semantic_interpreter') + deepseek_bound(first['model'], 512, first['output'])


def admit(selection, request):
    """Preflight credentials and readily detectable blocks. Wire reservation remains mandatory."""
    roles = selection.view()['roles']
    selected = {v['provider'] for v in roles.values()}
    if 'openai' in selected:
        product.openai_key()
    if 'deepseek' in selected and not os.getenv('DEEPSEEK_API_KEY'):
        raise Stop('DeepSeek credential missing. Configure the local DeepSeek key.')
    with product.transaction() as c:
        chosen = policy()
        for provider in sorted(selected):
            if product.provider_paused(c, provider):
                raise Stop(('OpenAI' if provider=='openai' else 'DeepSeek')+' access paused. Review provider holds.')
            # Only reserve exact wire size under the send lock. Reject impossible starts here.
            if provider == 'deepseek':
                minimum = deepseek_minimum(roles)
            else:
                minimum = OPENAI_MINIMUM if roles['semantic_interpreter']['provider']==provider else 1
            check(c, provider, minimum, chosen)
        c.execute('INSERT INTO interactive_requests VALUES(?)', (request,))


def prepare(run, profile='Standard', effort='Medium'):
    selection = role_settings.snapshot(profile, effort)
    admit(selection, run.id)
    run.product_meter.selection = selection
    return selection.view()
