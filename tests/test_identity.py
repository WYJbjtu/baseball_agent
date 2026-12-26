"""An editorial nameplate requires an identity, not a measured result."""
import asyncio
import json

from ballagent import agent, identity, presentation, product, visual_delivery
from ballagent.answer import Assessed
from ballagent.runtime import Passage, Run
from test_research_desk import desk


def test_artifact_order_only_preserves_checked_native_identities():
    from types import SimpleNamespace
    from ballagent import lab, sql_tools
    parent=dict(source='parquet',columns=['player_id','hits'],years=[2022],inputs=[],
                rows=[[900001,3],[900002,9],[900001,3]],digest='a'*64,
                version=dict(identity_columns={'player_id':'batter'},dimensions=[],register_identity=True),
                labels={'900001':'First Player','900002':'Second Player'})
    result=dict(columns=parent['columns'],rows=[parent['rows'][1],parent['rows'][0],parent['rows'][2]])
    query='SELECT player_id,hits FROM t0 ORDER BY hits DESC,player_id'
    def bind(sql=query,source=parent,rows=result):
        tree=sql_tools.compile_query(sql,'artifacts',{'t0'})[2]
        return identity.joined_keys(tree,{'t0':source},rows)
    version=bind()
    assert version['identity_columns']=={'player_id':'player_id'}
    assert not {'statistical','role_columns','projection_of'} & version.keys()
    child=dict(result,version=version,source='artifacts',inputs=['t0'],years=[2022],digest='b'*64)
    run=Run()
    run.tables['t0']=parent
    assert not identity.retained_join(child,run.tables)
    version['register_identity']=True
    ref=lab.register(child,SimpleNamespace(run=run),{})
    assert run.tables[ref]['labels']==parent['labels']
    for change in (dict(local_only=True),dict(digest='c'*64),dict(source='python'),dict(inputs=['t1'])):
        assert not identity.retained_join(child,{'t0':parent|change})
    for change in (dict(local_only=True),dict(source='python'),dict(inputs=['t1']),dict(digest=None),
                   dict(version={'dimensions':[]}),dict(version=parent['version']|{'statistical':{'metrics':{}}})):
        assert not bind(source=parent|change)
    for replacement in ('player_id+0 AS player_id,hits','hits AS player_id,player_id AS hits',
                        'player_id,hits+0 AS hits','DISTINCT player_id,hits','*'):
        assert not bind(query.replace('player_id,hits',replacement))
    assert not bind(query+' LIMIT 3') and not bind(query.replace(' DESC','+1 DESC'))
    for altered in ([900001,3.0],[900002,9],[900001,7],[900001.0,3]):
        changed=[*result['rows'][:2],altered]
        assert not bind(rows=result|dict(rows=changed))
        assert not identity.retained_join(child|dict(rows=changed),run.tables)


def test_historical_photo_hint_does_not_certify_a_statistical_period_or_affiliation():
    run = Run()
    q = run.task.question = 'Show 2019 Gerrit Cole and 2024 Shohei Ohtani.'
    visual_delivery.record(run,q,[visual_delivery.VisualNeed(kind='players',quote=q,
        members=[dict(subject='Gerrit Cole',year=2019),dict(subject='Shohei Ohtani',year=2024)])])
    run.presentation = presentation.compile_views(run,'{"kind":"identity","refs":["player:543037","player:660271"]}',q)
    item, = run.presentation['items']
    for key,years in [('player:543037',[2019]),('player:660271',[2024])]:
        row=item['records'][key]
        assert row['portraitYears']==years and 'year' not in row and 'team' not in row
        assert presentation.bound_scope(run,item['spec'],key,row)['year'] is None
    assert visual_delivery.report(run)['missing']=={'players':2}


def test_editorial_cards_without_research_or_statistical_delivery(desk):
    run = product.Limits().run()
    q = '请为大谷翔平和道奇各配一张身份卡，不要统计。'
    calls = []
    async def role(name, prompt, data, schema, r):
        calls.append(name)
        if name == 'semantic_interpreter':
            return schema(intent='Identify two subjects', outcome='Two identity cards', depth='Names only',
                          visuals=[dict(kind='identity', quote='身份卡', count=2,
                                        members=[dict(subject='大谷翔平'), dict(subject='道奇')])])
        if name == 'orchestrator':
            return schema(action='explain')
        assert name == 'composer' and data['requested_visuals_minimum'] == {'identity':2}
        options = data['presentation_options_not_evidence']['identity_options']
        assert options == {'player:660271':'Shohei Ohtani','team:LAD':'Los Angeles Dodgers'}
        assert 'webp' not in str(data) and not data['basis_lines']
        return schema(answer='球员与球队。\n:::visuals\n'+json.dumps(dict(kind='identity',refs=list(options),after=1)))
    assert asyncio.run(agent.ask(q, root=desk, run=run, call=role)) == '球员与球队。'
    assert calls == ['semantic_interpreter','orchestrator','composer'] and not run.tables
    item, = run.presentation['items']
    assert item['after'] == 1 and item['records'] == {
        'player:660271':{'player':660271,'name':'Shohei Ohtani'},
        'team:LAD':{'team':'LAD','name':'Los Angeles Dodgers'}}
    report = visual_delivery.report(run)
    assert report['delivered'] == {'identity':2} and not report['missing'] and report['matched_items'] == [0]
    visual_delivery.record(run,q,[visual_delivery.VisualNeed(kind='players',quote='身份卡')])
    assert visual_delivery.report(run)['missing'] == {'players':1}


def test_optional_nameplates_check_scope_and_never_accept_records_or_links():
    run = Run()
    run.task.question = 'Vladimir Guerrero Jr. and the Blue Jays'
    run.context.prior = {'question':'Shohei Ohtani'}
    assert identity.options(run) == {'player:665489':'Vladimir Guerrero Jr.','team:TOR':'Toronto Blue Jays'}
    spec = dict(kind='identity',refs=['player:665489'])
    choices = [spec | extra for extra in [dict(name='Fake'),dict(metrics=[]),dict(src='https://invalid/'),
                    dict(refs=['player:115223']),dict(refs=['player:660271']),{}]]
    run.presentation = presentation.compile_views(run,'\n'.join(map(json.dumps, choices)),run.task.question)
    assert len(run.presentation['items']) == 1
    report = visual_delivery.report(run)
    assert len(report['rejected']) == 5 and not report['requested'] and not report['missing']
    assert 'Fake' not in str(report) and 'invalid/' not in str(report)
    run.context.focus_question = run.context.prior['question']
    assert 'player:660271' in identity.options(run)


def test_wiki_identity_edges_are_assessed_not_retrieval_leads():
    run = Run()
    run.task.question = 'Which player won the award?'
    run.passages = [Passage('Award','wiki',0,'Result',knowledge={'people':[[677594,'Julio Rodríguez']],
                                                                    'scope':{'club':'SEA'}})]
    run.assessment = Assessed([],[],[],[])
    assert not identity.options(run)
    run.assessment.refs = ['p0']
    assert identity.options(run) == {'player:677594':'Julio Rodríguez','team:SEA':'Seattle Mariners'}
    run.task.visuals = [{'kind':'identity','quote':'player','count':1,'members':[{'subject':'Aaron Judge'}]}]
    run.presentation = presentation.compile_views(run,'{"kind":"identity","refs":["player:677594"]}',run.task.question)
    assert visual_delivery.report(run)['missing'] == {'identity':1}
    run.assessment.refs = []
    run.explanation = True
    run.cited_name = 'Julio Rodríguez'
    run.context.focus_question = run.task.question
    run.task.question = 'Now give me just his identity card.'
    assert identity.options(run) == {'player:677594':'Julio Rodríguez'}
    run.context.verify_prior = True
    assert not identity.options(run)
