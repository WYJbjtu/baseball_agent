"""Editorial identities, never statistics, affiliations or a source for prose."""
from functools import lru_cache
import json
from pathlib import Path
import re

from .domain import normal
from .knowledge_query import PLAYER_ID, literal_ids, research_terms
from .teams import ALIASES, CLUBS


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


def labels(ref, record):
    names = directory()[0].get(ref, [])
    if 'team' in record:
        code = record['team']
        return [code, *names, *(a for a, c in ALIASES.items() if c == code)]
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
            offer('team:'+ALIASES.get(code, code))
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
        for ref, _ in run.assessment.table_lines:
            try:
                native, _ = table(run, ref)
            except (KeyError, ValueError):
                continue
            version = native.get('version', {})
            for s in version.get('subjects', []):
                offer(f"player:{s['mlbam']}", s['name'])
            # Only checked player keys can nominate identities from measured
            # rows. Never accept a generated player_name or a prose mention.
            if native.get('source') not in ('postgres','parquet') or 'dimensions' not in version:
                continue
            columns = id_columns(native)
            for row in native['rows']:
                values = dict(zip(native['columns'],row,strict=True))
                for k in sorted(columns):
                    if type(pid := values.get(k)) is int:
                        offer(f'player:{pid}')
                if version.get('variants') or version.get('role_bindings'):
                    for role in ('pitcher','batter'):
                        for subject in row_version(native,values,role).get('subjects', []):
                            offer(f"player:{subject['mlbam']}", subject['name'])
                if len(result) >= 60:
                    break
    return dict(list(result.items())[:60])
