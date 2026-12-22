"""Independent, local-only reference reductions for the post-diagnostic development notes.
No role calls, web, generated SQL, writes or product ledger. Run as a module.
"""
from collections import defaultdict
import json
from statistics import stdev
import pyarrow.compute as pc
from ballagent import archive, pg
from ballagent.runtime import Run


def parquet(year, key, measurement, pitcher=None):
    sums=defaultdict(float);counts=defaultdict(int);seen=defaultdict(int)
    with archive.season_file(archive.archive_root(),year) as (f,_):
        fields=list(dict.fromkeys(['game_type','pitch_type',key,measurement,'pitcher']))
        for batch in f.iter_batches(columns=fields,use_threads=False):
            valid=pc.equal(batch.column('game_type'),'R')
            if pitcher is not None:valid=pc.and_(valid,pc.and_(pc.equal(batch.column('pitcher'),pitcher),pc.equal(batch.column('pitch_type'),'SL')))
            b=batch.filter(valid)
            keys=b.column(key);keys=pc.month(keys) if key=='game_date' else keys
            for k,x in zip(keys.to_pylist(),b.column(measurement).to_pylist()):
                if k is not None:
                    seen[k]+=1
                    if x is not None:sums[k]+=x;counts[k]+=1
    return {k:[n,sums[k]/n,seen[k]] for k,n in counts.items()}


def main():
    with pg.reader(Run()) as cur:
        cur.execute("""SELECT pitch_type, count(release_speed), sum(release_speed::numeric)/count(release_speed)
            FROM ONLY public.statcast_pitches WHERE game_type='R' AND game_date BETWEEN %s AND %s
            AND pitch_type IS NOT NULL AND release_speed IS NOT NULL GROUP BY pitch_type""",('2024-01-01','2024-12-31'))
        hot={k:[n,float(mean)] for k,n,mean in cur}
    cold=parquet(2020,'pitch_type','release_speed');out={}
    for y,d in [(2020,cold),(2024,hot)]:out[str(y)]=dict(sorted(d.items(),key=lambda kv:-kv[1][0])[:3])
    out['change_mph']={k:hot[k][1]-cold[k][1] for k in out['2020'] if k in out['2024']};out['CU_2024']=hot['CU']
    for y in (2019,2021):
        months=parquet(y,'game_date','release_spin_rate',506433);n=sum(v[0] for v in months.values())
        out[f'SL_{y}_506433']={'months':months,'sd_equal_months':stdev(v[1] for v in months.values()),'measured':n,'total_rows':sum(v[2] for v in months.values()),'pooled_rpm':sum(v[0]*v[1] for v in months.values())/n}
    print(json.dumps(out,indent=2,sort_keys=True))


if __name__=='__main__':main()
