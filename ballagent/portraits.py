"""Optional local overlay of operator-approved, pinned portrait derivatives.

No search, model input, private-directory lookups or browser-specified URLs.
The only possible remote operation here is restoring a known derivative.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import threading
import time
from datetime import date, datetime, timezone
from urllib.parse import unquote, urlsplit

from .teams import CLUBS

ASSETS = Path(__file__).with_name('ui') / 'assets'
UA = 'BaseballAgentV2/1.0 (https://github.com/WYJbjtu/baseball_agent; editorial portrait preparation)'
LICENSE = re.compile(r'CC BY(-SA)? (2\.0|2\.5|3\.0|4\.0)')


def license_url(license):
    if license == 'CC0':
        return 'https://creativecommons.org/publicdomain/zero/1.0/'
    match = LICENSE.fullmatch(license)
    if not match:
        raise ValueError('license outside allowlist')
    return f'https://creativecommons.org/licenses/by{"-sa" if match[1] else ""}/{match[2]}/'


def get(url, **params):
    """Maintenance-only Wikimedia client. Never follow or retry a redirect/refusal."""
    import requests
    u = urlsplit(url)
    if (u.scheme != 'https' or (u.netloc, u.path.split('/')[1]) not in {
            ('en.wikipedia.org', 'wiki'), ('commons.wikimedia.org', 'w'),
            ('upload.wikimedia.org', 'wikipedia'), ('thumb.wikimedia.org', 'wikipedia')}):
        raise ValueError('unexpected origin')
    time.sleep(.45)
    with requests.Session() as client:
        client.trust_env = False
        with client.get(url, headers={'User-Agent': UA}, timeout=15, params=params,
                        allow_redirects=False, stream=True) as response:
            if response.status_code in (301, 302, 404):
                raise ValueError('missing page or redirect: enter the canonical title')
            if response.status_code != 200:
                raise RuntimeError(f'HTTP {response.status_code}; stopping')
            out = bytearray()
            for chunk in response.iter_content(65536):
                out.extend(chunk)
                if len(out) > 8_000_000:
                    raise ValueError('resource too large')
            return bytes(out)


def crop(image, row):
    from PIL import Image
    if hashlib.sha256(image).hexdigest() != row['thumbnailSha256']:
        raise ValueError('thumbnail changed; review again')
    x, y, size = row['crop']
    with Image.open(io.BytesIO(image), formats=('JPEG', 'PNG')) as src:
        if (src.width * src.height > 5_000_000 or min(x, y) < 0 or size < 96
                or x + size > src.width or y + size > src.height or getattr(src, 'is_animated', False)):
            raise ValueError(f'invalid crop {row["crop"]} for {src.size}')
        square = src.convert('RGB').crop((x, y, x + size, y + size))
        output = io.BytesIO()
        square.resize((240, 240), Image.Resampling.LANCZOS).save(output, 'WEBP', quality=87, method=6)
        return output.getvalue()


def check_origin(row):
    if not (row['licenseUrl'] == license_url(row['license']) and row['credit'] and
            row['identity'].startswith('https://en.wikipedia.org/wiki/') and
            row['source'].startswith('https://commons.wikimedia.org/wiki/File:') and
            re.fullmatch(r'https://(?:thumb|upload)\.wikimedia\.org/wikipedia/commons/[^\s?#]+', row['thumbnail'])):
        raise ValueError('unapproved source or license')
    if '..' in unquote(row['thumbnail']).split('/'):
        raise ValueError('invalid thumbnail path')


def metadata(evidence):
    """The photo's reviewed context is separate from analytical scope."""
    team = evidence.get('team')
    neutral = evidence.get('neutral', False)
    capture = evidence.get('capture')
    context = evidence.get('context', '')
    if (set(evidence) - {'team','neutral','capture','context'} or type(neutral) is not bool or
            team is not None and (neutral or team not in CLUBS) or
            not isinstance(context, str) or (team or neutral or capture) and not context.strip() or
            context and (len(context) > 200 or not context.isprintable())):
        raise ValueError('provide a reviewed context and at most one known team or neutral')
    precision = 'unknown'
    if capture is not None:
        if not isinstance(capture, str) or len(capture) not in (4, 7, 10):
            raise ValueError('invalid capture date')
        precision = {4:'year', 7:'month', 10:'day'}[len(capture)]
        parsed = date.fromisoformat(capture + {4:'-01-01', 7:'-01', 10:''}[len(capture)])
        if parsed.isoformat()[:len(capture)] != capture or parsed > datetime.now(timezone.utc).date():
            raise ValueError('invalid capture date')
    return dict(team=team, neutral=neutral, capture=capture, precision=precision, context=context)


def cache_root(path, *, create=False):
    path = Path(path)
    if (not path.is_absolute() or path.resolve() != path or path.is_relative_to(ASSETS.parents[2])):
        raise ValueError('use an absolute private directory outside the project')
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError('portrait cache must be private and operator-owned')
    return path


def store(target, image):
    if hashlib.sha256(image).hexdigest() + '.webp' != target.name:
        raise ValueError('different derivative; check source and encoder')
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        tmp.write(image)
    Path(tmp.name).replace(target)


class Overlay:
    """Immutable catalog per server startup; recover images off the answer path."""
    def __init__(self, root, *, recover=False):
        self.root = cache_root(root)
        self.images = cache_root(self.root / 'portraits', create=True)
        self.catalog = json.loads((ASSETS / 'players.json').read_bytes())
        extra = self.root / 'players.json'
        if extra.exists():
            if extra.is_symlink() or extra.stat().st_size > 8_000_000:
                raise ValueError('unexpected register')
            overlay = json.loads(extra.read_bytes())
            if (not isinstance(overlay, dict) or overlay.get('schema') != 2 or
                    not isinstance(overlay.get('assets'), dict) or not isinstance(overlay.get('players'), dict)):
                raise ValueError('invalid register')
            known = {p['originalSha1'] for p in self.catalog['assets'].values()}
            fields = ('assetId','mlbam','file','title','credit','source','license','licenseUrl','identity',
                      'changes','reviewed','acquired','version','originalSha1','thumbnail','thumbnailSha256',
                      'crop','team','neutral','context','capture','precision')
            for key, raw in overlay['assets'].items():
                row = {k:raw[k] for k in fields}
                check_origin(row)
                if (not all(isinstance(v, str) and len(v) < 2048 for k,v in row.items()
                            if k not in ('crop','neutral','capture','team')) or
                        not all(v is None or isinstance(v, str) for v in (row['capture'],row['team'])) or
                        type(row['neutral']) is not bool or not isinstance(row['crop'],list) or
                        len(row['crop'])!=3 or not all(type(v) is int for v in row['crop'])):
                    raise ValueError('invalid asset metadata')
                context = metadata({k:row[k] for k in ('team','neutral','capture','context')})
                if (context['precision'] != row['precision'] or not re.fullmatch('[a-f0-9]{40}', row['originalSha1']) or
                        not re.fullmatch('[a-f0-9]{64}', row['thumbnailSha256'])):
                    raise ValueError('invalid source metadata')
                pid = row['mlbam']
                who = overlay['players'][pid]
                if (not re.fullmatch('[0-9]{6}', pid) or not re.fullmatch('[a-f0-9]{64}', key) or
                        row['file'] != key+'.webp' or row['assetId'] != key or key not in who['assets']):
                    raise ValueError('invalid asset binding')
                if key in self.catalog['assets'] or row['originalSha1'] in known:
                    continue
                known.add(row['originalSha1'])
                self.catalog['assets'][key] = row
                if (not isinstance(who['name'],str) or not isinstance(who['aliases'],list) or
                        not all(isinstance(v,str) for v in who['aliases'])):
                    raise ValueError('invalid identity')
                entry = self.catalog['players'].setdefault(pid, dict(name=who['name'], aliases=who['aliases'],
                                                                    identity=row['identity'], assets=[]))
                entry['assets'].append(key)
        self.recover = recover
        self.lock = threading.Lock()
        self.tried = set()
        self.queue = threading.BoundedSemaphore(6)

    def image(self, name):
        if not re.fullmatch('[a-f0-9]{64}\\.webp', name):
            return None
        row = self.catalog['assets'].get(name[:-5])
        if not row or row['file'] != name:
            return None
        target = self.images / name
        if target.exists():
            if target.is_symlink() or target.stat().st_size > 500_000:
                return None
            image = target.read_bytes()
            return image if hashlib.sha256(image).hexdigest() == name[:-5] else None
        # At most one fetch in flight, no retry storms. This is an image GET,
        # never the query worker; the anonymous silhouette is already visible.
        if not self.recover or not self.queue.acquire(blocking=False):
            return None
        try:
            with self.lock:
                if not self.recover or name in self.tried or len(self.tried) >= 30:
                    return None
                self.tried.add(name)
                check_origin(row)
                image = crop(get(row['thumbnail']), row)
                store(target, image)
                return image
        except RuntimeError:
            self.recover = False  # provider stop: no retries, including queued requests
        except Exception:
            # Missing optional tooling, decoding, transport or pin failures.
            return None
        finally:
            self.queue.release()
