"""An editorial nameplate requires an identity, not a measured result."""
import asyncio
import json

from ballagent import agent, identity, presentation, product, visual_delivery
from ballagent.answer import Assessed
from ballagent.runtime import Passage, Run
from test_research_desk import desk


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
