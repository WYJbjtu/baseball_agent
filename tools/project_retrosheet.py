"""Offline, deterministic column projection of the three reviewed Retrosheet season ZIPs.

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".
"""
import csv
import hashlib
import io
from pathlib import Path
import sys
import zipfile

import pyarrow as pa
import pyarrow.parquet as pq


ARCHIVES={2017:'8e5a15448b411958fcb05d2e8a0ca9a45bcee999a1aa6cd16769a32af5234995',
          2023:'d343e44aedd1c95688af7d9fe038bd0d445d6569f3e7efc092062fd1d40d3e5c',
          2026:'6d63c69145d9bb09c61299c18c2db3b14d8bb9cf8ff57350c81729ff24d68ed5'}


def project(root,year,digest):
    data=(root/f'{year}csvs.zip').read_bytes()
    if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('unreviewed edition')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        def read(name):
            with z.open(f'{year}{name}.csv') as f:
                yield from csv.DictReader(io.TextIOWrapper(f,encoding='utf8'))
        def key(r):return r['gid'],r['team'],r['id']
        names={(r['id'],r['first']+' '+r['last']) for r in read('allplayers')}
        if len(names)!=len(dict(names)):raise ValueError('ambiguous Retro ID')
        names=dict(names);games={r['gid']:r for r in read('gameinfo')}
        arms={};seen=set();rows=[]
        for r in read('pitching'):
            if r['stattype']=='value':
                if key(r) in arms:raise ValueError('duplicate pitching record')
                arms[key(r)]=r
        for r in read('batting'):
            if r['stattype']!='value':continue
            gid,team,pid=key(r);g=games[gid];p=arms.pop(key(r),{})
            home=g['hometeam']==team
            if (key(r) in seen or g['season']!=str(year) or g['date']!=r['date'] or g['gametype']!=r['gametype'] or
                    {team,r['opp']}!={g['visteam'],g['hometeam']}):raise ValueError('unmatched or duplicate game record')
            seen.add(key(r))
            if g['gametype']=='allstar':continue  # not regular club affiliations
            d=g['date']
            rows.append(dict(gid=gid,date=f'{d[:4]}-{d[4:6]}-{d[6:]}',competition=g['gametype'],team=team,opponent=r['opp'],
                             runs=int(g['hruns' if home else 'vruns']),against=int(g['vruns' if home else 'hruns']),
                             retro_id=pid,player=names[pid],starting_slot=int(r['b_lp']) if r['b_seq']=='1' else None,
                             pitcher_order=int(p['p_seq']) if p else None,outs=int(p['p_ipouts']) if p else None,
                             strikeouts=int(p['p_k']) if p else None,earned_runs=int(p['p_er']) if p else None))
            if p and (p['p_gs']=='1')!=(p['p_seq']=='1'):raise ValueError('unmatched starter')
        if arms:raise ValueError('pitcher absent from participation records')
    table=pa.Table.from_pylist(rows).replace_schema_metadata({'credit':__doc__,'zip_sha256':digest})
    out=Path(__file__).resolve().parents[1]/'ballagent'/'retrosheet_data'/f'{year}.parquet'
    out.parent.mkdir(exist_ok=True)
    pq.write_table(table,out,compression='zstd',compression_level=12)
    print(year,len(rows),out.stat().st_size,hashlib.sha256(out.read_bytes()).hexdigest())


if __name__=='__main__':
    for year,digest in ARCHIVES.items():project(Path(sys.argv[1]),year,digest)
