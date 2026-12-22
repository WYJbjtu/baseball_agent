"""Resolve, review and install Creative Commons portraits by MLBAM identity."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1] / 'ballagent'
if __name__ == '__main__' and not __package__:
    sys.path.insert(0, str(ROOT.parent))
from ballagent.portraits import cache_root, check_origin, crop, get, license_url, metadata, store
WIKI = ROOT / 'wiki_assets' / 'players.json'
ASSETS = ROOT / 'ui' / 'assets'
INDEX = ASSETS / 'players.json'
IMAGES = ASSETS / 'portraits'
API = 'https://commons.wikimedia.org/w/api.php'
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
                categories=value('Categories'), description=value('ImageDescription'), dateHint=value('DateTimeOriginal'))


def preview(work, titles, photo=None, refresh=False):
    if work.resolve().is_relative_to(ROOT.parent):
        raise ValueError('keep unreviewed candidates outside the project')
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    wiki = read(WIKI)
    published = read(INDEX, {'players': {}})
    for name, expected in titles:
        if expected and (work / f'{expected}.json').exists():
            continue
        try:
            pid, who = discover(name, expected, photo)
            path = work / f'{pid}.json'
            if path.exists():
                continue
            if not refresh and any(p['title'] == who['title'] for p in variants(published, pid)):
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


def variants(catalog, pid):
    return [catalog['assets'][key] for key in catalog['players'].get(pid, {}).get('assets', [])]


def append(catalog, pid, row, evidence):
    check_origin(row)
    key = row['file'][:-5]
    wiki = read(WIKI).get(pid)
    name, aliases = row.pop('name'), row.pop('aliases', [])
    who = catalog['players'].setdefault(pid, dict(name=wiki[0] if wiki else name,
              aliases=wiki[2:] if wiki else aliases, identity=row['identity'], assets=[]))
    if key in catalog['assets'] and key in who['assets']:
        return  # idempotent; don't overwrite an earlier review
    if not re.fullmatch('[a-f0-9]{64}', key) or key in catalog['assets'] or any(
            a['originalSha1'] == row['originalSha1'] or a['thumbnailSha256'] == row['thumbnailSha256']
            for a in catalog['assets'].values()):
        raise ValueError('duplicate image: review before adding another identity or crop')
    catalog['assets'][key] = dict(row, mlbam=pid, assetId=key, **metadata(evidence))
    who['assets'].append(key)


def migrate(context):
    previous = read(INDEX)
    if previous.get('schema') == 2:
        return
    catalog = {'schema':2, 'asOf':today(), 'players':{}, 'assets':{}}
    for pid, row in previous['players'].items():
        if hashlib.sha256((IMAGES / row['file']).read_bytes()).hexdigest()+'.webp' != row['file']:
            raise ValueError('restore original derivative before migration')
        append(catalog, pid, row, context.get(pid, {}))
    save(INDEX, catalog)


def paths(cache):
    if cache is None:
        return INDEX, IMAGES
    cache = cache_root(cache, create=True)
    return cache / 'players.json', cache_root(cache / 'portraits', create=True)


def install(work, approvals, *, cache=None, lazy=False):
    """An approval binds the human-reviewed thumbnail bytes, not just a URL, to an ID."""
    if lazy and not cache:
        raise ValueError('lazy derivatives only allowed in a private cache')
    index, directory = paths(cache)
    catalog = read(index, {'schema':2, 'players':{}, 'assets':{}})
    images = {}
    for pid, (sha, x, y, size, *context) in approvals.items():
        if not re.fullmatch(r'\d{6}', pid):
            raise ValueError('expected MLBAM ID')
        row = read(work / f'{pid}.json')
        if (row.pop('mlbam') != pid or row['thumbnailSha256'] != sha or
                row['licenseUrl'] != license_url(row['license']) or not row['credit']):
            raise ValueError('approval mismatch')
        if re.search(r'review needed|needs review|disputed|deletion request|youtube', row['categories'], re.I):
            raise ValueError('review needed, disputed or video-derived material')
        row['credit'] = credit(row['credit'])
        # Copy only the attribution/restore contract, never review cache prose.
        row = {k:row[k] for k in ('name','aliases','identity','title','credit','source','license','licenseUrl',
                                  'changes','acquired','version','originalSha1','thumbnail','thumbnailSha256')}
        row.update(crop=[x, y, size], reviewed=today())
        image = crop((work / f'{pid}.img').read_bytes(), row)
        row['file'] = hashlib.sha256(image).hexdigest() + '.webp'
        images[row['file']] = image
        append(catalog, pid, row, *context or [{}])
    directory.mkdir(parents=True, exist_ok=True)
    for name, image in images.items():
        target = directory / name
        if not lazy and not target.exists():
            store(target, image)
    catalog['asOf'] = today()
    save(index, catalog)


def restore(ids, cache=None):
    """Recreate missing local derivatives only if both input and output match their pins."""
    index, directory = paths(cache)
    catalog = read(index)
    directory.mkdir(parents=True, exist_ok=True)
    for row in (p for pid in ids or catalog['players'] for p in variants(catalog, pid)):
        name = row['file']
        if not re.fullmatch(r'[a-f0-9]{64}\.webp', name):
            raise ValueError('invalid asset filename')
        target = directory / name
        if target.exists():
            if hashlib.sha256(target.read_bytes()).hexdigest() != name[:-5]:
                raise ValueError('existing derivative differs: inspect before removing')
            continue
        check_origin(row)
        store(target, crop(get(row['thumbnail']), row))


def resolve(args):
    """An operator supplies a public identity; no chat or dossier is used for discovery."""
    pid = args.mlbam
    if not re.fullmatch(r'[0-9]{6}', pid):
        raise ValueError('expected MLBAM ID')
    for cache in ([args.cache, None] if args.cache else [None]):
        index, _ = paths(cache)
        for photo in variants(read(index, {'players':{}}), pid):
            if args.photo and photo['title'] != args.photo:
                continue
            if args.team and photo['team'] != args.team:
                continue
            if args.season and not (photo['capture'] or '').startswith(str(args.season)):
                continue
            restore([pid], cache)
            print('Verified, cached:', photo['assetId'], photo['team'], photo['capture'])
            return
    preview(args.work, [(args.title, pid)], args.photo, refresh=True)
    print('Review the candidate against the requested club and period before approval. No automatic publication.')


def coverage(archive):
    pics = set(read(INDEX)['players'])
    wiki = set(read(WIKI))
    catalog = read(INDEX)
    print('Catalog:', len(pics), 'identities;', len(catalog['assets']), 'photos;',
          sum(len(w['assets']) > 1 for w in catalog['players'].values()), 'with variants;',
          'Wiki:', len(pics & wiki), '/', len(wiki))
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
    sub = cmd.add_parser('resolve')
    sub.add_argument('work', type=Path)
    sub.add_argument('mlbam')
    sub.add_argument('title', help='public canonical English Wikipedia biography')
    sub.add_argument('--team')
    sub.add_argument('--season', type=int)
    sub.add_argument('--photo')
    sub.add_argument('--cache', type=Path)
    sub = cmd.add_parser('restore')
    sub.add_argument('ids', nargs='*', help='MLBAM IDs (default: all)')
    sub.add_argument('--cache', type=Path)
    cmd.add_parser('migrate').add_argument('context', type=Path)
    sub = cmd.add_parser('install')
    sub.add_argument('--cache', type=Path, help='install into a private local overlay instead of the release')
    sub.add_argument('--lazy', action='store_true', help='cache just reviewed pins for on-demand restoration')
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
    elif args.command == 'resolve':
        resolve(args)
    elif args.command == 'migrate':
        migrate(read(args.context))
    elif args.command == 'restore':
        restore(args.ids, args.cache)
    elif args.command == 'install':
        install(args.work, read(args.approvals), cache=args.cache, lazy=args.lazy)
    else:
        coverage(args.archive)


if __name__ == '__main__':
    main()
