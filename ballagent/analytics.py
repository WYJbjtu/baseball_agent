"""Analytical reasoning compiles to a closed IR; no model SQL, paths or expressions."""
from calendar import monthrange
from collections import defaultdict
from datetime import date
from fractions import Fraction
from typing import Literal
import math

import pyarrow as pa
import pyarrow.compute as pc
from pydantic import model_validator

from . import aggregate
from .aggregate import Aggregate

from . import archive
from .domain import Lookup, Observation, Scope, Strict, MEASURES, filters, normal
from .execution import record


class Analysis(Strict):
    aggregate: Aggregate | None = None
    measure: Lookup | None = None
    group_by: Literal['month','pitch','batter_side','pitcher_hand'] | None = None


    @model_validator(mode='after')
    def one_operation(self):
        if (self.aggregate is None)==(self.measure is None) or self.aggregate and self.group_by:
            raise ValueError('choose aggregate OR measure')
        return self


INSTRUCTIONS='''For repertoire, usage, multiple characteristics or multiple pitchers use {"aggregate":{"year":...,"players":[...],"group_by":["pitch"],"means":["mph","rpm"]}}. Each cell includes record count and share of this pitcher's filtered rows, plus [mean, measured count] for EACH selected column. Empty group_by means whole scope. Omit players for the bound subject, or use players="ranked" for all subjects of the active archive ranking. Preserve names and filters. Plate location is not pitch movement. Compile the assigned objective into a single read-only analytical operation. Inspect the supplied schema and metric definitions. Use group_by to compute independent means across the observed groups in one scan. Do not silently relax constraints, use counts as official totals, or invent subjects. null player refers to the bound subject. Return only the operation, not an answer.'''


def grouped(root,s,dimension,pid,run):
    """Aggregate actual, non-null measured groups. Missing dimension is not a named group."""
    run.acquire()
    if root is None or s.role!='pitcher' or s.metric not in MEASURES:
        return [],'grouped means require an archive pitcher and a measured metric'
    col={'month':'game_date','pitch':'pitch_type','batter_side':'stand','pitcher_hand':'p_throws'}[dimension]
    metric=MEASURES[s.metric][0];values=defaultdict(Fraction);counts=defaultdict(int)
    try:
        with archive.season_file(root,s.year) as (table,source):
            ids=archive.pitcher_ids(table,normal(s.player),run)
            if len(ids)!=1 or pid is not None and ids!={pid}:return [],'no unique matching pitcher identity'
            player_id,=ids
            columns=list(dict.fromkeys(['pitcher','game_date','game_type',metric,col,*filters(s)]))
            for b in table.iter_batches(batch_size=65536,columns=columns,use_threads=False):
                run.remaining(); keep=pc.and_(archive.scope_mask(b.column,s),pc.equal(b.column('pitcher'),player_id))
                b=b.filter(keep);keys=b.column(col);keys=pc.month(keys) if dimension=='month' else keys
                t=pa.table({'key':keys,'val':b.column(metric)}).drop_null().group_by(['key','val'],use_threads=False).aggregate([('val','count')])
                for key,value,n in zip(*[c.to_pylist() for c in t.columns]):
                    values[key]+=Fraction(value)*n;counts[key]+=n
                if len(values)>20:return [],'group count exceeds the query bound'
        out=[]
        for key in sorted(values):
            if dimension=='month':
                start=date(s.year,key,1).isoformat();end=date(s.year,key,monthrange(s.year,key)[1]).isoformat()
                restriction={'start':max(start,s.start or start),'end':min(end,s.end or end)}
            else:restriction={dimension:key}
            scope=Scope(**(s.model_dump()|restriction));mean=float(values[key]/counts[key])
            if not math.isfinite(mean):return [],'non-finite grouped mean'
            out.append(Observation(scope,player_id,source,mean,counts[key]))
        return out,None if out else 'no matching measured groups'
    except (OSError,ValueError,KeyError,OverflowError,pa.ArrowException):return [],'grouped archive scan unavailable or unsupported category'


async def analyze(task,execution,call):
    run=execution.run
    data={'objective':task,'request_constraints':execution.question,'metrics':{k:[v[1],v[2]] for k,v in MEASURES.items()},
          'schema':{'source':'season Statcast','role':'pitcher for observed groups','dimensions':['calendar month','Statcast pitch type','batter side','pitcher hand'],
                    'filters':['season','competition','inclusive dates','pitch','stand','p_throws']},
          'original_subject':run.established_subject,'previous_ids':execution.prior_ids,'admitted_prior_scopes':getattr(execution,'prior_scopes',[]),'bound_selection':run.selection,'prior_observations':[r.native() for r in run.results[-4:]],'budget':run.budget()}
    spec=await call('analytics',INSTRUCTIONS+' Copy full player names from request_constraints, even if the delegated objective omits them. Resolve relative years like that season from admitted_prior_scopes, not from the current year. Empty players is ONLY for a bound previous, selected or source-identified subject.',data,Analysis,run)
    if spec.aggregate is not None:
        def grounded(op):
            try:bindings=aggregate.bind(op,execution);return bool(bindings and all(bindings))
            except ValueError:return False
        run.event('aggregate_proposal',players=spec.aggregate.players,year=spec.aggregate.year,group_by=spec.aggregate.group_by,means=spec.aggregate.means,grounded=grounded(spec.aggregate))
        if (not grounded(spec.aggregate) and not execution.pick and not execution.source_jobs and run.can_send(4) and (run.limits or run.role_calls.get('analytics',0)<2)):
            data['rejected_operation']=spec.aggregate.model_dump(exclude_none=True)
            spec=await call('analytics',INSTRUCTIONS+' The subject did not bind. Use actual full names from the user request, or an available prior or ranked identity.',data,Analysis,run)
    if spec.aggregate is not None:
        execution.groups.setdefault(spec.aggregate,False)
        return drain_groups(execution)
    if spec.group_by is None:
        from .domain import Plan
        execution.register(Plan(lookups=[spec.measure]));execution.drain();return None
    execution.groups.setdefault(spec,False)
    return drain_groups(execution)


def drain_groups(execution):
    limitation=None
    for spec,done in execution.groups.items():
        if done:continue
        if isinstance(spec,aggregate.Aggregate):
            try:bindings=aggregate.bind(spec,execution)
            except ValueError:bindings=[]
            if not any(bindings) or not execution.run.tools_left:
                limitation='waiting for an unambiguous subject or available acquisition';continue
            execution.groups[spec]=True
            gap=aggregate.execute(spec,execution,[b for b in bindings if b])
            if not all(bindings):gap='; '.join(x for x in (gap,'one or more requested subjects could not be grounded') if x)
            if gap:limitation=gap
            continue
        binding=execution.binding(spec.measure)
        if not binding or not execution.run.tools_left:
            limitation='grouped analytical subject or acquisition capacity unavailable';continue
        execution.groups[spec]=True;gap=execute_group(spec,execution,binding)
        if gap:limitation=gap
    return limitation


def execute_group(spec,execution,binding):
    run=execution.run
    name,pid,origin,parent=binding;s=Scope(**(spec.measure.model_dump()|{'player':name}))
    run.event('group',dimension=spec.group_by,origin=origin,**s.model_dump(exclude={'player'}))
    rows,gap=grouped(execution.root,s,spec.group_by,pid,run)
    group=[]
    for row in rows:
        key=(row.scope,pid)
        if key in execution.scanned:
            group.append(execution.scanned[key]);continue
        i=record(run,row);execution.scanned[key]=i;group.append(i)
        if origin=='retrieved passage':run.origins[i]=parent
        if origin=='ranked observation':run.rank_links[i]=parent
        if origin=='picked observation':
            run.selection['lookups'].append(i)
            if parent in run.origins:run.origins[i]=run.origins[parent]
    if group:run.group_refs.append(group)
    return gap
