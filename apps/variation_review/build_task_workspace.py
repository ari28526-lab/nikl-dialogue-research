"""Build a small release-bound, offline workspace from audited local inputs."""
import argparse
from collections import Counter
import html
import io
import json
from pathlib import Path
import re
import shutil
import wave

from build_release_data import releases, digest
from portable import build as build_portable
from server import POS, Store

APP = Path(__file__).resolve().parent
KINDS = {'tense':'저해음 뒤 경음화', 'nasal':'비음 앞 비음화',
         'liquid':'저해음 뒤 ㄹ', 'insert':'ㄴ삽입 가능 환경'}
NOMINAL = {'NNG','NNP','XPN','XR'}
CODAS = ' ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ'
ONSETS = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'
VOWELS = 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'


def save(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False),encoding='utf8')


def form(m):
    return m.get('morph_surface', m.get('morph'))


def txt(u):
    return u['original'].get('form', u['original'].get('text',''))


def context_parts(rows, i):
    return [dict(uid=r['utterance_id'],text=txt(r)) for r in rows[max(0,i-1):i+2]]


def limits(row):
    a = row['morph_begin_utf32']
    return a, a + row['morph_length_utf32']


def junctions(sentence, morphs):
    starts, ends = {}, {}
    for m in morphs:
        a,b = limits(m)
        starts.setdefault(a,[]).append(m)
        ends.setdefault(b,[]).append(m)
    for match in re.finditer(r'(?=([가-힣])(\s*)([가-힣]))', sentence):
        a,b = match.start(1),match.start(3)
        left,right = ord(sentence[a])-44032,ord(sentence[b])-44032
        tail,head,vowel = CODAS[left%28],ONSETS[right//588],VOWELS[right//28%21]
        if tail in 'ㄱㄲㅋㄷㅌㅅㅆㅈㅊㅂㅍ':
            for kind, consonants in [('tense','ㄱㄷㅂㅅㅈ'),('nasal','ㄴㅁ'),('liquid','ㄹ')]:
                if head in consonants:
                    yield kind,a,b+1,tail+' + '+head
        if tail != ' ' and head=='ㅇ' and vowel in 'ㅣㅑㅕㅛㅠ':
            if (any(m['pos'] in NOMINAL for m in ends.get(a+1,[]))
                    and any(m['pos'] in NOMINAL for m in starts.get(b,[]))):
                yield 'insert',a,b+1,tail+' + '+vowel+' · 명사성 성분 접점 후보'


def clip(args, corpus, source, u, metadata):
    o = u['original']
    start,end = float(o['start']),float(o['end'])
    if not 0 < end-start <= 20:
        return None
    uid = u['utterance_id']
    if corpus == 'seoul':
        path = args.seoul_audio/(source+'.wav')
        if path not in args.checked_audio:
            if releases.sha(path) != metadata['source_wav_sha256']:
                raise ValueError('Seoul recording checksum mismatch')
            args.checked_audio.add(path)
    else:
        session = Path(source).stem
        if uid.split('.')[0] != session:
            return None
        year = re.search(r'DIALOGUE_(\d{4})',source)[1]
        base = args.modu_audio/('analysis_resolved_2020' if year=='2020' else 'canonical_original/'+year)
        path = base/session/(uid+'.wav')
        if not path.is_file():
            return None
    with wave.open(str(path),'rb') as wav:
        rate = wav.getframerate()
        if corpus=='seoul':
            first,last = round(start*rate),round(end*rate)
        else:
            first,last = 0,wav.getnframes()
            if abs(last/rate-(end-start)) > 0.15:
                return None
        if first < 0 or not first < last <= wav.getnframes():
            return None
        name = digest([corpus,source,uid,first,last])[:24]+'.wav'
        dest = args.out/'audio'/name
        wav.setpos(first)
        pcm = wav.readframes(last-first)
        buf = io.BytesIO()
        with wave.open(buf,'wb') as out:
            out.setparams(wav.getparams())
            out.writeframes(pcm)
        raw = buf.getvalue()
        if dest.exists() and dest.read_bytes()!=raw:
            raise ValueError('Audio identity changed')
        if not dest.exists():
            dest.write_bytes(raw)
        return dict(path='audio/'+name,start=start,end=end,scope='utterance',
                    sha256=releases.sha(dest))


def work_card(base, task, a,b, label, extra=None):
    identity = [base[k] for k in ('release','corpus','source','uid')]
    link = digest([*identity,a,b,label])
    return dict(**base,task=task,begin=a,end=b,label=label,link=link,
                id=digest([task,link]),**(extra or {}))


def bind_group(base,u,m,group,sequence):
    a,b = limits(m)
    lemma,pos = form(m),m['pos']
    oid = digest([base['release'],base['corpus'],base['source'],base['uid'],a,b,lemma,pos])
    token = m.get('token_text',m.get('token_surface'))
    same = [x for x in u['analysis']['morphemes'] if x['token_index']==m['token_index']]
    after = [[*limits(x),form(x),x['pos']] for x in same]
    for x in after:
        x[1] -= x[0]
    groups = group['candidate_groups']
    card = dict(occurrence_id=oid,question_group_id=oid,case_id=f'FREQ-{sequence:04d}',
                corpus=base['corpus'],source=base['source'],document=base['document'],uid=base['uid'],
                text=base['text'],target_begin=a,target_end=b,target_surface=base['text'][a:b],
                token_surface=token,lemma=lemma,provisional_pos=pos,context_parts=base['context'],
                analysis_version=base['release'],dictionary_version=base['dictionary'],
                alternatives=dict(before=after,after=after),evidence_flags=[],evidence_unknown=[],
                candidate_group_ids=[g['group_id'] for g in groups],assistant_proposal=None,
                authority='prepared_evidence_not_user_judgment',propagation_allowed=False)
    card['content_hash'] = digest(card)
    return card


def build(args):
    args.out.mkdir(parents=True,exist_ok=False)
    (args.out/'audio').mkdir()
    args.checked_audio = set()
    data = releases.read(args.dataset)
    version = data['analysis_version']
    frequency = releases.read(args.frequency)
    release = releases.read(args.catalog)['releases'][version]
    if frequency['binding'] != releases.sha(args.dataset)+':'+releases.sha(args.catalog):
        raise ValueError('Frequency and starter release differ')
    known = {}
    tasks = []
    for c in data['cards']:
        group = data['dictionary'][c['question_group_id']]
        groups = [g for g in group['candidate_groups']
                  if any(e['pos'] in ({'NNG':['명사'],'NNP':['명사'],'NNB':['명사','의존 명사'],
                                         'VV':['동사'],'VA':['형용사']}.get(c['provisional_pos'],[]))
                         for e in g['entries'])]
        if len(groups)>=2:
            known[c['lemma'],c['provisional_pos']] = dict(group,candidate_groups=groups)
        if c['release_mapping']=='requires_morphology_review':
            base = dict(release=version,dictionary=data['dictionary_version'],corpus='modu',
                        uid=c['uid'],source=c['source'],document=c['document'],text=c['text'],
                        context=c['context_parts'],morphs=c['alternatives']['after'])
            tasks.append(work_card(base,'morph',c['target_begin'],c['target_end'],c['token_surface'],
                                   dict(previous=c['alternatives']['before'],parent=c['occurrence_id'])))
    targets = {k:known[k] for r in sorted(frequency['rows'],key=lambda row:-row['modu'])
               if (k:=(r['lemma'],r['pos'])) in known}
    targets = dict(list(targets.items())[:20])
    counts = Counter()
    extra,dictionary = [],{}
    used = {(c['source'],c['uid'],c['target_begin'],c['target_end'],c['lemma'],c['provisional_pos'])
            for c in data['cards']}
    for corpus,sources in release['sources'].items():
        ordered = sorted(sources)
        if corpus=='modu':
            by_year = {}
            for s in ordered:
                by_year.setdefault(s.split('/')[0],[]).append(s)
            ordered = [group[i] for i in range(3) for group in by_year.values() if len(group)>i]
        else:
            ordered = ordered[::6][:12]
        for source in ordered:
            _,docs = releases.selected_source(args.catalog,version,corpus,source)
            for doc in docs:
                rows = doc['utterances']
                for i,u in enumerate(rows):
                    sentence = txt(u)
                    morphs = u['analysis']['morphemes']
                    if not sentence or not morphs:
                        continue
                    base = dict(release=version,dictionary=data['dictionary_version'],corpus=corpus,
                                source=source,document=doc['discourse_id'],uid=u['utterance_id'],
                                text=sentence,context=context_parts(rows,i),
                                morphs=[[form(m),m['pos']] for m in morphs])
                    for m in morphs:
                        k = (form(m),m['pos'])
                        a,b = limits(m)
                        if not 0<=a<b<=len(sentence):
                            continue
                        key = (source,base['uid'],a,b,*k)
                        if k in targets and counts[corpus,k]<4 and key not in used:
                            card = bind_group(base,u,m,targets[k],len(extra)+1)
                            extra.append(card)
                            dictionary[card['question_group_id']] = targets[k]
                            counts[corpus,k] += 1
                            used.add(key)
                        if m['pos'] in ('EC','EF') and counts[corpus,'grammar',m['pos']]<4:
                            tasks.append(work_card(base,'grammar',a,b,form(m)+' / '+m['pos']))
                            counts[corpus,'grammar',m['pos']] += 1
                            break
                    for kind,a,b,label in junctions(sentence,morphs):
                        if counts[corpus,kind]>=3:
                            continue
                        audio = clip(args,corpus,source,u,doc.get('recording_metadata',{}))
                        if audio:
                            card = work_card(base,'prosody',a,b,KINDS[kind],dict(kind=kind,cue=label,audio=audio))
                            tasks.append(card)
                            tasks.append(dict(card,id=digest(['realization',card['link']]),task='realization'))
                            counts[corpus,kind] += 1
                            break
    for corpus in release['sources']:
        if not all(counts[corpus,k] for k in KINDS) or not any(c['corpus']==corpus for c in extra):
            raise ValueError('A corpus is missing a starter queue: '+str(corpus))
    # Keep the old packet and its answers available at the original entry point.
    review = args.out/'homonyms'
    review.mkdir()
    data['cards'].extend(extra)
    data['dictionary'].update(dictionary)
    data['frequencies'] = frequency
    data['scope'] = f"바른 {release['analysis_version']} · 우리말샘 {data['dictionary_version']} · 서울·모두 선택 표본"
    save(review/'dataset.json',data)
    Store(review/'dataset.json',review/'reviews.sqlite')
    packet = build_portable(database=review/'reviews.sqlite',output=review,dataset=review/'dataset.json')
    records = {c['id']:dict(card=dict(c,case_id=c['label'],content_hash=digest(c)),state=dict(revision=0,decision=None))
               for c in tasks}
    if len(records)!=len(tasks):
        raise ValueError('Duplicate starter occurrence')
    payload = dict(details=records,base_states={k:dict(revision=0,decision=None) for k in records},
                   dataset_hash=releases.sha(args.dataset),legacy_hash='',catalog=dict(preferences={}),
                   release=version,dictionary=data['dictionary_version'])
    payload['packet_id'] = digest(payload)
    template = (APP/'task_workspace.html').read_text(encoding='utf8')
    page = template.replace('/*__ENGINE__*/',(APP/'portable_core.js').read_text(encoding='utf8'))
    page = page.replace('/*__APP__*/',(APP/'task_workspace.js').read_text(encoding='utf8'))
    page = page.replace('__HOMONYMS__',html.escape(Path(packet['html']).relative_to(args.out).as_posix()))
    page = page.replace('__PACKET__',json.dumps(payload,ensure_ascii=False).replace('<','\\u003c'))
    (args.out/'연구시작.html').write_text(page,encoding='utf8')
    report = dict(analysis=version,dictionary=data['dictionary_version'],frequency_scope=frequency['totals'],
                  frequency_targets=len(frequency['rows']),homonyms=dict(Counter(c.get('corpus','modu') for c in data['cards'])),
                  tasks=dict(Counter(c['task']+'/'+c['corpus'] for c in tasks)),
                  prosody=dict(Counter(c['corpus']+'/'+c['kind'] for c in tasks if c['task']=='prosody')),
                  packet=payload['packet_id'])
    save(args.out/'준비기록.json',report)
    print(json.dumps(report))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('catalog','dataset','frequency','seoul-audio','modu-audio','out'):
        parser.add_argument('--'+key,type=Path,required=True)
    build(parser.parse_args())
