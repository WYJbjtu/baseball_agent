"""Offline role requests, archived method lineage and arithmetic in native DuckDB."""
import asyncio

import pytest

from ballagent import agent, answer, continuity, knowledge_runtime, lab, product, semantic
from ballagent.domain import ProductVerdict
from ballagent.stores import ConversationStore
from test_research_desk import desk
from test_workbench_lineage import workbench, sql


def retain(store,desk,where='',question='Pitch count',*,decision=None):
    w=workbench(desk)
    r=w.run
    r.event('conversation_focus',reuse=True,changed=False,action='plan')
    sql(w,'SELECT COUNT(*) AS n FROM pitches '+where)
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0']}),r)
    if decision:
        r.delivered_summary=decision
        r.event('composition',inline_citations=[1])
    store.commit('thread',question,r)
    return r


@pytest.mark.parametrize('reader',['planner','analytics','judge'])
def test_historical_lookup_during_investigation_and_actual_reuse(desk,reader):
    store=ConversationStore()
    baseline=retain(store,desk,question='All')
    for condition in ("pitch_type='CU'","pitch_type IS NULL","pitch_type='FF'","game_type='R'"):
        retain(store,desk,'WHERE '+condition,question=condition)
    assert not store.artifact('thread',baseline.id,'t0')  # outside immediate page cache
    assert not store.get('other')
    q='How many observations did the last restriction remove?'
    run=product.Limits().run()
    async def roles(role,prompt,d,s,r):
        if role=='semantic_interpreter':  # Deliberately miss the dependency.
            return s(intent=q,outcome='Difference',depth='Counts')
        if role=='orchestrator':
            if d['phase']=='initialize':return s()
            return s(action='finalize',reason='sufficient_evidence')
        if role=='planner':
            if 'requested_context' in d:
                assert reader=='planner'
                view=d['requested_context']['artifacts_untrusted']['h4']
                assert view['rows']==[[7]] and view['ref']=='t0'
            else:
                assert not r.tables and d['history_index']['h4']['scope']=='All'
                if reader=='planner':return s(retrieve=dict(artifacts={'h4':0,'h0':0}))
            return s(analysis=True)
        if role=='analytics':
            if reader=='judge':
                if not r.tables:return s(tool='inspect_artifact',input_artifacts=['h0'])
                return s(tool='finish',input_artifacts=['t0'])
            if not r.tables:return s(tool='inspect_artifact',input_artifacts=['h4','h0'])
            assert 'game_type' in d['prior_methods_by_ref']['t1']['method']
            return s(tool='execute_sql',source='artifacts',input_artifacts=['t0','t1'],
                     sql='SELECT t0.n - t1.n AS removed FROM t0 CROSS JOIN t1',complete_on_success=True)
        if role=='judge':
            if reader=='judge':
                if not d.get('requested_pages'):return s(inspect={'h4':0})
                view,=d['requested_pages']
                assert view['ref']=='t1' and view['rows']==[[7]]
                return s(findings={'o0':['t0','t1']})
            assert dict((v['ref'],v['rows']) for v in d['analysis_tables'])=={'t0':[[7]],'t1':[[6]],'t2':[[1]]}
            return s(findings={'o0':['t0','t1','t2']})
        assert role=='composer' and 'history_index' not in d
        if reader=='judge':
            assert {v['ref'] for v in d['analysis_tables']}=={'t0','t1'}
            return s(answer='Six [1] of seven [2] remained.')
        assert next(v['rows'] for v in d['analysis_tables'] if v['ref']=='t2')==[[1]]
        return s(answer='One observation was removed [3].')
    text=asyncio.run(agent.ask(q,root=desk,run=run,previous=store.get('thread'),call=roles))
    store.commit('thread',q,run)
    assert any(e['event']=='history_retrieval' and e['caller']==reader and e['prior']==baseline.id+':t0' for e in run.events)
    assert all(any(e['event']=='artifact_projection' and e['role']==role and 'values' in e['tables'].values()
                   for e in run.events) for role in ('judge','composer'))
    if reader!='judge':
        assert 'One observation' in text
        assert [e['inputs'] for e in run.events if e['event']=='analysis_result']==[['t0','t1']]
        assert any(e['event']=='article_references' and e['cited']==['t2'] for e in run.events)


def test_article_choice_is_distinct_from_population_and_revalidated(desk):
    store=ConversationStore()
    first=retain(store,desk,decision='Compare the two left-side options [1].')
    revised=retain(store,desk,"WHERE game_type='R'",'Restrict to league games.',
                   decision='Keep those options and test the first strategy [1].')
    previous=store.get('thread')
    assert previous['research_archive'][0]['follows']==first.id
    assert 'test the first' not in str(revised.memory)
    run=product.Limits().run()
    initial,_,_=semantic.candidates('Discuss that selection.',previous,run)
    run.context.focus_question='Continue'
    assert 'test the first' in str(semantic.focus(run,initial))
    for role in ('planner','analytics','judge','composer'):
        packet=continuity.project(run,role,{})
        choices=packet['prior_choices_not_evidence']
        assert 'test the first' in choices[0]['delivered_excerpt']
        assert 'left-side' in choices[1]['delivered_excerpt']
        assert '[1]' not in str(choices)
    run.context.local_source='logs'
    assert not continuity.eligible_decisions(run) and not continuity.inventory(run)[0]
    assert not knowledge_runtime.inspect_task(run,'h0','planner')
    assert not run.tables


def test_invalidation_reaches_archived_descendants_and_preserves_siblings(desk):
    store=ConversationStore()
    w=workbench(desk)
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    sql(w,'SELECT n + 1 AS m FROM t0','artifacts')
    sql(w,"SELECT COUNT(*) AS n FROM pitches WHERE game_type='R'")
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0','t1','t2']}),w.run)
    store.commit('thread',w.question,w.run)
    # Restore only the parent and then invalidate it in a separate turn.
    run=product.Limits().run()
    semantic.candidates('Earlier?',store.get('thread'),run)
    assert continuity.retrieve(run,'h0','planner')=='t0' and len(run.tables)==1
    run.event('invalid_prior_tables',origins=[w.run.id+':t0'])
    # The next specialist in this investigation sees the retraction too,
    # even though the child was not yet restored when its input was rejected.
    assert not continuity.retrieve(run,'h1','analytics')
    assert set(continuity.project(run,'planner',{})['history_index'])=={'h2'}
    assert len(run.tables)==1
    store.commit('thread','Earlier?',run)
    next_run=product.Limits().run()
    semantic.candidates('Use valid findings.',store.get('thread'),next_run)
    eligible,blocked=continuity.inventory(next_run)
    assert set(blocked)=={w.run.id+':t0',w.run.id+':t1'}
    assert set(eligible)=={w.run.id+':t2'}
    assert not continuity.retrieve(next_run,'h1','analytics')
    assert continuity.retrieve(next_run,'h2','analytics')=='t0'
    assert next_run.tables['t0']['rows']==[[6]]


def test_method_mapping_survives_late_retrieval_and_wire_recheck(desk):
    store=ConversationStore()
    w=workbench(desk)
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    sql(w,'SELECT n * 2 AS twice FROM t0','artifacts')
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t1']}),w.run)
    store.commit('thread','Double the original count.',w.run)
    retain(store,desk,"WHERE game_type='R'",'League games only.')
    run=product.Limits().run()
    semantic.candidates('Compare both.',store.get('thread'),run)
    assert continuity.retrieve(run,'h0','planner')=='t0'
    assert continuity.retrieve(run,'h1','planner')=='t2'
    assert run.tables['t2']['rows']==[[14]]
    for role in ('planner','analytics','judge'):
        data=continuity.project(run,role,{})
        assert continuity.authorized(run,data)
        item=data['prior_methods_by_ref']['t2']
        assert item['scope']=='Double the original count.'
        assert item['inputs_in_original_code']=={'t0':'t1'}
        item['inputs_in_original_code']['t0']='t0'
        assert not continuity.authorized(run,data)


def test_explicit_choice_survives_two_routine_updates(desk):
    from ballagent.domain import Understanding
    store=ConversationStore()
    run=product.Limits().run()
    run.assessment=answer.Assessed([],[],[],[])
    run.explanation=True
    run.task.understanding=Understanding(intent='Pick a hitter',outcome='An option',depth='Brief',
                                        assumptions='Possibly a right-handed hitter')
    choice='Choose a left-handed pinch hitter.'
    run.delivered_summary=choice
    run.editorial_quote=('selection',choice)
    run.event('composition',inline_citations=[])
    store.commit('thread','Choose a tactic.',run)
    retain(store,desk,decision='Here is the full sample.')
    retain(store,desk,"WHERE game_type='R'",decision='Here is the subset.')
    later=product.Limits().run()
    initial,_,_=semantic.candidates('Repeat that choice.',store.get('thread'),later)
    latest,prior=continuity.eligible_decisions(later)
    assert 'subset' in latest['delivered_excerpt']
    assert prior['editorial_choice']['quote']==choice
    assert 'assumptions' not in prior and 'assumptions' in prior['initial_interpretation_only']
    data=semantic.focus(later,initial)
    hint=data['conversation']['prior_editorial_choice_not_evidence']['earlier_choice_check_for_revision']
    assert hint['quote']==choice and continuity.authorized(later,data)
    hint['quote']='A different hitter'
    assert not continuity.authorized(later,data)
    assert not later.tables


def test_concurrent_page_and_commit_cannot_evict_busy_thread(desk):
    clock=[0]
    busy=set()
    store=ConversationStore(lambda:clock[0],busy=busy)
    first=retain(store,desk)
    busy.add('thread')
    for i in range(48):
        clock[0]+=1
        store.commit(i,'Other question',product.Limits().run())
    assert len(store.expiry)==48
    clock[0]+=901
    assert not store.get(47)
    assert store.artifact('thread',first.id,'t0')['rows']==[[7]]
    retain(store,desk,"WHERE game_type='R'")
    busy.clear()
    assert store.get('thread')['research_archive'][0]['follows']==first.id
    clock[0]+=901
    assert not store.get('thread') and not store.archives


def test_tactical_interlude_preserves_hypothetical_order_until_replaced(desk):
    from ballagent import lineups, presentation
    from test_lineups import player_names
    import json
    store=ConversationStore()
    order=product.Limits().run()
    choices=player_names()
    selector=dict(kind='lineup',mode='hypothetical',order=choices)
    order.presentation=presentation.compile_views(order,json.dumps(selector),'')
    order.event('objective_terminal',status='explained',requirements=[])
    store.commit('thread','Suggest an order.',order)
    for question,replace in [('Why that construction?',False),('Give me two new orders.',True)]:
        run=product.Limits().run()
        semantic.candidates(question,store.get('thread'),run)
        run.context.focus_question='Suggest an order.'
        assert [v['name'] for v in lineups.prior_choices(run).values()]==choices
        run.event('conversation_focus',reuse=True,changed=False,action='plan')
        run.event('objective_terminal',status='explained',requirements=[])
        if replace:
            run.presentation=presentation.compile_views(run,'\n'.join([json.dumps(selector)]*2),'')
            assert len(run.presentation['items'])==2
        store.commit('thread',question,run)
    assert 'editorial_order' not in store.get('thread')['conversation_context']


def test_selected_player_drives_followup_calculation_after_profile_switch(desk,monkeypatch):
    """Two complete agent turns, inspecting both wire formats without an HTTP transport."""
    import json
    from ballagent import model, processing, responses, role_settings
    from ballagent.runtime import Stop
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','1')
    monkeypatch.setattr(lab,'local_names',lambda work:{101:'Jane Able',102:'Jo Gray'})
    store=ConversationStore()
    initial='Choose a pitcher as a small-sample illustration.'
    follow='Keep that pitcher and retrieve the earlier count.'
    async def turn(profile,q):
        run=product.Limits().run()
        role_settings.activate(role_settings.snapshot(profile,'Medium'))
        async def role(name,prompt,data,s,r):
            processing.authorize(r,data)
            config=role_settings.settings(name)
            ai=config.provider=='openai'
            assert ai==(q==follow)
            content,images=model.user_content(r,name,data,config.images)
            body=(responses.request(config,prompt,content,{'type':'text'},False) if ai else
                  json.dumps(dict(messages=[dict(role='system',content=prompt),dict(role='user',content=content)])))
            processing.verify_wire(r,name,body,ai,prompt,content,images)
            if name=='semantic_interpreter':
                if ai:
                    choice=data['conversation']['prior_editorial_choice_not_evidence']
                    assert 'Jo Gray' in choice['delivered_excerpt']
                return s(intent=q,outcome='Pitch count',depth='Sample',use_prior_subject=ai,
                         requirements=[dict(quote=q,evidence='measurement')])
            if name=='orchestrator':
                if data['phase']=='initialize':return s()
                return s(action='finalize',reason='sufficient_evidence')
            if ai:
                choice,=data['prior_choices_not_evidence']
                assert choice['mentioned_identities']=={'player:102':'Jo Gray'}
                if name=='planner':assert data['prior_support_by_entry']=={'1':['t0']}
            if name=='planner':return s(analysis=True)
            if name=='analytics':
                if not ai:
                    return s(tool='execute_sql',years=[2021],complete_on_success=True,
                             sql='SELECT pitcher, COUNT(*) AS n FROM pitches GROUP BY pitcher ORDER BY pitcher')
                pid=next(iter(choice['mentioned_identities'])).split(':')[1]
                assert data['artifacts'][0]['rows']==[[101,5],[102,2]]
                return s(tool='execute_sql',source='artifacts',input_artifacts=['t0'],complete_on_success=True,
                         sql=f'SELECT pitcher,n FROM t0 WHERE pitcher={pid}')
            if name=='judge':return s(findings={'o0':['t1'] if ai else ['t0']})
            assert name=='composer'
            if ai:assert data['analysis_tables'][0]['rows']==[[102,2]]
            return s(answer='Use Jo Gray, with two observations [1].')
        text=await agent.ask(q,root=desk,run=run,previous=store.get('one'),call=role)
        assert 'Jo Gray' in text
        store.commit('one',q,run)
        return run
    a=asyncio.run(turn('Light',initial))
    b=asyncio.run(turn('Expert',follow))
    assert b.tables['t0']['version']['retained_from']==a.id+':t0'
    assert b.tables['t1']['inputs']==['t0']
    assert any(e['event']=='verified_wire' and e['role']=='analytics' and
               e['choices']==[1] and e['history']==['t0'] for e in b.events)
    # Replaying an excerpt after the identity grant was removed must fail pre-wire.
    packet=continuity.project(b,'analytics',{})
    processing.authorize(b,packet)
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','0')
    fresh=product.Limits().run()
    semantic.candidates('Follow up?',store.get('one'),fresh)
    assert not continuity.eligible_decisions(fresh)
    with pytest.raises(Stop):processing.authorize(fresh,packet)


def test_archive_limits_and_topic_change_do_not_revive_earlier_choices(desk):
    store=ConversationStore()
    for _ in range(14):retain(store,desk,decision='Choose a trial.')
    run=product.Limits().run()
    run.event('conversation_focus',reuse=False,changed=True,action='plan')
    store.commit('thread','Change the subject.',run)
    later=product.Limits().run()
    semantic.candidates('Again?',store.get('thread'),later)
    assert len(later.context.history)==12 and not continuity.eligible_decisions(later)
    store.forget('thread')
    assert not store.archives and not store.get('thread')


def test_equal_counts_different_populations_are_independent_progress(desk):
    w=workbench(desk)
    commands=['SELECT COUNT(release_speed) AS n FROM pitches',
              "SELECT COUNT(*) AS n FROM pitches WHERE game_type='R'"]
    # Five rows are in both samples. A missing speed and an extra competition
    # make their sizes equal, without making them the same observation set.
    async def role(name,prompt,data,schema,run):
        if not commands:return schema(tool='finish')
        return schema(tool='execute_sql',years=[2021],sql=commands.pop(0))
    assert asyncio.run(lab.analyze(w.question,w,role)) is None
    first,second=w.run.tables.values()
    assert first['rows']==second['rows']==[[6]] and first['digest']==second['digest']
    assert first['code']!=second['code']
    assert [e['stalled'] for e in w.run.events if e['event']=='analytics_tool']==[0,0]


def test_ready_assignment_hands_two_historical_inputs_directly_to_analytics(desk):
    from ballagent import telemetry
    store=ConversationStore()
    retain(store,desk,question='All')
    for condition in ("pitch_type='CU'","pitch_type IS NULL","pitch_type='FF'","game_type='R'"):
        retain(store,desk,'WHERE '+condition,question=condition)
    run=product.Limits().run()
    q='How many observations did the last restriction remove?'
    calls=[]
    async def roles(role,prompt,d,s,r):
        calls.append(role)
        if role=='semantic_interpreter':return s(intent=q,outcome='Difference',depth='Small')
        if role=='orchestrator':
            if d['phase']=='initialize':return s()
            return s(action='finalize',reason='sufficient_evidence')
        if role=='planner':
            assert set(d['history_index'])=={f'h{i}' for i in range(5)}
            return s(analysis=True,use_history=['h4','h0'])
        if role=='analytics':
            assert [v['rows'] for v in d['artifacts']]==[[[7]],[[6]]]
            assert 'game_type' in next(m['code'] for m in d['input_methods'] if m['ref']=='t1')
            return s(tool='execute_sql',source='artifacts',input_artifacts=['t0','t1'],
                     sql='SELECT t0.n - t1.n AS removed FROM t0 CROSS JOIN t1',complete_on_success=True)
        if role=='judge':
            assert d['prior_methods_by_ref']['t0']['scope']=='All'
            assert d['prior_methods_by_ref']['t1']['method_ref']=='t1'
            return s(findings={'o0':['t0','t1','t2']})
        assert role=='composer' and next(v['rows'] for v in d['analysis_tables'] if v['ref']=='t2')==[[1]]
        return s(answer='One observation was removed [3].')
    text=asyncio.run(agent.ask(q,root=desk,run=run,previous=store.get('thread'),call=roles))
    store.commit('thread',q,run)
    assert 'One observation' in text
    assert calls.count('planner')==calls.count('analytics')==1
    trace=telemetry.artifact_usage(run.events)
    assert trace['inputs']=={'t2':['t0','t1']} and trace['citations']==['t2']
    assert [e['mapping'] for e in trace['retrieved']]==[['h4','t0'],['h0','t1']]


def test_selected_native_id_can_be_measured_without_authorizing_other_candidates(desk,monkeypatch):
    from ballagent.sql_tools import ToolError
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','1')
    monkeypatch.setattr(lab,'local_names',lambda w:{101:'Case A',102:'Case B'})
    store=ConversationStore()
    w=workbench(desk)
    sql(w,'SELECT pitcher, COUNT(*) AS n FROM pitches GROUP BY pitcher ORDER BY pitcher')
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0']}),w.run)
    w.run.delivered_summary='Choose Case B.'
    w.run.editorial_quote=('selection',w.run.delivered_summary)
    w.run.event('composition',inline_citations=[1])
    store.commit('thread',w.question,w.run)
    next_work=workbench(desk)
    r=next_work.run
    semantic.candidates('Check that pitcher.',store.get('thread'),r)
    assert not continuity.selected_ids(r)
    continuity.retrieve(r,'h0','analytics')
    assert continuity.selected_ids(r)=={102:'t0'}
    count='SELECT COUNT(*) AS n FROM pitches WHERE pitcher='
    with pytest.raises(ToolError,match='unbound'):sql(next_work,count+'101')
    assert sql(next_work,count+'102')['rows']==[[2]]
    assert r.tables['t1']['version']['register_identity']
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','0')
    with pytest.raises(ToolError,match='unbound'):sql(next_work,count+'102')


def test_browser_and_automatic_views_resolve_one_native_packet(desk):
    store=ConversationStore()
    r=retain(store,desk)
    packet=store.archives['thread'][0]
    assert 'native_tables' not in store.memory['thread']
    assert store.pages['thread'][r.id]==frozenset({'t0'})
    assert store.artifact('thread',r.id,'t0') is packet['native_tables']['t0']
    assert store.get('thread')['native_tables']['t0'] is packet['native_tables']['t0']
    # An address alone cannot outlive the authoritative record.
    store.archives['thread'].clear()
    assert not store.artifact('thread',r.id,'t0')
    assert 'native_tables' not in store.get('thread')
