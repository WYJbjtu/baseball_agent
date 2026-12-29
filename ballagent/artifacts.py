"""Bounded views of registered results. Never treat a page as the population."""
import base64
from hashlib import sha256
import json
import math
import re
import struct
import statistics

from .sql_tools import ToolError
from .sql_lineage import id_columns


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode())


ARCHIVE_BYTES = 4_000_000
PACKET_BYTES = ARCHIVE_BYTES - 65_536  # allow room for scope, use and decision metadata
AUTOMATIC_BYTES = 2_000_000
ARCHIVE_REFS = 32


def fit_closures(tables, refs, budget, *, automatic=False):
    """Select complete retained operands without copying or substituting rows.

    Registry IDs are topological. Opaque ancestors (including private inputs
    of a verified reduction) have no retained body. Preserve their IDs only.
    """
    saved={}
    costs={}
    remaining=budget-2  # enclosing object
    for ref in refs:
        pending={}
        todo=[ref]
        while todo:
            key=todo.pop()
            if key in saved or key in pending:continue
            t=tables.get(key)
            if not t or t.get('local_only'):continue
            pending[key]=t
            todo.extend(t['inputs'])
            if key not in costs:
                # Keep the original automatic memo's conservative ASCII JSON
                # accounting. The archive and browser both use compact UTF-8.
                costs[key]=len(json.dumps({key:t})) if automatic else size({key:t})-1
        cost=sum(costs[k] for k in pending)
        if cost<=remaining:
            saved.update(pending)
            remaining-=cost
    return saved


def text_blocks(text):
    """Lossless within normalized lines, including long tables and unpunctuated prose."""
    if len(text)<=650:
        yield text
        return
    for sentence in re.split(r'(?<=[.!?])\s+|(?<=[。！？])',text):
        while len(sentence)>650:
            boundary=sentence.rfind(' ',0,651)
            cut=boundary if boundary>320 else 650
            yield sentence[:cut]
            sentence=sentence[cut:].lstrip()
        if sentence:yield sentence


def wrapped_lines(content):
    """Rejoin hard-wrapped prose, not lists, records or independent paragraphs."""
    pending=''
    for line in content.splitlines():
        text=' '.join(line.split())
        if pending:
            if text and not re.match(r'(?:[#|*>!]|```|- |`*\(?[\dA-Za-z]{1,3}[.)] |Whereas\b)',text):
                text=pending+' '+text
            else:yield pending
            pending=''
        if (40<=len(line.strip())<=96 and len(text)<500 and (text[-1:].isalnum() or text.endswith(',')) and
                not re.match(r'(?:[#|*>!]|```|- )',text) and ' ' in text):
            pending=text
        else:yield text
    if pending:yield pending


def document_text(content):
    """Bounded, inert provider text. Store section locations, not headings as findings.

    Block offsets address the retained representation, not the publisher's DOM.
    Neither length nor the provider's success flag establishes completeness.
    """
    blocks=[];sections=[];total=0;clipped=False;skipped=0
    if not isinstance(content,str):content=''
    for text in wrapped_lines(content):
        if not text:continue
        if re.match(r'^#{1,6} ',text):
            if len(sections)<100:sections.append((len(blocks),text.lstrip('# ')[:96]))
            continue
        if text.startswith(('![','```')) or not text.isprintable():
            skipped+=1;continue
        for piece in text_blocks(text):
            n=len(piece.encode())
            if total+n>96000 or len(blocks)>=1000:
                clipped=True;break
            blocks.append(piece);total+=n
        if clipped:break
    details={'returned_chars':len(content),'returned_bytes':len(content.encode()),'retained_chars':sum(map(len,blocks)),
             'retained_bytes':total,'blocks':len(blocks),'skipped_lines':skipped,'locally_truncated':clipped,
             'completeness':'local limit' if clipped else 'unknown' if blocks else 'no usable text'}
    return blocks,sections,details


def find_in_document(doc,start,phrase):
    """Literal, case-insensitive lookup in retained text. Never a network search."""
    needle=' '.join(phrase.casefold().split())
    if not needle:return None
    for i in range(start,len(doc.blocks)):
        block=' '.join(doc.blocks[i].casefold().split())
        if needle in block:return i
        # A hard block boundary can split a phrase, even an unspaced word.
        if doc.details and i+1<len(doc.blocks):
            following=doc.blocks[i+1][:len(needle)].casefold()
            for separator in (' ',''):
                pos=(block+separator+following).find(needle)
                if 0<=pos<len(block):return i
    return None


def document_window(doc,offset):
    """Yield addressed text from a previously authorized document, not its index row."""
    size=count=0
    for i in range(offset,min(offset+22,len(doc.blocks))):
        text=' '.join(doc.blocks[i].split())
        for piece in text_blocks(text):
            if not piece or not piece.isprintable():continue
            if count==22 or size+len(piece)>5300:return
            size+=len(piece);count+=1
            yield i,piece


def figure(tab):
    """Identity of the sanitized raster in the store, not the proposed plot size."""
    if tab.get('local_only') or not tab.get('png'):return None
    raw = base64.b64decode(tab['png'],validate=True)
    width,height = struct.unpack('>II',raw[16:24])
    return {'format':'png','width':width,'height':height,'sha256':sha256(raw).hexdigest()}


def profile(columns, rows, *, distribution=False, budget=4000, tab=None):
    """Compute before paging. Extremum row indices are relative to this result, not a source census."""
    # Mixed branches can share an output name (and even mph) without sharing
    # a quantity. An overall extremum or average would have no defined meaning.
    if tab and heterogeneous(tab):return {}
    summary = {}
    for i, name in enumerate(columns):
        pairs = [(v, j) for j, row in enumerate(rows) if (v := row[i]) is not None]
        stats = {'measured': len(pairs)}
        if pairs and all(type(v) in (int, float) and math.isfinite(v) for v, _ in pairs):
            lo = min(pairs)
            hi = max(pairs, key=lambda p: p[0])
            stats.update(min=lo[0], max=hi[0], first_min_row=lo[1], first_max_row=hi[1],
                         min_ties=sum(x==lo[0] for x,_ in pairs),max_ties=sum(x==hi[0] for x,_ in pairs))
            if distribution:
                values = [v for v, _ in pairs]
                stats.update(mean=statistics.mean(values), median=statistics.median(values))
        if all(type(v) in (str, int, float, bool) for v, _ in pairs):
            stats['distinct'] = len({v for v, _ in pairs})
        if size(summary) + size({name:stats}) > budget:
            break
        summary[name] = stats
    return summary


def structured_sample(columns, row, budget, offset):
    """Exact path/value pairs for a Python row too wide to show atomically.

    Show scalar siblings and small summaries before large vectors, even if the
    vector was written first. Never replace an original cell in rows with a
    truncated look-alike. Offsets count values in this traversal, not bytes.
    """
    def leaves(value,path):
        if isinstance(value,dict):
            for key,child in sorted(value.items(),key=lambda p:size(p[1])):
                yield from leaves(child,[*path,key])
        elif isinstance(value,list):
            for i,child in enumerate(value):yield from leaves(child,[*path,i])
        else:yield path,value
    sample={'offset':offset,'path_values':[],'partial':True}
    for i,pair in enumerate(leaves(dict(zip(columns,row,strict=True)),[])):
        if i<offset:continue
        n=size(pair)+1
        if n>budget:
            if sample['path_values']:
                sample['next_value_offset']=i;break
            sample['oversize_values_skipped']=sample.get('oversize_values_skipped',0)+1
            continue
        sample['path_values'].append(pair);budget-=n
    return sample


def heterogeneous(tab):
    v=tab.get('version',{})
    return bool(v.get('variants') or v.get('binding_warning'))


def bindings(version):
    """The same native meaning travels with previews and non-cited input methods."""
    from .foundation_catalog import GRAINS
    keys=('measure_labels','measure_filters','source_fields','units','samples','count_columns','pitch_counts','dimensions','dimension_columns',
          'filters','role_columns','identity_columns','club_columns','season_column','subjects','display_ids','variants',
          'role_bindings','binding_warning','aggregate_source','input_grain','ratio_components','projected_arithmetic','groupings_sql','relations',
          'population_metrics','population_scales','source_spans_not_census','statistical','projection_of','designated_side','rank_order')
    result={k:version[k] for k in keys if version.get(k)}
    if version.get('observed_keys') and not version.get('statistical'):
        result['observed_dimensions_only']=[{k:group[k] for k in ('relation','columns','years')}
                                            for group in version['observed_keys']]
    if grains:={k:GRAINS[k] for k in version.get('relations',()) if k in GRAINS}:result['source_grains']=grains
    return result


def preview(ref, tab, offset=0, limit=10, *, method=False, budget=3500, columns=(), where=None, summarize=False,nested_offset=0):
    version=tab.get('version',{})
    if tab.get('local_only'):
        private={'ref':ref, 'source':tab['source'], 'total_rows':len(tab['rows']),
                 'access':'local-only intermediate; aggregate directly on native relations or their join before returning data'}
        if feedback:=version.get('release_feedback'):private['access']='local-only intermediate. '+feedback
        if fields:=version.get('aggregate_input'):
            private.update(aggregate_input=fields,input_grain=version['input_grain'],
                           access='local only; can use source=artifacts for dimension groups, counts and paired measured means')
        return private
    fields = tab['columns']
    if positions:=version.get('withdrawn_outputs'):
        # No mixed rows, summaries or selectable values. A specialist can
        # recover a separate direct projection of the sound native columns.
        return {'ref':ref,'source':tab['source'],'years':tab['years'],'total_rows':len(tab['rows']),
                'withdrawn_outputs':[fields[i] for i in positions],
                'columns_available_for_projection':[c for i,c in enumerate(fields) if i not in positions],
                'access':'Mixed result withdrawn. Use a separate direct SQL projection of unaffected columns only.',
                **({'method':tab['code']} if method else {})}
    where = where or {}
    columns = list(columns or fields)
    if not (set(columns) | set(where)) <= set(fields):
        raise ToolError('unknown column; available: ' + ', '.join(fields)[:160])
    rows = tab['rows']
    if where or columns != fields:
        select = [fields.index(k) for k in columns]
        filters = [(fields.index(k), v) for k,v in where.items()]
        rows = [[r[i] for i in select] for r in rows
                if all((r[i] in v if isinstance(v,list) else r[i]==v) for i,v in filters)]
    sample = []
    for row in rows[offset:offset+limit]:
        n=size(row)+1
        if budget<n or nested_offset:break
        budget-=n
        sample.append(row)
    end = offset + len(sample)
    out = {'ref':ref, 'columns':columns, 'rows':sample, 'offset':offset, 'total_rows':len(tab['rows']),
           'complete':offset == 0 and end == len(rows), 'source':tab['source'], 'years':tab['years'], 'inputs':tab['inputs']}
    if original:=version.get('method_inputs'):
        out['inputs_in_original_code']=dict(zip(original,tab['inputs'],strict=True))
    if not where and columns==fields and sample and tab.get('version',{}).get('ratio_columns'):
        out['computed_ratios']={f'{fields[i]} / {fields[j]}':values for i,j,values in ratios(tab,sample)}
    if where:
        out.update(where=where, matching_rows=len(rows))
    if end < len(rows):
        if sample:out['next_offset']=end
        elif limit and budget>=256 and any(isinstance(v,(list,dict)) for v in rows[offset]):
            out['structured_sample']=structured_sample(columns,rows[offset],budget,nested_offset)
        elif limit:out['row_too_wide']='project columns or compute a smaller result'
    if summarize:
        out['all_matching_rows_summary'] = profile(columns, rows, distribution=True, tab=tab)
    if tab.get('labels'):
        indices = [columns.index(c) for c in id_columns(tab) if c in columns]
        out['directory_labels'] = {str(r[i]):tab['labels'][str(r[i])] for r in sample for i in indices if str(r[i]) in tab['labels']}
    if tab.get('png'):
        out['figure'] = figure(tab)
    if not method:
        # Keep the native quantity with the values, even if methods are paged
        # out. A tagged union is interpreted by matching a branch on each row.
        if meaning:=bindings(version):out['native_bindings']=meaning
    if checks:=version.get('population_checks'):out['population_checks']=checks
    if spatial:=tab.get('version',{}).get('spatial'):out['spatial']=spatial
    if method:
        out.update(method=tab['code'], version=tab.get('version',{}))
        if tab['source'] in ('parquet','postgres'):
            from .foundation_reader import MART
            relations=version.get('relations',['pitches'])
            out['runtime_filter']={name+('.season IN' if name in MART or name in ('team_seasons','player_seasons','savant_defense') else '.game_date year IN'):tab['years']
                                   for name in relations}
    return out


def inspect_page(ref,tab,**options):
    """An exact method and page without local inventory tokens or duplicate lineage."""
    view=preview(ref,tab,method=True,**options)
    if 'version' in view:
        meta=view['version']
        view['version']={k:v for k,v in meta.items() if k not in
                         ('partitions','inventory_ref','retained_from','years','population_checks',
                          'method_inputs','spatial','processing')}
    return view


def reduce_page(page, budget):
    """Fit only already released content. Keep offsets and whole cells exact."""
    if size(page)<=budget:return page
    if not isinstance(page,dict) or 'ref' not in page or 'access' in page:return
    if page.get('retained_neighbors') and page['ref'].startswith('p'):
        primary={k:v for k,v in page.items() if k!='retained_neighbors'}
        primary['neighbors_omitted']=True
        return primary if size(primary)<=budget else None
    rows=page.get('rows',[])
    structured=page.get('structured_sample')
    columns=page.get('columns')
    if not columns or not (rows or structured):return
    # Never clip a program or silently invent the omitted tail of a page.
    base={k:v for k,v in page.items() if k not in ('rows','structured_sample','next_offset','complete','computed_ratios')}
    base.update(complete=False,projection_limited=True)
    for field in ('','executed_sql_including_runtime_checks','method','version'):
        if field and field in base:
            del base[field]
            base[field+'_omitted']=True
        room=budget-size(base)-80
        if room<=0:continue
        retained=[]
        for row in rows:
            room-=size(row)+1
            if room<0:break
            retained.append(row)
        if retained:
            item=dict(base,rows=retained)
            if len(retained)<len(rows):item['next_offset']=base.get('offset',0)+len(retained)
            elif 'next_offset' in page:item['next_offset']=page['next_offset']
            else:item['complete']=page.get('complete',False)
            return item
        if structured:
            sample={**structured,'path_values':[]}
            room-=size(sample)
            for entry in structured['path_values']:
                room-=size(entry)+1
                if room<0:break
                sample['path_values'].append(entry)
            if not sample['path_values']:continue
            if len(sample['path_values'])<len(structured['path_values']):
                sample['next_value_offset']=sample['offset']+sample.get('oversize_values_skipped',0)+len(sample['path_values'])
            item=dict(base,rows=[],structured_sample=sample)
            if size(item)<=budget:return item
    # A complete row may be wider than the remaining context. Show only
    # explicitly addressed values, never a partial row under the full schema.
    if rows and len(columns)==len(rows[0]):
        sample=structured_sample(columns,rows[0],budget-size(base)-128,0)
        item=dict(base,rows=[],structured_sample=sample)
        if sample['path_values'] and size(item)<=budget:return item


def quotient(a,b):
    if type(a) in (int,float) and type(b) in (int,float) and b>0 and math.isfinite(v:=a/b):return v
    return None


def ratios(tab,rows):
    for i,j in tab.get('version',{}).get('ratio_columns',[]):
        if i>=len(tab['columns']) or j>=len(tab['columns']):continue
        yield i,j,[quotient(r[i],r[j]) for r in rows]


def endpoint_checks(tab, column, pairs):
    """Signed changes within one verified set of keys; not a test or a trend claim."""
    version=tab.get('version',{})
    season=version.get('season_column')
    if not season or column not in version.get('aggregate_columns',()):return []
    fields=tab['columns']
    keys=set(version.get('dimensions',())) | set(version.get('role_columns',{}).values()) | set(version.get('dimension_columns',{}).values())
    keys.discard(season)
    # Never drop an unknown grouping column or infer grain from row order.
    if set(fields)-keys-{season}-set(version['aggregate_columns']):return []
    groups={}
    for i,value in pairs:
        row=dict(zip(fields,tab['rows'][i],strict=True))
        y=row[season]
        if y not in tab['years']:return []
        by_year=groups.setdefault(tuple(row[k] for k in sorted(keys)),{})
        if y in by_year:return []
        by_year[y]=(i,value)
    checks=[]
    for points in groups.values():
        if len(points)<2:continue
        first,last=min(points),max(points)
        i,a=points[first];j,b=points[last]
        if math.isfinite(b-a):checks.append({'from_row':i,'to_row':j,'years':[first,last],'last_minus_first':b-a})
    return checks


def annual_steps(tab,column,pairs):
    """Largest observed year-to-year move in each comparable measured series.
    Keep the actual keys, sign and tied intervals. Never bridge a missing year.
    """
    binding=tab.get('version',{}).get('statistical',{})
    metric=binding.get('metrics',{}).get(column,{})
    if not metric.get('sample'):return []
    groups=binding['groups'];fields=tab['columns']
    period=next((k for k,v in groups.items() if v in ('season','game_year')),None)
    if not period:return []
    series={};moves=[]
    for i,value in pairs:
        row=dict(zip(fields,tab['rows'][i],strict=True));year=row[period]
        key=tuple((k,row[k]) for k in groups if k!=period)
        points=series.setdefault(key,{})
        if year not in tab['years'] or year in points:return []
        points[year]=(i,value)
    for key,points in series.items():
        steps=[]
        for y,(i,x) in sorted(points.items()):
            if y+1 not in points:continue
            j,b=points[y+1]
            if math.isfinite(b-x):steps.append((i,j,y,b-x))
        if not steps:continue
        largest=max(abs(step[3]) for step in steps)
        moves.extend(dict(group=dict(key),from_row=i,to_row=j,years=[y,y+1],later_minus_earlier=delta)
                     for i,j,y,delta in steps if abs(delta)==largest)
    return moves


def split_checks(tables):
    """Direction for like measures pivoted into columns, tied to output row positions."""
    checks=[]
    for ref,tab in tables.items():
        v=tab.get('version',{})
        if tab.get('local_only') or v.get('withdrawn_outputs') or not v.get('statistical') or heterogeneous(tab):continue
        groups={}
        for i,col in enumerate(tab['columns']):
            measure=v.get('measure_labels',{}).get(col)
            unit=v.get('units',{}).get(col)
            filters=v.get('measure_filters',{}).get(col)
            if measure and unit and isinstance(filters,dict) and filters:
                groups.setdefault((measure,unit),[]).append((i,col,filters))
        for (measure,unit),pair in groups.items():
            if len(pair)!=2:continue
            (a,left,first),(b,right,second)=pair
            if first.keys()!=second.keys() or sum(first[k]!=second[k] for k in first)!=1:continue
            values=[]
            for index,row in enumerate(tab['rows'][:6]):
                x,y=row[a],row[b]
                if (type(x) not in (int,float) or type(y) not in (int,float)
                        or not math.isfinite(x-y)):continue
                values.append(dict(row=index,larger=left if x>y else right if x<y else 'equal',
                                   left_minus_right=x-y))
            if values:
                item=dict(ref=ref,measure=measure,unit=unit,left=left,right=right,
                          filters=[first,second],comparisons=values)
                if size(checks)+size(item)>2500:return checks
                checks.append(item)
    return checks


def comparisons(tables):
    """Numerical aids, not semantic equivalence. Row positions refer to the full result."""
    aids=[]
    def numeric(tab):
        version=tab.get('version',{})
        # Standing columns order competitors but are not measurements.
        # Neither row number nor a descending rank has a "higher" winner.
        ignored=set(version.get('rank_columns',()))|set(version.get('circular_columns',()))
        binding=version.get('statistical',{})
        ignored.update(binding.get('groups',{}))
        ignored.update(k for k,m in version.get('source_fields',{}).items()
                       if m.get('unit') in ('ID','year','code','ordinal','slot'))
        roles=[k for k,v in binding.get('groups',{}).items() if v=='role']
        if roles and any(len({r[tab['columns'].index(k)] for r in tab['rows']})>1 for k in roles):
            # Keep the scoped series in comparison.checked. A flat ranking
            # would pool offensive and defensive credits.
            return
        for i,key in sorted(enumerate(tab['columns']),key=lambda kv:kv[1] not in version.get('samples',{})):
            if key in ignored or key in ('pitcher','batter','player_id','year','season','game_pk',version.get('season_column'),
                       *version.get('identity_columns',{}),*version.get('club_columns',{}),
                       *version.get('role_columns',{}).values(),*version.get('dimensions',()),*version.get('dimension_columns',{}).values()):continue
            values=[(n,r[i]) for n,r in enumerate(tab['rows']) if r[i] is not None]
            if values and all(type(x) in (int,float) and math.isfinite(x) for _,x in values):yield key,values
        for i,j,values in ratios(tab,tab['rows']):
            if all(x is not None and math.isfinite(x) for x in values):
                yield f"{tab['columns'][i]} / {tab['columns'][j]}",list(enumerate(values))
    visible={k:t for k,t in tables.items() if not t.get('local_only') and t['rows']
             and not heterogeneous(t) and not t.get('version',{}).get('withdrawn_outputs')}
    for ref,t in visible.items():
        if not 2<=len(t['rows'])<=40:continue
        clubs=t.get('version',{}).get('club_columns',{})
        from .statistical import _metrics
        from .comparison import ordered_pair
        binding=t.get('version',{}).get('statistical')
        metrics=_metrics(binding) if binding and 'metrics' in binding else {}
        # Keep each rank or pair within a single varying dimension. The
        # scoped series can still compare multiple splits independently.
        dimensions=set((binding or {}).get('groups',{}))
        dimensions.update(t.get('version',{}).get('dimensions',()))
        dimensions.update(t.get('version',{}).get('dimension_columns',{}).values())
        varying=[key for i,key in enumerate(t['columns']) if key in dimensions and
                 any(r[i]!=t['rows'][0][i] for r in t['rows'][1:])]
        # Only name ranks for one row per bound club. A split or repeated
        # season is not a club ranking. Keep order positions for all tables.
        club_keys=[]
        if len(clubs)==1 and (key:=next(iter(clubs))) in t['columns']:
            index=t['columns'].index(key)
            labels=[r[index] for r in t['rows']]
            if all(isinstance(x,str) and x and len(x)<=6 for x in labels) and len(set(labels))==len(labels):
                club_keys=labels
        for name,pairs in numeric(t):
            if len(pairs)<2:continue
            groups={}
            for i,value in sorted(pairs,key=lambda p:-p[1]):groups.setdefault(value,[]).append(i)
            item={'ref':ref,'column':name}
            if len(varying)<=1:item['descending_row_groups']=list(groups.values())
            else:item['check_scope']={'varying':varying,'comparison':'Hold the other keys fixed for each contrast.'}
            if unit:=metrics.get(name,{}).get('unit'):
                item['value_unit']=unit
            if len(varying)<=1 and 3<=len(t['rows'])<=12 and t.get('labels') and len(pairs)==len(t['rows']):
                ids=id_columns(t)&set(t['columns'])
                if len(ids)==1:
                    j=t['columns'].index(next(iter(ids)))
                    names=[t['labels'].get(str(r[j])) for r in t['rows']]
                    top=next(iter(groups.values()))
                    if all(names) and len(set(names))==len(names) and len(top)<=3:
                        item['max_in_returned_rows']={'value':max(groups),'subjects':[names[i] for i in top]}
            if club_keys and len(varying)<=1:
                ranks={};rank=1
                for group in groups.values():
                    ranks.update((club_keys[i],rank) for i in group)
                    rank+=len(group)
                item['descending_rank_within_output_only']=ranks
            if len(t['rows'])>2 and (checks:=endpoint_checks(t,name,pairs)):
                item['within_group_changes']=checks
            if len(t['rows'])>2 and (steps:=annual_steps(t,name,pairs)) and size(steps)<1200:
                item['largest_adjacent_annual_changes']=steps
            if len(t['rows'])==2 and len(varying)<=1:
                a,b=pairs[0][1],pairs[1][1]
                if math.isfinite(b-a):
                    delta=b-a
                    if varying and name in metrics and varying[0] in binding['groups']:
                        try:
                            pair=ordered_pair(t,varying[0],name,metrics[name])
                        except (ValueError, KeyError, TypeError, ArithmeticError):
                            continue
                        if not pair:continue
                        item.update(pair)
                        delta=pair['second_minus_first']*(1 if pair['ordered_rows'][0]==0 else -1)
                    else:
                        if unit:item['row1_minus_row0_unit']='percentage points' if unit in ('fraction','%') else unit
                        item['row1_minus_row0']=delta*100 if unit=='fraction' else delta
                    item['higher_value_row']=0 if delta<0 else 1 if delta>0 else 'tie'
                    # Only name a side using the same verified ID edge used
                    # for directory labels. Never use an arbitrary name cell.
                    ids=id_columns(t)&set(t['columns'])
                    if len(ids)==1 and delta and t.get('labels'):
                        col=t['columns'].index(next(iter(ids)))
                        names=[t['labels'].get(str(r[col])) for r in t['rows']]
                        if all(names) and names[0]!=names[1]:
                            item['higher_value_subject']=names[item['higher_value_row']]
                if (type(a)==type(b)==int and min(a,b)>=0 and
                        metrics.get(name,{}).get('quantity','').startswith(('SUM(','COUNT(','row count'))):
                    item['sum_if_disjoint_additive_counts']=a+b
                if 'ordered_rows' not in item and b>=0 and (q:=quotient(b,a)) is not None:item['row1_over_row0']=q
            aids.append(item)
            if size(aids)>3200:return aids[:-1]
    if len(visible)==2 and all(len(t['rows'])==1 for t in visible.values()):
        (ra,a),(rb,b)=visible.items();left=dict(numeric(a))
        changes={}
        av,bv=a.get('version',{}),b.get('version',{})
        same_method=(a.get('code') and a['code']==b.get('code') and a.get('inputs')==b.get('inputs')
                     and a.get('source')==b.get('source') and
                     all(av.get(key)==bv.get(key) for key in
                         ('statistical','filters','measure_filters','relations','role_bindings','projection_of')))
        for k,p in numeric(b):
            if k not in left:continue
            # A shared alias is not a shared statistic. For derived measures
            # require the same operation and inputs, not just matching units.
            label=av.get('measure_labels',{}).get(k)
            if label or k in bv.get('measure_labels',{}):
                if label!=bv.get('measure_labels',{}).get(k) or av.get('units',{}).get(k)!=bv.get('units',{}).get(k):continue
            if not same_method:
                # For typed tables without SQL, the checked ratio itself may
                # be the only native operation. Its operand positions must agree.
                if (a.get('code') or b.get('code') or k in a['columns'] or a['columns']!=b['columns']
                        or av.get('ratio_columns')!=bv.get('ratio_columns')):continue
            x,y=left[k][0][1],p[0][1]
            if not math.isfinite(y-x):continue
            changes[k]={'difference':y-x}
            if y>=0 and (q:=quotient(y,x)) is not None:changes[k]['ratio']=q
            if size(changes)>3000:
                del changes[k];break
        if changes:aids.append({'minuend':rb,'subtrahend':ra,'same_named_columns_only':changes})
    return aids


def location_view(tab, view, budget):
    """Fit named groups rather than paging across 108-element positional arrays."""
    if not view.get('spatial'):
        return view
    from .spatial import summaries
    named = summaries(tab)
    if not named:
        return view
    result = {k:v for k,v in view.items() if k not in ('rows','structured_sample','next_offset',
              'full_table_summary','extrema_rows','projection_omitted','row_too_wide')}
    result['location_summary'] = []
    room = budget-size(result)-32
    for group in named[:36]:
        # Cell order isn't a reliable spatial instruction, especially across
        # languages. Bind both axes and tied extrema to each actual count.
        cells=[v for row in group['cells_top_first'] for v in row]
        labels=[f'{y} {x} ({zy}{zx})' for y,zy in [('top','上排'),('middle','中排'),('bottom','下排')]
                for x,zx in [('left','左列'),('center','中列'),('right','右列')]]
        group=dict(group,catcher_view_counts=dict(zip(labels,cells,strict=True)),
                   highest_cells=[k for k,v in zip(labels,cells) if v==max(cells) and group['inside']],
                   lowest_cells=[k for k,v in zip(labels,cells) if v==min(cells) and group['inside']])
        room -= size(group)+1
        if room < 0:
            break
        result['location_summary'].append(group)
    visible = len(result['location_summary'])
    result['complete'] = visible == len(named)
    if not result['complete']:
        result['next_offset'] = visible
    elif visible == 2 and all(g['located'] for g in named):
        # Keep the operands attached to their own populations even if the
        # question names the two groups in reverse database order.
        a,b = sorted(named, key=lambda g: g['inside_pct_of_located'], reverse=True)
        gap = a['inside_pct_of_located'] - b['inside_pct_of_located']
        check = dict(higher=a['label'] if gap else None, lower=b['label'] if gap else None, gap_pp=gap)
        if size(result)+size(check)+32 <= budget:
            result['inside_share_comparison'] = check
    return result if size(result) <= budget else view


def review_views(tables,budget,focus=()):
    """One inventory, methods once, exact small outputs and bounded samples.

    Prioritize nominated outputs and leaves, never infer relevance from recency
    alone. All handles remain inspectable, including omitted input methods.
    """
    parents={ref for t in tables.values() for ref in t['inputs']}
    order=sorted(reversed(tables),key=lambda k:(k not in focus,k in parents,len(tables[k]['rows'])))
    views={k:preview(k,t,limit=0) for k,t in tables.items()}
    room=budget-size(list(views.values()));seen={}
    for ref in order:
        t=tables[ref];view=views[ref]
        if t.get('local_only'):continue
        meta={k:v for k,v in t.get('version',{}).items() if k in ('subjects','date_coverage','scope','rounding_purpose','retained_from')}
        if meta:view['version']=meta
        code=t['code']
        if code in seen:view['method_ref']=seen[code]
        elif size(code)<=min(20000 if ref in focus else 9000,max(0,room-256*len(order))):
            view['method']=code;seen[code]=ref;room-=size(code)
        else:view['method_omitted']=True
    room=budget-size(list(views.values()))
    for ref in order:
        t=tables[ref];old=views[ref]
        if old.get('access'):continue
        primary=ref in focus or not focus and ref not in parents
        if old.get('spatial'):
            page=location_view(t,old,size(old)+min(room,18000 if primary else 4000))
            views[ref]=page;room-=size(page)-size(old)
            continue
        cap=min(room,9000 if primary else 2400)
        if cap<150:continue
        # Keep a small comparison together when it fits the same byte budget.
        # A prefix ordered by season can otherwise hide an entire period.
        compact=len(t['rows'])<=48 and size(t['rows'])<=cap
        page=preview(ref,t,limit=len(t['rows']) if compact else 24 if primary else 6,budget=cap)
        if not page['complete'] and primary:
            page['full_table_summary']=profile(t['columns'],t['rows'],budget=min(1200,cap),tab=t)
        page.update({k:v for k,v in old.items() if k in ('version','method','method_ref','method_omitted')})
        cost=size(page)-size(old)
        if cost<=room:views[ref]=page;room-=cost
    return list(views.values())


def evidence_views(tables, budget=24000, *, method=True):
    """Reserve the inventory first; don't let a large early table crowd out the results.

    Incomplete projections include full-column reductions and actual row bindings.
    Rows are never sorted by what happens to be in the preview.
    """
    views = {ref:preview(ref,t,limit=0) for ref,t in tables.items()}
    budget -= size(list(views.values()))
    # Small results first, preferring this turn to retained inputs at the same size.
    order = sorted(reversed(tables),key=lambda k:('retained_from' in tables[k].get('version',{}), len(tables[k]['rows'])))
    for ref in order:
        t = tables[ref]
        if views[ref].get('access'):continue
        remaining = budget + size(views[ref])
        # Large populations need coverage and extrema, not hundreds of raw
        # groups repeated at each review. Keep small comparisons intact. The
        # native relation, inspection pages and browser store are unchanged.
        limit=96 if len(t['rows'])<=96 else 24
        stats=None
        for amount in (min(48000 if t['source']=='python' else 16000,max(0,remaining//2)), 3000, 0):
            view = preview(ref,t,limit=limit,method=method,budget=amount)
            if not view['complete']:
                if stats is None:stats = profile(t['columns'],t['rows'],distribution=True,budget=3200,tab=t)
                view['full_table_summary'] = stats
                indices = sorted({v[key] for v in stats.values() for key in ('first_min_row','first_max_row') if key in v})
                extremes = {}
                for i in indices:
                    if i < len(view['rows']):continue
                    row = t['rows'][i]
                    if size(extremes)+size(row)>3200:break
                    extremes[i]=row
                if extremes:view['extrema_rows']=extremes
                if t.get('labels'):
                    for col in id_columns(t):
                        if col not in t['columns']:continue
                        j=t['columns'].index(col)
                        view['directory_labels'].update({str(row[j]):t['labels'][str(row[j])] for row in extremes.values() if str(row[j]) in t['labels']})
            if size(view)<=remaining:
                budget=remaining-size(view);views[ref]=view;break
        else:
            # A method or full-column profile can exceed the remaining room
            # even when a compact result would fit. Flag omissions explicitly.
            compact=preview(ref,t,limit=12,budget=max(0,budget-200))
            if method:compact['method_omitted']=True
            if size(compact)<=remaining:
                views[ref]=compact;budget=remaining-size(compact)
            else:
                views[ref]['projection_omitted']=True
                if method:views[ref]['method_omitted']=True
    return list(views.values())


def methods(tables, refs, budget=14000, *, deduplicate=False):
    """Expose inclusion criteria even when Judge cites only a derived result."""
    seen = set();included={}
    result = []
    todo = [r for r in refs if r in tables]
    selected=set(todo)
    while todo:
        ref = todo.pop(0)
        if ref in seen:
            continue
        seen.add(ref)
        t = tables[ref]
        if t.get('local_only'):
            continue
        item = {k:t[k] for k in ('source','years','inputs')} | {'ref':ref}
        version=t.get('version',{})
        if original:=version.get('method_inputs'):
            item['inputs_in_original_code']=dict(zip(original,t['inputs'],strict=True))
        if spatial:=version.get('spatial'):item['spatial']=spatial
        if positions:=version.get('withdrawn_outputs'):
            item.update(dependency_only=True, withdrawn_outputs=[t['columns'][i] for i in positions])
        elif ref not in selected:
            # Preserve hidden input semantics for Python and SQL derivatives.
            # Direct evidence already has these bindings in the preview.
            item['dependency_only']=True
            meaning=bindings(version)
            if meaning and size(meaning)<=budget:
                item['native_bindings']=meaning;budget-=size(meaning)
        if deduplicate and t['code'] in included:
            item['method_ref']=included[t['code']]
        elif size(t['code']) <= budget:
            item['code'] = t['code']
            if deduplicate:included[t['code']]=ref
            budget -= size(t['code'])
        else:
            item['method_omitted'] = True
        result.append(item)
        todo.extend(k for k in t['inputs'] if k in tables)
    return result


def display(ref, tab, budget):
    """Round only in authored prose. Preserve small nonzero numbers in the native appendix."""
    def cell(v):
        if isinstance(v, (list,dict)):
            return json.dumps(v,ensure_ascii=False,separators=(',',':'))
        return 'NULL' if v is None else str(v)
    v = preview(ref, tab, limit=48, budget=budget)
    if v.get('access'):return f"{ref} · {v['access']}"
    data = [f"{ref} ({tab['source']}, years {tab['years']}, {v['total_rows']} result rows" +
            (f", inputs {', '.join(tab['inputs'])}" if tab['inputs'] else '') +
            (', PNG figure' if tab.get('png') else '') + f"): {', '.join(v['columns'])}"]
    version=tab.get('version',{})
    if binding:=version.get('statistical'):
        # Use only verified field names and scalar bindings in the appendix.
        # Full methods can contain untrusted text and are not published.
        scope=binding.get('scope',{})
        fixed=', '.join(f'{k}={value}' for k,value in sorted(scope.items())
                        if type(value) is int or isinstance(value,str) and value.isalnum() and len(value)<=16)
        data.append('Observation grain: '+binding['grain']+('. Fixed scope: '+fixed if fixed else '')+'.')
    if side:=version.get('designated_side'):
        data.append(f'Population restricted to the designated {side} side.')
    if labels:=version.get('measure_labels'):data.append('Measurements: '+', '.join(f'{k} = {v} ({version["units"][k]})' for k,v in labels.items()))
    if pairs:=version.get('ratio_components'):
        data.append('Count ratios: '+', '.join(f"{k} = {p['multiplier']} × {p['numerator']} / {p['denominator']}" for k,p in pairs.items()))
    for key,order in version.get('rank_order',{}).items():
        direction='high' if order['descending'] else 'low'
        data.append(f"{key} is {order['mode']} rank on {order['column']} ({direction} first).")
    if warning:=version.get('binding_warning'):data.append(warning)
    for branch in version.get('variants',()):
        labels=branch.get('measure_labels',{})
        if labels:data.append('For '+json.dumps(branch['match'])+': '+', '.join(f'{k} = {v} ({branch["units"][k]})' for k,v in labels.items()))
    if spatial:=tab.get('version',{}).get('spatial'):
        data.extend(spatial[k] for k in ('coordinates','vertical','population','grid','density'))
    def display_row(row):
        cells = list(map(cell,row))
        for name in id_columns(tab):
            if name in tab['columns']:
                i = tab['columns'].index(name)
                if label := tab.get('labels',{}).get(cells[i]):cells[i] += f' ({label})'
        return ' | '.join(cells)
    data.extend(display_row(row) for row in v['rows'])
    if v.get('computed_ratios'):
        data.append('Row arithmetic (shown rows): '+json.dumps(v['computed_ratios'],ensure_ascii=False,separators=(',',':')))
    if not v['complete']:
        data.append(f"Preview only: {len(v['rows'])} of {v['total_rows']}. Unshown groups may exist.")
        if 'structured_sample' in v:
            data.append('Partial row, exact path/value pairs: '+json.dumps(v['structured_sample']['path_values'],ensure_ascii=False,separators=(',',':')))
        stats = profile(tab['columns'], tab['rows'], budget=min(3200,budget), tab=tab)
        # Include actual extremal rows, not just a value to match to the first visible name.
        extremes = {s[k] for s in stats.values() for k in ('first_min_row','first_max_row') if k in s}
        data.append('Full result summary (zero-based row indices; first occurrence, not proof of uniqueness): ' +
                    json.dumps(stats,ensure_ascii=False,separators=(',',':')))
        left = min(2400,budget)
        for i in sorted(extremes):
            line = f"Row {i}: " + display_row(tab['rows'][i])
            left -= len(line.encode())
            if left < 0:
                break
            data.append(line)
    return '\n'.join(data)
