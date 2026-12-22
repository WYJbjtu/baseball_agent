"""Prepare *reviewed* Creative Commons portraits. No runtime downloads or name joins."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1] / 'ballagent'
WIKI = ROOT / 'wiki_assets' / 'players.json'
ASSETS = ROOT / 'ui' / 'assets'
INDEX = ASSETS / 'players.json'
IMAGES = ASSETS / 'portraits'
UA = 'BaseballAgentV2/1.0 (https://github.com/WYJbjtu/baseball_agent; editorial portrait preparation)'
API = 'https://commons.wikimedia.org/w/api.php'
LICENSE = re.compile(r'CC BY(-SA)? (2\.0|2\.5|3\.0|4\.0)')
PHOTO = re.compile(r'File:[^/\n]+\.(?:jpe?g|png)', re.I)
CHANGES = 'Square crop, resize and WebP conversion; adapted image under the same license.'


def today():
    return datetime.now(timezone.utc).date().isoformat()


def read(path, default=None):
    return json.loads(path.read_text('utf-8')) if path.exists() else default


def save(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + '\n', 'utf-8')
    tmp.replace(path)


def get(url, **params):
    """Only Wikimedia endpoints. One in flight. Never retry or follow a redirect."""
    import requests
    u = urlsplit(url)
    if (u.scheme != 'https' or (u.netloc, u.path.split('/')[1]) not in {
            ('en.wikipedia.org', 'wiki'), ('commons.wikimedia.org', 'w'),
            ('upload.wikimedia.org', 'wikipedia'), ('thumb.wikimedia.org', 'wikipedia')}):
        raise ValueError('unexpected origin')
    time.sleep(.45)
    with requests.get(url, headers={'User-Agent': UA}, timeout=20, params=params,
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


def discover(name, expected, photo=None):
    """Require a profile and a Commons photo (infobox by default) on the same page."""
    from bs4 import BeautifulSoup
    url = 'https://en.wikipedia.org/wiki/' + quote(name.replace(' ', '_'), safe='().,-')
    page = BeautifulSoup(get(url), 'html.parser')
    ids = set()
    for link in page.select('a[href]'):
        u = urlsplit(link['href'])
        if u.hostname in ('www.mlb.com', 'mlb.com'):
            # The dedicated statistics link, not slugged references to teammates.
            match = re.fullmatch(r'/player/(\d{6})/?', u.path)
            if match:
                ids.add(match[1])
    if len(ids) != 1 or expected and ids != {expected}:
        raise ValueError('missing, ambiguous or conflicting MLB profile')
    photos = [unquote(img['resource'].split('/wiki/')[-1]).replace('_', ' ')
              for img in page.select('img[resource]' if photo else '.infobox-image img[resource]')
              if '/wikipedia/commons/' in img.get('src', '')]
    if not photos or photo and photo not in photos:
        raise ValueError('no Commons portrait candidate')
    title = photo or photos[0]
    if not PHOTO.fullmatch(title):
        raise ValueError('unsupported medium')
    return ids.pop(), {'name': name.split(' (')[0], 'identity': url, 'title': title}


def credit(line):
    # Keep names, handles and crop credits; discard stock location/contact link captions.
    return re.sub(r' from [A-Za-z .,-]+, (?:USA|United States|PA)$', '', line.split(': Flickr ,')[0]).strip()


def license_url(license):
    m = LICENSE.fullmatch(license)
    if not m:
        raise ValueError('license outside allowlist')
    return f'https://creativecommons.org/licenses/by{"-sa" if m[1] else ""}/{m[2]}/'


def commons(title):
    from bs4 import BeautifulSoup
    data = json.loads(get(API, action='query', format='json', prop='imageinfo', titles=title,
                          iiprop='url|extmetadata|sha1|timestamp', iiurlwidth='500', maxlag=5))
    if 'error' in data:
        raise RuntimeError(data['error']['code'])
    pages = list(data['query']['pages'].values())
    if len(pages) != 1 or not pages[0].get('imageinfo'):
        raise ValueError('missing Commons image')
    info = pages[0]['imageinfo'][0]
    meta = info['extmetadata']

    def value(key):
        raw = meta.get(key, {}).get('value', '')
        return ' '.join(BeautifulSoup(raw, 'html.parser').stripped_strings) if '<' in raw else raw.strip()

    license = value('LicenseShortName')
    link = license_url(license)
    if value('LicenseUrl').replace('http:', 'https:').rstrip('/') != link.rstrip('/'):
        raise ValueError('license URL mismatch')
    if not value('Artist') or value('Restrictions') or value('Attribution'):
        raise ValueError('missing artist or special terms: review separately')
    if not info['descriptionurl'].startswith('https://commons.wikimedia.org/wiki/File:'):
        raise ValueError('unexpected source link')
    return dict(credit=value('Artist'), source=info['descriptionurl'], license=license,
                licenseUrl=link, changes=CHANGES, acquired=today(), version=info['timestamp'],
                originalSha1=info['sha1'], thumbnail=info['thumburl'].split('?')[0],
                categories=value('Categories'), description=value('ImageDescription'))


def preview(work, titles, photo=None, refresh=False):
    if work.resolve().is_relative_to(ROOT.parent):
        raise ValueError('keep unreviewed candidates outside the project')
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    wiki = read(WIKI)
    published = read(INDEX, {'players': {}})['players']
    for name, expected in titles:
        if expected and (work / f'{expected}.json').exists():
            continue
        try:
            pid, who = discover(name, expected, photo)
            path = work / f'{pid}.json'
            if path.exists():
                continue
            if not refresh and published.get(pid, {}).get('title') == who['title']:
                print(name, 'unchanged candidate'); continue
            who.update(commons(who['title']))
            who['name'], _, *aliases = wiki.get(pid, [who['name'], None])
            who.update(aliases=aliases, mlbam=pid)
            image = get(who['thumbnail'])
            who['thumbnailSha256'] = hashlib.sha256(image).hexdigest()
            (work / f'{pid}.img').write_bytes(image)
            save(path, who)
            print(pid, name, who['license'], who['credit'][:80])
        except ValueError as error:
            print(name, 'skipped:', error)


def crop(image, row):
    from PIL import Image
    if hashlib.sha256(image).hexdigest() != row['thumbnailSha256']:
        raise ValueError('thumbnail changed; review again')
    x, y, size = row['crop']
    with Image.open(io.BytesIO(image), formats=('JPEG', 'PNG')) as src:
        if (src.width * src.height > 5_000_000 or min(x, y) < 0 or size < 96
                or x + size > src.width or y + size > src.height):
            raise ValueError(f'invalid crop {row["crop"]} for {src.size}')
        square = src.convert('RGB').crop((x, y, x + size, y + size))
        output = io.BytesIO()
        square.resize((240, 240), Image.Resampling.LANCZOS).save(output, 'WEBP', quality=87, method=6)
        return output.getvalue()


def install(work, approvals):
    """An approval binds the human-reviewed thumbnail bytes, not just a URL, to an ID."""
    catalog = read(INDEX, {'players': {}})
    players = catalog['players']
    images = {}
    for pid, (sha, x, y, size) in approvals.items():
        if not re.fullmatch(r'\d{6}', pid):
            raise ValueError('expected MLBAM ID')
        row = read(work / f'{pid}.json')
        if (row.pop('mlbam') != pid or row['thumbnailSha256'] != sha or
                row['licenseUrl'] != license_url(row['license']) or not row['credit']):
            raise ValueError('approval mismatch')
        if re.search(r'review needed|needs review|disputed|deletion request|youtube', row['categories'], re.I):
            raise ValueError('review needed, disputed or video-derived material')
        row['credit'] = credit(row['credit'])
        del row['description'], row['categories']  # review context only; no imported prose
        row.update(crop=[x, y, size], reviewed=today())
        image = crop((work / f'{pid}.img').read_bytes(), row)
        row['file'] = hashlib.sha256(image).hexdigest() + '.webp'
        images[row['file']] = image
        players[pid] = row
    for key in ('originalSha1', 'file'):
        if len({v[key] for v in players.values()}) != len(players):
            raise ValueError('duplicate image across identities')
    IMAGES.mkdir(parents=True, exist_ok=True)
    for name, image in images.items():
        if not (IMAGES / name).exists():
            (IMAGES / name).write_bytes(image)
    catalog['asOf'] = today()
    save(INDEX, catalog)
    for path in IMAGES.glob('*.webp'):
        if path.name not in {row['file'] for row in players.values()}:
            print('Check obsolete file before manually removing:', path.name)


def restore(ids):
    """Recreate missing local derivatives only if both input and output match their pins."""
    players = read(INDEX)['players']
    IMAGES.mkdir(parents=True, exist_ok=True)
    for pid in ids or players:
        row = players[pid]
        name = row['file']
        if not re.fullmatch(r'[a-f0-9]{64}\.webp', name):
            raise ValueError('invalid asset filename')
        target = IMAGES / name
        if target.exists():
            if hashlib.sha256(target.read_bytes()).hexdigest() != name[:-5]:
                raise ValueError('existing derivative differs: inspect before removing')
            continue
        image = crop(get(row['thumbnail']), row)
        if hashlib.sha256(image).hexdigest() != name[:-5]:
            raise ValueError('different encoder or crop; restore from Git or review afresh')
        target.write_bytes(image)


def coverage(archive):
    pics = set(read(INDEX)['players'])
    wiki = set(read(WIKI))
    print('Catalog:', len(pics), 'Wiki:', len(pics & wiki), '/', len(wiki))
    if archive:
        import duckdb
        # Mirror knowledge_data.archive_records' identity guards; never send names/IDs to a service.
        counts = Counter()
        with duckdb.connect(':memory:') as db:
            for path in sorted(archive.glob('mlb_statcast_[0-9][0-9][0-9][0-9].parquet')):
                if path.is_symlink() or not path.is_file() or path.stat().st_size > 512 * 1024**2:
                    raise ValueError('invalid archive partition')
                year = int(path.stem[-4:])
                for pid, name, n in db.execute('''select pitcher, player_name, count(*) from read_parquet(?)
                        where pitcher > 0 and year(game_date) = ? group by 1, 2''', [str(path), year]).fetchall():
                    if name and name.isprintable() and len(name) <= 70:
                        counts[pid] += n
        if not counts:
            raise ValueError('no valid archive pitchers')
        rows = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        for group, pool in [('Directory', rows), ('Top 50 by rows', rows[:50])]:
            print(group, len(pics & {str(pid) for pid, _ in pool}), '/', len(pool))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cmd = cli.add_subparsers(dest='command', required=True)
    sub = cmd.add_parser('preview')
    sub.add_argument('work', type=Path)
    sub.add_argument('titles', nargs='*', help='canonical public English Wikipedia page titles')
    sub.add_argument('--wiki', action='store_true', help='also look up the project-authored Wiki seeds')
    sub.add_argument('--photo', help='alternative Commons File: title present in this biography')
    sub.add_argument('--refresh', action='store_true', help='recheck even published titles in a fresh workdir')
    cmd.add_parser('restore').add_argument('ids', nargs='*', help='MLBAM IDs (default: all)')
    sub = cmd.add_parser('install')
    sub.add_argument('work', type=Path)
    sub.add_argument('approvals', type=Path)
    cmd.add_parser('coverage').add_argument('--archive', type=Path)
    args = cli.parse_args()
    if args.command == 'preview':
        titles = [(name, None) for name in args.titles]
        if args.wiki:
            titles.extend((entry[0], pid) for pid, entry in read(WIKI).items())
        if args.photo and len(titles) != 1:
            cli.error('--photo requires a single biography')
        preview(args.work, titles, args.photo, args.refresh)
    elif args.command == 'restore':
        restore(args.ids)
    elif args.command == 'install':
        install(args.work, read(args.approvals))
    else:
        coverage(args.archive)


if __name__ == '__main__':
    main()
