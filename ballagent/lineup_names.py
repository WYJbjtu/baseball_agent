"""Optional, private editorial name matching. No query tool or evidence path."""
import json
import os
import re

from .domain import normal
from . import foundation_names

FILE = 'lineup-names.json'
LIMIT = 2_000_000


def edition_digest(root):
    from .foundation_reader import catalog
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        value = catalog(fd)['directory']
        if isinstance(value,str) and re.fullmatch('[0-9a-f]{64}',value):
            return value
        raise ValueError('edition does not have an identity directory')
    finally:
        os.close(fd)


def key(name):
    return normal(name).replace('.','').replace(',','')


def lookup(run):
    """Only for local presentation, outside model context and conversation memory."""
    from . import archive, product
    from .runtime import Stop
    if not (run.product_meter and foundation_names.enabled(run) and
            os.getenv('BASEBALL_PRODUCT_PROFILE','local') == 'local'):
        return {}
    try:
        root = archive.archive_root()
        if not root:
            return {}
        with os.fdopen(product.private_fd(product.directory()/FILE,os.O_RDONLY),'rb') as f:
            raw = f.read(LIMIT+1)
        if len(raw)>LIMIT:
            return {}
        data = json.loads(raw)
        if data['directory'] != edition_digest(root) or data['credit'] != foundation_names.CREDIT:
            return {}
        return data['players'] if isinstance(data['players'],dict) else {}
    except (ValueError, KeyError, TypeError, OSError, Stop, RecursionError):
        return {}
