"""A closed-wire product exercise. Responses are fixtures; the IR, serializer, source tools,
archive scan, admissions, scheduling and resource accounting are production code."""
import asyncio
from datetime import date
import json

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import agent,model
from ballagent.runtime import Run
from test_general import response,SITE,INDEX


def partition(root):
    rows=[dict(player_name=n,pitcher=i,game_type=g,game_date=date(2033,4,5),pitch_type='SI',stand=side,release_speed=v)
          for n,i,g,side,v in [('Rusk, Vela',73101,'R','L',88.),('Rusk, Vela',73101,'R','R',92.),('Rusk, Vela',73101,'W','R',110.),
                                ('Elt, Caro',74201,'R','L',74.),('Venn, Nilo',74202,'R','L',80.)]]
    pq.write_table(pa.Table.from_pylist(rows),root/'mlb_statcast_2033.parquet')


def measure(name,year=2033):return dict(player=name,year=year,competition='regular',metric='pitch_speed',pitch='SI')


@pytest.mark.parametrize('case',['source-first','row-first','missing-season','ambiguous','judge-unavailable'])
def test_stateful_wire(tmp_path,monkeypatch,case):
    partition(tmp_path);r=Run();first=case!='row-first'
    parts=['Who opened the Blue Assembly game?', 'Report her regular-season mean sinker speed.'] if first else ['Compare Caro Elt and Nilo Venn’s sinker speeds.', 'Which park is named on the slower pitcher’s scorecard?']
    year=2034 if case=='missing-season' else 2033
    q=f'{year}: '+ ' '.join(parts);needs=[{'quote':part,'evidence':kind} for part,kind in zip(parts,('original','measurement') if first else ('measurement','original'))]
    url=f'https://{SITE}/scorecard';fact=('The opening pitcher was either Vela Rusk or Caro Elt.' if case=='ambiguous' else 'Vela Rusk delivered the opening pitch for the Blue Assembly.') if first else 'Caro Elt pitched at Hazel Park.'
    summaries=[];wire=[];model_views=[]
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture-only');monkeypatch.setenv('BASEBALL_SEARCH_INDEX','mwmbl')
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS',json.dumps({SITE:'8.8.4.4'}));monkeypatch.setenv('BASEBALL_MWMBL_IPV4','8.8.8.8')
    def server(req):
        if str(req.url)!=model.URL:
            assert 'authorization' not in req.headers
            host=req.headers['host'];wire.append((host,req.url.path));assert host in (INDEX,SITE)
            if host==INDEX:return response([{'url':url,'title':'A game program, edited by Oren Talvek','extract':'UNVERIFIED'}])
            if req.url.path=='/robots.txt':return response(b'User-agent: *\nDisallow: /private','text/plain')
            assert req.url.path=='/scorecard';return response(f'<link rel="canonical" href="{url}"><article><h1>Program</h1><p>{fact}</p></article>'.encode(),'text/html')
        messages=json.loads(req.content)['messages'];assert [m['role'] for m in messages]==['system','user'];d=json.loads(messages[1]['content'])
        role=next(e['role'] for e in reversed(r.events) if e['event']=='model_send');model_views.append((role,d));assert 'UNVERIFIED' not in str(d)
        if role=='orchestrator':
            assert 'passages' not in d and 'results' not in d and fact not in str(d)
            summaries.append((d['phase'],d['objective_status']))
            if d['phase']=='initialize':out=dict(action='plan',reason='dependent_work',requirements=needs)
            else:out=dict(action='finalize',reason='sufficient_evidence' if d['objective_status']=='supported' else 'no_feasible_path',retain_refs=['p0','r99'])
        elif role=='planner':
            if 'results' in d:out={'no_alternative':True}
            elif first:out={'research':'Identify the opener','search':'Blue Assembly game program','source':'web','lookups':[measure(None,year)]}
            else:out={'lookups':[measure('Nilo Venn')|{'key':'v'},measure('Caro Elt')|{'key':'e'}], 'pick':{'operands':['e','v'],'direction':'lower'},'after_pick':True,'research':'Read the selected pitcher’s original scorecard'}
        elif role=='web_research':
            if not first:assert d['selected_observation']['player_id']==74201
            out={'action':'search','source':'web','query':'Elt game scorecard'} if not d['documents'] else {'action':'open','document':0} if not d['window'] else {'action':'finish','keep':[0]}
        elif 'operands' in d:assert [v['player_id'] for v in d['operands']]==[74201,74202];out={'direction':'lower'}
        elif role=='judge' and 'passages' in d:
            if case=='judge-unavailable' and r.results:return httpx.Response(429)
            if first:
                out={'findings':{'o0':['p0'],'o1':(['r0','p0'] if r.results else ['p0'])},
                     'referent':None if case=='ambiguous' else {'name':'Vela Rusk','passage':0}}
            else:out={'findings':{'o0':['r0','r1'],'o1':['p0']},'verified_pick':True}
        elif role=='composer':out={'lead':[{'text':fact,'basis':[next(i for i,line in d['evidence_lines'] if fact in line)]}]} if case!='ambiguous' else {}
        else:assert role=='judge' and 'sentences' in d;out={'supported':[0]}
        return response({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(out)}}],'usage':{'prompt_tokens':1,'completion_tokens':1}})
    client=httpx.AsyncClient;monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(server),**kw))
    text=asyncio.run(agent.ask(q,root=tmp_path,run=r));assert len(wire)==3 and url in text
    assert sum(r.role_calls.values())<=11 and r.tokens_left>=0 and summaries[0]==('initialize','open')
    if case=='ambiguous':assert not r.results and not (r.memory or {}).get('cited_name') and r.task.status=='partial'
    elif case=='judge-unavailable':assert not r.published and r.memory['cited_name']=='Vela Rusk' and r.events[-1]['reason']=='model_http_error' and '90.00' not in text
    elif case=='missing-season':assert r.memory['nominated_refs']==['p0'] and not r.published and r.memory['cited_name']=='Vela Rusk' and 'season archive not found' in text and r.task.status=='partial'
    else:
        assert r.task.status=='supported' and r.role_calls['planner']==1 and r.role_calls['composer']==1
        assert ('90.00 mph' in text and '2 measured records' in text and r.origins=={0:[0]}) if first else ('74.00 mph' in text and 'Hazel Park' in text and r.research_links=={0:1})
    # -s exposes a reproducible trace; mocked usage is *not* a real token count.
    print(json.dumps({'case':case,'answer':text,'status':r.task.status,'calls':r.role_calls,'wire_reservation':100000-r.tokens_left,
                      'acquisitions':6-r.tools_left,'source_attempts':8-r.web_left,'db_calls':20-r.db_left,'model_usage':'fixture placeholders',
                      'trace':[e for e in r.events if e['event'] in ('coordinate','progress','pick','action','branch_assessment','memory_retention','objective_terminal','final')]}))
