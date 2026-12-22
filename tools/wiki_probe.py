"""Offline development probes against a named edition, not independent acceptance data.

No writes or calls to a model, web, archive or database server. The optional
Retrosheet view is for offline operator inspection, not a runtime permission.
The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".
"""
import argparse
from collections import Counter
import json
from math import ceil
from pathlib import Path
from time import perf_counter

from ballagent.knowledge import Knowledge


# For comparisons, all listed records must be in the first three results.
CASES = {
    'seasons': [
        ('2016 World Series MVP', 'series:world:2016'),
        ('2023 World Series champion', 'series:world:2023'),
        ('Who took the Fall Classic in 2002?', 'series:world:2002'),
        ('Who won the World Series in 1994?', 'history:strike:1994'),
        ('Which teams won the World Series in 2012 and 2014?', 'series:world:2012 series:world:2014'),
        ('2024 AL Central standings', 'standings:2024:AL-Central'),
        ('2023 ALCS Game 7 final score', 'game:retro:HOU202310230'),
        ('Which pitcher led MLB in strikeouts in 2017?', 'leader:2017:strikeouts'),
    ],
    'people': [
        ('2018 AL Cy Young', 'award:cy-young:AL:2018'),
        ('2017 José Altuve awards', 'award:mvp:AL:2017'),
        ('2025年国联赛扬奖得主是谁？', 'award:cy-young:NL:2025'),
        ('2023 NL and AL Cy Young winners', 'award:cy-young:AL:2023 award:cy-young:NL:2023'),
        ('2024 NL Rookie of the Year', 'award:roy:NL:2024'),
        ('What club did Ichiro Suzuki play for in 2013?', 'stint:400085:NYY:2012'),
        ('Who went to Boston in the 2020 Mookie Betts trade?', 'transaction:betts:2020'),
        ('Juan Soto Mets contract value', 'transaction:soto:2024'),
        ('2023 Shohei Ohtani pitching appearances', 'affiliation:2023:ohtas001:LAA:regular'),
        ('Who was the first player in the 40-70 club?', 'history:acuna:40-70'),
    ],
    'rules': [
        ('pitch clock with men on base 2023 and 2024', 'rule:timer-2023 rule:timer:2024'),
        ('How many teams made the postseason in 2020?', 'rule:playoffs:2020'),
        ('How many challenges for ABS in 2026?', 'rule:abs:2026'),
        ('What is the difference between a DFA and being optioned?', 'transaction:dfa transaction:option'),
        ('Can the pitcher throw to first a third time?', 'rule:disengagements'),
        ('When did the National League use the DH in 2020–2022?', 'rule:dh:2020 rule:dh:2022'),
        ('When did the Astros change leagues?', 'team:hou:move'),
    ],
    'paraphrases': [
        ('After Washington lost its team, which Canadian franchise relocated there?', 'team:wsh:move'),
        ('大谷翔平什么时候首次做到单赛季五十轰五十盗？', 'history:ohtani:50-50'),
        ('What is the name of the stat that values context-dependent changes in the odds of a win?', 'metric:wpa'),
        ('Why is an average of speeds off the bat not the same thing as rate of hard contact?', 'method:contact'),
        ('¿Quién fue el jugador más valioso de la Serie Mundial de 2022?', 'series:world:2022'),
        ('What was the start of the modern integration era for the Brooklyn ballclub?', 'history:integration:1947'),
        ('In October 2023, how did the Rangers clinch the pennant?', 'game:retro:HOU202310230'),
        ('When did a single midwinter deal send two Boston stars to the Dodgers?', 'transaction:betts:2020'),
    ],
    'methods': [
        ('上垒率', 'metric:obp'), ('K/9 and K%', 'metric:k_per_nine metric:k_rate'),
        ('挥空率和每球挥空率的分母是什么？', 'metric:swstr metric:whiff_rate'),
        ('What does wRC+ measure?', 'metric:wrc_plus'),
        ('What is the difference between plate_z in 2025 and 2026?', 'method:plate:pre-abs method:plate:abs'),
        ('What does ホームラン mean?', 'term:home-run'),
        ('pitches outside the strike zone offered at', 'metric:chase'),
        ('ERA estimator based on homers, walks and strikeouts', 'metric:fip'),
        ('Where do I find seasonal constants?', 'source:weights'),
        ('Why sacrifice an out to increase the chance of scoring one run?', 'strategy:bunt'),
        ('How could a pooled average rise if every returning player slowed down?', 'method:pooling'),
    ],
}


def probe(store, mode, sources, repeats):
    timings=[];totals=Counter();success=Counter();missing=[];first=0;found=0;targets=0
    for family, pairs in CASES.items():
        for q, expected in pairs:
            wanted=set(expected.split());totals[family]+=1;targets+=len(wanted)
            for i in range(repeats):
                start=perf_counter()
                hits=store.search(q,3,mode=mode,allow_sources=sources)
                ms=(perf_counter()-start)*1000
                if i:timings.append(ms)  # discard first pass of each query
            ids=[r['id'] for r in hits];found+=len(wanted.intersection(ids))
            first+=bool(ids and ids[0] in wanted)
            if wanted.issubset(ids):success[family]+=1
            else:missing.append({'query':q,'missing':sorted(wanted.difference(ids)), 'returned':ids})
    timings.sort()
    return {'first_relevant':first,'all_at_3':sum(success.values()),'queries':sum(totals.values()),
            'targets_at_3':found,'targets':targets,'by_family':{k:[success[k],v] for k,v in totals.items()},
            'warm_ms':{p:round(timings[ceil(p*len(timings)/100)-1],2) for p in (50,95)},'misses':missing}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('db',type=Path)
    parser.add_argument('--repeats',type=int,default=4,choices=range(2,21))
    parser.add_argument('--retrosheet',action='store_true')
    args=parser.parse_args()
    store=Knowledge(args.db);sources=('editorial','contract')+(('retrosheet',) if args.retrosheet else ())
    manifest=store.status()
    report={'fingerprint':manifest['fingerprint'],'sources':sources,'repeats':args.repeats,
            'modes':{mode:probe(store,mode,sources,args.repeats) for mode in ('structured','lexical','dense','hybrid')}}
    print(json.dumps(report,ensure_ascii=False,indent=2))
