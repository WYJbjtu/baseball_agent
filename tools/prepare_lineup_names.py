"""Offline optional local nameplate index. Never modify the sealed edition."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

from ballagent import foundation_names, lineup_names, product


def build(root, register):
    from ballagent.foundation_store import digest
    directory = lineup_names.edition_digest(root)
    raw = (root/'directory.json').read_bytes()
    if sha256(raw).hexdigest()!=directory:
        raise ValueError('identity directory differs from seal')
    pin = json.loads(raw)['register']
    if digest(register)!=pin:
        raise ValueError('use the original register for this edition')
    entries = {}
    ids = Counter()
    # Do not expose biographical data, debut dates, affiliations or raw
    # records. A missing bridge or duplicate match blocks that display key.
    fields = ('key_mlbam','name_first','name_last','name_suffix','mlb_played_first')
    for key,first,last,suffix,played in foundation_names.columns(register,fields):
        if not (first and last and played):
            continue
        name = ' '.join(s for s in (first,last,suffix) if s)
        if not name.isprintable() or len(name)>80:
            continue
        bound = None
        if key.isdecimal() and 0<int(key)<10**9:
            bound = [int(key),name]
            ids[bound[0]] += 1
        for label in {lineup_names.key(first+' '+last),lineup_names.key(name)}:
            entries[label] = bound if label not in entries else None
    if digest(register)!=pin:
        raise ValueError('register changed')
    players = {k:(v if v and ids[v[0]]==1 else None) for k,v in entries.items()}
    raw = json.dumps(dict(directory=directory,credit=foundation_names.CREDIT,players=players),
                     ensure_ascii=False,separators=(',',':')).encode('utf-8')
    if not players or len(raw)>lineup_names.LIMIT:
        raise ValueError('invalid projection size')
    return raw


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('register',type=Path)
    args = parser.parse_args()
    raw = build(args.root,args.register)
    target = product.directory()/lineup_names.FILE
    with tempfile.NamedTemporaryFile(dir=target.parent) as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
        # Exclusive installation. Updating a private selection is a
        # deliberate offline operation after retaining the old version.
        os.link(out.name,target)
    print('Installed private editorial labels:',len(raw),'bytes')


if __name__=='__main__':
    main()
