"""Read-only, throttled concordance of coda-final nominal + i/VCP + vowel ending.

Machine morphology and transcription candidates only; never acoustic judgments.
Writes a resumable local journal, JSONL concordance and a compact HTML review.
"""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import time

NOUNS = {'NNG', 'NNP', 'NNB', 'NP', 'NR'}
CODA_ONSET = {1:0,2:1,4:2,7:3,8:5,16:6,17:7,19:9,20:10,22:12,23:14,24:15,25:16,26:17,27:18}
FOCUS = re.compile('때무[녀녔]|때문[여였]')


def save(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    temp = p.with_suffix(p.suffix + '.partial')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(p)


def hangul(c):
    n = ord(c) - 0xac00
    return (n // 588, n // 28 % 21, n % 28) if 0 <= n < 11172 else None


def coda_final(word):
    return bool(word and hangul(word[-1]) and hangul(word[-1])[2])


def vowel_initial(word):
    return bool(word and hangul(word[0]) and hangul(word[0])[0] == 11)


def resyllabified(noun, ending):
    h = hangul(noun[-1]) if noun else None
    e = hangul(ending[0]) if ending else None
    if not h or not e or h[2] not in CODA_ONSET or e[0] != 11:
        return None
    return noun[:-1] + chr(ord(noun[-1]) - h[2]) + chr(0xac00 + CODA_ONSET[h[2]] * 588 + e[1] * 28 + e[2])


def orth_class(noun, surface, ending):
    if noun + '이었' in surface:
        return 'full_ieot_spelling'
    if noun + '이어' in surface:
        return 'full_ieo_spelling'
    if noun + '였' in surface or noun + '여' in surface:
        return 'contracted_yeo_spelling_candidate'
    for e in ('였', '여'):
        candidate = resyllabified(noun, e)
        if candidate and candidate in surface:
            return 'resyllabified_yeo_spelling_candidate'
    return 'other_vowel_ending_or_alignment_review'


def token_key(r):
    return (r['utt_id'], r.get('sentence_index', ''), r['token_index'])


def morph(r):
    return r.get('morph_surface', r.get('morph', ''))


def token(r):
    return r.get('token_surface', r.get('token_text', ''))


def detect(rows):
    """An utterance, in stored order; retain cross-token cases separately."""
    result = []
    for i in range(1, len(rows) - 1):
        before, cop, after = rows[i-1:i+2]
        if cop['pos'] != 'VCP' or morph(cop) != '이':
            continue
        if before['pos'] not in NOUNS or not coda_final(morph(before)):
            continue
        if not after['pos'].startswith('E') or not vowel_initial(morph(after)):
            continue
        if not before['utt_id'] == cop['utt_id'] == after['utt_id']:
            raise ValueError('utterance_grouping_error')
        same = token_key(before) == token_key(cop) == token_key(after)
        surfaces = [token(before)]
        for r in (cop, after):
            if token_key(r) != token_key(before) and token(r) not in surfaces:
                surfaces.append(token(r))
        surface = ' '.join(surfaces)
        noun = morph(before)
        chain = []
        for r in rows[i-1:]:
            if r['utt_id'] != cop['utt_id'] or (chain and token_key(r) != token_key(cop)):
                break
            chain.append(morph(r) + '/' + r['pos'])
        result.append(dict(utt_id=cop['utt_id'], token_index=cop['token_index'],
            morph_index=cop['morph_index'], noun=noun, noun_pos=before['pos'],
            nominal_scope='common_or_bound_noun' if before['pos'] in {'NNG','NNB'} else 'proper_noun' if before['pos']=='NNP' else 'pronoun_or_numeral_control',
            ending=morph(after), ending_pos=after['pos'], surface=surface,
            ending_family='eo_eot' if morph(after).startswith(('어','었')) else 'a_at' if morph(after).startswith(('아','았')) else 'other_vowel',
            review_flags=['possible_verb_misanalysis'] if noun=='들' and surface.startswith('들여다') else [],
            orthographic_class=orth_class(noun, surface, morph(after)), same_token=same,
            morphology=' + '.join(chain), focus_ttaemun=noun=='때문',
            utterance_start=cop.get('utterance_start',''), utterance_end=cop.get('utterance_end',''),
            token_begin=before.get('token_begin_utf32',before.get('token_begin_in_utterance','')),
            coordinate_scope='stored analysis text; UTF32; original edge whitespace may differ',
            evidence='machine_morphology_and_transcription_only',human_verified=False,
            actual_glide_realization='not_acoustically_checked'))
    return result


def checked_bytes(path, expected):
    if expected['bytes'] > 64 * 2**20:
        raise ValueError('single_compressed_file_over_64MiB')
    data = path.read_bytes()
    if len(data) != expected['bytes'] or hashlib.sha256(data).hexdigest() != expected['sha256']:
        raise ValueError('completed_source_receipt_mismatch')
    return data


def read_json_gz(path, expected):
    data = checked_bytes(path, expected)
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:
        raw=f.read(12*2**20+1)
        if len(raw)>12*2**20:raise MemoryError('single_context_over_12MiB')
        return json.loads(raw)


def scan_source(path, corpus):
    recpath = path.parent / 'RECEIPT.json'
    recbytes = recpath.read_bytes()
    receipt = json.loads(recbytes)
    raw = checked_bytes(path, receipt['outputs'][path.name])
    matches = []
    n = 0
    with gzip.open(io.BytesIO(raw), 'rt', encoding='utf-8-sig', newline='') as stream:
        rd = csv.DictReader(stream)
        current, group = None, []
        for row in rd:
            n += 1
            if current is not None and row['utt_id'] != current:
                matches.extend(detect(group)); group = []
            current = row['utt_id']; group.append(row)
        matches.extend(detect(group))
    expected = receipt['counts'][corpus + '_morphemes']
    if n != expected:
        raise ValueError('morpheme_count_mismatch')
    contexts = {}
    probes = []
    # Read every transcription, including when a contraction was not tagged VCP.
    if corpus == 'modu':
        p = path.parent / 'utterances.csv.gz'
        raw = checked_bytes(p, receipt['outputs'][p.name])
        with gzip.open(io.BytesIO(raw), 'rt', encoding='utf-8-sig', newline='') as stream:
            originals = ((r['utt_id'], r['form'], r.get('speaker_id',''), '', '') for r in csv.DictReader(stream))
            wanted = {m['utt_id'] for m in matches}
            nu = 0
            for uid, text, speaker, start, end in originals:
                nu += 1
                if uid in wanted: contexts[uid] = (text, speaker, start, end)
                for hit in FOCUS.finditer(text):
                    probes.append(dict(utt_id=uid, speaker_id=speaker, utterance=text,
                        observed=hit.group(),begin_utf32=hit.start(),end_utf32=hit.end(),
                        evidence='literal_transcription_probe_no_morphology_requirement',human_verified=False))
        if nu != receipt['counts']['modu_utterances']:
            raise ValueError('utterance_count_mismatch')
    else:
        doc = read_json_gz(path.parent/'discourse.json.gz',receipt['outputs']['discourse.json.gz'])
        wanted = {m['utt_id'] for m in matches}
        nu = 0
        for u in doc['utterances']:
            nu += u['analysis']['status'].startswith('response_saved')
            original = u['original']; text = original.get('text',''); uid=u['utterance_id']
            override = u['analysis'].get('text_override')
            analyzed = override['text'] if override else text
            if uid in wanted: contexts[uid]=(analyzed,'',original.get('start',''),original.get('end',''))
            for hit in FOCUS.finditer(text):
                probes.append(dict(utt_id=uid,speaker_id='',utterance=text,
                    observed=hit.group(),begin_utf32=hit.start(),end_utf32=hit.end(),
                    evidence='literal_transcription_probe_no_morphology_requirement',human_verified=False))
    for m in matches:
        if m['utt_id'] not in contexts: raise ValueError('candidate_context_missing')
        text,speaker,start,end=contexts[m['utt_id']]
        m.update(utterance=text,speaker_id=speaker)
        if start != '': m.update(utterance_start=start,utterance_end=end)
        # Raw substring and model token are separate: normalization is never hidden.
        try:
            begin=int(m['token_begin'])
            m['surface_matches_text_at_begin']=text[begin:begin+len(m['surface'])]==m['surface']
        except ValueError: m['surface_matches_text_at_begin']=False
    return dict(corpus=corpus,source=path.parent.name,
        relative_source=path.parent.as_posix(),receipt_sha256=hashlib.sha256(recbytes).hexdigest(),
        morphemes=n,utterances=receipt['counts'][corpus+'_utterances'],matches=matches,probes=probes)


def priority_and_memory():
    if os.name != 'nt': return
    import ctypes
    kernel=ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype=ctypes.c_void_p
    kernel.SetPriorityClass.argtypes=[ctypes.c_void_p,ctypes.c_ulong]
    if not kernel.SetPriorityClass(kernel.GetCurrentProcess(),0x4000):
        raise OSError('priority_unavailable')


def write_outputs(journal, out, complete):
    counts=Counter(); types=Counter(); sample=defaultdict(list); checks=Counter()
    with (out/'occurrences.jsonl').open('w',encoding='utf-8') as rows, (out/'literal_probes.jsonl').open('w',encoding='utf-8') as probes:
        for line in journal.open(encoding='utf-8'):
            rec=json.loads(line); corpus=rec['corpus']
            counts[corpus+'_sources']+=1;counts[corpus+'_utterances']+=rec['utterances'];counts[corpus+'_morphemes']+=rec['morphemes']
            for m in rec['matches']:
                m.update(corpus=corpus,source=rec['source'],relative_source=rec.get('baseline_relative',rec['relative_source']))
                rows.write(json.dumps(m,ensure_ascii=False)+'\n')
                scope=m['nominal_scope']; category=m['orthographic_class']
                counts['opportunities']+=1; counts[corpus+'_opportunities']+=1
                counts['scope:'+scope]+=1;counts['class:'+category]+=1
                counts['same_token:'+str(m['same_token'])]+=1
                counts['ending_family:'+m.get('ending_family','legacy_unspecified')]+=1
                if m.get('ending_family')=='eo_eot' and scope=='common_or_bound_noun' and m['same_token']:
                    counts['main_eo_eot_total']+=1
                    counts['main_eo_eot:'+category]+=1
                    counts[corpus+':main_eo_eot:'+category]+=1
                    if m.get('review_flags'):counts['main_eo_eot_flagged']+=1
                counts['focus_ttaemun']+=m['focus_ttaemun']
                checks['text_span_match:'+str(m['surface_matches_text_at_begin'])]+=1
                types[(corpus,scope,m['noun'],m['ending'],m['surface'],category)]+=1
                key=('focus' if m['focus_ttaemun'] else category)
                if len(sample[key])<60:sample[key].append(m)
            for p in rec['probes']:
                p.update(corpus=corpus,source=rec['source'],relative_source=rec.get('baseline_relative',rec['relative_source']))
                probes.write(json.dumps(p,ensure_ascii=False)+'\n');counts['literal_probe:'+p['observed']]+=1
                if len(sample['literal_probe'])<60:sample['literal_probe'].append(p)
    type_rows=[dict(corpus=k[0],scope=k[1],noun=k[2],ending=k[3],surface=k[4],category=k[5],count=v) for k,v in types.most_common()]
    save(out/'types.json',type_rows)
    summary=dict(schema='coda_copula_transcription_concordance.v1',complete=complete,counts=dict(counts),checks=dict(checks),
        scope='Completed Bareun 3.3 baseline, Seoul and Modu 2020-2025. Coda-final NNG/NNB main; NNP, NP/NR controls kept separate. Immediately adjacent i/VCP and Hangul vowel-initial E*.',
        literal_probe='tteomunyeo/tteomunyeot and ttaemun+yeo/yeot spellings, independent of VCP tagging; not a general parser-independent contraction census.',
        limitations=['No audio listening or acoustic judgment. Normalized spelling can conceal a glide.',
            'Machine morphological segmentation can omit or misclassify contractions. Counts are detected environments, not true realization rates.',
            'Other orthographic class includes endings outside eo/eot and coordinate/morphology ambiguity. Cross-token and proper-name cases require review.',
            'Raw-source original edge-whitespace coordinates are not reconstructed; coordinates refer to the frozen analysis text.'],
        actual_glide_realizations_confirmed=0,actual_glide_absence_proven=False,new_api_calls=0,production_modified=False)
    save(out/'SUMMARY.json',summary)
    esc=html.escape
    sections=[]
    for key,items in sample.items():
        trs=[]
        for m in items:
            trs.append('<tr>'+''.join('<td>'+esc(str(m.get(k,'')))+'</td>' for k in ('corpus','source','utt_id','noun','surface','morphology','utterance'))+'</tr>')
        sections.append('<h2>'+esc(key)+'</h2><table><tr>'+''.join('<th>'+t+'</th>' for t in ['자료','파일','발화 ID','명사','표기','분석','문맥'])+'</tr>'+''.join(trs)+'</table>')
    page='''<!doctype html><meta charset="utf-8"><title>자음 말음 명사·계사 활음화 검토</title><style>body{font:16px/1.6 system-ui;margin:32px;color:#182331}table{border-collapse:collapse;width:100%;font-size:14px}td,th{border:1px solid #ccd5df;padding:7px;text-align:left;vertical-align:top}th{background:#edf3fa}td:last-child{min-width:300px}pre{white-space:pre-wrap;background:#f3f6f8;padding:15px}</style><h1>자음 말음 명사 + 이/VCP + 모음 시작 어미</h1><p>전사와 기계 형태 분석의 검토 후보입니다. 실제 활음화·비활음화는 청취 전 미확인입니다. ‘때문이었어 → 때무녔어’는 사용자 검색 예시이며 관찰 사례로 미리 세지 않습니다.</p><p>전체 출현 목록: occurrences.jsonl / 어형별 빈도: types.json / 분석기 독립 표기 검색: literal_probes.jsonl. 아래는 범주별 최대 60개 예시이며 전체 목록을 대체하지 않습니다.</p>'''
    page+='<pre>'+esc(json.dumps(summary,ensure_ascii=False,indent=2))+'</pre>'+''.join(sections)
    (out/'REVIEW.html').write_text(page,encoding='utf-8')
    return summary


def run(args):
    priority_and_memory()
    from benchmark_lossless_gzip import available_memory
    args.output.mkdir(parents=True,exist_ok=True)
    journal=args.output/'SOURCES.jsonl'
    if args.output.resolve().is_relative_to(args.input.resolve()):raise ValueError('output_inside_input')
    binding=dict(code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        input_root=str(args.input.resolve()),focus='coda_final_nominal_i_VCP_vowel_ending',
        baseline_final_sha256=hashlib.sha256((args.input.parent/'FULL_FINAL.json').read_bytes()).hexdigest())
    contract=args.output/'CONTRACT.json'
    if contract.exists() and json.loads(contract.read_text('utf-8'))!=binding:
        raise ValueError('search_resume_contract_changed_use_new_output')
    save(contract,binding)
    done=set()
    if journal.exists():
        for line in journal.open(encoding='utf-8'):
            rec=json.loads(line);done.add(rec['relative_source'])
    sources=[(p/'morphemes.csv.gz','seoul') for p in sorted((args.input/'seoul').iterdir()) if p.is_dir()]
    if args.modu_inventory:
        for line in args.modu_inventory.open(encoding='utf-8-sig'):
            item=json.loads(line)
            p=args.input/'modu'/Path(item['receipt_relative']).parent/'morphemes.csv.gz'
            sources.append((p,'modu'))
    elif not args.limit or args.limit>len(sources):
        sources.extend((p,'modu') for p in sorted((args.input/'modu').rglob('morphemes.csv.gz')))
    total=len(sources)
    if args.limit:sources=sources[:args.limit]
    start=time.monotonic();processed=len(done)
    with journal.open('a',encoding='utf-8') as stream:
        for path,corpus in sources:
            if path.parent.as_posix() in done:continue
            if (args.output/'STOP').exists():break
            free=available_memory()
            if free is not None and free<args.memory_floor_mib*2**20:
                save(args.output/'STATE.json',dict(status='paused_memory_floor',sources=processed,total=total));break
            rec=scan_source(path,corpus)
            rec['baseline_relative']=path.parent.relative_to(args.input).as_posix()
            stream.write(json.dumps(rec,ensure_ascii=False)+'\n');stream.flush()
            processed+=1
            if processed%100==0:
                save(args.output/'STATE.json',dict(status='running',sources=processed,total=total,elapsed_seconds=time.monotonic()-start))
                print(json.dumps(dict(sources=processed,total=total,elapsed_seconds=round(time.monotonic()-start,1))),flush=True)
            time.sleep(args.delay)
    complete=processed==total
    summary=write_outputs(journal,args.output,complete)
    save(args.output/'STATE.json',dict(status='complete' if complete else 'partial_preserved',sources=processed,total=total,elapsed_seconds=time.monotonic()-start))
    print(json.dumps(dict(complete=complete,counts=summary['counts'],checks=summary['checks']),ensure_ascii=True),flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--input',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--limit',type=int,default=0);ap.add_argument('--delay',type=float,default=.02)
    ap.add_argument('--modu-inventory',type=Path)
    ap.add_argument('--memory-floor-mib',type=int,default=650)
    run(ap.parse_args())
