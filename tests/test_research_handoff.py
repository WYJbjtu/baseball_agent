"""Real role serialization and local calculations. All provider replies are synthetic."""
import asyncio
import json

from ballagent import agent, answer, interactive, model, product, role_settings, telemetry
from ballagent.domain import Contribution, ProductVerdict, TableReview
from ballagent.prompts import Prompts
from test_interactive import configure
from test_native_deepseek import wire, reply
from test_research_desk import desk
from test_workbench_lineage import sql, workbench


def test_method_and_finding_reach_the_wire_and_answer(desk,monkeypatch):
    configure(monkeypatch)
    run=product.Limits().run()
    interactive.prepare(run,'Standard','Medium')
    question='How complete is speed coverage for the regular season in this sample?'
    purpose='Check speed availability against all recorded regular-season pitches.'
    statement="SELECT COUNT(*) AS decisions, COUNT(release_speed) AS measured FROM pitches WHERE game_type='R'"
    note='Coverage is measurable even though one speed is missing.'
    bodies=[]
    pending=[]
    def respond(req):
        body=json.loads(req.content)
        role,decision=pending.pop()
        bodies.append((role,body))
        # Article responses use Markdown on the actual wire. Other roles use JSON.
        content=decision['answer'] if role=='composer' else json.dumps(decision)
        return reply(dict(model=body['model'],choices=[dict(finish_reason='stop',
                     message=dict(content=content))],
                     usage=dict(prompt_tokens=40,completion_tokens=8,total_tokens=48,prompt_cache_hit_tokens=0)))
    wire(monkeypatch,respond)
    async def decide(role,prompt,d,schema,r):
        if role=='semantic_interpreter':
            out=dict(intent=question,outcome='Coverage',depth='Account for missing data',
                     requirements=[dict(quote=question,evidence='measurement')])
        elif role=='orchestrator':
            out=dict(action='plan') if d['phase']=='initialize' else dict(action='finalize',reason='sufficient_evidence')
        elif role=='planner':out=dict(analysis=purpose)
        elif role=='analytics':
            if not r.tables:out=dict(tool='execute_sql',years=[2021],sql=statement)
            else:
                out=dict(tool='finish',input_artifacts=['t0'],updates=[
                    dict(text='Keep missing speeds out of the velocity denominator.',
                         details={'alternative':'Report coverage separately.'},evidence=['t0']),
                    dict(text='The missing observation was a slow pitch.',evidence=['t0'])])
        elif role=='judge':
            assert 'recent_tools' not in d and d['analysis_tables'][0]['rows']==[[6,5]]
            assert d['research_objectives_not_evidence']==[dict(refs=['t0'],assignment=purpose)]
            if not d.get('inspection_complete'):out=dict(inspect={'t0':0})
            else:
                page,=d['requested_pages']
                assert page['executed_sql_including_runtime_checks']==r.tables['t0']['executed']
                out=dict(findings={'o0':['t0']},notes=[dict(status='supported',outcome='o0',ref='t0',summary=note)],
                         reviews=[dict(id='f0',revision=1,status='supported',basis='The two samples differ.'),
                                  dict(id='f1',revision=1,status='unsupported',basis='Missing speed is unknown.')])
        else:
            assert role=='composer'
            item,=d['research_contributions']
            assert item['id']=='f0' and item['assessment_basis']=='The two samples differ.'
            assert d['reviewed_observations_not_evidence'][0]['summary']==note
            assert 'slow pitch' not in str(d)
            out=dict(answer='Five of six pitches have speeds. Use those five to estimate velocity. '+item['citation_insert'])
        pending.append((role,out))
        return await model.complete(role,prompt,d,schema,r)
    async def exercise():
        role_settings.activate(run.product_meter.selection)
        return await agent.ask(question,root=desk,run=run,call=decide)
    text=asyncio.run(exercise())
    assert text.split('\n\nEvidence:')[0]=='Five of six pitches have speeds. Use those five to estimate velocity. [1]'
    assert '{{finding' not in text
    judge=[b for role,b in bodies if role=='judge']
    assert len(judge)==2 and statement in judge[0]['messages'][-1]['content'] and purpose in str(judge[0])
    assert 'executed_sql_including_runtime_checks' in str(judge[-1])
    assert 'Report coverage separately.' in str(bodies[-1]) and 'slow pitch' not in str(bodies[-1])
    result=telemetry.artifact_usage(run.events)
    assert note not in str(result) and purpose not in str(result)
    assert result['roles']['judge']['serialized_methods']==['t0']
    assert result['findings']['f0@1']['citation_inserted']
    assert 'composer' in result['findings']['f0@1']['serialized']
    assert result['findings']['f1@1']['assessment']=='unsupported'
    assert 'composer' not in result['findings']['f1@1']['serialized']


def test_new_interpretation_reopens_old_basis_without_reacquisition(desk):
    work=workbench(desk)
    run=work.run
    sql(work,'SELECT COUNT(*) AS n FROM pitches')
    answer.assess(work.question,[],ProductVerdict(findings={'o0':['t0']}),run)
    sql(work,'SELECT COUNT(release_speed) AS measured FROM pitches')
    prompts=Prompts(run,work,{})
    def refs():return {v['ref'] for v in prompts.evidence(None,None)['analysis_tables']}
    assert refs()=={'t1'}
    run.workspace.submit(run,'analytics',[Contribution(text='Only a subset has speed readings.',evidence=['t0','t1'])])
    assert refs()=={'t0','t1'} and len(run.tables)==2
    prompts.build('judge',prompts.evidence(None,None),TableReview)
    answer.assess(work.question,[],ProductVerdict(findings={'o0':['t0','t1']},reviews=[
        dict(id='f0',revision=1,status='partial',basis='The reason is unknown.')]),run)
    view=run.workspace.read(run,'composer','f0')
    assert view['citation_insert']=='{{finding:f0:1}}' and view['citations']==[1,2]
    run.workspace.submit(run,'analytics',[Contribution(op='qualify',target='f0',base=1,text='Regular season only.')])
    revised=run.workspace.read(run,'composer','f0')
    assert revised['assessment']=='unreviewed' and 'citation_insert' not in revised
    assert not run.workspace.authorized(run,'composer',dict(research_contributions=[view],basis_lines=[1,2]))


def test_disposition_identifiers_cover_long_investigations_without_bodies():
    tables=[f't{i}' for i in range(69)]+['private label']
    result=telemetry.artifact_usage([dict(event='assessment',table_use=dict.fromkeys(tables,'private'),tables=tables)])
    assert result['roles']['judge']['reviewed']==tables[:-1]
    assert 'private' not in str(result)


def test_partial_finding_survives_stale_sibling_and_failed_optional_graphic(desk,monkeypatch):
    from ballagent import product_composer, presentation
    work=workbench(desk)
    run=work.run
    sql(work,'SELECT COUNT(*) AS n FROM pitches')
    sql(work,'SELECT COUNT(release_speed) AS measured FROM pitches')
    run.workspace.submit(run,'analytics',[Contribution(text='Measured and total samples differ.',
                                                      evidence=['t0','t1'])])
    prompts=Prompts(run,work,{})
    prompts.build('judge',prompts.evidence(None,None),TableReview)
    answer.assess(work.question,[],ProductVerdict(findings={'o0':['t0','t1']},reviews=[
        dict(id='f0',revision=1,status='partial',basis='Only coverage is established.')]),run)
    attempts=[]
    def unavailable(*args,**kwargs):
        attempts.append(1)
        raise ValueError('unsupported representation')
    monkeypatch.setattr(presentation,'compile_views',unavailable)
    async def article(role,instructions,d,schema,r):
        packet=prompts.build(role,d,schema)
        item,=packet['research_contributions']
        assert item['assessment']=='partial'
        return schema(answer='Six of seven rows contain speeds. The cause is unknown. '+item['citation_insert']+
                      '\n\nAn unreviewed assertion {{finding:f0:2}}'+
                      '\n:::visuals\n{"kind":"locations","ref":"t0"}')
    text=asyncio.run(product_composer.compose(work.question,run,article))
    assert attempts and 'cause is unknown. [1, 2]' in text
    assert '{{finding' not in text and 'unreviewed assertion' not in text and ':::visuals' not in text
    assert not run.presentation['items']
