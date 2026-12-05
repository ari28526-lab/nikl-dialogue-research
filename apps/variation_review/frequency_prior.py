"""Recover scoped human judgments with their original text, coordinates and dictionary evidence."""
from collections import defaultdict
import json
from pathlib import Path
from frequency_index import ROOT, ro
from contextlib import closing

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))

def active(path):
    rows=[json.loads(x) for x in path.read_text(encoding='utf-8-sig').splitlines() if x.strip()]
    replaced={r.get('supersedes') for r in rows}
    return [r for r in rows if r['judgment_id'] not in replaced]

def records():
    root=ROOT/'outputs/reviews'
    organized=root/'modu_organized_20261023'
    old=read(root/'variation_workbench_v1/dataset.json')
    compared=read(root/'variation_workbench_v1/comparison.json')
    cards={c['occurrence_id']:c for c in old['cards']+compared['cards']}
    examples={}
    for p in (organized/'questions').glob('*.json'):
        for x in read(p).get('examples',[]):
            if isinstance(x,dict) and 'occurrence_id' in x and 'text' in x:examples[x['occurrence_id']]=x
    spans={x['unit']:x['payload'] for g in read(organized/'QUESTION_GROUPS.json')['display_groups'] for x in g['examples']}
    original={c['oid']:c for c in read(organized/'REVIEW_PACKET.json')['cards']}
    rows=active(organized/'JUDGMENTS.jsonl')
    with closing(ro(root/'variation_workbench_v1/reviews.sqlite')) as db:
        for oid,rev,raw in db.execute('select oid,revision,decision from current where decision is not null'):
            d=json.loads(raw)
            rows.append(dict(occurrence_id=oid,judgment_id=f'workbench-{oid}-{rev}',structured_judgment=dict(form=cards[oid]['lemma'],pos=d['pos'],selected_group_id=d['group_id']),stage='semantics',status=d['status']))
    tags=defaultdict(list)
    for p in organized.glob('*_TAGS.jsonl'):
        for l in p.read_text(encoding='utf-8-sig').splitlines():
            t=json.loads(l);tags[t.get('occurrence_id')].append(t.get('label',p.stem))
    for r in rows:
        oid=r['occurrence_id'];oldcard=cards.get(oid,{})
        x=oldcard or examples.get(oid) or original.get(oid,{})
        j=r['structured_judgment'];v=r.get('provenance',{});span=v.get('raw_span')
        if isinstance(span,dict):span=[span.get('morph_begin'),span.get('morph_end')]
        if not span and 'target_begin' in x:span=[x['target_begin'],x['target_end']]
        form=j.get('form',x.get('lemma'));pos=j.get('pos',x.get('provisional_pos'))
        if not span and x.get('unit') in spans and form:
            detail=spans[x['unit']]
            matches={(detail['begin']+m[3],detail['begin']+m[3]+m[4]) for m in x.get('after',[])+x.get('before',[]) if m[-2]==form}
            if len(matches)==1:span=list(matches.pop())
        g=j.get('selected_group_id')
        groups=old['dictionary'].get(oldcard.get('question_group_id'),{}).get('candidate_groups',[])
        proposed=(x.get('assistant_proposal') or {}).get('additional_group_candidates',[])
        if r.get('question_id') and r.get('example_number'):
            followup=organized/'questions'/(r['question_id']+'_FOLLOWUPS.json')
            if followup.exists() and g:
                items=read(followup).get('items',{})
                if isinstance(items,dict):proposed=proposed+items.get(str(r['example_number']),{}).get('groups',[])
        groups=groups+proposed
        evidence=[e for grp in groups if grp['group_id']==g for e in grp['entries']]
        yield dict(jid=r['judgment_id'],corpus='modu',source=x.get('source',v.get('source')),uid=x.get('uid',v.get('utterance')),
                   text=x.get('text'),span=span,form=form,pos=pos,group=g,stage=r['stage'],status=r['status'],
                   evidence=evidence,target=j.get('dictionary_evidence_target_id'),details=j,tags=tags[oid])
    for p in sorted((root/'seoul_dialogue_20261023').glob('*/JUDGMENTS.jsonl')):
        cases={c['case_id']:c for c in read(p.parent/'CASES.json')['cases']}
        for r in active(p):
            c=cases[r['case_id']];m=c['native_target'];a=m['morph_begin_utf32']
            g=r.get('selected_group_id');evidence=c.get('lexical_candidates',{}).get('entries',[])
            if g and not evidence:
                other=p.parent/(c['alias']+'_SEMANTIC_CARD.json')
                if other.exists():evidence=read(other)['entries']
            decision=r['morphology_decision'];o=c['original_utterance']
            yield dict(jid=r['judgment_id'],corpus=c['corpus'],source=c['source_file'],uid=m['utt_id'],
                       text=o if isinstance(o,str) else o['form'],span=[a,a+m['morph_length_utf32']],
                       form=m.get('morph',m.get('morph_surface')),pos=m['pos'],group=g,stage='semantics' if g else 'morphology',
                       status=r['status'],evidence=[e for e in evidence if (e.get('group') or e.get('group_id'))==g],
                       target=None,details=decision,tags=[])
