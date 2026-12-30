"""Project-authored Shared Knowledge. These pages cannot become evidence.

The installed code and its validators are the edition. Never write into the
database of sealed observations, or use a renderer fixture as a source.
"""
from functools import lru_cache
from hashlib import sha256
import json


VERSION = 'operations-1'

# Reviewed semantic requirements enforced after structural validation. The
# labels here are selector identifiers, never research objectives.
COMPONENTS = {
    'board': ('Illustrate a tactic or target',
        'Illustrative only. marker, runner, point and label require at. Other marks need points. '
        'For moves and throws use a field arrow with action and points. relay and cutoff require a defender and base plus a distinct via fielder. '
        'Field coordinates are feet or named anchors. Use adjacent bases for route. Keep occupied bases and outs. '
        'For zone use only coordinates on the unit square. Omit field settings. '
        'No measured points or facts-only passages. Omit a drawing when geometry is uncertain.'),
    'chart': ('Compare groups or seasonal series',
        'Native statistical groups with unique labels and compatible measures. Use one table for subsets. '
        'lines needs at least two measured seasons per series, bars needs 2–60 measurements, '
        'scatter needs two axes in x,y order and at least two complete pairs. '
        'A full set of zone groups with native pitch counts can also draw a Gameday map.'),
    'identity': ('Identify players or clubs by name or portrait',
        'Distinct keys from identity_options. Missing photos use silhouettes. No measurement or inferred affiliation.'),
    'lineup': ('Display a complete batting order',
        'Nine distinct resolved batters. recorded needs a ref with verified starts for one game and team in order, '
        'plus rows when larger than nine. Omit order, vs and positions. Otherwise use ref with rows, '
        'or order with names, identity keys or nine measured picks. A club label requires verified club and season. '
        'Optional alignment requires full defensive assignments. For partial choices write a labeled list instead.'),
    'locations': ('Compare measured plate distributions',
        'One or more native zone distributions with positive denominators and matching frame. '
        'At most 36 groups. Scatter shows bins. Do not infer individual crossings.'),
    'mix': ('Compare listed pitch usage',
        'One full native pitch_type table with count naming a verified pitch COUNT(*) column, '
        'or one published pitch-only breakdown without count. At most 18 groups. Shares use the listed total.'),
    'movement': ('Compare mean pitch movement',
        'One native season by pitch_type. Use a matched pitch count and paired pfx_x and pfx_z means '
        'in catcher-view feet. Separate sample counts cannot prove pairing.'),
    'park': ('Explain a venue with a schematic',
        'Use an available dated park_editions key. This does not establish which games were played.'),
    'players': ('Compare measured player cards or profiles',
        'Native identity by verified key or scoped subject. Use display profile for a team-themed layout. '
        'Choose measured columns for broad tables, verified defaults for small sets. '
        'Omit unknown n or rank. A pooled result cannot fill a season request.'),
    'team': ('Identify a club with a badge or card',
        'Use a supported club code, plus year for dated naming. For measurements supply ref, row and '
        'one to three metrics together from a matching native club group. A note adds editorial context only.'),
    'trend': ('Show one measurement across seasons',
        'Select a single metric for 2 to 10 distinct seasons with the same subject, role and scope. '
        'Use compatible methods. A pooled row is not a season point.'),
}

# A renderer may exist in the gallery or as an internal layout without a
# live selector. Separate this reference from the choices sent to Composer.
RENDERERS = {
    'directory':'Club directory needs year. Use team for a single club.',
    'profile':'Player files need name. Optional player, team, year, role and metrics. Use players with display profile.',
    'scoreboard':'Game summary needs mode and home and away teams. Starters, innings and totals are optional.',
    'orders':'Paired orders use mode and order entries. Unknown names leave open slots. Optional team, year and positions.',
    'changes':'Substitutions need mode and before and after arrays with key and name. Optional slot and position.',
    'event':'Play panels use mode with participants, illustrative steps or measured home-ft points. Only illustrations support routes.',
    'alignment':'Defense needs mode and assignments with position and name. Optional player and workload. Use lineup with display alignment.',
    'spray':'Contact chart needs points and frame or direction groups with optional n. Chart coordinates are not field distances.',
    'strikezone':'Pitch crossings need mode and pitches. Only finite plate_x and plate_z plot. Optional sz_bot and sz_top.',
    'sequence':'One plate appearance uses mode and pitches with increasing pitch_number. Optional outcome. Gaps stay visible.',
    'zones':'Gameday cells use zone and counts. Rate operands depend on the chosen metric. Missing values remain blank.',
}

VOCABULARY = {
    'scope':'Optional names only. Choose any helpful structure, including nested lists, scalar values or incomplete choices.',
    'identity':'player_id (MLBAM), player_name, retro_id (separate namespace), team, home_team, away_team, game_pk, gid, season, game_date, game_type',
    'role':'position, role, lineup_slot. Distinguish observed experience, proposed usage and a required rule.',
    'measurement':'population, unit, sample_size, numerator, denominator, metric, definition, table, row. Preserve native precision and handles.',
    'interpretation':'finding, alternatives, recommendation, uncertainty, limitation, unresolved. Distinguish hypotheses from supported results. '
                     'Record what could change a tentative decision and why. Revise that part when evidence arrives.',
}


def _type(field, definitions, nested):
    """Compact rendering of the validation schema including nested controls."""
    if '$ref' in field:
        name = field['$ref'].split('/')[-1]
        if name not in nested:
            nested[name] = {}
            nested[name] = _parameters(definitions[name], definitions, nested)
        return name
    if 'anyOf' in field:
        return ' or '.join(_type(s, definitions, nested) for s in field['anyOf'] if s.get('type')!='null')
    if 'enum' in field:
        return '|'.join(map(str, field['enum']))
    if 'const' in field:
        return str(field['const'])
    if 'items' in field:
        value = 'array of (' + _type(field['items'], definitions, nested) + ')'
    else:
        value = field.get('type','JSON')
    limits = [f'{k}={v}' for k,v in field.items() if k in (
        'minItems','maxItems','minLength','maxLength','minimum','maximum','exclusiveMinimum','exclusiveMaximum','pattern')]
    return ' '.join([value,*limits])


def _parameters(schema, definitions, nested):
    result = {'required':{}, 'optional':{}}
    for key, field in schema['properties'].items():
        section = 'required' if key in schema.get('required',()) else 'optional'
        result[section][key] = _type(field, definitions, nested)
    return result


def _visuals():
    from . import presentation
    spec = presentation.SPEC.json_schema()
    mapping = spec['discriminator']['mapping']
    if mapping.keys()!=COMPONENTS.keys():
        raise ValueError('review presentation knowledge for changed selectors')
    for kind, (purpose, binding) in COMPONENTS.items():
        definition = spec['$defs'][mapping[kind].split('/')[-1]]
        nested = {}
        params = _parameters(definition,spec['$defs'],nested)
        params['required']['kind'] = kind
        optional = params['optional']
        selectors = {'kind':kind, 'purpose':purpose, **params, 'binding':binding}
        if 'refs' in optional and 'ref' in optional:
            selectors['require_one'] = {k:optional.pop(k) for k in ('ref','refs')}
        if kind in ('mix','players','trend'):
            selectors['published_alternative'] = 'For published observations use oN references only, without measurement or row arguments.'
            # Cards shares one validation model. Only advertise controls
            # meaningful for this specific variant after the binding checks.
            if kind!='players':
                optional.pop('display')
            if kind=='mix':
                selectors['table_requires'] = {'count':optional.pop('count')}
                for key in ('rows','metrics','custom_labels','rank'):
                    optional.pop(key)
                nested.clear()
            else:
                optional.pop('count')
        if 'custom_labels' in optional:
            optional['custom_labels']='object mapping custom metric column to a short plain label on a single table when allowed'
        if kind in ('players','lineup'):
            selectors['player_ids'] = ('On a single ref use distinct positive native player IDs instead of rows. '
                                       'Requires a unique matching row per ID. For lineup only in proposed mode.')
        if kind in ('players','lineup','chart','trend','locations'):
            selectors['from_workspace'] = ('With a single native ref, rows or allowed player_ids can read a current supported '
                                           'ArtifactSelection citing it. Use field for objects. Values must be integers.')
            nested['ArtifactSelection'] = _parameters(presentation.ArtifactSelection.model_json_schema(),{},nested)
            if kind=='lineup':
                selectors['mixed_pick'] = 'For a proposed order a measured pick may replace row with player_id.'
        if nested:
            selectors['types'] = nested
        yield selectors


def _workspace():
    from .domain import Contribution, ResearchReview
    from .research_content import MAX_BYTES, MAX_DEPTH, MAX_NODES
    forms = {}
    for model in (Contribution,ResearchReview):
        schema = model.model_json_schema()
        forms[model.__name__] = _parameters(schema,schema.get('$defs',{}),{})
    return {
        **forms,
        'limits':dict(max_revision_bytes=MAX_BYTES,content_depth=MAX_DEPTH,content_nodes=MAX_NODES),
        'authoring':'Include updates with your action if supported. Default op add creates a new fN without target or base. '
                    'Start with content (any inert JSON value), text or details. Include topic if useful. Native evidence stays '
                    'in tN, pN or rN. Web may refer to wN kept on this action. Use links to pin related fN versions, '
                    'tasks for existing jN, requirements for oN or gN. No invented identifiers. Nested ref or $ref handles must also appear in evidence or links.',
        'revision':'For edits include target fN and base equal to the observed revision. Changes apply in sequence. '
                   'Check each receipt and reread on conflict. An imported object is a turn-local copy. Edit it here. Its current version needs fresh review for Composer. '
                   'Changes to a linked version can invalidate dependent conclusions. '
                   'link adds evidence or links. extend and qualify add text or details. Give basis for correct or supersede '
                   '(full replacement including evidence) or withdraw (last editor, basis only).',
        'editing':'Only append, set, merge and remove take path, an array of object keys or zero-based list indices within content. '
                  'An empty path addresses the root. Supply the new value in content, including explicit null. append adds one list item. '
                  'set replaces the value or creates an object field. merge updates object fields shallowly. remove takes a nonempty '
                  'path without content and shifts later list indices. A note without content can start a root object with merge or a list with append. An explicit null must be replaced with set.',
        'review':'Read fN at offset 0 first. Continue large objects by the returned offset. Judge may review a particular path and revision. '
                 'Content and reviews describe research. Verify numerical claims against native sources and keep unsupported choices tentative.',
    }


@lru_cache(maxsize=1)
def edition():
    """Return immutable serialized pages. Each reader gets its own copy."""
    from .presentation import MAX_VIEWS
    selectors = {f'k{i}':item for i,item in enumerate(_visuals(),3)}
    catalog = {key:f"{item['kind']} — {item['purpose']}" for key,item in selectors.items()}
    browser_key = f'k{3+len(selectors)}'
    overview = {
        'live_selectors':catalog,
        'placement':f'Optional after Markdown. Write :::visuals on a new line then up to {MAX_VIEWS} JSON objects, one per line. '
                    'after counts prose blocks from 1, default end. Use zero-based rows, admitted tN and exact columns. '
                    'Never supply measured values. If a binding fails keep the text, supported table or partial list.',
        'automatic':'An admitted Python figure is attached separately. No PNG selector.',
        'renderer_reference':browser_key+' describes browser layouts that cannot be selected directly.',
    }
    pages = {'k0':_workspace(), 'k1':VOCABULARY, 'k2':overview, **selectors, browser_key:{'not_selectable':RENDERERS}}
    output = tuple((key,json.dumps(item,ensure_ascii=False,sort_keys=True,separators=(',',':'))) for key,item in pages.items())
    digest = sha256(repr(output).encode()).hexdigest()
    return VERSION+':'+digest[:16],output


def page(ref):
    version, items = edition()
    body = dict(items).get(ref)
    if body:
        return dict(ref=ref, edition=version, guidance=json.loads(body))
