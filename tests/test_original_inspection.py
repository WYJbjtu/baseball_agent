"""Local navigation over the same original and source refs as the independent Judge."""
import asyncio

from ballagent import research, web
from ballagent.runtime import Run
from test_general import SITE, response, route


def test_navigate_to_late_relationship_without_new_fetch_or_title_as_evidence(route):
    url='https://'+SITE+'/minutes'
    lines=['The season review lists opening-night pitchers.']*40+['The recipient of the silver bat was Pia North.']
    def server(req):
        assert req.headers['host']==SITE
        if req.url.path=='/robots.txt':return response(b'User-agent: *\nDisallow: /private','text/plain')
        assert req.url.path=='/minutes'
        return response((f'<link rel="canonical" href="{url}"><article><h1>Minutes</h1>'+''.join(f'<p>{p}</p>' for p in lines)+'</article>').encode(),'text/html')
    wire=route(server);r=Run();web.store(r,[('Candidate not evidence',url)])
    async def call(role,p,d,s,r):
        assert role=='web_research' and d['user_request'].startswith('Use the season review')
        if not d['window']:return s(action='open',document=0)
        if d['original_window']['start']==0:
            assert d['original_window']['paragraphs_in_original']==41
            assert all('North' not in e['text'] for e in d['window'])
            assert all('North' not in p.text for p in r.passages)  # keyword-ranked intake missed it
            return s(action='inspect',document=0,query='SILVER  bat')
        assert d['window']==[{'id':0,'paragraph':40,'text':lines[40]}]
        return s(action='finish',keep=[0])
    gap=asyncio.run(research.investigate('Identify the opening-night pitcher from the season review',r,call,
                    request='Use the season review to identify the silver bat recipient and measure her pitching.'))
    assert not gap and wire==[(SITE,'/robots.txt'),(SITE,'/minutes')]
    assert r.tools_left==5 and r.passages[-1].native()==dict(title='Minutes',url=url,paragraph=40,text=lines[40],fetched_from=url)
    assert r.events[-1]['window_document']==0 and r.events[-1]['kept']==[len(r.passages)-1]


def test_find_miss_does_not_create_passage_or_send_and_open_is_not_inspect(route):
    base='https://'+SITE;wire=route(lambda req:None);r=Run();web.store(r,[('Lead',base+'/lead'),('Minutes',base+'/minutes')])
    r.documents[base+'/minutes'].blocks=['An actual original paragraph.']
    async def choose(role,p,d,s,r):
        if d['document'] is None:
            return s(action='inspect',document=0,query='does not exist')
        if d['document']==0:
            assert d['limitation']=='no accessible original in that window'
            return s(action='inspect',document=1,query='does not exist')
        assert d['window']==[] and d['limitation']=='phrase not found in remaining original paragraphs'
        return s(action='finish',keep=[0,-1])
    gap=asyncio.run(research.investigate('Find the requested distinction',r,choose))
    assert gap and not wire and not r.passages


def test_do_not_choose_research_that_cannot_both_search_and_open(route):
    wire=route(lambda req:None);r=Run(tools_left=1);web.store(r,[('Unrelated title','https://'+SITE+'/minutes')])
    async def choose(role,p,d,s,r):
        assert s is research.SelectOriginal and d['eligible_originals']==[0]
        return s(document=None)
    assert asyncio.run(research.investigate('Which player?',r,choose)) and not wire and not r.passages
