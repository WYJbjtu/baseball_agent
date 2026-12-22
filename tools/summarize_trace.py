"""Offline resource ledger. A delivered answer is not a graded success."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path


def summarize(events,answers):
    roles=defaultdict(Counter);operations=Counter();source=Counter();finals=Counter();elapsed=[];delivered=set();requests=set()
    for e in events:
        k=e['event'];requests.add(e['request'])
        if k=='model_send':roles[e['role']]['sends']+=1
        elif k=='model_usage':
            for field in ('input_tokens','output_tokens'):roles[e['role']][field]+=e[field]
        elif k=='model_end':roles[e['role']]['latency_ms']+=e['latency_ms']
        elif k in ('lookup','rank','group','db_call','document_selected','candidates'):operations[k]+=1
        elif k in ('web_resolve','web_send'):source[k+':'+e['stage']]+=1
        elif k=='final':finals[e['reason']]+=1
    for a in answers:
        if a.get('status')==200 and a.get('answer') and a.get('request'):delivered.add(a['request'])
        elapsed.append(a['elapsed_ms'])
    return dict(requests=len(requests),terminal_delivered=len(delivered),attempted_without_answer=len(requests-delivered),
                roles=dict(roles),operations=operations,source_attempts_and_sends=source,final_reasons=finals,
                elapsed_ms=elapsed,total_ms=sum(elapsed))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('events',type=Path);p.add_argument('answers',type=Path);a=p.parse_args()
    print(json.dumps(summarize(*([json.loads(l) for l in f.read_text().splitlines()] for f in (a.events,a.answers))),indent=2))
