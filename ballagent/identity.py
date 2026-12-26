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


def native_keys(tree):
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
        if not isinstance(select,exp.Select) or scope.outer_columns:continue
        owners={}
        for alias,(_,source) in scope.selected_sources.items():
            if isinstance(source,exp.Table):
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
                             or name=='player_id' and original in PLAYER_IDS):
                projected[name]=original
    return {key:group for key,types in [('identity_columns',PLAYER_IDS),('club_columns',clubs)]
            if (group:={k:v for k,v in projected.items() if v in types})}


def labels(ref, record):
    names = directory()[0].get(ref, [])
    if record.get('nameOnly'):
        return [record['name']]
    if 'team' in record:
        return display_labels(record['team'],record.get('year'))
    return [str(record['player']), f"MLBAM {record['player']}", record['name'], *names]


def options(run):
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

    for text in (run.task.question, run.context.focus_question):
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
            if native.get('source') not in ('postgres','parquet') or 'dimensions' not in version:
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
                if len(result) >= 60:
                    break
    return dict(list(result.items())[:60])
