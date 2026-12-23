"""Release, retrieval and role checks. No installed DB, network, keys or archive needed."""
import asyncio
from contextlib import closing
from datetime import date
import shutil
import sqlite3
from threading import Event

import pytest

from ballagent import agent, answer, knowledge_build as build, knowledge_runtime as bridge
from ballagent import knowledge_wiki as wiki, product, research, retrosheet
from ballagent.domain import KnowledgeQuery, Verdict
from ballagent.knowledge import Knowledge, connect
from ballagent.prompts import Prompts
from ballagent.runtime import Run
from ballagent.stores import ConversationStore, MemoryService
from test_research_desk import desk


@pytest.fixture(scope='module')
def published(tmp_path_factory):
    path = tmp_path_factory.mktemp('wiki')/'edition.sqlite3'
    build.build(path)
    return Knowledge(path)


@pytest.fixture
def edition(published, tmp_path, monkeypatch):
    path = tmp_path/'working.sqlite3'
    shutil.copyfile(published.path,path)
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(path))
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    return Knowledge(path)


def test_season_integrity_and_coverage(published):
    k = published
    assert build.audit(k.path)['valid']
    for y in range(1995,2027):
        series = k.inspect(f'series:world:{y}')
        assert series['years']==[y] and series['attributes']['mvp'] and series['url'].startswith('https://www.mlb.com/')
        if y >= 2010:
            for lg in ('AL','NL'):
                for category in wiki.AWARDS:
                    r = k.inspect(f'award:{category}:{lg}:{y}')
                    assert r['years']==[y] and r['attributes']['league']==lg and r['attributes']['club']
                    assert all(name==k.inspect(f'identity:mlbam:{pid}')['title'] for pid,name in r['people'])
    cov = k.coverage()
    assert cov['seasons_present']['standings']==[2017,2023,2024,2025,2026]
    assert cov['seasons_present']['transaction']==[2012,2019,2020,2021,2023,2024]
    assert cov['seasons_present']['game:retro']==sorted(retrosheet.EDITIONS)
    assert cov['collections']['membership'] > 6000 and cov['collections']['metric'] >= 40
    assert cov['reviewed']['2026']==wiki.REVIEW and date.fromisoformat(cov['as_of'])==date.today()
    public=k.coverage(allow_sources=('editorial','contract'))
    assert public['seasons_present']['standings']==[2024,2025] and not public['seasons_present']['affiliation']
    assert public['seasons_present']['stint'] and set(public['sources'])=={'contract','editorial'}
    assert not k.coverage(allow_sources=())['sources']


def test_game_vs_series_and_player_namespaces(published):
    k=published
    game=k.search('Who won Game 7 of the 2017 World Series?',1)[0]
    assert game['attributes']['score']==[5,1] and game['attributes']['winner']=='HOU'
    assert game['attributes']['credit']==retrosheet.CREDIT
    assert game['attributes']['projection_sha256']==retrosheet.EDITIONS[2017]
    assert not k.search('Game 7 World Series final score',as_of='2017-11-02')
    assert k.search('2023 World Series',1,club='TEX')[0]['attributes']['mvp']=='Corey Seager'
    assert k.search('2016 World Series',1,club='CLE')[0]['attributes']['opponent']=='Cleveland Indians'
    assert not k.search('2025 World Series winner',club='TEX')
    assert k.search('1994 World Series winner',1)[0]['attributes']['played'] is False
    row=k.search('Shohei Ohtani pitching appearances',1,year=2023,club='LAA',source='retrosheet')[0]
    a=row['attributes']
    assert (a['retro_id'],a['games'],a['starts'],a['outs'],a['strikeouts'])==('ohtas001',135,23,396,167)
    assert not row['people'] and not k.search('Shohei Ohtani',source='retrosheet',entity=660271)
    assert k.search('2023 most strikeouts',1)[0]['attributes']['value']==281
    assert k.resolve('イチロー',2012)[0]['people']==[[400085,'Ichiro Suzuki']]
    assert not k.resolve('イチロー',2020)
    assert k.resolve('Paul Skenes',2025)[0]['people']==[[694973,'Paul Skenes']]
    assert k.resolve('大谷翔平')[0]['people']==[[660271,'Shohei Ohtani']]
    assert k.search('오타니 쇼헤이',collection='player',mode='structured')[0]['people']==[[660271,'Shohei Ohtani']]
    assert {r['attributes']['club'] for r in k.search('Ichiro Suzuki',year=2012,collection='membership')}=={'Seattle Mariners','New York Yankees'}
    assert k.search('Juan Soto',year=2024,entity=665742,collection='membership')[0]['attributes']['club']=='New York Yankees'
    assert k.search('Juan Soto contract value',as_of='2024-12-11')[0]['attributes']['salary']['nominal_usd']==765000000


@pytest.mark.parametrize('q,expected',[
    ('2025年國聯賽揚獎得主是誰？','award:cy-young:NL:2025'),
    ('2017 José Altuve awards','award:mvp:AL:2017'),
    ('2023 ALCS Game 7 final score','game:retro:HOU202310230'),
    ('2025 AL Central standings','standings:2025:AL-Central'),
    ('What does ホームラン mean?','term:home-run'),
    ('WRC+','metric:wrc_plus'),('K-BB%','metric:k_minus_bb'),('O-Swing%','metric:chase'),
    ('What is a DFA?', 'transaction:dfa'),('How does the 2020 postseason format work?', 'rule:playoffs:2020'),
    ('pitch clock 2023','rule:timer-2023'),('pitch clock 2024','rule:timer:2024'),
    ('plate_z 2025','method:plate:pre-abs'),('plate_z 2026','method:plate:abs'),
    ('2026 ABS challenge system','rule:abs:2026')])
def test_discriminative_hits(published,q,expected):
    row=published.search(q,1)[0]
    assert row['id']==expected and published.inspect(row['ref'])['text']==row['text']


def test_comparison_scope_and_semantics(published):
    k=published
    assert {r['id'] for r in k.search('2023 NL and AL Cy Young winners')}=={'award:cy-young:AL:2023','award:cy-young:NL:2023'}
    assert {r['id'] for r in k.search('World Series winners 2013–2016')}=={f'series:world:{y}' for y in range(2013,2017)}
    assert not k.search('Cy Young winner 2025',year=2026)
    assert not k.search('2027 pitch timer',collection='history')
    assert not k.search('Use MLB.com only. World Series 2023')
    assert k.search('Whiff%',mode='structured')[0]['attributes']['denominator'].startswith('swings')
    assert k.search('2024 NL Rookie of the Year',mode='lexical')[0]['attributes']['winner']=='Paul Skenes'
    hits=k.search('pitches outside the strike zone',mode='dense',collection='metric')
    assert hits and all(list(r['ranks'])==['dense'] for r in hits)
    assert {r['id'] for r in k.search('K/9 and K%',2)}=={'metric:k_per_nine','metric:k_rate'}


def test_correction_withdrawal_and_restore(edition,monkeypatch):
    k=edition
    prior=k.status();old=k.inspect('award:mvp:NL:2025');other=k.inspect('series:world:2024')
    before=bridge.snapshot(old).native()
    assert build.season(k.path,2025)['unchanged'] and len(k.snapshots())==1
    original=wiki.load
    def correction(name):
        obj=original(name)
        if name=='seasons.json':
            obj['2025']['mvp'][1][2]='test correction'
            del obj['2025']['manager']
        return obj
    monkeypatch.setattr(wiki,'load',correction)
    with closing(connect(k.path)) as reader:
        new=build.season(k.path,2025)
        assert reader.execute('select fingerprint from build').fetchone()[0]==prior['fingerprint']
    assert new['last_update']=={'packs':['2025','reference'],'indexed':1,'removed':2}
    assert new['model_sha256']==prior['model_sha256'] and k.inspect(other['id'])==other
    assert not k.inspect('award:manager:NL:2025') and k.inspect(old['ref'])==old
    assert bridge.intact(before) and not bridge.intact(before,active=True)
    corrected=k.inspect(old['id']);assert corrected['ref']!=old['ref'] and corrected['ref'] in k.snapshots(2)['refs']
    assert build.restore(k.path,1)['fingerprint']==prior['fingerprint']
    assert len(k.snapshots())==3 and k.inspect(old['id'])==old and k.inspect(corrected['ref'])==corrected
    assert k.inspect('award:manager:NL:2025') and bridge.intact(before,active=True)
    assert build.audit(k.path)['valid']


def test_invalid_update_lock_and_crash_leave_previous_generation(edition,monkeypatch):
    k=edition
    prior=k.status()['fingerprint']
    with pytest.raises(ValueError,match='no reviewed'):build.season(k.path,2032)
    with build.writer(k.path), pytest.raises(BlockingIOError):build.season(k.path,2023)
    with pytest.raises(ValueError,match='duplicate'):wiki.unique([('a',1),('a',2)])
    with pytest.raises(ValueError,match='unreviewed Wiki reference'):
        build.validate(k.inspect('series:world:2008') | {'url':'https://example.com/unknown'})
    with pytest.raises(ValueError,match='award league'):
        list(wiki.honors(2024,{'mvp':[['LAD','Alice','OF'],None]},{}))
    with pytest.raises(ValueError,match='invalid effective'):
        list(wiki.sections([dict(years=[2021,2023],attributes={'effective':[2021,2023]})],{}))
    with monkeypatch.context() as m:
        def conflicting(*args,**kwargs):
            row=k.inspect('series:world:2008');row.pop('ref')
            yield '2008',[row,row|{'text':'conflicting text'}]
        m.setattr(wiki,'packs',conflicting)
        with pytest.raises(ValueError,match='conflicting Wiki'):build.season(k.path,2008)
    with monkeypatch.context() as m:
        def fail(*args):raise KeyboardInterrupt
        m.setattr(build,'_install',fail)
        with pytest.raises(KeyboardInterrupt):build.build(k.path,force=True)
    assert k.status()['fingerprint']==prior and len(k.snapshots())==1
    leftover=k.path.with_name('.'+k.path.name+'.stage-abc12345')
    leftover.write_bytes(b'partial');assert build.season(k.path,'reference')['unchanged']
    assert not leftover.exists() and build.audit(k.path)['valid']


def test_bad_snapshot_and_corrupt_index_fail_closed(edition):
    k=edition
    with closing(sqlite3.connect(k.path)) as c:
        c.execute("update snapshots set refs='[]'");c.commit()
    with pytest.raises(ValueError,match='invalid snapshot'):build.restore(k.path,1)
    assert k.inspect('series:world:2025')
    with pytest.raises(ValueError,match='invalid snapshot'):build.audit(k.path)


def test_temporal_and_original_admission(edition):
    p=bridge.snapshot(edition.inspect('series:world:2024'))
    for q,kind,temporal in [('Who leads today?', 'finding','current_state'),('Read the independent report.', 'original','historical'),
                            ('Who won in 2025?', 'finding','historical')]:
        r=product.Limits().run();r.task.question=q;r.task.add(q,'test',kind,temporal=temporal);r.retain([p])
        assert not answer.assess(q,[],Verdict(findings={'o0':['p0']}),r,r.passages).refs
    r=Run();q='World Series winners 2024 and 2025';r.task.question=q;r.task.add(q,'test',temporal='historical')
    r.retain([p]);answer.assess(q,[],Verdict(findings={'o0':['p0']}),r,r.passages)
    assert r.task.gaps
    r.retain([bridge.snapshot(edition.inspect('series:world:2025'))])
    answer.assess(q,[],Verdict(findings={'o0':['p0','p1']}),r,r.passages)
    assert not r.task.gaps


@pytest.mark.parametrize('finish',[False,True])
def test_product_direct_assignment_retains_assessed_evidence(desk,edition,finish):
    r=product.Limits().run();q='Who won the 2008 World Series?';calls=[]
    if finish:
        r.finish_signal=Event()
        r.emit=lambda e: r.finish_signal.set() if e['event']=='knowledge_retrieval' else None
    async def roles(role,prompt,data,schema,run):
        calls.append(role)
        if role=='semantic_interpreter':return schema(intent=q,outcome='Series winner',depth='Brief fact',requirements=[{'quote':q,'temporal':'historical'}])
        if role=='orchestrator':return schema(direct_knowledge={'query':q})
        if role=='judge':
            assert data['passages'][0]['knowledge']['ref'].startswith('series:world:2008@')
            return schema(findings={'o0':['p0']})
        assert role=='composer' and 'Phillies' in str(data['evidence_lines'])
        return schema(answer='The Philadelphia Phillies won. [1]')
    out=asyncio.run(agent.ask(q,root=desk,run=r,call=roles))
    assert calls==['semantic_interpreter','orchestrator','judge','composer'] and 'series:world:2008@' in out
    assert not any(e['event'] in ('web_send','plan') for e in r.events)
    assert MemoryService.retrieve(r.memory)['citations'][0]['knowledge']['ref']==edition.inspect('series:world:2008')['ref']
    if finish:assert r.task.terminal=='finish_now'
    store=ConversationStore();store.commit('home',q,r)
    assert store.get('home')['citations'] and not store.get('away')


def test_direct_miss_leaves_planner_free_to_reformulate(desk,edition):
    r=product.Limits().run();q='Who won the 2024 NL MVP?';calls=[]
    async def roles(role,prompt,data,schema,run):
        calls.append(role)
        if role=='semantic_interpreter':return schema(intent=q,outcome='Award winner',depth='Brief fact',requirements=[{'quote':q,'temporal':'historical'}])
        if role=='orchestrator':
            if data['phase']=='initialize':return schema(direct_knowledge={'query':q,'year':2023})
            assert data['objective_status']=='supported'
            return schema(action='finalize',reason='sufficient_evidence')
        if role=='planner':return schema(knowledge={'query':q,'year':2024})
        if role=='judge':return schema(findings={'o0':['p0']})
        assert role=='composer' and 'Shohei Ohtani' in str(data['evidence_lines'])
        return schema(answer='Shohei Ohtani. [1]')
    asyncio.run(agent.ask(q,root=desk,run=r,call=roles))
    assert calls==['semantic_interpreter','orchestrator','planner','judge','orchestrator','composer']
    assert [e['caller'] for e in r.events if e['event']=='knowledge_retrieval']==['orchestrator','planner']


def test_guidance_never_registers_answers_or_bypasses_source_gates(desk,edition,monkeypatch):
    r=product.Limits().run();r.task.question='How does MLBAM 660271 whiff rate relate to plate_z in 2026?'
    for role in ('analytics','judge','composer'):
        data=Prompts(r,None,{}).build(role,{'analysis_tables':[{'ref':'t0'}]},Verdict)
        assert any(row['ref'].startswith('metric:whiff_rate@') for row in data['knowledge_guidance_not_evidence'])
        if role=='judge':assert 'method:plate:abs@' in str(data['knowledge_guidance_not_evidence'])
    strategy=bridge.hints('small ball',r,'composer',collection='domain')
    assert strategy and all(row['ref'].startswith('strategy:') for row in strategy)
    glossary=bridge.hints('挥空',r,'composer',collection='domain')
    assert any(row['ref'].startswith('term:whiff@') for row in glossary)
    assert not bridge.hints('2026 ABS challenge',r,'composer',collection='domain')
    assert not r.passages and not r.memory and not r.assessment
    p=bridge.snapshot(edition.inspect('leader:2023:strikeouts'))
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','1');monkeypatch.setenv('BASEBALL_RETROSHEET','1')
    assert bridge.source_allowed(r,p)
    monkeypatch.setenv('BASEBALL_RETROSHEET','0')
    assert not bridge.source_allowed(r,p) and set(bridge.sources(r))=={'editorial','contract'}
    assert not bridge.source_allowed(r,bridge.snapshot(edition.inspect('source:pg')))
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','0')
    assert not bridge.hints('whiff rate',r,'judge',collection='metric')


def test_web_research_can_choose_local_without_a_web_send(desk,edition,monkeypatch):
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','0')
    q='Who won the 2025 AL Cy Young Award?';r=product.Limits().run();r.task.question=q;r.task.add(q,'test',temporal='historical')
    async def roles(role,prompt,data,schema,run):
        assert role=='web_research'
        if not run.passages:return schema(action='knowledge',knowledge=KnowledgeQuery(query=q))
        assert 'Tarik Skubal' in str(data['retained_passages'])
        return schema(action='finish')
    assert not asyncio.run(research.investigate(q,r,roles))
    assert len(r.passages)==1 and not r.memory and not r.assessment
    assert not any(e['event']=='web_send' for e in r.events)
    assert next(e for e in r.events if e['event']=='knowledge_retrieval')['caller']=='web_research'
