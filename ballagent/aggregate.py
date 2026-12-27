"""Bounded projection / group-by on one trusted season. No SQL or model expressions."""
from collections import defaultdict
import math
from typing import Annotated, Literal

import pyarrow as pa
import pyarrow.compute as pc
from pydantic import Field

from . import archive
from .domain import Lookup, Scope, Observation, SeasonFilters, filters, normal
from .execution import record
from .providers import research

DIMENSIONS = {'pitch':'pitch_type','month':'game_date','batter_side':'stand','pitcher_hand':'p_throws'}
MEANS = {'mph':'release_speed','rpm':'release_spin_rate','plate_x_ft':'plate_x','plate_z_ft':'plate_z',
         'horizontal_break_ft':'pfx_x','vertical_break_ft':'pfx_z','exit_mph':'launch_speed'}
Dimension = Literal['pitch','month','batter_side','pitcher_hand']
Measure = Literal['mph','rpm','plate_x_ft','plate_z_ft','horizontal_break_ft','vertical_break_ft','exit_mph']


class Aggregate(SeasonFilters):
    competition: Literal['regular','postseason'] = 'regular'
    players: Annotated[tuple[Annotated[str,Field(min_length=2,max_length=70)],...],Field(max_length=6)] | Literal['ranked'] = ()
    group_by: Annotated[tuple[Dimension,...],Field(max_length=2)] = ('pitch',)
    means: Annotated[tuple[Measure,...],Field(max_length=5)] = ('mph','rpm')

    def selection(self):return self.model_dump(exclude={'players','group_by','means'})


def bind(spec,work):
    names=spec.players or (None,)
    if names=='ranked':
        ranked=[(i,r) for i,r in enumerate(work.run.results) if getattr(r,'ranking',None)]
        if len(work.ranked)!=1 or not ranked or any(r.ranking['tied']!=1 for _,r in ranked):return []
        return [(r.scope.player,r.player_id,'ranked observation',i) for i,r in ranked]
    scopes=[Lookup(**spec.selection(),player=name,metric='pitch_rows') for name in names]
    return [work.binding(s) for s in scopes]


def execute(spec,work,bindings):
    run=work.run;run.acquire()
    if work.root is None:return 'no season archive configured for grouped analysis'
    groups=tuple(dict.fromkeys(spec.group_by));means=tuple(dict.fromkeys(spec.means))
    bindings={normal(b[0]):b for b in bindings};ids=defaultdict(set);cells={};limitations=[]
    try:
        with archive.season_file(work.root,spec.year) as (t,source):
            available=t.schema_arrow.names
            absent=[m for m in means if MEANS[m] not in available];means=[m for m in means if m not in absent]
            if absent:limitations.append('partition lacks '+', '.join(absent))
            columns=list(dict.fromkeys(['player_name','pitcher','game_type','game_date',*filters(spec),
                                        *(DIMENSIONS[g] for g in groups),*(MEANS[m] for m in means)]))
            run.event('aggregate',year=spec.year,subjects=len(bindings),dimensions=list(groups),means=means,unavailable=absent)
            for b in t.iter_batches(columns=columns,batch_size=65536,use_threads=False):
                run.remaining();names=b.column('player_name').dictionary_encode();wanted=[]
                for idx,label in enumerate(names.dictionary.to_pylist()):
                    last,comma,first=label.partition(',');name=normal(first+' '+last if comma else last)
                    if name in bindings:
                        ids[name].update(pc.unique(pc.filter(b.column('pitcher'),pc.equal(names.indices,idx))).to_pylist());wanted.append(idx)
                if not wanted:continue
                b=b.filter(pc.and_(archive.scope_mask(b.column,spec),pc.is_in(names.indices,value_set=pa.array(wanted,type=names.indices.type))))
                if not b.num_rows:continue
                data={'pid':b.column('pitcher')}
                for g in groups:
                    v=b.column(DIMENSIONS[g]);data[g]=pc.month(v) if g=='month' else v
                for m in means:data[m]=b.column(MEANS[m])
                grouped=pa.table(data).group_by(['pid',*groups],use_threads=False).aggregate([('pid','count'),*((m,op) for m in means for op in ('sum','count'))])
                for row in grouped.to_pylist():
                    key=(row['pid'],*(row[g] for g in groups));cell=cells.setdefault(key,[0,defaultdict(float),defaultdict(int)])
                    cell[0]+=row['pid_count']
                    for m in means:
                        cell[1][m]+=row[m+'_sum'] or 0;cell[2][m]+=row[m+'_count']
                if len(cells)>80:return 'more than 80 grouped cells; narrow the subjects or grouping'
    except FileNotFoundError:return 'requested season partition not found'
    except (OSError,ValueError,KeyError,OverflowError,pa.ArrowException):return 'partition could not be grouped safely'
    # Publish each independently grounded subject as ONE native artifact. Null group keys
    # remain in the row count and percentage denominator, not a made-up pitch category.
    protect=research();withheld=set()
    for key,(name,expected,origin,parent) in bindings.items():
        if len(ids[key])!=1 or expected is not None and ids[key]!={expected}:
            limitations.append(name+': no unique matching season identity');continue
        pid,=ids[key]
        if type(pid) is not int or pid<=0:limitations.append(name+': invalid season identity');continue
        rows=[(k[1:],v) for k,v in cells.items() if k[0]==pid];total=sum(cell[0] for _,cell in rows)
        if not total:limitations.append(name+': no matching pitch rows');continue
        detail=[]
        for keys,(n,sums,counts) in sorted(rows,key=lambda item:-item[1][0]):
            values={}
            for m in means:
                if protect and counts[m]==1:
                    withheld.add(m)
                    values[m]=None
                else:
                    values[m]=round(sums[m]/counts[m],2) if counts[m] and math.isfinite(sums[m]) else None
            detail.append({**dict(zip(groups,keys)), 'rows':n,'usage_pct':round(n*100/total,2),
                           **{m:[v,counts[m]] for m,v in values.items()}})
        scope=Scope(**spec.selection(),player=name,metric='pitch_rows')
        i=record(run,Observation(scope,pid,source,total,total,breakdown=tuple(detail)))
        if origin=='retrieved passage':run.origins[i]=parent
        if origin=='ranked observation':run.rank_links[i]=parent
        if origin=='picked observation':
            run.selection['lookups'].append(i)
            if parent in run.origins:run.origins[i]=run.origins[parent]
    if withheld:
        limitations.append('Single-observation means stay local. A null mean with measured count 1 '
                           'indicates a withheld value for '+', '.join(sorted(withheld)))
    return '; '.join(limitations) or None
