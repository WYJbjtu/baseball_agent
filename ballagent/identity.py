"""Editorial identities, never statistics, affiliations or a source for prose."""
from functools import lru_cache
import json
from pathlib import Path
import re

from .domain import normal
from .knowledge_query import PLAYER_ID, literal_ids, research_terms
from .teams import ALIASES, CLUBS, canonical, display_labels


@lru_cache(maxsize=1)
def directory():
    # Reuse public asset identifiers only. No private overlay, portraits or
    # arbitrary names proposed by the model go to the Composer.
    root = Path(__file__).parent
    players = json.loads((root/'ui/assets/players.json').read_bytes())['players']
    names = {'player:'+pid: [row['name'], *row['aliases']] for pid, row in players.items()}
    for pid, (name, _, *aliases) in json.loads((root/'wiki_assets/players.json').read_bytes()).items():
        names['player:'+pid] = [name, *aliases, *names.get('player:'+pid, ())]
    for code, name in CLUBS.items():
        # A city or a search hint (e.g. "Cards") is not an identity. Don't
        # project a modern name onto a historical franchise nickname.
        nickname = ' '.join(name.split()[-2:]) if name.endswith((' Sox', ' Jays')) else name.split()[-1]
        multilingual = [a for a in research_terms()['clubs'][code].split() if re.search('[ぁ-鿿]', a)]
        names['team:'+code] = [name, nickname, *multilingual]
    index = {}
    for ref, labels in names.items():
        for label in labels:
            key = normal(label).rstrip('.')
            if key in index and index[key] != ref:
                index[key] = None  # ambiguous name
            else:
                index[key] = ref
    # Longest first so the name before a generational suffix isn't
    # independently offered as a second, different player.
    keys = sorted(index, key=len, reverse=True)
    patterns = [re.escape(k) if re.search('[ぁ-鿿]', k) else r'(?<![a-z0-9])'+re.escape(k)+r'(?![a-z0-9])' for k in keys]
    return names, index, re.compile('|'.join(patterns))


def whole_source(field,owner):
    """A bare star or a qualified star over one known source, with no replacements."""
    from sqlglot import exp
    if isinstance(field,exp.Column) and field.table and field.table==owner:field=field.this
    return isinstance(field,exp.Star) and not any(field.args.values())


def native_keys(tree, *, parents=None):
    """Follow unchanged ID and club columns, not an alias or coincident value.

    These edges allow directory labels, not a claim about eligibility, a
    player's role, an affiliation, or whether a measurement may be released.
    Return None if ambiguous names also invalidate metric bindings.
    """
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    from .foundation_catalog import RELATIONS
    from .sql_tools import COLUMNS, PLAYER_IDS
    clubs={'team','opponent','batting_team','pitching_team','home_team','away_team'}
    keys=PLAYER_IDS | clubs
    # Explicit relation column lists change which physical column owns a name.
    if any(a.columns for a in tree.find_all(exp.TableAlias)):return {}
    bound={};projected={}
    for scope in traverse_scope(tree):
        select=scope.expression
        projected=bound[scope]={}
        if (isinstance(select,exp.Union) and len(scope.union_scopes)==2 and
                not select.args.get('distinct') and not select.args.get('by_name') and not scope.outer_columns):
            # A tagged position cohort can combine different underlying
            # fielder IDs. Keep a neutral ID only at a proven common ordinal.
            left,right=scope.union_scopes
            a,b=([e.output_name for e in arm.expression.selects] for arm in (left,right))
            if len(a)==len(b) and '*' not in a+b:
                for l,r in zip(a,b):
                    if ((l=='player_id' or l and l.casefold() not in keys)
                            and bound[left].get(l) in PLAYER_IDS
                            and bound[right].get(r) in PLAYER_IDS):
                        projected[l]='player_id'
            continue
        if not isinstance(select,exp.Select) or scope.outer_columns:continue
        owners={}
        for alias,(_,source) in scope.selected_sources.items():
            if isinstance(source,exp.Table):
                if parents is not None:
                    owners[alias]={'player_id':'player_id'} if source.name in parents else {}
                    continue
                fields=COLUMNS if source.name=='pitches' else RELATIONS.get(source.name,())
                owners[alias]={k:k for k in fields if k in keys}
            else:owners[alias]=bound.get(source,{})
        if not owners:continue
        sole=next(iter(owners.values())) if len(owners)==1 else {}
        fields=select.expressions
        names=[f.output_name.casefold() for f in fields if f.output_name]
        # DuckDB may silently suffix duplicate names in a subquery. A copied
        # expression and an invented literal must never compete for one slot.
        if len(names)!=len(set(names)):return None
        if stars:=[f for f in fields if f.is_star]:
            # SELECT *, RANK() ... preserves the original projected keys.
            if {k.casefold() for k in sole}.intersection(names):return None
            if len(stars)==len(owners)==1 and whole_source(stars[0],next(iter(owners))):
                projected.update(sole)
            continue
        for field in fields:
            col=field.unalias()
            if not isinstance(col,exp.Column):continue
            owner=owners.get(col.table,{}) if col.table else sole
            original=owner.get(col.name)
            name=field.alias_or_name
            if original and (name==original or name.casefold() not in keys
                             or original=='player_id' and name in ('pitcher','batter')
                             or name=='team' and original in ('batting_team','pitching_team')
                             or name=='player_id' and original in PLAYER_IDS):
                projected[name]=original
    return {key:group for key,types in [('identity_columns',PLAYER_IDS),('club_columns',clubs)]
            if (group:={k:v for k,v in projected.items() if v in types})}


def _same_player_rows(parent, result):
    """A whole-row permutation, including types and duplicate multiplicity."""
    from collections import Counter
    from .sql_lineage import id_columns
    from .sql_tools import PLAYER_IDS
    columns=parent['columns']
    if (result['columns']!=columns or len({k.casefold() for k in columns})!=len(columns)
            or 'player_id' not in columns or id_columns(parent)!={'player_id'}
            or parent['version'].get('identity_columns',{}).get('player_id') not in PLAYER_IDS
            or not result['rows'] or len(parent['rows'])!=len(result['rows'])):return False
    index=columns.index('player_id')
    if not all(len(row)==len(columns) and type(row[index]) is int and 0<row[index]<10**9
               for row in result['rows']):return False
    return Counter(map(json.dumps,parent['rows']))==Counter(map(json.dumps,result['rows']))


def joined_keys(tree, inputs, result):
    """Only reordered or intersecting unmodified native IDs. No measurement rights."""
    from sqlglot import exp
    from .sql_lineage import id_columns
    if (len(inputs) not in (1,2) or 'player_id' not in result['columns'] or tree.find(exp.Union,exp.Subquery)
            or any(t.get('inputs') or t.get('local_only') or t.get('source')!='parquet'
                   or not t.get('digest') or 'player_id' not in t['columns']
                   or 'player_id' not in id_columns(t) for t in inputs.values())):return {}
    if len(inputs)==1:
        ref,parent=next(iter(inputs.items()))
        # Leave measured projections and all role/period inference to the
        # statistical binder. This path can only carry a checked name.
        if (parent['version'].get('statistical') or parent['version'].get('spatial')
                or not isinstance(tree,exp.Select) or not tree.args.get('order') or not tree.args.get('from_')
                or any(v for k,v in tree.args.items() if k not in ('expressions','from_','order'))
                or not isinstance(source:=tree.args['from_'].this,exp.Table) or source.name!=ref
                or any(a.columns for a in tree.find_all(exp.TableAlias))
                or not all(isinstance(c,exp.Column) and c.table in ('',source.alias_or_name)
                           and c.name in parent['columns'] for c in [*tree.expressions,
                           *(key.this for key in tree.args['order'].expressions)])
                or [c.name for c in tree.expressions]!=parent['columns']
                or not _same_player_rows(parent,result)):return {}
        return dict(identity_columns={'player_id':'player_id'},dimensions=[],aggregate_columns=[],
                    identity_join=[parent['digest']],identity_reorder=True)
    joins=list(tree.find_all(exp.Join))
    if len(joins)!=1:return {}
    join=joins[0]
    left=join.parent.args.get('from_')
    if not left or not isinstance(left.this,exp.Table) or not isinstance(join.this,exp.Table):return {}
    a,b=left.this,join.this
    on=join.args.get('on')
    if (join.side or join.kind not in ('','INNER') or join.method or {a.name,b.name}!=inputs.keys()
            or not isinstance(on,exp.EQ) or a.alias_or_name.casefold()==b.alias_or_name.casefold()
            or not all(isinstance(c,exp.Column) and c.name=='player_id' for c in (on.this,on.expression))
            or {on.this.table,on.expression.table}!={a.alias_or_name,b.alias_or_name}):return {}
    edges=native_keys(tree,parents=inputs)
    if not edges or edges.get('identity_columns',{}).get('player_id')!='player_id':return {}
    index=result['columns'].index('player_id')
    for table in inputs.values():
        j=table['columns'].index('player_id')
        ids={row[j] for row in table['rows'] if type(row[j]) is int and 0<row[j]<10**9}
        if not all(type(r[index]) is int and r[index] in ids for r in result['rows']):return {}
    return dict(identity_columns={'player_id':'player_id'},dimensions=[],aggregate_columns=[],
                identity_join=[t['digest'] for t in inputs.values()])


def retained_join(table, tables):
    parents=table.get('inputs',[])
    digests=table.get('version',{}).get('identity_join',[])
    reorder=table.get('version',{}).get('identity_reorder')
    if not (table.get('source')=='artifacts' and not table.get('local_only')
            and len(parents)==len(digests)==(1 if reorder else 2) and
            all((p:=tables.get(key)) and not p.get('local_only') and p.get('digest')==digest
                and p.get('source')=='parquet' and not p.get('inputs') for key,digest in zip(parents,digests))):return False
    if not reorder:return True
    parent=tables[parents[0]]
    return (bool(digests[0]) and parent.get('years')==table.get('years') and _same_player_rows(parent,table) and
            all(not parent['version'].get(k) or table['version'].get(k)
                for k in ('register_identity','retrosheet','packaged_retrosheet')))


def labels(ref, record):
    names = directory()[0].get(ref, [])
    if record.get('nameOnly'):
        return [record['name']]
    if 'team' in record:
        return display_labels(record['team'],record.get('year'))
    return [str(record['player']), f"MLBAM {record['player']}", record['name'], *names]


def portrait_years(run, ref, record):
    """A photo selection hint only. Never supply a measured season or club."""
    names = {normal(label) for label in labels(ref,record)}
    years = {m['year'] for need in run.task.visuals
             if need['kind'] in ('players','identity','lineup','trend')
             for m in need.get('members',[]) if m.get('year') and normal(m.get('subject') or '') in names}
    if years:
        return sorted(years)
    # A common historical period can orient autonomous picks. An active
    # search window says nothing about the desired edition of a portrait.
    periods = run.task.periods
    if (periods and all(req.quote in periods for req in run.task.requirements)
            and all(not p.current and not p.recency_only for p in periods.values())):
        scopes = {(p.start.year,p.end.year) for p in periods.values()}
        if len(scopes)==1:
            start,end = scopes.pop()
            return list(range(start,end+1))
    return []


def options(run,*,limit=60):
    """Only the active user scope and actual approved identity edges, not a roster."""
    from .presentation import table
    from .sql_lineage import id_columns, row_version
    names, index, pattern = directory()
    result = {}

    def offer(ref, fallback=None):
        if ref in names:
            result[ref] = names[ref][0]
        elif fallback and len(fallback) <= 80 and fallback.isprintable():
            result[ref] = fallback

    for text in (run.task.question, run.context.focus_question,
                 run.context.focus_goal if run.context.focus_question else None):
        if not text:
            continue
        for match in pattern.finditer(normal(text)):
            if ref := index[match[0]]:
                offer(ref)
        for code in re.findall(r'(?<![a-zA-Z0-9])[A-Z]{2,3}(?![a-zA-Z0-9])', text):
            offer('team:'+ALIASES.get(code,code))
        for pid in sorted(literal_ids(PLAYER_ID, text)):
            offer(f'player:{pid}')
    for observation in run.published:
        offer(f"player:{observation['player_id']}")
    # A selected follow-up may reuse the retained subject's native identity
    # without importing measurements or treating an old answer as evidence.
    if (run.explanation and run.context.focus_question and run.cited_name and run.passages
            and not run.context.verify_prior and (pid := run.passages[0].identity(run.cited_name))):
        offer(f'player:{pid}', run.cited_name)
    if run.assessment:
        if run.established_subject:
            name, i = run.established_subject
            if f'p{i}' in run.assessment.refs and (ref := index.get(normal(name).rstrip('.'))):
                offer(ref)
        for i, passage in enumerate(run.passages):
            if (meta := passage.knowledge) and f'p{i}' in run.assessment.refs:
                for pid, name in meta.get('people', []):
                    offer(f'player:{pid}', name)
                scope = meta.get('scope', {})
                for key in ('club', 'champion', 'opponent', 'mvp'):
                    label = scope.get(key)
                    if not isinstance(label, str):
                        continue
                    if key != 'mvp' and label in CLUBS:
                        offer('team:'+label)
                    elif (ref := index.get(normal(label).rstrip('.'))) and ref.startswith('player:' if key=='mvp' else 'team:'):
                        offer(ref)
        admitted=[]
        for ref, _ in run.assessment.table_lines:
            try:
                native, _ = table(run, ref)
            except (KeyError, ValueError):
                continue
            admitted.append((ref,native))
        # A large discovery cohort must not fill the editorial budget before
        # the selected case. Focus affects ordering only, never admission.
        for _,native in sorted(admitted,key=lambda t:(t[0] not in run.analysis_focus,len(t[1]['rows']))):
            version = native.get('version', {})
            for s in version.get('subjects', []):
                offer(f"player:{s['mlbam']}", s['name'])
            # Only checked player keys can nominate identities from measured
            # rows. Never accept a generated player_name or a prose mention.
            if 'dimensions' not in version or (native.get('source') not in ('postgres','parquet')
                    and not retained_join(native,run.memory['native_tables'])):
                continue
            columns = id_columns(native)
            lineup=any(v['kind']=='lineup' for v in run.task.visuals)
            for row in native['rows']:
                values = dict(zip(native['columns'],row,strict=True))
                for k in sorted(columns):
                    if type(pid := values.get(k)) is int:
                        label=native.get('labels',{}).get(str(pid))
                        if lineup and not label and 0<pid<10**9 and k in version.get('identity_columns',{}):
                            label=f'MLBAM {pid}'
                        offer(f'player:{pid}', label)
                for k in version.get('club_columns',{}):
                    code=values.get(k)
                    if isinstance(code,str):offer('team:'+canonical(code))
                if version.get('variants') or version.get('role_bindings'):
                    for role in ('pitcher','batter'):
                        for subject in row_version(native,values,role).get('subjects', []):
                            offer(f"player:{subject['mlbam']}", subject['name'])
                if limit and len(result) >= limit:
                    break
    return dict(list(result.items())[:limit])
