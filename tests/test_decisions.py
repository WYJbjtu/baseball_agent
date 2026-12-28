"""Synthetic final wording, checked rows, optional layout and later amendments."""
import asyncio
import json

import pytest

from ballagent import (answer, continuity, decisions, editorial, identity, lineups,
                       presentation, product, product_composer, semantic)
from ballagent.domain import Understanding
from ballagent.stores import ConversationStore
from test_lineups import measured, player_names
from test_presentation import views


POSITIONS='C SS 2B DH 3B RF LF 1B CF'.split()
PICKS=[8,1,7,3,5,9,4,0,6]


def selection(*,register=False):
    run=product.Limits().run()
    run.task.question='Propose a batting order.'
    run.task.understanding=Understanding(intent='Choose nine',outcome='Order',depth='Tradeoff',
                                         deliverables=['batting_order'],fielding='alignment')
    sql="""SELECT team,player_id,SUM(completed_pa) AS n,SUM(hits) AS h FROM player_seasons
           WHERE role='batter' AND game_type='R' GROUP BY 1,2"""
    sample=measured(sql,'team player_id n h',[['SEA',870000+i,100+i,60-i] for i in range(10)])
    run.memory,run.assessment=sample.memory,sample.assessment
    run.memory['analytical_focus'].update(request=run.id,assessment='assessed')
    run.tables=run.memory['native_tables']
    tab=run.tables['t0']
    tab.update(inputs=[],code=sql,labels={str(870000+i):f'Test Hitter {i}' for i in range(10)})
    tab['version'].update(source_relations=['player_seasons'])
    run.assessment.ref_citations={'t0':1}
    if register:
        tab['version']['register_identity']=True
        run.event('register_identity')
    run.event('objective_terminal',status='supported',requirements=[])
    run.event('conversation_focus',reuse=False,changed=False,action='plan')
    return run


def continue_order(store):
    run=product.Limits().run()
    semantic.candidates('Amend the proposal.',store.get('thread'),run)
    run.context.focus_question='Propose a batting order.'
    run.event('conversation_focus',reuse=True,changed=False,action='explain')
    run.event('objective_terminal',status='explained',requirements=[])
    run.assessment=answer.Assessed([],[],[],[])
    run.explanation=True
    return run


@pytest.mark.parametrize('layout',[True,False])
def test_measured_order_and_revisions_outlive_optional_display_only_with_authorization(monkeypatch,layout):
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','1')
    store=ConversationStore()
    run=selection(register=True)
    calls=[]
    async def choose(role,prompt,data,schema,r):
        calls.append(schema)
        if schema is editorial.OrderChoice:
            assert 'sequencing' in prompt and 'starts and workload' in prompt
            return schema(selector=dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS,positions=POSITIONS,
                                        metrics=['h','absent_metric'],team='SEA',year=2024))
        slots=data['selected_order']['slots']
        assert slots[0]['name']=='Test Hitter 8' and slots[0]['metrics']=={'h':52}
        assert 'executed model' in prompt
        return schema(answer='The leadoff choice has 52 hits [1].')
    if not layout:
        pages=presentation.pages
        def unavailable(spec,*args):
            if spec['kind']=='lineup':raise RuntimeError('layout offline')
            return pages(spec,*args)
        monkeypatch.setattr(presentation,'pages',unavailable)
    text=asyncio.run(product_composer.compose(run.task.question,run,choose))
    assert calls==[editorial.OrderChoice,product_composer.Article]
    assert bool(run.presentation['items'])==layout
    assert text.startswith('① Test Hitter 8 (C)') and 'absent_metric' not in text
    store.commit('thread',run.task.question,run)
    decision=store.archives['thread'][0]['decision']
    slots=decision['ordered_selection']['slots']
    assert [s['player'] for s in slots]==[870000+i for i in PICKS]
    assert slots[0]['operand']==dict(original_ref='t0',row=8,columns=['h'])
    assert 'Test Hitter 2' not in str(slots) and decision['cited']==['t0']
    revision=continue_order(store)
    previous=lineups.prior_choices(revision)
    assert previous['slot:2']==dict(name='Test Hitter 1',position='SS')
    revision.task.understanding=Understanding(intent='Reorder',outcome='Swap',depth='Brief',
                                              deliverables=['batting_order'],change_hitters=False)
    async def reorder(role,prompt,data,schema,r):
        if schema is editorial.Reorder:return schema(slots=[2,1,3,4,5,6,7,8,9])
        assert data['selected_order']['slots'][0]['name']=='Test Hitter 1'
        return schema(answer='I swapped the first two hitters.')
    text=asyncio.run(product_composer.compose('Swap one and two.',revision,reorder))
    assert text.startswith('① Test Hitter 1 (SS) · ② Test Hitter 8 (C)')
    assert 'https://github.com/chadwickbureau/register' in text
    store.commit('thread','Swap one and two.',revision)
    saved=store.archives['thread'][0]['decision']
    assert saved['order_basis']==run.id
    assert saved['ordered_selection']['slots'][2:]==[
        {k:v for k,v in pick.items() if k!='operand'} for pick in slots[2:]]
    later=continue_order(store)
    assert lineups.prior_choices(later)['slot:1']==previous['slot:2']
    packet=continuity.project(later,'planner',{})
    assert packet['prior_support_by_entry']['1']==['h0']
    assert continuity.authorized(later,packet)
    packet['prior_choices_not_evidence'][0]['ordered_selection']['slots'][0]['player']=0
    assert not continuity.authorized(later,packet)
    catalog=presentation.suggestions(later)[1]
    assert continuity.authorized(later,dict(presentation_options_not_evidence=catalog))
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','0')
    assert not lineups.prior_choices(later) and not continuity.eligible_decisions(later)
    assert not continuity.authorized(later,dict(presentation_options_not_evidence=catalog))
    with pytest.raises(presentation.Rejected,match='current permission'):
        presentation.table(run,'t0')
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','1')
    later.event('invalid_prior_tables',origins=[run.id+':t0'])
    assert not lineups.prior_choices(later) and not continuity.eligible_decisions(later)


def test_delivered_markdown_and_sparse_personnel_edit_preserve_other_positions():
    run=product.Limits().run()
    run.task.understanding=Understanding(intent='Propose',outcome='Nine',depth='Brief',deliverables=['batting_order'])
    run.explanation=True
    run.assessment=answer.Assessed([],[],[],[])
    names=player_names()
    table='| Slot | Player | Position |\n|---|---|---|\n'+'\n'.join(
        f'| {i} | **{s}** | {p} |' for i,(s,p) in enumerate(zip(names,POSITIONS),1))
    run.delivered_summary='Opening. '*150+'\n\n'+table+'\n\n'+'End. '*200
    run.event('composition',inline_citations=[])
    store=ConversationStore()
    store.commit('thread','Choose.',run)
    assert not decisions.markdown_order(run,table+'\n'+table)
    later=continue_order(store)
    options=lineups.prior_choices(later)
    assert [s['name'] for s in options.values()]==names
    later.task.understanding=Understanding(intent='Substitute',outcome='Order',depth='Brief',
                                          change_hitters=True,deliverables=['batting_order'])
    candidate=next(v[0] for k,v in identity.directory()[0].items() if k.startswith('player:') and v[0] not in names
                   and identity.directory()[1].get(identity.normal(v[0]).rstrip('.'))==k)
    async def change(role,prompt,data,schema,r):
        assert schema is editorial.OrderEdit
        return schema(changes={'2':{'player':candidate}},slots=[1,3,2,4,5,6,7,8,9])
    card,order=asyncio.run(editorial.select_order(later,dict(question='Substitute and reorder.',
            presentation_options_not_evidence=presentation.suggestions(later)[1]),change))
    assert [s['name'] for s in order['slots']]==[names[0],names[2],candidate,*names[3:]]
    assert [s['position'] for s in order['slots']]==['C','2B','SS',*POSITIONS[3:]]


def test_unique_final_quotation_supplies_card_and_selection_without_proofreading():
    run=selection()
    run.task.understanding=Understanding(intent='Choose',outcome='One hitter',depth='Explain',
                                         deliverables=['recommendation'])
    quote='I recommend Test Hitter 3 [1].'
    meta=json.dumps(dict(kind='decision',type='selection',quote=quote))
    assert not decisions.anchor(quote+' '+quote,meta)
    assert not decisions.anchor('I recommend Test Hitter 8 [1].',meta)
    assert not decisions.anchor(quote,meta+'\n'+meta)
    async def write(role,prompt,data,schema,r):
        assert schema is product_composer.Article and '"kind":"decision"' in prompt
        return schema(answer='Background. '*130+'\n\n'+quote+'\n\n'+'Further context. '*50+'\n:::visuals\n'+meta)
    article=asyncio.run(product_composer.compose('Choose one.',run,write))
    assert quote in article and ':::visuals' not in article
    continuity.capture(run)
    choice=run.context.editorial_decision['editorial_choice']
    assert choice['selected_subject']=='player:870003' and '[1]' not in choice['quote']
    item,=run.presentation['items']
    assert item['spec']['kind']=='players' and list(item['records'])==['t0:3']
    assert 'Test Hitter 3' not in run.context.editorial_decision['delivered_excerpt']


def test_native_id_order_respects_duplicate_rows_and_rejects_changed_scope():
    run=selection()
    ids=[870003,870001]
    spec=dict(kind='players',ref='t0',player_ids=ids)
    card,=views(run,spec)
    assert [card['records'][k]['player'] for k in card['spec']['refs']]==ids
    assert not views(run,spec|dict(rows=[0,2]),spec|dict(player_ids=[870003,870003]))
    run.tables['t0']['rows'].append(run.tables['t0']['rows'][1])
    assert not views(run,spec)
    with pytest.raises(presentation.Rejected):
        editorial.bind_order(run,dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS,year=2019,metrics=['missing']))


def test_simple_unmeasured_contrast_omits_editorial_send_but_numeric_work_keeps_it():
    run=product.Limits().run()
    run.explanation=True
    run.task.understanding=Understanding(intent='Contrast',outcome='Definition',depth='Brief',deliverables=['comparison'])
    assert not product_composer.editorial_packet('One uses swings and one uses pitches.',{},[],focus=True,run=run)
    assert product_composer.editorial_packet('A sample of 200 pitches.',{},[],focus=True,run=run)


def test_markdown_and_optional_card_disagreement_preserves_supported_table_and_sibling():
    run=product.Limits().run()
    run.task.understanding=Understanding(intent='Propose',outcome='Nine',depth='Brief',deliverables=['batting_order'])
    run.explanation=True
    run.assessment=answer.Assessed([],[],[],[])
    names=player_names()
    run.presentation=presentation.compile_views(run,'\n'.join(map(json.dumps,[
        dict(kind='lineup',mode='proposed',order=names[::-1]),dict(kind='team',team='SEA',display='badge')])), '')
    table='| Slot | Player | Position |\n|---|---|---|\n'+'\n'.join(
        f'| {i} | {s} | {p} |' for i,(s,p) in enumerate(zip(names,POSITIONS),1))
    decisions.remember_order(run,None,table)
    run.delivered_summary=table
    run.event('composition',inline_citations=[])
    continuity.capture(run)
    assert [r['name'] for r in run.context.editorial_decision['ordered_selection']['slots']]==names
    assert [v['spec']['kind'] for v in run.presentation['items']]==['team']


def test_retracted_measured_proposal_does_not_reappear_through_selected_order(monkeypatch):
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','1')
    store=ConversationStore()
    run=selection(register=True)
    item=editorial.bind_order(run,dict(kind='lineup',mode='proposed',ref='t0',rows=PICKS,positions=POSITIONS,metrics=['h']))
    run.delivered_summary=editorial.order_text(item)
    decisions.remember_order(run,item,run.delivered_summary)
    run.event('composition',inline_citations=[])
    store.commit('thread',run.task.question,run)
    later=continue_order(store)
    prior=later.context.prior_lineup['entry_request']
    assert prior==run.id
    catalog=presentation.suggestions(later)[1]
    first=lineups.prior_order(later)['slot:1']
    packet=dict(selected_order=dict(slots=[dict(previous_slot=1,name=first['name'])]))
    assert continuity.authorized(later,packet)
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','0')
    assert not continuity.authorized(later,packet)
    assert not continuity.authorized(later,dict(presentation_options_not_evidence=catalog))
    assert 'prior_editorial_order' not in semantic.focus(later,{}).get('conversation',{})


def test_explanation_inherits_disclosure_basis_and_recommendations_are_not_picks(monkeypatch):
    from ballagent import credits
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','1')
    store=ConversationStore()
    run=selection(register=True)
    run.delivered_summary='Avoid Test Hitter 8 [1].'
    run.editorial_quote=('recommendation',run.delivered_summary)
    run.event('composition',inline_citations=[1])
    store.commit('thread',run.task.question,run)
    choice=run.context.editorial_decision['editorial_choice']
    assert choice['identities']=={'player:870008':'Test Hitter 8'}
    assert 'selected_subject' not in choice and 'selected_subjects' not in choice
    revision=continue_order(store)
    revision.delivered_summary='Test Hitter 8 needs a different role.'
    revision.event('composition',inline_citations=[])
    assert 'register' in credits.for_answer(revision,revision.delivered_summary)
    store.commit('thread','Explain that decision.',revision)
    later=continue_order(store)
    packet=continuity.project(later,'planner',{})
    assert 'different role' in str(packet) and 'disclosure_basis' not in str(packet)
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','0')
    assert not continuity.eligible_decisions(later)
    assert not continuity.authorized(later,packet)
