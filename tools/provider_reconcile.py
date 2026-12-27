"""Offline shared-profile reconciliation. Never print individual requests, results or ledger IDs."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from ballagent import product, providers
from tools.ablation import load
from tools.ablation_scores import continuation_pins


def reconcile(manifest, directory, subsets=()):
    frozen, cases = load(manifest)
    if frozen.get('processing') not in ('common','research'):
        raise ValueError('expected a shared-profile study')
    pin = sha256(manifest.read_bytes()).hexdigest()
    bindings = continuation_pins(manifest, frozen, subsets)
    counts = Counter(scheduled=len(frozen['jobs']))
    sizes = []
    requests = set()
    check = {'model':'model','provider':'provider','role':'role','pricing_version':'version',
             'input_tokens':'input','output_tokens':'output','reasoning_tokens':'reasoning',
             'response_model':'returned','cache_hit_tokens':'cached','cache_write_tokens':'written',
             'latency_ms':'latency_ms','estimated_nano_usd':'estimated_nano'}
    with closing(sqlite3.connect((product.directory()/'usage.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory = sqlite3.Row
        for job in frozen['jobs']:
            folder = directory / job['name']
            receipt = folder/'job.json'
            if not receipt.exists():
                counts['missing_jobs'] += 1
                if folder.exists():
                    raise ValueError('unreceipted attempt')
                continue
            config = json.loads(receipt.read_bytes())
            if (config['manifest'] != bindings.get(job['name'],pin) or config['job'] != job
                    or config['sources'] != frozen['sources']):
                raise ValueError('changed controls')
            for i,_ in enumerate(cases[job['case']].get('questions',[None])):
                trace = folder/f'{i}.json'
                identity = folder/f'{i}.id'
                if not identity.exists():
                    if trace.exists():
                        raise ValueError('missing request identity')
                    counts['missing_turns'] += 1
                    continue
                request = identity.read_text()
                if request in requests:
                    raise ValueError('duplicate request')
                requests.add(request)
                rows = db.execute('''SELECT * FROM sends LEFT JOIN campaign ON send=id
                                     WHERE request=? ORDER BY id''',(request,)).fetchall()
                operations=db.execute('SELECT operation,status,state,micro_usd FROM web_tools WHERE request=? ORDER BY id DESC',
                                      (request,)).fetchall() if frozen['processing']=='research' else []
                for op in operations:
                    counts['tools']+=1
                    if op['micro_usd'] is None:counts['held_nano']+=750_000
                    else:counts['priced_nano']+=op['micro_usd']*1000
                if frozen['processing']=='research' and (rows or operations):
                    if not db.execute('SELECT 1 FROM substitution_requests WHERE request=?',(request,)).fetchone():
                        raise ValueError('missing campaign membership')
                if trace.exists():
                    record = json.loads(trace.read_bytes())
                    metrics = record['metrics']
                    sends = metrics['model_sends']
                    actual=[(op['operation'],op['status'],op['state'],op['estimated_micro_usd']) for op in record['tools']]
                    if actual!=[tuple(op) for op in operations] or len(rows)!=len(sends) or len(rows)!=record['usage']['sends']:
                        raise ValueError('dispatch mismatch')
                    counts.update(turns=1, latency_ms=metrics['latency_ms'],schema_errors=metrics['schema_errors'])
                else:
                    counts['interrupted_turns'] += 1
                    sends = [None]*len(rows)
                for send,row in zip(sends,rows,strict=True):
                    counts['sends'] += 1
                    if not row['send'] or row['model']!=config['roles'][row['role']]['model']:
                        raise ValueError('unmatched allocation')
                    settled = row['state']=='settled'
                    if (settled and frozen['processing']=='research' and
                            not providers.matches_response(row['model'],row['returned'])):
                        raise ValueError('unverified response identity')
                    if send is not None:
                        keys = check if settled else ('provider','model','role','pricing_version')
                        if (bool(send.get('settled')) != settled or
                                any(send.get(k)!=row[check[k]] for k in keys)):
                            raise ValueError('provider accounting mismatch')
                    if row['estimated_nano'] is None:
                        counts['unpriced'] += 1
                        counts['held_nano'] += row['bound_nano']
                    else:
                        counts['priced_nano'] += row['estimated_nano']
                    if not settled:
                        counts['unknown_usage'] += 1
                        continue
                    sizes.append(row['input'])
                    for k in ('input','output','reasoning','cached','written'):
                        if row[k] is not None:
                            counts[k] += row[k]
                        elif k!='written' or row['provider']=='openai':
                            counts['unreported_'+k] += 1
    return dict(counts, smallest_input=min(sizes,default=None), largest_input=max(sizes,default=None))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--continued',action='append',type=Path,default=[])
    args = parser.parse_args()
    print(json.dumps(reconcile(args.manifest,args.directory,args.continued),sort_keys=True))
