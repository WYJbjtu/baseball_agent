"""Install one verified pair for the next process. Never change a live worker's paths."""
from hashlib import sha256
import os

from . import foundation, foundation_store as raw, knowledge, knowledge_build, product, serving
from .mart_build import read, log


def _retain(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError('conflicting release receipt')
    else:
        raw.write_atomic(path,data)


def _select(directory, selection):
    data = raw.encode(selection)
    # A content-addressed private record preserves each selection, including the
    # old unpinned format, without putting paths or activation history in Git.
    def save(settings):
        encoded = raw.encode(settings)
        _retain(directory/f'serving-{sha256(encoded).hexdigest()}.json',encoded)

    previous = serving.local_defaults()
    if previous:
        save(previous)
    save(selection)
    if previous != selection:
        raw.write_atomic(directory/'serving.json',data)
        fd = os.open(directory,os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def switch(root, index, sources, rollback=False):
    from .mart import audit, pair, writer
    if os.getenv('BASEBALL_PRODUCT_PROFILE','local') != 'local':
        raise ValueError('only the local serving profile can be switched')
    directory = product.directory()
    with writer(directory), knowledge_build.index_lock(index):
        if not root.is_dir() or not index.is_file():
            raise ValueError('missing edition or index')
        mart = 'mart' in read(root/'catalog.json')
        if rollback:
            # A previously installed pair can outlive its original raw inputs.
            seal = foundation.verify(root)
            knowledge_build.audit(index)
            receipts = [p for p in directory.glob('serving-*.json') if
                        read(p).get('BASEBALL_ARCHIVE')==str(root) and
                        read(p).get('BASEBALL_KNOWLEDGE_DB')==str(index)]
            if not receipts:
                raise ValueError('rollback requires a retained serving selection')
            settings = read(receipts[0])
            if (pin:=settings.get('BASEBALL_KNOWLEDGE_SHA256')) and pin!=raw.digest(index):
                raise ValueError('rollback index no longer matches the receipt')
        else:
            seal = audit(root,sources)
            info = pair(root,index)
            settings = serving.local_defaults()
            if not settings:
                raise ValueError('install private source switches explicitly before first activation')
            settings.update(BASEBALL_ARCHIVE=str(root),BASEBALL_KNOWLEDGE_DB=str(index),
                            BASEBALL_KNOWLEDGE_SHA256=info['index_sha256'])
        serving.validate_settings(settings)
        for key, value in settings.items():
            if os.environ.get(key,value)!=value:
                raise ValueError(f'clear conflicting {key} override')
        if os.getenv('BASEBALL_KNOWLEDGE_ENABLED')=='0':
            raise ValueError('cannot activate with knowledge disabled')
        serving.verify_pair(root,index)
        manifest = knowledge.Knowledge(index).status()
        if mart:
            receipt = dict(edition=seal,knowledge=manifest['fingerprint'],
                           dictionary=manifest['dictionary'],index_sha256=raw.digest(index))
            _retain(index.with_suffix('.verified.json'),raw.encode(receipt))
        _select(directory,settings)
        log(selected=root.name,seal=seal,knowledge=manifest['fingerprint'])
