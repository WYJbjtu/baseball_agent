"""Request-local navigation receipts. No transcripts, source prose or new log store."""
from hashlib import sha256
import os
import re


def scrub(fields):
    secrets=[s for k in ('DEEPSEEK_API_KEY','OPENAI_API_KEY','POSTGRES_PASSWORD','BASEBALL_NPS_API_KEY','BASEBALL_BRAVE_API_KEY',
                         'TAVILY_API_KEY','BASEBALL_WEB_CONTACT','BASEBALL_WIKI_CONTACT') if (s:=os.getenv(k))]
    def clean(v):
        if isinstance(v,str):
            for secret in secrets:v=v.replace(secret,'[redacted]')
            v=re.sub(r'(?i)https?://\S*(?:\?|@)\S*','[redacted URL]',v)
            return re.sub(r'(?i)\b(?:Bearer\s+[a-z0-9._-]+|sk-[a-z0-9_-]{12,}|(?:token|password|api[_-]?key|secret)\s*[=:]\s*\S+|\S+@\S+)',
                          '[redacted]',v)
        if isinstance(v,dict):return {k:clean(x) for k,x in v.items()}
        if isinstance(v,(list,tuple)):return [clean(x) for x in v]
        return v
    return clean(fields)


# Even rejected hits can explain coverage. Keep only public hostnames, safe
# article paths and recognized numeric locators. Never log URL parameters.
# Match ASCII like discovery: Unicode case folding can turn K into a false 'k' host.
HOST=r'(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}'


def safe_url(raw):
    if not isinstance(raw,str) or len(raw)>650:return None
    if '//' in raw[8:] or set(raw[8:].partition('#')[0].split('/')) & {'.','..'}:return None
    if re.fullmatch(rf'https://{HOST}(?:/[a-z0-9._~/-]{{0,400}})?(?:#(?:content#)?\d{{1,6}}(?:#\d{{1,6}}){{0,7}})?',raw,re.I|re.ASCII):return raw
    return None


def record_hit(run,rank,hit,title,url,issue,scores):
    raw=hit.get('url')
    host=re.match(rf'https?://({HOST})(?=[/?#]|$)',raw,re.I|re.ASCII) if isinstance(raw,str) else None
    public_path=safe_url(re.split('[?#]',raw,maxsplit=1)[0]) if host and not safe_url(raw) else None
    # A digest only of fields that are already safe to display. Never hash a hidden query or body.
    pair=sha256((scrub(title)+'\0'+scrub(raw)).encode()).hexdigest() if safe_url(raw) and isinstance(title,str) and title.isprintable() and len(title)<=200 else None
    run.event('provider_hit',rank=rank,provider_pair_sha256=pair,host=host[1].lower() if host and len(host[1])<=200 else None,
              **({'display_path_only':public_path} if public_path else {}),
              title=title if isinstance(title,str) and title.isprintable() and len(title)<=200 else None,
              url=safe_url(raw),metadata_exclusion=issue,normalized_url=safe_url(url) if not issue else None,**scores,
              supplied_characters={k:len(v) if isinstance(v:=hit.get(k),str) else None for k in ('snippet','summary','content')})


def view(data):
    """IDs in the actual wire projection, not the whole catalog or a planned prompt."""
    window=next((data[k] for k in ('provider_excerpt_window','original_window','structured_window') if k in data),{})
    return {**{k:window[k] for k in ('start','next_offset','matched_block') if k in window},
            'search_count':len(data.get('searches',[])),
            'metadata':[[m['search'],m['rank']] for m in data.get('index_metadata_not_evidence',[]) if 'search' in m],
            'documents':[d['read'] for d in data.get('documents',[]) if d['state']!='unavailable'],
            'window':data.get('document'),'window_ids':[p['id'] for p in data.get('window',[])],
            'window_blocks':[p['paragraph'] for p in data.get('window',[])],
            'window_chars':sum(len(p['text']) for p in data.get('window',[])),
            'representation':next((d.get('representation','publisher original') for d in data.get('documents',[]) if d['read']==data.get('document') and data.get('window')),None),
            'fetch_ids':data.get('fetch_ids',[]),'compared':[p['ref'] for p in data.get('compare_passages',[])],
            'open_capacity':data.get('additional_open_capacity')}


def project(run):
    """Join the worker's bounded, allow-field events. Never expose the event stream."""
    if not run.inspect_research:return None
    searches=[];reads=[];decisions=[];evidence=[];stops=[];plans=[];skipped=[]
    pending=reading=terminal=focus=None
    guide=[];requirements=[];documents=[];periods={};clock=None
    sizes=('returned_chars','returned_bytes','retained_chars','retained_bytes','blocks','skipped_lines','locally_truncated','completeness','matches_abstract')
    admitted={};disputed=[];used=[];reviewed=set();planner=None;composer=[];withheld={};composition=None
    judge_page=set()
    def take(*keys):return {k:e[k] for k in keys if k in e}
    for e in run.events:
        kind=e['event']
        if kind=='request_context':clock=e['request_utc']
        elif kind=='conversation_focus':focus=take('reuse','changed','resumed','action','scope_turns','verify_prior','prior_research','prerequisite')
        elif kind=='model_send' and e.get('role')=='planner':planner=e['model']
        elif kind=='proposal':
            periods.update(e.get('periods',{}))
            plans.append({'model':planner,**take('analysis','research','research_first','dependent','strategy')})
        elif kind=='research_guidance':guide.append(take('edition','families'))
        elif kind=='search_proposal':
            pending={**take('source','channel','domains','query'),'candidates':[],'attempts':[]}
            searches.append(pending);reading=None
        elif kind=='deepseek_query' and pending:
            pending['request']=take('query','count','need_content','operators','preference','content_decision')
        elif kind=='native_search' and pending:
            pending['native']=take('searches','hits','annotations','citations_matching_source_url','plaintext_pages')
        elif kind=='provider_hit' and pending:
            item=take('rank','host','url','display_path_only','title','published','authority','rerank_score','supplied_characters','provider_pair_sha256')
            if e.get('normalized_url') and e['url']!=e['normalized_url']:item['normalized_url']=e['normalized_url']
            # A transient processor grant does not authorize exporting descriptions.
            item.update(eligible=False,exclusion=e['metadata_exclusion'],description=None)
            pending['candidates'].append(item)
        elif kind=='discovery_filter' and pending:
            pending.update(take('index','hits','eligible','new_documents'))
            policies={p['rank']:p for p in e.get('policies',[])}
            for item in pending['candidates']:
                if policy:=policies.get(item['rank']):
                    item.update({k:policy[k] for k in ('eligible','document','description_chars','access','fetch_eligible','origin','title_variants') if k in policy})
                    item['exclusion']=None if policy['eligible'] else policy['access']
        elif kind=='candidates' and pending:
            pending.update(take('search','hits','index'))
            if not pending['candidates']:
                # Publisher search exposes followed links, not results-page prose.
                pending['candidates']=[{'document':i,'url':safe_url(u),'eligible':True} for i,u in zip(e['refs'],e['urls'])]
                pending['eligible']=len(e['refs'])
            pending=None
        elif kind in ('query_rejected','web_stop') and pending:
            pending.update(take('reason'));pending=None
        elif kind in ('search_skipped','navigation_skipped','strategy_rejected'):
            item={'stage':kind,**take('reason','search','document')}
            if re.fullmatch(r'''[\w .,:’'"-]{1,160}''',e.get('query') or ''):item['query']=e['query']
            skipped.append(item)
        elif kind=='model_send' and 'research_view' in e:
            v=e['research_view']
            decisions.append({'model':e['model'],**{k:v[k] for k in ('search_count','metadata','documents','window','window_ids','open_capacity',
                               'window_blocks','window_chars','representation','fetch_ids','compared','start','next_offset','matched_block') if k in v}})
        elif kind=='schema_error' and e['role']=='web_research' and decisions:
            decisions[-1]['invalid_shape']=[issue['type'] for issue in e['issues']]
        elif kind=='navigation' and decisions:
            decisions[-1].update(take('action','document','kept','offset','literal_lookup','around','outcome','publication','preference'))
        elif kind=='document_available':documents.append(take('document','representation','origin',*sizes))
        elif kind=='fetch_response' and reading:reading.update(take('returned_chars','returned_bytes','title_changed','title_available'))
        elif kind=='structured_read':
            reads.append({'document':e['index'],'url':safe_url(e['url']),'route':'Retrosheet · '+e['record'],
                          'attempts':[],**take('rows','season','zip_sha256','digest')})
        elif kind=='structured_stop':stops.append({'new_passages':0,**take('reason')})
        elif kind in ('provider_selected','document_selected'):
            reading={'document':e['index'],'url':safe_url(e['url']),'attempts':[],
                     'route':'Fetch' if kind=='provider_selected' else 'cached' if e['cached'] else 'original'}
            reads.append(reading);pending=None
        elif kind in ('read_stop','read_result') and reading and reading['document']==e['index']:
            reading.update(take('reason','refused','paragraphs','result_document',*sizes))
            reading['outcome']='failed' if reading.get('reason') or kind=='read_stop' else 'usable text'
            reading=None
        elif kind=='web_send' and (reading or pending):
            (reading or pending)['attempts'].append(take('stage','provider','ms'))
        elif kind=='web_status' and (reading or pending):
            (reading or pending).setdefault('http',[]).append(take('stage','status','provider'))
        elif kind=='research_tool' and (reading or pending):
            (reading or pending)['tool']=take('operation','status','state','disposition','scope','provider_code','latency_ms','estimated_micro_usd')
        elif kind=='artifact' and 'representation' in e:evidence.append(take('ref','document','paragraph','representation','block_in_abstract'))
        elif kind=='prompt_context' and 'judge_passage_refs' in e:
            judge_page=set(e['judge_passage_refs'])
        elif kind=='assessment' and 'cited' in e:
            reviewed.update(judge_page);judge_page.clear()
            withheld=e.get('withheld',{})
            start=len(e['accepted'])+len(e['tables'])+1
            admitted={f'p{i}':n for n,i in enumerate(e['cited'],start)}
            disputed=[f'p{i}' for i in e['disputed']]
        elif kind=='model_send' and 'composer_sources' in e:composer=e['composer_sources']
        elif kind=='composition':used=e.get('inline_citations',[]);composition='delivered'
        elif kind=='composition_limited':composition='limited'
        elif kind=='research_stop':stops.append(take('reason','new_passages'))
        elif kind=='objective_terminal':
            from . import visual_delivery
            result=visual_delivery.terminal(run)
            terminal={k:result[k] for k in ('reason','status') if k in result}
            requirements=[{'prior':bool(r.get('source')),**{k:r[k] for k in ('id','anchor','temporal','needs','status','refs') if k in r}}
                          for r in e.get('requirements',[])]
    if not (searches or reads or decisions or stops or any(p.get('research') for p in plans) or
            focus and any(focus.get(k) for k in ('verify_prior','prior_research','prerequisite'))):return None
    for p in evidence:
        ref=p['ref'];p.update(reviewed=ref in reviewed,citation=admitted.get(ref),disputed=ref in disputed,inline=admitted.get(ref) in used)
        if ref not in admitted and ref in withheld:p['reason']=withheld[ref]
        if ref not in reviewed and ref not in admitted and p.get('reason') in (None,'not selected by Judge'):
            p['reason']='not in a completed review window'
    # Track rows, not just URLs. Duplicate index hits can share a read ID, but
    # only the newest row for that URL is in the model's metadata projection.
    for search in searches:
        later=[d for d in decisions if d['search_count']>search.get('search',-1)]
        for item in search['candidates']:
            key=[search.get('search'),item.get('rank')];doc=item.get('document')
            item['metadata_shown']=any(key in d['metadata'] for d in later)
            item['offered']=any(doc in d['documents'] for d in later)
            item['fetch_offered']=any(doc in d.get('fetch_ids',[]) for d in later)
            item['selected']=doc is not None and (any(doc==r['document'] for r in reads) or
                any(doc==d['window'] and d['window_ids'] for d in later))
            if item['eligible'] and not item['selected']:
                item['unused']='not chosen by research' if item['offered'] else 'no subsequent model offer'
    for d in documents:
        d['blocks_shown']=sorted({b for v in decisions if v['window']==d['document'] for b in v.get('window_blocks',[])})
    counts={'fetch_selections':sum(r['route']=='Fetch' for r in reads),
            'fetch_requests':sum(e['event']=='web_send' and e['stage']=='provider_fetch' for e in run.events),
            'fetch_bodies':sum(e['event']=='fetch_response' and bool(e['returned_chars']) for e in run.events),
            'publisher_retrievals':sum(r['route']=='original' and r.get('outcome')=='usable text' for r in reads),
            'native_calls':sum('native' in s for s in searches)}
    return scrub({'version':2,'clock':clock,'periods':periods,'documents':documents,'counts':counts,
                  'focus':focus,'plans':plans,'guide':guide,'requirements':requirements,'composer_sources':composer,'composition':composition,
                  'searches':searches,'skipped':skipped,'decisions':decisions,
                  'reads':reads,'evidence':evidence,'stops':stops,'terminal':terminal})
