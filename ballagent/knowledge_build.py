"""Atomic Shared Knowledge builds and per-pack updates. No network or in-place writes."""
from collections import Counter,defaultdict
from contextlib import closing, contextmanager
from datetime import date
from typing import get_args
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from time import monotonic

from .knowledge import Knowledge,canon,checksum,connect,database,encode,encoder,tokens,unpack
from .knowledge_data import DATA,REVIEW,SOURCES,archive_records,authored,sha
from .domain import Collection, normal
from . import knowledge_wiki as wiki

FORMAT='baseball-kb-3'
HISTORY='''CREATE TABLE IF NOT EXISTS snapshots(
 generation INTEGER PRIMARY KEY, fingerprint TEXT, manifest TEXT, refs TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
 CREATE TABLE IF NOT EXISTS encoders(sha256 TEXT PRIMARY KEY, vocab TEXT, basis BLOB, dim INTEGER);
 CREATE TABLE IF NOT EXISTS club(id TEXT, code TEXT, PRIMARY KEY(id, code));
 CREATE INDEX IF NOT EXISTS by_club ON club(code,id);
 CREATE INDEX IF NOT EXISTS by_pack ON active(pack,id);
 CREATE INDEX IF NOT EXISTS by_alias_owner ON alias(id);
 CREATE INDEX IF NOT EXISTS by_year ON season(year,id);'''
DDL='''CREATE TABLE IF NOT EXISTS records(ref TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE active(id TEXT UNIQUE NOT NULL,ref TEXT UNIQUE NOT NULL,collection TEXT,source TEXT,dated INTEGER,day TEXT,vec BLOB,pack TEXT);
CREATE TABLE alias(key TEXT,id TEXT,PRIMARY KEY(key,id));
CREATE TABLE season(id TEXT,year INTEGER,PRIMARY KEY(id,year));
CREATE TABLE person(id TEXT,pid INTEGER,PRIMARY KEY(id,pid)); CREATE INDEX by_person ON person(pid,id);
CREATE VIRTUAL TABLE chunks USING fts5(title,aliases,body,tokenize='unicode61');
CREATE TABLE build(fingerprint TEXT,manifest TEXT,vocab TEXT,basis BLOB,dim INTEGER);'''

def fit(rows):
    import numpy as np
    from scipy.sparse import csr_matrix
    from scipy.sparse.linalg import svds
    # Balance authored sections against repeated roster/appearance templates.
    groups=defaultdict(list)
    for r in rows:groups[r['collection']].append(r)
    docs=[]
    for group in groups.values():
        for r in sorted(group,key=lambda r:hashlib.sha256(r['id'].encode()).digest())[:96]:
            docs.append(Counter(tokens(' '.join([r['title'],*r['aliases'],r['text'],r.get('zh','')]))))
            # Parallel editorial glosses share one bilingual pivot (title/aliases).
            # Model trained on corpus content, not on eval queries or answers.
            if r.get('zh'):docs.append(Counter(tokens(' '.join([r['title'],*r['aliases'],r['zh']]))))
    df=Counter(w for d in docs for w in d);words=sorted(df,key=lambda w:(-df[w],w))[:6000]
    vocab=[(w,1+math.log((1+len(docs))/(1+df[w]))) for w in words];idx={w:(i,idf) for i,(w,idf) in enumerate(vocab)}
    xs=[];ys=[];vals=[]
    for i,d in enumerate(docs):
        terms=[(idx[t][0],(1+math.log(n))*idx[t][1]) for t,n in d.items() if t in idx];norm=math.sqrt(sum(v*v for _,v in terms)) or 1
        for j,v in terms:xs.append(i);ys.append(j);vals.append(v/norm)
    mat=csr_matrix((vals,(xs,ys)),shape=(len(docs),len(words)));dim=min(48,min(mat.shape)-1)
    if dim<2:raise ValueError('not enough source sections to train semantic index')
    _,_,vt=svds(mat,k=dim,which='LM',v0=np.linspace(.1,1,min(mat.shape)),random_state=17)
    basis=vt[::-1].astype('<f4').copy()
    for row in basis:
        if row[np.argmax(abs(row))]<0:row*=-1
    return vocab,idx,basis


def validate(r):
    if not r['id'] or '@' in r['id'] or not r['title'] or not r['text'] or not r['version'] or r['source'] not in (*SOURCES,'retrosheet') or not r['url'].startswith(('dataset:','https://')):raise ValueError('invalid record/provenance')
    if r['collection'] not in get_args(Collection):raise ValueError('invalid collection')
    if r.get('pack'):
        reviewed=date.fromisoformat(r['reviewed'])
        if r['years'] and max(r['years'])>reviewed.year:raise ValueError('season later than review cutoff')
        if r['attributes'].get('date') and date.fromisoformat(r['attributes']['date'])>reviewed:raise ValueError('event later than review cutoff')
        wiki.check_provenance(r)
        if not all(isinstance(label,str) and label.strip() for label in r['aliases']):raise ValueError('invalid Wiki aliases')
        if not set(r['attributes'].get('clubs',[]))<=wiki.teams.CLUBS.keys():raise ValueError('invalid club code')
        if r['pack']!='reference' and r['years']!=[int(r['pack'])]:raise ValueError('invalid pack scope')
    if r['years']!=sorted(set(r['years'])) or any(not 1800<=y<=2100 for y in r['years']):raise ValueError('invalid season')
    if any(type(pid)!=int or pid<1 or not name.strip() for pid,name in r['people']):raise ValueError('invalid entity')
    if r['collection']=='metric' and not {'formula','numerator','denominator','calculable','fields','unit'}<=r['attributes'].keys():raise ValueError('missing metric definition')


def _base(root,legacy,daily):
    if root and (not root.is_absolute() or not root.is_dir()):raise ValueError('invalid archive location')
    files={};counts=Counter();items=list(authored());sources={sid:{'publisher':p,'scope':s,'permission':l,'reviewed':REVIEW} for sid,(p,s,l) in SOURCES.items()}
    if root:items.extend(archive_records(root,files,counts))
    extra={}
    if daily:
        from .knowledge_daily import daily_records
        items.extend(daily_records(daily,root,extra,counts))
    if root and not files:raise ValueError('no approved season partitions')
    # Salvage only bilingual search aliases for directory entries whose native ID AND canonical name agree.
    # Do not import biographies, authority flags, nicknames, current teams or V1 code.
    migration={};players={r['people'][0][0]:r for r in items if r['collection']=='player'}
    if legacy:
        if legacy.name!='players.json' or legacy.is_symlink() or legacy.stat().st_size>65536:raise ValueError('invalid legacy alias file')
        if sha(legacy)!='2d2b85938fade368013f2d1eb3d419ef357cf1833047261e248e5f0499809988':raise ValueError('unreviewed legacy alias edition')
        raw=json.loads(legacy.read_text());used=0
        for item in raw['items']:
            pid=item.get('payload',{}).get('player_id');row=players.get(pid)
            if not row or normal(item['title']) not in {normal(n) for _,n in row['people']}:counts['legacy_id_or_name_unconfirmed']+=1;continue
            als=[a for a in item['aliases'] if 4<=len(a)<=20 and all('\u3400'<=c<='\u9fff' for c in a)]
            if als:row['aliases']+=als;row['attributes']['search_only_aliases']=als;row['attributes']['alias_source']='V1 players.json '+sha(legacy);used+=1
            else:counts['no_eligible_full_alias']+=1
        migration={'source_sha256':sha(legacy),'records_with_search_aliases':used}
    seen={};bilingual=json.loads((DATA/'bilingual.json').read_text())
    for r in items:
        zh=bilingual.get(r['id']) or bilingual.get('field:'+r['attributes'].get('field',''))
        if zh:r['zh']=zh
        r['language']='en+zh' if zh else 'en';r['reviewed']=REVIEW
        validate(r);key=r['id']
        if key in seen:
            if r!=seen[key]:raise ValueError('conflicting stable record ID: '+key)
            counts['duplicate']+=1
        seen[key]=r
    binding={}
    if root and (root/'catalog.json').exists() and (root/'READY').exists():
        catalog = json.loads((root/'catalog.json').read_bytes())
        if 'mart' in catalog:
            from . import data_dictionary
            rows,binding['dictionary'] = data_dictionary.records(root)
            if rows.keys() & seen.keys():
                raise ValueError('duplicate schema record')
            for record in rows.values():
                validate(record)
            seen.update(rows)
        if 'defense' in catalog or 'mart' in catalog:
            binding['edition_seal']=(root/'READY').read_text()
    return seen, dict(**binding, partitions=files, daily_samples=extra, assets={p.name:sha(p) for p in DATA.glob('*.json')},
                      legacy_migration=migration, sources=sources, rejections=dict(counts))


def _wiki(select, with_logs):
    rows, reports = {}, {}
    for pack, items in wiki.packs(select, with_logs=with_logs):
        members = {}
        for r in items:
            r.update(pack=pack, language='en', reviewed=r.get('reviewed', wiki.REVIEW))
            if r['version']=='editorial-1': r['version']='wiki-1'
            r['aliases']=list(dict.fromkeys(r['aliases']))
            validate(r)
            key = r['id']
            if key in rows and rows[key] != r: raise ValueError('conflicting Wiki record: '+key)
            rows[key] = members[key] = r
        if not members: raise ValueError('empty Wiki pack')
        reports[pack] = dict(sha256=checksum(members), reviewed=min(r['reviewed'] for r in members.values()),
                             sources=dict(Counter(r['source'] for r in members.values())),
                             collections=dict(Counter(r['collection'] for r in members.values())))
    return rows, reports


def fingerprint(m, refs):
    inputs = {k:m[k] for k in ('partitions','daily_samples','assets','legacy_migration')}
    if 'dictionary' in m:inputs['dictionary']=m['dictionary']
    if 'edition_seal' in m:inputs['edition_seal']=m['edition_seal']
    if m['format']==FORMAT: inputs.update(wiki=m['wiki'], model_sha256=m['model_sha256'])
    elif m['format']!='baseball-kb-2': raise ValueError('unknown knowledge format')
    return checksum([m['format'],refs,m['sources'],inputs])


def vector(r, words, idx, basis):
    # Season rows have stable keys and BM25 documents, not thousands of near-identical vectors.
    if r.get('pack') not in (None, 'reference'): return None
    return encode(Counter(w for group in words for w in group),idx,basis).astype('<f4').tobytes()


def index(c, r, ref, idx, basis):
    key = r['id']
    labels = list(dict.fromkeys([key,r['title'],*r['aliases']]))
    words = [tokens(v) for v in (r['title'],' '.join(labels),r['text']+' '+r.get('zh',''))]
    body = canon(r)
    if not c.execute('insert or ignore into records values(?,?)',(ref,body)).rowcount:
        if c.execute('select body from records where ref=?',(ref,)).fetchone()[0]!=body:
            raise ValueError('conflicting retained revision')
    rowid = c.execute('insert into active values(?,?,?,?,?,?,?,?)',
        (key,ref,r['collection'],r['source'],int(bool(r['years'])),r['attributes'].get('date'),vector(r,words,idx,basis),r.get('pack'))).lastrowid
    c.executemany('insert or ignore into alias values(?,?)',((normal(a),key) for a in labels))
    c.executemany('insert into season values(?,?)',((key,y) for y in r['years']))
    c.executemany('insert into club values(?,?)',((key,code) for code in wiki.club_codes(r)))
    c.executemany('insert or ignore into person values(?,?)',((key,pid) for pid,n in r['people']))
    c.execute('insert into chunks(rowid,title,aliases,body) values(?,?,?,?)',(rowid,*(' '.join(t) for t in words)))


@contextmanager
def index_lock(path):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if path.is_symlink(): raise ValueError('invalid corpus location')
    with os.fdopen(os.open(str(path)+'.lock',os.O_CREAT|os.O_NOFOLLOW|os.O_RDWR,0o600),'a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


@contextmanager
def writer(path):
    with index_lock(path):
        # Verified release paths are process-stable. Refresh a mart by
        # selecting a fresh index path, including for restore and season edits.
        if path.with_suffix('.verified.json').exists():
            raise ValueError('verified serving index is immutable; choose a new index path')
        # A killed writer can leave a private, unpublished stage. Never resume its journal.
        prefix = '.'+path.name+'.stage-'
        pattern = re.compile(re.escape(prefix)+r'[a-z0-9_]{8}(?:-journal)?')
        for stale in path.parent.iterdir():
            if pattern.fullmatch(stale.name) and stale.is_file(): stale.unlink()
        fd,name = tempfile.mkstemp(prefix=prefix,dir=path.parent)
        os.close(fd)
        tmp = Path(name)
        try: yield tmp
        finally: tmp.unlink(missing_ok=True)


def build(path=None,root=None,legacy=None,force=False,*,daily=None,with_logs=True):
    return _publish(path, (root,legacy,daily), None, force, with_logs)


def season(path, year=None):
    """Install all packs on an existing edition, or replace one season and shared references."""
    return _publish(path, None, None if year is None else ['reference',str(year)], False, True)


def _reset_indexes(c):
    for table in ('chunks','alias','season','person','club','active','build'):
        c.execute('drop table '+table)
    c.executescript(DDL+HISTORY)


def _remember_encoder(c, m):
    c.execute('insert or ignore into encoders select ?,vocab,basis,dim from build', (m['model_sha256'],))


def _seal(c, m, ordered):
    if ordered != [r[0] for r in c.execute('select ref from active order by id')]:
        raise ValueError('incomplete generation')
    stamp = fingerprint(m, ordered)
    m.update(fingerprint=stamp, records=len(ordered), chunks=len(ordered),
             collections=dict(c.execute('select collection,count(*) from active group by collection')))
    c.execute('update build set fingerprint=?,manifest=?', (stamp,canon(m)))
    _remember_encoder(c, m)
    c.execute('insert into snapshots(fingerprint,manifest,refs) values(?,?,?)', (stamp,canon(m),canon(ordered)))
    c.execute("insert into chunks(chunks) values('integrity-check')")
    c.commit()
    if c.execute('pragma integrity_check').fetchone()!=('ok',): raise ValueError('SQLite integrity failure')


def _install(tmp, path):
    os.replace(tmp, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)


def restore(path, generation):
    """Rebuild the active indexes from retained evidence, not today's source files.

    Rollback is a new generation. Later revisions and their encoders stay available.
    A migrated v2 snapshot is published under v3 with the same refs and no Wiki packs.
    """
    start = monotonic()
    path = Path(path).expanduser().absolute()
    with writer(path) as tmp:
        with closing(sqlite3.connect(tmp)) as c:
            with closing(connect(path)) as prior: prior.backup(c)
            row = c.execute('select fingerprint,manifest,refs from snapshots where generation=?', (generation,)).fetchone()
            if not row: raise ValueError('unknown knowledge generation')
            stamp, manifest, refs = row
            m, ordered = json.loads(manifest), json.loads(refs)
            if stamp != m['fingerprint'] or stamp != fingerprint(m,ordered): raise ValueError('invalid snapshot')
            saved = c.execute('select vocab,basis,dim from encoders where sha256=?',(m['model_sha256'],)).fetchone()
            if not saved or hashlib.sha256(saved[0].encode()+saved[1]).hexdigest()!=m['model_sha256']:
                raise ValueError('missing or invalid snapshot encoder')
            idx,basis = encoder(stamp,*saved)
            _reset_indexes(c)
            c.execute('insert into build values(?,?,?,?,?)', ('','',*saved))
            for body in c.execute('select body,ref from json_each(?) j join records r on r.ref=j.value', (refs,)):
                r = unpack(body)
                ref = r.pop('ref')
                validate(r)
                index(c,r,ref,idx,basis)
            m.update(format=FORMAT, wiki=m.get('wiki',{}), seconds=round(monotonic()-start,3),
                     last_update={'restored_generation':generation,'indexed':len(ordered)})
            _seal(c,m,ordered)
        audit(tmp)
        _install(tmp,path)
        return m


def _publish(path, base, select, force, with_logs):
    start = monotonic()
    path = Path(path or database()).expanduser().absolute()
    with writer(path) as tmp:
        old = Knowledge(path).status() if path.exists() else None
        if not old and not base: raise ValueError('build a base edition first')
        rows, reports = _wiki(select, with_logs)
        if base:
            core, m = _base(*base)
            if rows.keys() & core.keys(): raise ValueError('Wiki record shadows base record')
            rows.update(core)
            m['wiki'] = reports
        else:
            m = dict(old, wiki={**old.get('wiki',{}), **reports}, sources=old['sources'].copy())
        m['format'] = FORMAT
        if any('retrosheet' in p['sources'] for p in m['wiki'].values()):
            m['sources']['retrosheet'] = dict(publisher='Retrosheet', permission=wiki.retrosheet.CREDIT,
                scope='Packaged Daily Logs; historical appearances and games only', reviewed=wiki.REVIEW)
        refs = {key:key+'@'+checksum(r) for key,r in rows.items()}
        with closing(sqlite3.connect(tmp)) as c:
            previous = {}
            if old:
                with closing(connect(path)) as prior:
                    previous = {key:(ref,pack) for key,ref,pack in prior.execute('select id,ref,'+
                        ('pack' if old['format']==FORMAT else 'NULL')+' from active order by id')}
                    old_refs = [ref for ref,_ in previous.values()]
                    if fingerprint(old,old_refs)!=old['fingerprint']: raise ValueError('invalid base generation')
                    if not base:
                        for key,(ref,pack) in previous.items():
                            if key in rows and pack!=rows[key]['pack']: raise ValueError('record belongs to another pack: '+key)
                            if pack not in reports: refs[key]=ref
                        if old['format']==FORMAT and old['fingerprint']==fingerprint(m,[refs[k] for k in sorted(refs)]):
                            return old | {'unchanged':True}
                    prior.backup(c)
                if old['format']!=FORMAT: c.execute('alter table active add column pack text')
                c.executescript(HISTORY)
                _remember_encoder(c,old)
                if old['format']!=FORMAT:
                    for data in c.execute("select body,ref from active join records using(ref) where source='editorial'"):
                        r = unpack(data)
                        c.executemany('insert into club values(?,?)', ((r['id'],code) for code in wiki.club_codes(r)))
                    c.execute('insert into snapshots(fingerprint,manifest,refs) values(?,?,?)',
                              (old['fingerprint'],canon(old),canon(old_refs)))
            if base:
                if old: _reset_indexes(c)
                else: c.executescript(DDL+HISTORY)
                vocab,idx,basis = fit([rows[k] for k in sorted(rows) if rows[k].get('pack') in (None,'reference')])
                m.update(model_sha256=hashlib.sha256(canon(vocab).encode()+basis.tobytes()).hexdigest(),
                         dense_model='local TF-IDF latent semantic analysis',dimensions=len(basis),vocabulary=len(vocab))
                c.execute('insert into build values(?,?,?,?,?)',('', '',canon(vocab),basis.tobytes(),len(basis)))
            else:
                b = c.execute('select fingerprint,vocab,basis,dim from build').fetchone()
                if b[0]!=old['fingerprint'] or hashlib.sha256(b[1].encode()+b[2]).hexdigest()!=m['model_sha256']:
                    raise ValueError('invalid base encoder')
                idx,basis = encoder(*b)
            ordered = [refs[k] for k in sorted(refs)]
            stamp = fingerprint(m,ordered)
            if not force and old and old['fingerprint']==stamp: return old | {'unchanged':True}
            changed = {k for k in rows if k not in previous or previous[k][0]!=refs[k]}
            removed = previous.keys()-refs.keys()
            if not base:
                for key in sorted(removed | (changed & previous.keys())):
                    c.execute('delete from chunks where rowid=(select rowid from active where id=?)',(key,))
                    for table in ('alias','season','person','club','active'): c.execute('delete from '+table+' where id=?',(key,))
            for key in sorted(rows if base else changed): index(c,rows[key],refs[key],idx,basis)
            m.update(seconds=round(monotonic()-start,3),
                     last_update={'indexed':len(rows) if base else len(changed),'removed':len(removed),'packs':sorted(reports)})
            _seal(c,m,ordered)
        _install(tmp,path)
        return m


def audit(path):
    with closing(connect(path)) as c:
        count=0;refs=[]
        for ref,body in c.execute('select ref,body from records'):
            r=json.loads(body);validate(r)
            if ref!=r['id']+'@'+checksum(r):raise ValueError('revision checksum mismatch')
            count+=1
        stamp,manifest=c.execute('select fingerprint,manifest from build').fetchone()
        m=json.loads(manifest);refs=[r[0] for r in c.execute('select ref from active order by id')]
        if m['format']==FORMAT:
            if m['collections']!=dict(c.execute('select collection,count(*) from active group by collection')):
                raise ValueError('invalid collection counts')
            for table in ('alias','season','person','club'):
                if c.execute(f'select 1 from {table} t left join active a using(id) where a.id is null limit 1').fetchone():
                    raise ValueError('orphaned metadata index')
            for pack,report in m['wiki'].items():
                rows=c.execute('select id,body from active join records using(ref) where pack=?',(pack,))
                members={key:json.loads(body) for key,body in rows}
                if not members or checksum(members)!=report['sha256']: raise ValueError('invalid Wiki pack digest')
            models=set()
            for key,vocab,basis,dim in c.execute('select * from encoders'):
                if key!=hashlib.sha256(vocab.encode()+basis).hexdigest() or len(basis)!=dim*len(json.loads(vocab))*4:
                    raise ValueError('invalid retained encoder')
                models.add(key)
            last=None
            for last,meta,keys in c.execute('select fingerprint,manifest,refs from snapshots order by generation'):
                version=json.loads(meta);saved=json.loads(keys)
                if version['model_sha256'] not in models: raise ValueError('missing snapshot encoder')
                if last!=version['fingerprint'] or fingerprint(version,saved)!=last or c.execute('select 1 from json_each(?) j left join records r on r.ref=j.value where r.ref is null limit 1',(keys,)).fetchone():raise ValueError('invalid snapshot')
            if last!=stamp:raise ValueError('missing active snapshot')
        b=c.execute('select vocab,basis from build').fetchone()
        if hashlib.sha256(b[0].encode()+b[1]).hexdigest()!=m['model_sha256']:raise ValueError('invalid semantic model checksum')
        if c.execute('select count(*) from active left join records using(ref) where body is null').fetchone()[0]:raise ValueError('active revision missing')
        idx,basis=encoder(m['fingerprint'],b[0],b[1],m['dimensions'])
        for a in c.execute('select a.rowid,a.*,r.body from active a join records r using(ref)'):
            r=json.loads(a['body']);labels=list(dict.fromkeys([r['id'],r['title'],*r['aliases']]))
            def vals(table,col):return {v[0] for v in c.execute(f'select {col} from {table} where id=?',(r['id'],))}
            if (r['id']!=a['id'] or a['source']!=r['source'] or a['collection']!=r['collection'] or a['dated']!=bool(r['years']) or a['day']!=r['attributes'].get('date') or
                    vals('season','year')!=set(r['years']) or vals('person','pid')!={pid for pid,n in r['people']} or vals('alias','key')!={normal(label) for label in labels}):raise ValueError('invalid record metadata index')
            fts=c.execute('select title,aliases,body from chunks where rowid=?',(a['rowid'],)).fetchone()
            words=[tokens(v) for v in (r['title'],' '.join(labels),r['text']+' '+r.get('zh',''))]
            if not fts or tuple(fts)!=tuple(' '.join(t) for t in words):raise ValueError('invalid lexical document')
            if m['format']==FORMAT and (a['pack']!=r.get('pack') or a['pack'] and a['pack'] not in m['wiki']):raise ValueError('invalid pack ownership')
            if m['format']==FORMAT and vals('club','code')!=set(wiki.club_codes(r)):raise ValueError('invalid club index')
            if vector(r,words,idx,basis)!=a['vec']:raise ValueError('invalid dense vector')
        if (stamp!=m['fingerprint'] or fingerprint(m,refs)!=m['fingerprint'] or len(refs)!=m['records'] or c.execute('select count(*) from chunks').fetchone()[0]!=len(refs) or c.execute('select count(*) from active where length(vec)!=?',(m['dimensions']*4,)).fetchone()[0] or c.execute('pragma integrity_check').fetchone()[0]!='ok'):raise ValueError('index integrity failure')
        return {'valid':True,'active':len(refs),'retained_revisions':count,'fingerprint':m['fingerprint'],'bytes':path.stat().st_size}
