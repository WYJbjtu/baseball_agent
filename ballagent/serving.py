"""Operator-local serving selection. Never load shell code or change research grants."""
import json
import os
from pathlib import Path
import re
import sqlite3

from . import archive, foundation_names, foundation_reader, knowledge, product
from .runtime import Stop


PATHS = {'BASEBALL_ARCHIVE', 'BASEBALL_KNOWLEDGE_DB'}
SWITCHES = {'BASEBALL_FOUNDATION_NAMES', 'BASEBALL_FOUNDATION_LOGS'}
OFF = {'BASEBALL_PG_ENABLED', 'BASEBALL_DEEPSEEK_NATIVE_SEARCH'}


def validate_settings(data):
    keys = PATHS | SWITCHES | OFF
    pin = 'BASEBALL_KNOWLEDGE_SHA256'
    if (not isinstance(data,dict) or data.keys() not in (keys,keys | {pin})
            or any(not isinstance(v,str) or not v.isprintable() for v in data.values())
            or any(not Path(data[k]).is_absolute() for k in PATHS)
            or any(data[k] not in ('0','1') for k in SWITCHES)
            or any(data[k]!='0' for k in OFF)
            or pin in data and not re.fullmatch('[0-9a-f]{64}',data[pin])):
        raise ValueError('invalid serving settings')


def local_defaults():
    if os.getenv('BASEBALL_PRODUCT_PROFILE', 'local') != 'local':
        return {}
    try:
        path = product.directory() / 'serving.json'
        with os.fdopen(product.private_fd(path, os.O_RDONLY), 'rb') as f:
            raw = f.read(8193)
        if len(raw) > 8192:
            raise ValueError
        data = json.loads(raw, object_pairs_hook=product.unique_object)
        validate_settings(data)
        return data
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError, Stop):
        raise Stop('Invalid private serving.json; check permissions, absolute paths and serving switches.') from None


def index_manifest():
    manifest = knowledge.Knowledge().status()
    if not re.fullmatch('[0-9a-f]{64}', manifest['fingerprint']):
        raise ValueError('invalid knowledge fingerprint')
    return manifest


def verify_pair(root,index=None):
    """Verify serving bytes once per launch, not per turn. The raw store stays offline."""
    from . import foundation
    seal=foundation.verify(root)
    if os.getenv('BASEBALL_KNOWLEDGE_ENABLED') == '0' and index is None:
        return
    manifest = knowledge.Knowledge(index).status() if index else index_manifest()
    catalog = json.loads((root / 'catalog.json').read_bytes())
    if manifest.get('edition_seal') != (seal if 'defense' in catalog else None):
        raise Stop('Knowledge index does not match the selected defense edition. Switch both paths together.')
    if 'mart' in catalog:
        from . import data_dictionary
        data_dictionary.verify(root,index or knowledge.database())
    years = catalog['partitions']
    expected = {}
    for year in years:
        name = foundation.filename('pitches', year)
        expected[name] = json.loads((root / f'{year}.json').read_bytes())['files'][name]
    if expected != {k: v['sha256'] for k, v in manifest['partitions'].items()}:
        raise Stop('Knowledge index does not match the selected pitch partitions. Switch both paths together.')


def configure():
    defaults = local_defaults()
    for key, value in defaults.items():
        os.environ.setdefault(key, value)
    if fallback := os.environ.pop('_BASEBALL_ARCHIVE_FALLBACK', None):
        os.environ.setdefault('BASEBALL_ARCHIVE', fallback)
    root = archive.archive_root()
    # Even an explicit PG override must not reintroduce the legacy population.
    marked = root and any((root / marker).exists() for marker in ('READY', 'catalog.json', 'selection.json'))
    if not defaults and not marked:
        os.environ.setdefault('BASEBALL_PG_ENABLED', '1')
        return
    if os.environ.setdefault('BASEBALL_PG_ENABLED', '0') != '0':
        raise Stop('Set BASEBALL_PG_ENABLED=0 for a foundation edition; overlapping sources are unsafe.')
    try:
        if defaults or (marked and (root/'READY').exists() and
                        'mart' in json.loads((root/'catalog.json').read_bytes())):
            from .foundation_store import digest
            if (defaults.get('BASEBALL_KNOWLEDGE_SHA256') and
                    str(knowledge.database())==defaults['BASEBALL_KNOWLEDGE_DB'] and
                    digest(knowledge.database())!=defaults['BASEBALL_KNOWLEDGE_SHA256']):
                raise ValueError('knowledge file changed since verification')
            if not root or not root.is_absolute() or not knowledge.database().is_absolute():
                raise ValueError
            if os.getenv('BASEBALL_DEEPSEEK_NATIVE_SEARCH')=='1' and 'mart' in json.loads((root/'catalog.json').read_bytes()):
                raise Stop('Native search is disabled for this serving selection.')
            verify_pair(root)
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error):
        raise Stop('Cannot verify serving.json edition and knowledge index. Check both paths and run offline verification.') from None


def describe(run):
    """Local operator view only. Recheck scoped relation availability, not just flags."""
    from . import sql_tools, providers
    from .execution import Execution
    root = archive.archive_root()
    view = {'native_search_enabled': os.getenv('BASEBALL_DEEPSEEK_NATIVE_SEARCH') == '1'}
    view.update(processing=providers.processing(),transfer={
        'research':'Authorized baseball observations, statistics and identity labels. Search metadata, reviewed originals and scoped Fetch only.',
        'common':'Daily Logs only. No linked IDs, pitch analysis or external discovery.',
        'existing':'Authorized baseball observations and statistics under existing processor grants.'}[providers.processing()])
    if knowledge.available():
        try:
            view['knowledge_fingerprint'] = index_manifest()['fingerprint']
            name = knowledge.database().name
            if re.fullmatch(r'knowledge[-.\w]{0,80}\.sqlite3', name):
                view['knowledge_database'] = name
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
            pass  # optional legacy index; a private selection is checked by verify_pair at startup
    if not root or not (root / 'READY').exists():
        return view
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        catalog = foundation_reader.catalog(fd)
        seal = foundation_reader.read_at(fd, 'READY', 64).decode('ascii')
    finally:
        os.close(fd)
    years = sorted(map(int, catalog['partitions']))
    sql_tools.years_ok(years)
    work = Execution(run, root, '', {}, False)
    index = foundation_reader.inventory(work, years)
    if set(index) != set(years):
        raise ValueError('incomplete foundation inventory')
    observations = [c for y in index.values() for c in y['observed'].values()]
    relations = set.intersection(*(set(y['relations']) for y in index.values()))
    view.update(edition=root.name if re.fullmatch(r'edition-[-.\w]{1,80}', root.name) else 'sealed',
                seal=seal, pitch_fields=0 if providers.common() else len(sql_tools.schema('parquet', years, work)),
                relations=sorted({'pitches', *relations} & foundation_reader.analytical_sources(run)), directory_ids=len(foundation_names.directory(root, run)),
                statcast_dates=[min(c['first'] for c in observations), max(c['last'] for c in observations)],
                decisions=sum(c['rows'] for c in observations), games=sum(c['games'] for c in observations))
    for name in foundation_reader.DEFENSE_PINS:
        covered = [y for y in years if name in index[y]['relations']]
        if covered:
            view[name] = dict(years=covered, rows=sum(index[y]['defensive_coverage'][name]['rows'] for y in covered))
    if 'logs' in relations:
        view['retrosheet_dates'] = [index[years[0]]['logs_span'][0], index[years[-1]]['logs_span'][1]]
    return view
