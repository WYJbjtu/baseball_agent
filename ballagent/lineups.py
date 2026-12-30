"""Native club identities and batting orders. No acquisition or write path.

A recorded order requires a single attested game, nine original participants
and nine native slot keys. A proposal only asserts editorial choices.
"""
from datetime import date
import re
from typing import Annotated, Literal

from pydantic import Field, field_validator

from . import assignments, identity, teams, lineup_names, metric_labels
from .domain import Strict, normal


Year = Annotated[int, Field(ge=1876, le=2100)]
Row = Annotated[int, Field(ge=0, le=2047)]
Text = Annotated[str, Field(min_length=1, max_length=96)]
Position = Literal['P','C','1B','2B','3B','SS','LF','CF','RF','DH']
Table = Annotated[str, Field(pattern=r'^t[0-9]{1,3}$')]
Column = Annotated[str, Field(pattern=r'^[a-zA-Z_][a-zA-Z_0-9]{0,62}$')]


class Selection(Strict):
    after: int | None = Field(default=None, ge=1, le=128)
    year: Year | None = None
    ref: Table | None = None
    metrics: list[Column] = Field(default_factory=list,max_length=3)
    custom_labels: metric_labels.CustomLabels = Field(default_factory=dict)

    @field_validator('metrics',mode='before')
    @classmethod
    def columns(cls,items):
        # Player cards also spell a plain column as {"column":...}. Only
        # accept that exact synonym. The native binding owns scale and n.
        if isinstance(items,list):
            return [m['column'] if isinstance(m,dict) and set(m)=={'column'} else m for m in items]
        return items


class Team(Selection):
    kind: Literal['team']
    team: Text
    display: Literal['badge','card'] = 'card'
    note: Text | None = None
    row: Row | None = None


class Pick(Strict):
    player: Text
    slot: int | None = Field(default=None, ge=1, le=9)
    position: Position | None = None
    role: Text | None = None


class MeasuredPick(Strict):
    ref: Table
    row: Row
    position: Position | None = None
    role: Text | None = None
    metrics: list[Column] | None = Field(default=None,min_length=1,max_length=3)


class Lineup(Selection):
    kind: Literal['lineup']
    display: Literal['compact','alignment'] | None = None
    mode: Literal['hypothetical','proposed','recorded']
    order: list[Text | Pick | MeasuredPick] | None = Field(default=None,min_length=9,max_length=9)
    positions: list[Position | None] | None = Field(default=None,min_length=9,max_length=9)
    team: Text | None = None
    vs: Literal['L','R'] | None = None
    rows: list[Row] | None = Field(default=None,min_length=9,max_length=9)


CLUB_GUIDE = '''• Club identity: {"kind":"team","team":"CODE","display":"badge","after":1} or larger display:"card", include year for historical references, optional note (short editorial angle, no figures). Use the atlas code even for earlier names. No evidence needed to identify a club. For a measured card include ref plus zero-based row and metrics (one to three exact columns of a measured club group). No claims about current membership.
'''
GUIDE = CLUB_GUIDE + '''• Explain the proposed choices or supported portion in the article. A complete optional card also supplies an exact plain list. Never invent missing entries to draw it. For recorded starts use the verified slots in order, identify a DH only with a positive flag and limit commentary to requested facts backed by the cited results. {"kind":"lineup","mode":"hypothetical","order":["Full Name",{"player":"player:ID","position":"DH","role":"Drive in runners"},...]} Replace placeholders with nine distinct players in batting order; every entry is a unique full name or exact identity_options key, or an object as shown. Optional vs:"L" or "R" = opposing pitcher in the scenario. A matchup label cannot establish a measured split. Use compatible groups for every hitter, and never put opposite-hand statistics under that label. Positions are proposed, use only unique P or DH, C, 1B, 2B, 3B, SS, LF, CF, RF. Omit unneeded positions. Preserve cross-team/era freedom. No claims of optimization, announcement, availability or roster status. Different orders get separate selectors. Optional display:"compact" for a short list or display:"alignment" to accompany a fully assigned proposal with a schematic of the same defenders. Do not add positions to get a drawing.
'''
MEASURED = '''• For measured orders prefer {"kind":"lineup","mode":"proposed","ref":"t0","rows":[0,2,1,3,4,5,6,7,8],"metrics":["pa","avg"]} with 1–3 useful EXACT checked columns. An offer demonstrates source order only. Reorder the nine zero-based row indices into YOUR batting order. Optional positions:["LF","SS","CF","DH","1B","3B","RF","C","2B"] aligned with rows, null for unassigned. No names with rows. Across multiple tables use order of nine {"ref":"t0","row":1,"position":"SS","metrics":["avg"]} objects instead of top-level ref and rows. Add team and year only if verified on all nine. For recorded starts copy a checked mode:"recorded" selector exactly. Never rearrange a recorded order.
'''
BRIEF = '''A complete batting order has nine distinct players, separate from pitching order. Partial proposals can evolve in shared artifacts. Preserve hypothetical choices and cross-era freedom. A supplied player name in a fantasy order is a choice, not by itself a historical finding. Use explanation for a purely editorial exercise and investigate any actual factual requirements. Verify factual constraints including current availability when requested. A measured club sample can use one group per player_id, team, season with role='batter' and a count or sum. Preserve native IDs for directory labels. Never cast an ID to a name. Missing names need not exclude qualified hitters. Check factual eligibility, not optimality of a proposed order.'''
LOGS = '''When requested, Retrosheet Daily Logs are directly queryable as logs via execute_sql parquet. Use normalized logs.team codes (AZ, ATH, otherwise directory codes), NOT Retrosheet codes (retro_team). For player totals on that source, group directly by team, player_id and retro_id and sum batting credits e.g. SUM(pa), SUM(hits), SUM(home_runs). Include substitutes. Order the aggregate and keep enough rows to check any cutoff. Only for an actual recorded starting nine, filter lineup_order=1 and team/date. GROUP BY game_date, game_number, team, lineup_slot, player_id, optionally is_dh and game_type. Include COUNT(*) per group. Retain gid or game_pk or date + game_number to distinguish doubleheaders.'''


def club(code, year):
    from .presentation import atlas, require
    code = code.removeprefix('team:').upper()
    key, abbr, name = teams.edition(code, year)
    require(code not in teams.PAST_CODES or code == abbr, 'club code outside dated edition')
    number = atlas()[key+'@2025'][0]
    return dict(team=key, abbreviation=abbr, name=name, teamId=number, year=year)


def _editorial(run, value):
    from .presentation import safe_label, require
    from .product_composer import publishable
    if not value or run.copy_protected:
        return None
    require(publishable(run, value), 'copy protection')
    safe_label(value)
    # Numeric performance belongs in checked metric fields. Keep year
    # references in editorial text but omit a quantitative caption.
    if re.search(r'\d',re.sub(r'(?<!\d)(?:19|20)\d{2}(?!\d)', '', value)):
        return None
    return value


def _row(run, view, i, *, player_columns=None, table_ref=None, focus=()):
    """Repurpose the statistical compiler's physical grouping and metric checks."""
    from . import presentation as p, statistical as stats
    from .product_composer import publishable
    tab, source = p.table(run, table_ref or view.ref)
    tab = _order_table(tab,view)
    b = tab['version']['statistical']
    p.require(stats._native(tab, run.memory['native_tables']) and tab['years'], 'requires native measured groups')
    if projection:=tab['version'].get('projection_of'):
        p.require(getattr(view,'mode',None)!='recorded', 'recorded order requires original groups')
        source+=f" ← {tab['inputs'][0]} · {projection['source']} · {projection['rows']} groups"
    values = dict(zip(tab['columns'], tab['rows'][i], strict=True))
    scope = stats._scope(tab, values)
    if scope.get('game_date'):
        year = date.fromisoformat(scope['game_date']).year
        p.require(year in tab['years'] and scope['year'] in (None, year), 'inconsistent game season')
        scope['year'] = year
    p.require(getattr(view,'year',None) is None or scope['year'] == view.year, 'measurement season mismatch')
    columns=view.metrics if player_columns is None else player_columns
    if (isinstance(view,Lineup) and view.mode!='recorded' and 'metrics' not in view.model_fields_set):
        # Omitted measures opt in to the same checked defaults as an
        # offered proposal. An explicit [] requests no measures.
        columns=metric_labels.defaults(tab['version'],stats.preferred(b['metrics'],'batter' if b['grain']=='logs' else None),focus)
    p.require(len(columns) == len(set(columns)), 'duplicate measure')
    if columns and getattr(view,'mode',None)!='recorded':
        # Keep the exact members and native scope. A present ineligible
        # column still fails below, even when another column is usable.
        kept=[name for name in columns if name in tab['columns']]
        if len(kept)<len(columns):
            p.require(kept or isinstance(view,Lineup),'measured team card needs a measure')
            run.event('visual_skipped',reason='optional measure unavailable',omitted=len(columns)-len(kept))
            columns=kept
    result = dict(source=source, sourceRow=f'{table_ref or view.ref}:{i}',
                  years=tab['years'], year=scope['year'], grain=b['grain'], metrics={},
                  group=stats._labels(tab,scope), clauses=b['clauses'])
    text = ' '.join(b['clauses'])
    splits=[]
    checked=stats._metrics(b)
    for j, name in enumerate(columns):
        meta = checked[name]
        if isinstance(view,Lineup):
            p.require(meta.get('credit_role','batter')=='batter', 'pitching credits are not batting measures')
        split=meta.get('split',{})
        p.require(all(scope.get(k,v)==v for k,v in split.items()), 'measure contradicts group scope')
        splits.append({**scope,**split})
        definition = meta['definition']
        text += ' '+definition
        label = metric_labels.title(run,view,name,meta)
        if meta.get('split'):
            label += ' · '+stats._series(meta)
        item=stats._value(dict(meta,column=name), values)
        result['metrics'][f'm{j}'] = dict(item, column=name,
            unit=meta.get('unit',''), label=label if len(label)<=64 else 'Scoped measure · see method', definition=definition,
            sampleColumn=meta.get('sample'),places=0 if type(item['value']) is int else 3)
    # Individual conditional aggregates may have different scopes. Only
    # advertise a split common to every selected measure on the card.
    scopes=splits or [scope]
    result['scope']={k:scopes[0][k] for k in ('game_type','p_throws','pitch_type','stand','role')
                     if scopes[0].get(k) is not None and all(s.get(k)==scopes[0][k] for s in scopes)}
    if isinstance(view,Lineup) and view.vs:
        p.require(all(s.get('p_throws',view.vs)==view.vs for s in scopes),
                  'proposed matchup contradicts measured pitcher hand')
    p.safe_label(re.sub(r' (?:[<>]=?|<>) ', ' ', text))
    p.require(publishable(run,text), 'copy protection')
    return scope,result,tab


def _order_table(tab,view=None):
    """Separate historical slots from pre-join batting-only measurements."""
    binding=tab.get('version',{}).get('recorded_order')
    if binding and (view is None or isinstance(view,Lineup) and view.mode=='recorded'):
        return dict(tab,version={**tab['version'],'statistical':dict(binding,metrics={})})
    batting=tab.get('version',{}).get('proposal_batting')
    if batting and (view is None or isinstance(view,Lineup) and view.mode!='recorded'):
        return dict(tab,version={**tab['version'],'statistical':batting})
    return tab


def team(view, run):
    from .presentation import require
    year = view.year
    require(bool(view.ref) == bool(view.metrics) == (view.row is not None), 'supply ref, row and metrics together')
    fields = {}
    if view.ref:
        scope, measurement, _ = _row(run,view,view.row)
        require(not any(k in scope for k in ('batter','pitcher','player_id','retro_id')), 'player group is not a team group')
        codes = {teams.canonical(scope[k]) for k in ('team','batting_team','pitching_team') if k in scope}
        require(codes == {teams.canonical(view.team.removeprefix('team:').upper())}, 'club binding mismatch')
        year = scope['year']
        if year is None:
            code, = codes
            require(all(teams.edition(code,y)[2]==teams.CLUBS[code]
                        for y in measurement['years']), 'club name differs across the selected seasons')
        fields['measurement'] = measurement
    rec = club(view.team,year)
    if note := _editorial(run,view.note):
        fields['note'] = note
    ref = 'team:'+rec['team']
    return dict(kind='team',display=view.display,refs=[ref]),{ref:{**rec,**fields}}


def _resolve(value, options, historical, run):
    from .presentation import require
    if value in options and value.startswith('player:'):
        return int(value[7:]),options[value]
    names,index,_ = identity.directory()
    label = lineup_names.key(value)
    if label in historical:
        item = historical[label]
        require(isinstance(item,list) and len(item)==2 and type(item[0]) is int and 0<item[0]<10**9 and
                isinstance(item[1],str) and item[1].isprintable() and 0<len(item[1])<=80,
                'player name missing or ambiguous')
        if not any(e['event']=='register_identity' for e in run.events):
            run.event('register_identity')
        return item
    key = normal(value).rstrip('.')
    ref = index.get(key)
    require(ref and ref.startswith('player:'), 'player name missing or ambiguous')
    return int(ref[7:]),names[ref][0]


def _supplied(value, historical, run):
    """A literal fantasy entry, never an inferred identity or biographical claim."""
    key=lineup_names.key(value)
    if not (run.explanation and not run.task.requirements and historical.get(key,False) is None):
        return None
    # A register ambiguity marker confirms a label, not an ID. Preserve
    # only what the user actually supplied, excluding suffix fragments.
    match=re.search(r'(?<!\w)'+re.escape(value)+r'(?!\w|,?\s+(?:jr|sr|ii|iii|iv)\b)',
                    run.task.question,re.I)
    if not match:
        return None
    from .presentation import safe_label
    if not any(e['event']=='register_identity' for e in run.events):
        run.event('register_identity')
    return f'supplied:{match.start()}',safe_label(match.group())


def _batter(scope, binding, values):
    """A native batter key, a batting slot or a positive credited batting total."""
    from .presentation import integer, require
    grain=binding['grain']
    if grain in ('pitches','plate_appearances'):
        return integer(scope['batter'],1),scope.get('batting_team')
    if grain in ('logs','player_batting_seasons'):
        require(scope.get('lineup_slot') in range(1,10) or
                any(m.get('batting_credit') and values[name] is not None and integer(values[name])>0
                    for name,m in binding['metrics'].items()), 'no credited batting participation')
    else:
        require(grain in ('player_seasons','appearances') and scope.get('role')=='batter', 'missing batter scope')
    return integer(scope['player_id'],1),scope.get('team')


def _one_complete_game(tab, year):
    """One unsliced team/date population of nine originals proves a single game.

    The sealed logs builder requires all nine slots for both clubs in every
    game and a unique first appearance per slot. A doubleheader contributes
    eighteen original rows, even if the same nine people started twice.
    """
    from sqlglot import exp
    from . import sql_tools
    version=tab['version']
    if (tab['source']!='parquet' or not tab.get('code') or len(tab['rows'])!=9
            or version.get('relations')!=['logs'] or not version.get('retrosheet')):
        return False
    pin=version.get('partitions',{}).get(str(year))
    if not isinstance(pin,dict) or not re.fullmatch(r'[0-9a-f]{64}',pin.get('logs','')):
        return False
    try:
        _,_,tree=sql_tools.compile_query(tab['code'],'parquet',{'logs'})
    except sql_tools.ToolError:
        return False
    allowed={'from_','expressions','where','group','order'}
    if (not isinstance(tree,exp.Select) or any(v for k,v in tree.args.items() if k not in allowed)
            or not tree.args.get('group') or not tree.args.get('from_')):
        return False
    source=tree.args['from_'].this
    if (not isinstance(source,exp.Table) or source.name!='logs'
            or any(v for k,v in source.args.items() if k not in ('this','alias'))):
        return False
    for term in sql_tools.where_terms(tree):
        if not isinstance(term.this,exp.Column):
            return False
        field=term.this.name
        if isinstance(term,exp.EQ) and field in ('game_date','game_type','team','opponent','lineup_order'):
            value=term.expression
            if (field=='game_date' and isinstance(value,exp.Cast) and value.to.this.value=='DATE'):
                value=value.this
            if isinstance(value,exp.Literal):
                continue
        if (isinstance(term,exp.Between) and field=='lineup_slot' and term.args['low']==exp.Literal.number(1)
                and term.args['high']==exp.Literal.number(9)):
            continue
        return False
    for field in tree.expressions:
        value=field.unalias()
        if isinstance(value,exp.Count) and isinstance(value.this,exp.Star) and value.sql()=='COUNT(*)':
            index=tab['columns'].index(field.alias_or_name)
            return all(type(row[index]) is int and row[index]==1 for row in tab['rows'])
    return False


def identity_pool(run, ref):
    """Offer checked batter identities when the method has no metric adapter."""
    from .observed_keys import batter_column, retained
    from .presentation import table
    from .statistical import _native
    tab, source = table(run,ref)
    column = batter_column(tab)
    if column is None or 'statistical' in _order_table(tab)['version'] and _native(tab,run.memory['native_tables']):
        return
    if retained(run,ref,tab):
        return tab, source, column


def batting_order(view, run, *, offer=False):
    from .presentation import names, integer, require, Rejected
    recorded = view.mode == 'recorded'
    mixed = any(isinstance(p,MeasuredPick) for p in view.order or ())
    if mixed:
        require(not view.ref and not view.rows and all(isinstance(p,MeasuredPick) for p in view.order),
                'use nine measured picks without separate table or rows')
    require(view.ref or mixed or view.order and not (view.rows or view.metrics or view.team or view.year),
            'club, season and measures require verified batter rows')
    require(not recorded or view.ref and not view.order and not view.vs and not view.positions,
            'recorded order needs native slots')
    require(view.order or view.rows or recorded, 'supply a batting order')
    rows = view.rows or list(range(9))
    if view.ref and not view.rows:
        from .presentation import table
        require(len(table(run,view.ref)[0]['rows']) == 9, 'choose nine specific rows')
    resolve = view.order and not mixed
    options = identity.options(run) if resolve else {}
    historical = lineup_names.lookup(run) if resolve else {}
    previous = prior_order(run,historical) if resolve else {}
    picks = []
    aliases = {}
    game = None
    counted=False
    pools={}
    focus=metric_labels.focus(run) if not recorded and 'metrics' not in view.model_fields_set else {}
    team = club(view.team,view.year) if view.team else None
    require(not team or view.year, 'club sample requires a season')
    for i,row in enumerate(rows):
        slot = i+1
        pick = view.order[i] if view.order else None
        if isinstance(pick,str):
            pick = Pick(player=pick)
        position = pick.position if pick else None
        if view.positions:
            require(position in (None,view.positions[i]),'conflicting proposed position')
            position=view.positions[i]
        literal = _supplied(pick.player,historical,run) if resolve and not view.ref else None
        binding=view
        if mixed:
            row=pick.row
            binding=view.model_copy(update={'ref':pick.ref,**({'metrics':pick.metrics} if pick.metrics else {})})
            chosen=None
        elif literal:
            chosen = None, literal[1]
        elif pick and pick.player in previous:
            prior = previous[pick.player]
            chosen = prior['player'],prior['name']
            if not prior['public'] and not any(e['event']=='register_identity' for e in run.events):
                run.event('register_identity')
        else:
            try:chosen = _resolve(pick.player,options,historical,run) if pick else None
            except Rejected as exc:
                # No candidate labels or register values in repair feedback.
                raise Rejected(f'slot {slot}: {exc}') from None
        entry = {}
        if binding.ref and view.mode=='proposed' and binding.ref not in pools:
            pools[binding.ref]=identity_pool(run,binding.ref)
        if pool:=pools.get(binding.ref):
            require(not (view.team or view.year or view.vs or binding.metrics),
                    'identity only: omit team, season, matchup and measures')
            tab, source, column = pool
            pid = integer(tab['rows'][row][column],1)
            require(not chosen or chosen[0]==pid,'batter identity mismatch')
            name = names(tab,'batter',pid,{},tab['version'])
            if name == f'MLBAM {pid}':
                name = identity.directory()[0].get(f'player:{pid}', [name])[0]
            # Preserve the cited row dependency without inventing a year,
            # denominator, formula or verified value for this ranking.
            entry['measurement']=dict(source=source, sourceRow=f'{binding.ref}:{row}',
                years=[], year=None, grain='Batter identity only', metrics={}, scope={},
                group=f'MLBAM {pid}', clauses=[])
        elif binding.ref:
            scope, measurement, tab = _row(run,binding,row,focus=focus.get(binding.ref,()))
            grain = measurement['grain']
            pid,code = _batter(scope,tab['version']['statistical'],dict(zip(tab['columns'],tab['rows'][row],strict=True)))
            require(not chosen or chosen[0]==pid,'batter measurement mismatch')
            name = names(tab,'batter',pid,{},tab['version'])
            if name == f'MLBAM {pid}':
                name = identity.directory()[0].get(f'player:{pid}', [name])[0]
            entry['measurement'] = measurement
            if teams.canonical(code) in teams.CLUBS:
                measurement['team']=teams.canonical(code)
            if measurement['scope'].get('stand') in ('L','R'):
                entry['observedSide'] = measurement['scope']['stand']
            if recorded:
                require(grain == 'logs' and tab['version'].get('retrosheet') and scope.get('lineup_order') == 1,
                        'unverified original batting order')
                slot = integer(scope['lineup_slot'],1)
                # Retrosheet game numbers distinguish same-day games. A
                # bridged MLB game ID alone is also unambiguous if present.
                if not (scope.get('gid') or scope.get('game_pk') or scope.get('game_date') and scope.get('game_number') is not None):
                    counted=counted or _one_complete_game(tab,scope['year'])
                    require(scope.get('game_date') and counted,'game or doubleheader number missing')
                current = {k:scope[k] for k in ('gid','game_date','game_number','game_pk','game_type') if k in scope}
                if counted:
                    current['completeStart']=True
                require(game is None or game == current, 'different games in one lineup')
                game = current
                if scope.get('is_dh') is True:
                    position = 'DH'
                if not team:
                    team = club(code,scope['year'])
            if team:
                require(team['year'] and team['year'] == scope['year'] and team['team'] == teams.canonical(code),
                        'team or season mismatch')
        else:
            pid,name = chosen
        key = literal[0] if literal else f'player:{pid}'
        base=re.sub(r' (jr|sr|ii|iii|iv)$','',lineup_names.key(name))
        require(base not in aliases or pid and aliases[base], 'ambiguous duplicate batter')
        aliases[base]=pid
        require(not resolve or pick.slot in (None,slot), 'batting slot disagrees with list order')
        if position:
            entry['position'] = position
        if literal:
            entry['nameOnly']=True
        elif pick and (note := _editorial(run,pick.role)):
            entry['role'] = note
        record = dict(slot=slot,player=pid,name=name,**entry)
        if not binding.ref and pid and (years:=identity.portrait_years(run,key,record)):
            record['portraitYears']=years
        picks.append((key,record))
    # The selector menu shows a batting population before positions have
    # been chosen. Check the actual presentation separately.
    complete = not (recorded or offer) and assignments.playable(run)
    experience = complete and run.task.understanding.fielding == 'experience'
    assignments.validate([row for _,row in picks], complete=complete,
                         rule=assignments.ninth(run) if complete else None,
                         experience=assignments.admitted_groups(run,year=view.year) if experience else None)
    if (not offer and not recorded and getattr(run.task.understanding,'change_hitters',None) is False):
        previous=prior_order(run)
        require(previous and {row['player'] for row in previous.values()}=={r['player'] for _,r in picks},
                'preserve all prior identities for this edit')
    records = dict(picks)
    refs = sorted(records,key=lambda k:records[k]['slot'])
    require([records[k]['slot'] for k in refs] == list(range(1,10)), 'invalid batting slots')
    return dict(kind='lineup',mode=view.mode,refs=refs,team=team,year=team['year'] if team else view.year,
                vs=view.vs,game=game,**({'display':view.display} if view.display else {})),records


def proposals(ref, tab, needs, focus=()):
    """Offer starts by game and editable row bindings in source order."""
    from .presentation import MAX_VIEWS
    from .statistical import _scope, preferred
    tab=_order_table(tab)
    b = tab.get('version',{}).get('statistical')
    if not b or not tab.get('rows'):
        return
    recorded=False
    if b['grain']=='logs':
        groups = {}
        for i,row in enumerate(tab['rows']):
            scope = _scope(tab,dict(zip(tab['columns'],row,strict=True)))
            if scope.get('lineup_order') == 1 and scope.get('lineup_slot') in range(1,10):
                key = tuple(scope.get(k) for k in ('team','gid','game_date','game_number','game_pk'))
                groups.setdefault(key,[]).append(i)
        if len(groups)<=6:
            for rows in groups.values():
                if len(rows)==9:
                    recorded=True
                    choice = dict(kind='lineup',mode='recorded',ref=ref)
                    if len(tab['rows'])!=9:
                        choice['rows'] = rows
                    yield choice
    if tab['version'].get('recorded_order'):
        return
    # A pool small enough for the normal player-card pages may also support
    # an editorial order. Offering the shape creates no research obligation.
    pool=(b['grain'] in ('logs','player_batting_seasons') and len(tab['rows'])<=10*MAX_VIEWS and
          any(m.get('batting_credit') for m in b['metrics'].values()))
    if not recorded and ('lineup' in needs or pool) and len(tab['rows'])>=9:
        indices,clubs,years={},set(),set()
        for i,row in enumerate(tab['rows']):
            try:
                values=dict(zip(tab['columns'],row,strict=True))
                scope=_scope(tab,values)
                pid,code=_batter(scope,b,values)
            except (ValueError,KeyError,TypeError):
                continue
            if pid in indices:
                continue
            indices[pid]=i
            clubs.add(teams.canonical(code))
            years.add(scope['year'])
            if len(indices)==9:
                fields=preferred(b['metrics'],'batter' if b['grain']=='logs' else None)
                choice=dict(kind='lineup',mode='proposed',ref=ref,rows=list(indices.values()),
                            metrics=metric_labels.defaults(tab['version'],fields,focus))
                if len(years)==1 and None not in years:
                    choice['year']=years.pop()
                    if len(clubs)==1 and clubs<=teams.CLUBS.keys():
                        choice['team']=clubs.pop()
                yield choice
                break
    if 'team' in needs or len(tab['rows'])<=4:
        for i,row in enumerate(tab['rows'][:10]):
            scope = _scope(tab,dict(zip(tab['columns'],row,strict=True)))
            code = scope.get('team') or scope.get('batting_team') or scope.get('pitching_team')
            if code:
                if fields:=metric_labels.defaults(tab['version'],preferred(b['metrics']),focus):
                    yield dict(kind='team',team=code,ref=ref,row=i,metrics=fields)


def annotate_starts(run, selectors, tables):
    """Give the editor a short, slot-sorted view inside the same citation.

    Never use prose, unretained rows, a preview order or a projection from
    another citation. Ordinary table inspection remains available for score,
    timing and other requests. The absence of a DH flag is inconclusive.
    """
    from . import presentation
    if not run.assessment:
        return
    cited = dict(run.assessment.table_lines)
    previews = {v['ref']:v for v in tables if v.get('ref') in cited and not v.get('access')
                and v.get('citation')==cited[v['ref']] and v['ref'] in run.assessment.refs}
    remaining = presentation.MAX_VIEWS
    for selector in selectors:
        ref = selector.get('ref')
        if (ref not in previews or selector.get('kind')!='lineup' or selector.get('mode')!='recorded'
                or ref in run.assessment.unreviewed):
            continue
        try:
            spec, rows = batting_order(Lineup.model_validate(selector),run)
            order = [rows[key] for key in spec['refs']]
            entry = dict(team=spec['team']['name'],year=spec['year'],game=spec['game'],
                         slots_1_to_9=[row['name'] for row in order])
            if dh:=next((row for row in order if row.get('position')=='DH'),None):
                entry['designated_hitter_slot']=dh['slot']
        except (ValueError,KeyError,IndexError,TypeError,AttributeError,OverflowError,OSError):
            continue
        starts=previews[ref].setdefault('recorded_starts',[])
        if entry not in starts:
            starts.append(entry)
            remaining-=1
            if not remaining:
                break


def proposal_context(run):
    """Retain at most one delivered editorial choice, with no display text."""
    if run.context.delivered_proposal:
        return run.context.delivered_proposal
    packet = run.presentation or {}
    if packet.get('v')!=1 or packet.get('request')!=run.id:
        return None
    orders = [item for item in packet['items'] if item['spec']['kind']=='lineup']
    if len(orders)!=1:
        return None  # "the order" would be ambiguous
    return proposal_ids(orders[0])


def proposal_ids(item):
    """A private or fantasy order can travel as slot keys only."""
    spec = item['spec']
    if spec['mode'] not in ('proposed','hypothetical') or spec.get('team') or spec.get('year'):
        return None
    rows = [item['records'][key] for key in spec['refs']]
    if (any('measurement' in row or row.get('nameOnly') for row in rows)
            or [row['slot'] for row in rows] != list(range(1,10))
            or len({row['player'] for row in rows})!=9):
        return None
    return {'vs':spec.get('vs'),'picks':[(r['player'],r.get('position')) for r in rows]}


def prior_order(run, historical=None):
    """Rebind a thread-local editorial order. Never give private names to the model."""
    ctx = run.context
    if (not ctx.prior_lineup or not ctx.focus_question or ctx.local_material_excluded or ctx.verify_prior or ctx.publisher_only
            or ctx.required_collection or ctx.publisher_scope is not None or run.required_publishers):
        return {}
    if request:=ctx.prior_lineup.get('entry_request'):
        # Measured selections never become unscoped fantasy orders. Revoked
        # or evicted operands also withdraw this route back to their IDs.
        from .continuity import admitted_decisions
        for packet in admitted_decisions(run):
            if packet['analytical_focus']['request']!=request:continue
            order=packet['decision']['ordered_selection']
            return {f"slot:{s['slot']}":dict(player=s['player'],name=s['name'],
                    position=s.get('position'),public=True) for s in order['slots']}
        return {}
    public = identity.directory()[0]
    picks = ctx.prior_lineup['picks']
    labels = {}
    if any('player:'+str(pid) not in public for pid,_ in picks):
        if historical is None:
            historical = lineup_names.lookup(run)
        labels = {row[0]:row[1] for row in historical.values()
                  if isinstance(row,list) and len(row)==2 and type(row[0]) is int
                  and isinstance(row[1],str) and row[1].isprintable() and 0<len(row[1])<=80}
    result = {}
    for i,(pid,position) in enumerate(picks,1):
        ref = 'player:'+str(pid)
        name = public[ref][0] if ref in public else labels.get(pid)
        if not name:
            return {}
        result[f'slot:{i}'] = dict(player=pid,name=name,position=position,public=ref in public)
    return result


def prior_choices(run):
    return {key:{'position':d['position'],**({'name':d['name']} if d['public'] else {})}
            for key,d in prior_order(run).items()}
