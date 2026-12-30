"""Check executable knowledge, role-local reads and actual DeepSeek envelopes offline."""
import asyncio
import json
from pathlib import Path
import re

from ballagent import agent, domain, interactive, knowledge_operations as ops, knowledge_runtime as kb
from ballagent import lab, model, presentation, product, research, role_settings
from ballagent.execution import Execution
from ballagent.product_composer import Article
from ballagent.prompts import Prompts
from test_interactive import configure
from test_native_deepseek import reply, wire
from test_research_desk import desk


def test_every_live_kind_and_renderer_is_accounted_for():
    index = ops.page('k2')['guidance']
    schema = presentation.SPEC.json_schema()
    controls = schema['discriminator']['mapping']
    selectors = {g['kind']:g for key in index['live_selectors'] if (g:=ops.page(key)['guidance'])}
    assert selectors.keys()==controls.keys()
    for kind, doc in selectors.items():
        contract = schema['$defs'][controls[kind].split('/')[-1]]
        assert doc['required'].keys()==set(contract['required'])
        assert doc['required']['kind']==kind and doc['binding'] and doc['purpose']
        available = set().union(*(doc.get(k,{}) for k in ('required','optional','require_one','table_requires')))
        excluded = {'players':{'count'}, 'trend':{'display','count'},
                    'mix':{'display','custom_labels','rank','rows','metrics'}}
        assert available==contract['properties'].keys()-excluded.get(kind,set())
        if 'require_one' in doc:
            assert doc['require_one'].keys()=={'ref','refs'}
        if 'from_workspace' in doc:
            assert doc['types']['ArtifactSelection']['required'].keys()=={'artifact','revision'}
    assert 'count' in selectors['mix']['table_requires']
    assert 'metrics' in selectors['chart']['required']
    assert 'positions' in selectors['lineup']['optional']
    assert 'marks' in selectors['board']['required']
    # The renderer exports the three extension maps at the end of each module.
    root = Path(presentation.__file__).parent/'ui'
    exported = set()
    for name in ('pitch','scorecards','field'):
        exports = (root/(name+'.js')).read_text().rsplit('return {',1)[1].split('}',1)[0]
        exported.update(re.findall(r'(?:^|,)([a-z]+)(?=[:,]|$)',exports))
    separate = ops.page('k14')['guidance']['not_selectable']
    assert exported==separate.keys()|{'movement'}
    assert separate.keys().isdisjoint(controls)


def test_artifact_contracts_and_versioned_rollback(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    run=product.Limits().run()
    version, pages = ops.edition()
    assert all(len(v.encode())<4096 for k,v in pages)
    for role in role_settings.DEFAULTS:
        assert kb.operational_context(run,role,{})['operational_knowledge_not_evidence']['edition']==version
        assert kb.inspect_task(run,'k0',role)==ops.page('k0')
    controls=ops.page('k0')['guidance']
    for cls in (domain.Contribution,domain.ResearchReview):
        guide=controls[cls.__name__]
        assert guide['required'].keys()=={k for k,v in cls.model_fields.items() if v.is_required()}
        assert guide['optional'].keys()==cls.model_fields.keys()-guide['required'].keys()
    assert set(controls['Contribution']['optional']['op'].split('|'))==set(domain.Contribution.model_json_schema()['properties']['op']['enum'])
    assert 'path' in controls['ResearchReview']['optional']
    assert kb.inspect_task(run,'k99','analytics') is None
    assert kb.inspect_task(run,'k1','judge',offset=1) is None
    assert kb.inspect_task(run,'k1','composer',visual=True) is None
    controls.clear()
    assert ops.page('k0')['guidance']
    for switch in ('BASEBALL_KNOWLEDGE_ENABLED','BASEBALL_OPERATIONAL_KNOWLEDGE'):
        monkeypatch.setenv(switch,'0')
        assert kb.operational_context(run,'composer',{})=={}
        assert not kb.inspect_task(run,'k2','composer')
        monkeypatch.setenv(switch,'1')
        assert kb.inspect_task(run,'k2','composer')['edition']==version
    run.context.required_collection='player'
    assert not kb.inspect_task(run,'k0','judge')
    assert not run.tables and not run.passages


def test_web_and_analyst_read_the_same_reference_without_acquisition(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    run=product.Limits().run()
    before=run.tools_left,run.web_left
    question='Consider different definitions of playing time.'
    work=Execution(run,desk,question,{},False)
    actual=lab.tool(lab.Action(tool='retrieve_context',query='k1'),work,{})
    assert actual==[ops.page('k1')]
    reads=[]
    async def decide(role,prompt,data,schema,run):
        assert role=='web_research'
        if not reads:
            reads.append(True)
            return schema(action='retrieve_context',query='k1')
        reads.append(data['requested_artifacts']['k1'])
        return schema(action='finish')
    asyncio.run(research.investigate(question,run,decide))
    assert reads==[True,ops.page('k1')]
    assert not run.passages and not run.documents
    assert (run.tools_left,run.web_left)==before


def test_web_guide_and_planner_read_the_same_later_finding_page(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    run=product.Limits().run()
    work=Execution(run,desk,'Compare alternative explanations.',{},False)
    content=['a'*3100,'b'*3100,'last']
    run.workspace.submit(run,'analytics',[domain.Contribution(content=content)])
    offset=run.workspace.page(run,'planner','f0')['next_offset']
    request=domain.PlanningContext(artifacts={'f0':offset,'k0':0})
    expected=kb.planner_context(request,work,{})['artifacts_untrusted']
    assert expected['f0']['path_values'][0]==dict(path=[offset],value=content[offset])
    assert expected['k0']==ops.page('k0')
    received=[]
    async def decide(role,prompt,data,schema,run):
        if 'requested_artifacts' not in data:
            return schema(action='retrieve_context',query='k0',compare=['f0'],compare_offset=offset)
        received.append(data['requested_artifacts'])
        return schema(action='finish')
    asyncio.run(research.investigate(work.question,run,decide))
    assert received==[expected]


def test_requested_selector_guidance_is_bounded_and_drops_before_work(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    monkeypatch.setenv('BASEBALL_PRODUCT_CONTEXT_COMPOSER','8192')
    run=product.Limits().run()
    run.task.visuals=[dict(kind='density',count=1),dict(kind='bars',count=1)]
    prompts=Prompts(run,None,{})
    data={'presentation_options_not_evidence':{'compatible_selectors':[{'kind':'team'}]}}
    packet=prompts.project('composer',data,Article)
    pages=packet['operational_knowledge_not_evidence']['pages']
    assert [p['ref'] for p in pages]==['k2','k7','k4']
    assert [p['guidance']['kind'] for p in pages[1:]]==['locations','chart']
    assert run.events[-1]['operational_pages']==['k2','k7','k4']
    request='x'*7900
    packet=prompts.project('composer',{'question':request},Article)
    assert packet['question']==request and not run.events[-1]['operational_pages']


def test_actual_role_wires_receive_requested_operational_pages(desk,monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    q='Compare the number of regular season pitches by type in the 2021 sample.'
    run=product.Limits().run()
    interactive.prepare(run,'Standard','Medium')
    packets={role:[] for role in role_settings.DEFAULTS}
    outcomes={
        'semantic_interpreter':[dict(intent=q,outcome='By type',depth='Counts',
            requirements=[dict(quote=q,evidence='measurement')])],
        'orchestrator':[dict(action='plan'),dict(action='inspect',refs=['k1'],reason='evidence_ready'),
                        dict(action='finalize',reason='sufficient_evidence')],
        'planner':[dict(retrieve=dict(method='k1')),dict(analysis=q,updates=[
            dict(topic='observations',content={'ref':'shortlist','rows':[{'class':'tentative'}],'checked':False})])],
        'analytics':[dict(tool='retrieve_context',query='k0',updates=[
                         dict(op='set',target='f0',base=1,path=['checked'],content=True)]),
                     dict(tool='execute_sql',source='parquet',years=[2021],complete_on_success=True,
                          sql="SELECT pitch_type, COUNT(*) AS n FROM pitches WHERE game_type='R' GROUP BY pitch_type")],
        'judge':[dict(inspect={'k0':0}),dict(findings={'o0':['t0']})],
        'composer':['INSPECT k4:0','Three FF, two CU and one unclassified pitch [1].'],
    }

    def intercept(req):
        assert str(req.url)==model.URL
        role=next(e['role'] for e in reversed(run.events) if e['event']=='verified_wire')
        body=json.loads(req.content)
        assert body['thinking']=={'type':'enabled'} and body['reasoning_effort']=='high'
        packets[role].append(json.loads(body['messages'][-1]['content']))
        response=outcomes[role].pop(0)
        content=response if isinstance(response,str) else json.dumps(response)
        return reply(dict(model=body['model'],choices=[dict(finish_reason='stop',message=dict(content=content))],
            usage=dict(prompt_tokens=160,completion_tokens=80,total_tokens=240,prompt_cache_hit_tokens=0)))

    wire(monkeypatch,intercept)

    async def turn():
        role_settings.activate(run.product_meter.selection)
        return await agent.ask(q,run=run,root=desk)

    answer=asyncio.run(turn())
    assert 'Three FF' in answer and not any(outcomes.values())
    for items in packets.values():
        if items:
            assert items[0]['operational_knowledge_not_evidence']['edition']==ops.edition()[0]
    assert packets['analytics'][0]['research_contributions'][0]['content']['checked'] is False
    for caller in ('judge','composer'):
        row=packets[caller][0]['research_contributions'][0]
        assert row['content']['checked'] is True and row['revision']==2
        assert row['assessment']=='unreviewed' and 'citation_insert' not in row
    assert packets['planner'][1]['requested_context']['methods_not_evidence']==[ops.page('k1')]
    assert packets['orchestrator'][2]['requested_artifacts']=={'k1':ops.page('k1')}
    assert packets['analytics'][1]['recent_tools'][0]['result']==[ops.page('k0')]
    assert packets['judge'][1]['requested_pages']==[ops.page('k0')]
    assert ops.page('k2') in packets['composer'][0]['operational_knowledge_not_evidence']['pages']
    assert packets['composer'][1]['requested_pages']==[ops.page('k4')]
    assert not run.passages and run.assessment.refs==['t0']
