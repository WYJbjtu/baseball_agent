"""Optional, append-only descriptions of already assessed contributions.

No description is a measurement, identity binding, permission or tool input.
The native records and the existing assessment ledger remain authoritative.
"""
from .artifacts import PACKET_BYTES, size


def origin(run, ref):
    return run.tables.get(ref,{}).get('version',{}).get('retained_from',run.id+':'+ref)


def append(run, verdict):
    if not run.product_meter or not run.task.assessments or run.restricted:return
    assessment=run.task.assessments[-1]
    saved=(run.memory or {}).get('native_tables',{})
    eligible=set(run.assessment.refs)-set(run.assessment.unreviewed)
    # Do not persist model paraphrases of passages or restricted inputs.
    if run.assessment.private_lines or run.assessment.disputed:return
    for note in getattr(verdict,'annotations',()):
        refs=list(dict.fromkeys([note.ref,*note.evidence]))
        if (not set(refs)<=eligible or not any(set(refs)<=set(req.refs) for req in run.task.requirements)
                or any(run.tables.get(k,{}).get('local_only') for k in refs)):
            run.event('annotation_skipped',reason='no common assessed basis')
            continue
        key=origin(run,note.ref)
        table=run.tables.get(note.ref,{})
        history=table.get('annotations',[])
        current=[a for review in run.task.assessments for a in review.get('annotations',())
                 if a['target']==key]
        previous=next((a for a in reversed([*history,*current]) if a['topic']==note.topic),None)
        entry=dict(id=f"{run.id}:{assessment['id']}:{len(assessment.get('annotations',()))}",
                   target=key,author='judge',topic=note.topic,description=note.description,
                   evidence=[origin(run,k) for k in refs])
        if note.replace:
            if not previous:continue
            entry['supersedes']=previous['id']
        # A relation is not an authorization edge. Avoid copying text into the
        # conversation when its full analytical exposure cannot be rechecked.
        if (not run.passages and not run.documents and not run.results and not run.discoveries
                and set(run.tables)<=eligible and set(run.tables)<=saved.keys()
                and len(run.tables)<=32 and not any(t.get('local_only') for t in run.tables.values())):
            entry['requires']=[origin(run,k) for k in run.tables]
            updated=[*history[-7:],entry]
            # Preserve the original closures and automatic-view capacity first.
            if size(updated)<=8192 and size(saved)+size(entry)+64<=PACKET_BYTES:
                run.tables[note.ref]={**table,'annotations':updated}
                saved[note.ref]={**saved[note.ref],'annotations':updated}
        assessment.setdefault('annotations',[]).append(entry)
        run.event('annotation',ref=note.ref,inputs=refs,revision=entry['id'],
                  supersedes=entry.get('supersedes'))


def visible(run,role,data):
    """Rebind origins only through visible, authorized live references."""
    from .assessment import defective_refs
    from .lab import input_restriction
    if role not in ('judge','composer','analytics') or run.restricted:return []
    keys={v['ref'] for key in ('analysis_tables','artifacts','requested_pages')
          for v in data.get(key,()) if isinstance(v,dict) and 'ref' in v and not v.get('access')}
    entries=[entry for k in keys for entry in run.tables.get(k,{}).get('annotations',())]
    if role=='composer' and run.assessment:
        keys.intersection_update(run.assessment.refs)
        keys.update(k for k in run.assessment.refs if k.startswith(('r','p')))
        entries.extend(a for review in run.task.assessments for a in review.get('annotations',()))
    if not entries:return []
    blocked=defective_refs(run)
    allowed={origin(run,k):k for k in sorted(keys-blocked)
             if k not in run.tables or not (run.tables[k].get('local_only') or input_restriction(run,run.tables[k]))}
    # Compute the complete chain, even when a newer link is no longer visible.
    seen={a['supersedes'] for a in entries if a.get('supersedes')}
    out=[]
    for entry in reversed(entries):
        if entry['id'] in seen:continue
        seen.add(entry['id'])
        if not all(k in allowed for k in (*entry.get('requires',()),*entry['evidence'])):continue
        out.append(dict(ref=allowed[entry['target']],topic=entry['topic'],description=entry['description'],
                        evidence=[allowed[k] for k in entry['evidence']]))
        if len(out)==4:break
    return out
