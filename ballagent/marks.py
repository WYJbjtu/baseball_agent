"""Opt-in, operator-licensed local club marks. No acquisition or redistribution.

Validate the private register with python -m ballagent.marks /absolute/path.
The operator must verify the grant and the period represented by each design.
"""
from datetime import date, datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
import re
import stat

from .portraits import ASSETS, cache_root
from .teams import edition

PUBLIC = ('club_id', 'variant', 'surface', 'first', 'last', 'credit', 'sha256')
FIELDS = {*PUBLIC, 'source', 'permission', 'scope', 'expires'}


def private_bytes(path, limit):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
            info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > limit):
        raise ValueError('expected a bounded, private regular file')
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) != info.st_size:
        raise ValueError('file changed')
    return data


def checked_png(root, digest):
    """Only pinned, static PNGs. Exclude embedded metadata, scripts and trailers."""
    from PIL import Image
    data = private_bytes(root / (digest + '.png'), 512_000)
    if sha256(data).hexdigest() != digest:
        raise ValueError('PNG digest mismatch')
    if (data[:8] != b'\x89PNG\r\n\x1a\n' or data[8:16] != b'\0\0\0\rIHDR' or
            not all(1 <= int.from_bytes(data[i:i+4], 'big') <= 1024 for i in (16, 20))):
        raise ValueError('expected a PNG up to 1024 px')
    i = 8
    while i < len(data):
        kind = data[i+4:i+8]
        if (kind == b'IHDR' and i != 8) or kind not in (b'IHDR', b'PLTE', b'tRNS', b'sRGB', b'gAMA', b'pHYs', b'cHRM', b'IDAT', b'IEND'):
            raise ValueError('unsupported PNG chunk')
        i += 12 + int.from_bytes(data[i:i+4], 'big')
        if kind == b'IEND':
            break
    if i != len(data) or not data.endswith(b'\0\0\0\0IEND\xaeB`\x82'):
        raise ValueError('incomplete PNG or trailing content')
    with Image.open(BytesIO(data), formats=('PNG',)) as image:
        image.verify()
    with Image.open(BytesIO(data), formats=('PNG',)) as image:
        image.load()
    return data


class Marks:
    """Read once at startup. Check expiry again for each catalog and byte request."""
    def __init__(self, path):
        root = cache_root(path)
        clubs = {team['id']: team['code'] for team in json.loads((ASSETS/'parks.json').read_bytes())['teams']}
        records = json.loads(private_bytes(root / 'marks.json', 512_000))
        if not isinstance(records, list) or len(records) > 360:
            raise ValueError('expected a JSON list of up to 360 mark records')
        self._images = {}
        self._records = []
        slots = set()
        size = 0
        for index, row in enumerate(records):
            try:
                if (not isinstance(row, dict) or set(row) != FIELDS or
                        type(row['club_id']) is not int or row['club_id'] not in clubs or
                        row['variant'] not in ('cap', 'uniform', 'primary') or
                        row['surface'] not in ('light', 'dark', 'either') or
                        row['scope'] != 'local_display' or
                        not all(isinstance(row[k], str) and row[k].isprintable() and
                                row[k].strip() and len(row[k]) <= 500
                                for k in ('credit', 'source', 'permission')) or
                        not re.fullmatch('[0-9a-f]{64}', row['sha256'])):
                    raise ValueError('invalid mark metadata')
                expires = date.fromisoformat(row['expires']) if row['expires'] is not None else date.max
                if expires < datetime.now(timezone.utc).date():
                    continue
                first, last = row['first'], row['last']
                years = [None]
                if first is not None or last is not None:
                    code = clubs[row['club_id']]
                    if (type(first) is not int or type(last) is not int or first > last or
                            edition(code, first) != edition(code, last)):
                        raise ValueError('identify one dated club edition per record')
                    years = range(first, last + 1)
                for year in years:
                    key = (row['club_id'], row['variant'], row['surface'], year)
                    if key in slots:
                        raise ValueError('overlapping marks')
                    slots.add(key)
                digest = row['sha256']
                if digest not in self._images:
                    data = checked_png(root, digest)
                    size += len(data)
                    if size > 24_000_000:
                        raise ValueError('register exceeds 24 MB')
                    self._images[digest] = data
                self._records.append((expires, {k:row[k] for k in PUBLIC}))
            except (OSError, ValueError, TypeError, SyntaxError, OverflowError) as exc:
                raise ValueError(f'invalid mark record {index + 1}') from exc

    def catalog(self):
        today = datetime.now(timezone.utc).date()
        return [record for expires, record in self._records if expires >= today]

    def image(self, filename):
        if any(record['sha256'] + '.png' == filename for record in self.catalog()):
            return self._images[filename[:-4]]
        return None


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory')
    args = parser.parse_args()
    records = Marks(args.directory).catalog()
    print(f"{len(records)} active records for {len({r['club_id'] for r in records})} clubs")
