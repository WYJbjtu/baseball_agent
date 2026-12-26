"""Scoped knowledge retrieval and bounded public-source decisions. No network."""
import asyncio
from test_native_deepseek import tools
from test_research_desk import desk
from ballagent import research, web
from ballagent import answer, knowledge, knowledge_runtime, product
from ballagent.domain import KnowledgeQuery, Verdict
from test_baseball_wiki import edition, published


def test_spelled_season_range_reaches_review(edition):
    q='Which clubs won the World Series from 2004 to 2008?'
    years=set(range(2004,2009))
    assert knowledge.season_literals('2004年到2008年',None)==years
    assert knowledge.season_literals('2004 and 2008',None)=={2004,2008}
    assert knowledge.season_literals('Compare 2004 to 2008',None)=={2004,2008}
    r=product.Limits().run();r.task.question=q;r.task.add(q,'request clause',temporal='historical')
    assert not knowledge_runtime.gather(KnowledgeQuery(query=q),r,q)
    assert len(r.passages)==5
    assert {p.knowledge['years'][0] for p in r.passages if p.knowledge['scope'].get('champion')}==years
    a=answer.assess(q,[],Verdict(findings={'o0':['p0','p1']}),r,r.passages)
    assert a.refs and r.task.status=='partial'


def test_named_original_adapter_limits_discovery_without_granting_rights():
    assert knowledge.publisher_scope('Read an actual National Park Service page about a team.')==('www.nps.gov',)
    assert knowledge.publisher_scope('Read a Wikipedia article or another source about a team.') is None
    assert knowledge.publisher_scope('How could I evaluate a Crossref record?') is None


def test_awards_admit_both_categories_without_equating_a_subset_to_all(edition):
    q='Who won the AL and NL MVP and Cy Young awards in 2022?'
    r=product.Limits().run();r.task.question=q;r.task.add(q,'request clause',temporal='historical')
    assert not knowledge_runtime.gather(KnowledgeQuery(query=q),r,q)
    categories={f'p{i}':p.knowledge['scope']['award'] for i,p in enumerate(r.passages)}
    assert sorted(categories.values())==['Cy Young']*2+['Most Valuable Player']*2
    subset=[k for k,v in categories.items() if v=='Cy Young']
    a=answer.assess(q,[],Verdict(findings={'o0':subset}),r,r.passages)
    assert a.refs==subset and r.task.status=='partial'
    a=answer.assess(q,[],Verdict(findings={'o0':list(categories)}),r,r.passages)
    assert set(a.refs)==categories.keys() and r.task.status=='supported'
    assert not knowledge.award_types('2013 World Series MVP')
    assert not knowledge.award_types('Roy Halladay')
    assert not knowledge.predicate_ok('NL MVP 2022',dict(award='Rookie of the Year',league='NL'))


def test_named_unavailable_publisher_stops_before_discovery(tools):
    q='From MLB.com coverage, when was a change announced?'
    knowledge_runtime.constrain_request(tools,q)
    assert tools.context.publisher_scope==('mlb.com',)
    assert not web.available(tools) and not web.channels(tools)
    assert not knowledge.publisher_scope('How did this evolve from 2023 to 2025?')
    assert knowledge.publisher_scope('Based on reports.example reporting, who was selected?')==('reports.example',)
    async def no_calls(*args,**kwargs):
        raise AssertionError('no usable route')
    reason=asyncio.run(research.investigate(q,tools,no_calls))
    assert 'publisher' in reason and not tools.discoveries and not tools.passages


def test_exclusive_metadata_site_filter_cannot_yield_evidence(tools,monkeypatch):
    spec=research.Navigate(action='search',source='web',query='site:mlb.com schedule')
    assert 'metadata' in research.prepare_index(tools,spec,(),None)[2]
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS','{"www.mlb.com":null}')
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{"www.mlb.com":{"process":true}}')
    # A separately authorized original channel still works, but the page
    # permission of the provider has not changed.
    _,pages,reason=research.prepare_index(tools,spec,(),None)
    assert not reason and not pages


def test_article_selection_uses_only_inspected_ids_after_long_paragraph(tools,monkeypatch):
    url='https://news.example/notes'
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS','{"news.example":null}')
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{"news.example":{"process":true}}')
    async def original(link,run):
        assert link==url
        return 'Game notes',['The game moved to Thursday.','Background. '*620+'The umpire was Jane Green.']
    monkeypatch.setattr(web,'original',original)
    web.user_links(tools,url)
    async def decide(role,prompt,data,schema,run):
        assert not run.passages  # opening an article alone registers nothing
        if schema is research.SelectOriginal:return schema(document=0)
        if not data['window']:return schema(action='open',document=0)
        info=data['original_window']
        assert info['paragraphs_in_original']==2 and info['blocks_available']>22
        if not info['start']:
            assert 'Jane Green' not in str(data)
            return schema(action='inspect',document=0,query='umpire')
        assert data['window'][0]['text']=='The umpire was Jane Green.'
        return schema(action='finish',keep=[0])
    assert not asyncio.run(research.investigate('Who umpired?',tools,decide))
    p,=tools.passages
    assert p.url==url and p.text=='The umpire was Jane Green.' and knowledge_runtime.source_allowed(tools,p)
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{"news.example":{"process":false}}')
    assert not research.window(tools,0,0) and not knowledge_runtime.source_allowed(tools,p)


def test_navigation_pressure_keeps_current_window_and_selection(tools,monkeypatch):
    from ballagent.prompts import Prompts
    monkeypatch.setenv('BASEBALL_PRODUCT_CONTEXT_WEB_RESEARCH','8192')
    docs=[dict(read=i,state='abstract_available',url='https://report.example/'+'a'*142+str(i),
               title='Title '+str(i)+'n'*100,actions=['fetch','inspect']) for i in range(30)]
    packet=dict(documents=docs,document=22,fetch_ids=list(range(30)),
        index_metadata_not_evidence=[{'description':'long lead '*900}],
        window=[{'paragraph':45,'id':0,'text':'Unabridged window.'}],
        retained_passages=[{'ref':'p0','text':'Original passage.'}],
        user_request='Check this article.',user_outcomes=[dict(id='o1',needs=['p'])])
    output=Prompts(tools,None,{}).project('web_research',packet,research.Navigate)
    assert output['projection_limited'] and not tools.finalizing_for_capacity
    assert output['documents'][22]==docs[22]
    assert all(output[k]==packet[k] for k in ('window','retained_passages','fetch_ids','user_request','user_outcomes'))


def test_duplicate_candidate_prefers_unseen_offsets_and_keeps_previous_handle(tools,monkeypatch):
    from ballagent import deepseek_web
    from test_native_deepseek import URL
    r=product.Limits(research_rounds=2).run()
    content='\n'.join(['First date reported.']+['Section text.']*21+['Actual result.'])
    async def post(*args):
        return {'results':[dict(title='Schedule',url=URL,content=content)]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    async def decide(role,prompt,d,s,run):
        if not d['searches']:return s(action='search',query='first schedule')
        if len(d['searches'])==1:
            assert d['provider_excerpt_window']['next_offset']==22
            return s(action='search',query='metropolitan result',keep=[0])
        assert d['provider_excerpt_window']['start']==22
        assert d['retained_passages'][0]['text']=='First date reported.'
        assert d['navigation_capacity']['decisions_including_this']>0
        assert d['navigation_capacity']['acquisition_rounds_left']==0
        return s(action='finish',keep=[0])
    assert not asyncio.run(research.investigate('What happened?',r,decide))
    assert [p.text for p in r.passages]==['First date reported.','Actual result.']


def test_inspector_does_not_call_omitted_or_interrupted_passages_reviewed(tools):
    from ballagent import research_inspector
    for ref in ('p0','p1'):
        tools.event('artifact',ref=ref,representation='test')
    tools.event('prompt_context',judge_passage_refs=['p1'])
    tools.event('assessment',accepted=[],tables=[],cited=[1],disputed=[])
    tools.event('prompt_context',judge_passage_refs=['p0'])  # interrupted
    tools.event('research_stop',reason='stopped')
    omitted,seen=research_inspector.project(tools)['evidence']
    assert not omitted['reviewed'] and seen['reviewed'] and seen['citation']==1


def test_final_navigation_slot_is_for_evidence_not_a_new_purchase(tools,monkeypatch):
    from ballagent import deepseek_web
    from ballagent.runtime import Stop
    from test_native_deepseek import URL
    sends=[]
    async def post(run,op,payload):
        sends.append(op)
        return {'results':[dict(title='Schedule',url=URL,content='\n'.join(['Record.']*130))]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    calls=[]
    async def decide(role,prompt,d,s,run):
        calls.append(s)
        if len(calls)==1:raise Stop('model_schema_mismatch')
        if len(calls)==2:
            assert d['format_errors']
            return s(action='search',query='games')
        assert 'format_errors' not in d
        if len(calls)<6:return s(action='inspect',document=0,offset=d['provider_excerpt_window']['next_offset'])
        assert s is research.SelectPassages and d['additional_open_capacity']==0
        return s(action='finish',keep=[1])
    assert not asyncio.run(research.investigate('When?',tools,decide))
    assert len(calls)==6 and sends==['search']
    assert len(tools.passages)==1 and tools.passages[0].paragraph==67


def test_original_candidate_selection_can_open_or_decline_before_repeating_search(tools,monkeypatch):
    from ballagent import deepseek_web
    url='https://bulletin.example/club-transition'
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS','{"bulletin.example":null}')
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{"bulletin.example":{"process":true}}')
    sent=[]
    async def post(run,op,payload):
        sent.append('search')
        return {'results':[dict(title='2022 club transition',url=url),
                           dict(title='Other business',url='https://bulletin.example/unrelated')]}
    async def original(link,run):
        assert link==url
        sent.append('open')
        return 'Club announcements',['The staff changed in August.']
    monkeypatch.setattr(deepseek_web,'_post',post)
    monkeypatch.setattr(web,'original',original)
    for choice in (None,0):
        sent.clear()
        r=product.Limits(research_rounds=4).run()
        q='Read the original club transition announcement.'
        r.task.question=q;r.task.add(q,'request clause','original')
        menus=[]
        async def decide(role,prompt,d,s,run):
            if not d['searches']:return s(action='search',query='club transition 2022')
            if s is research.SelectOriginal:
                assert not menus and d['eligible_originals']==[0] and not run.passages
                assert d['last_acquisition']['readable_ids']==[]
                assert d['last_acquisition']['unopened_original_leads']==[0,1]
                menus.append('choice')
                return s(document=choice)
            return s(action='finish',keep=[0] if d['window'] else [])
        gap=asyncio.run(research.investigate(q,r,decide))
        assert menus and bool(gap)==(choice is None)
        assert sent==(['search'] if choice is None else ['search','open'])
        assert [p.url for p in r.passages]==([] if choice is None else [url])


def test_provider_window_prioritizes_topic_and_alternate_source(tools,monkeypatch):
    from ballagent import deepseek_web
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','pages')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS','[]')
    rows=[('Archive index','one'),('Silver trophy engraving','two'),('Silver trophy maker','three')]
    async def post(run,op,payload):
        return {'results':[dict(title=title,url=f'https://{host}.example/story',content='Article body.')
                           for title,host in rows]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    q='Silver trophy engraving'
    asyncio.run(web.search_collection(q,tools,'web',need_content=True))
    leads=tools.discoveries[0].leads
    assert not tools.passages and research.next_window(tools,q,leads,None)==(1,0)
    tools.retain(research.window(tools,1,0))
    assert research.next_window(tools,q,leads,'new_source')==(2,0)


def test_dry_literal_search_returns_to_inspected_original_for_selection(tools,monkeypatch):
    from ballagent.runtime import Document
    r=product.Limits().run()
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS','{"bulletin.example":null}')
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{"bulletin.example":{"process":true}}')
    url='https://bulletin.example/club'
    r.documents[url]=Document('Personnel',url,['Club news.','A new manager arrived.'],fetched_from=url)
    async def decide(role,prompt,data,s,run):
        if s is research.SelectPassages:
            assert [b['paragraph'] for b in data['window']]==[0,1]
            return s(keep=[1])
        if not data['window']:return s(action='inspect',document=0)
        return s(action='inspect',query='unmatched literal',document=0)
    assert not asyncio.run(research.investigate('Find the change.',r,decide))
    assert [p.paragraph for p in r.passages]==[1]
    assert len([e for e in r.events if e['event']=='original_selection'])==1
    assert not any(e['event']=='web_send' for e in r.events)


def test_original_markup_is_bounded_and_checked_for_late_restrictions(tools,monkeypatch):
    import pytest
    from ballagent.runtime import Document,Stop
    url='https://bulletin.example/club'
    r=product.Limits().run()
    r.documents[url]=Document('Club',url)
    async def robots(*a):return 'reader'
    async def get(*args,**kw):
        assert args[6]==1_048_576
        return body
    monkeypatch.setattr(web,'check_robots',robots)
    monkeypatch.setattr(web,'get',get)
    prefix=f'<link rel="canonical" href="{url}"><article><h1>Club</h1><p>Short paragraph.</p></article>'.encode()
    body=prefix+b'<script>'+b'x'*300000+b'</script>'
    assert asyncio.run(web.original(url,r))==('Club',['Short paragraph.'])
    body+=b'<meta itemprop="isAccessibleForFree" content="false">'
    with pytest.raises(Stop,match='restricted content'):asyncio.run(web.original(url,r))
    body=prefix+b'<p>'+b'x'*250000+b'</p>'
    with pytest.raises(Stop,match='body too large'):asyncio.run(web.original(url,r))


def test_provider_selection_survives_literal_miss_without_original_access(tools,monkeypatch):
    from ballagent import deepseek_web
    monkeypatch.setenv('BASEBALL_DEEPSEEK_SEARCH_USE','pages')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_CONTENT_HOSTS','[]')
    async def post(run,op,payload):
        return {'results':[dict(title='Personnel',url='https://bulletin.example/news',
                                content='The club chose a new manager on Tuesday.')]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    asyncio.run(web.search_collection('manager',tools,'web',need_content=True))
    async def decide(role,prompt,data,s,run):
        if s is research.SelectPassages:
            assert 'Search' in data['representation'] and data['window']
            return s(keep=[0])
        if not data['window']:return s(action='inspect',document=0)
        return s(action='inspect',query='unmatched literal',document=0)
    assert not asyncio.run(research.investigate('Find the change.',tools,decide))
    assert len(tools.passages)==1
    assert tools.passages[0].fetched_from in web.PROVIDERS
    assert sum(e['event']=='provider_selection' for e in tools.events)==1
