"""Read-only queries/build for the approved 808 metadata records; no inference."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys
import zipfile
import os

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/reviews/variation_research_foundation_revised_20261111'
BASE = ROOT / 'outputs/reviews/automatic_realization_preparation_20261110'
START = ROOT / 'outputs/reviews/prosody_review_start_20261111'

def read(path):
    return json.loads(Path(path).read_text('utf-8-sig'))

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), 'utf8')

def require(condition, message):
    if not condition:
        raise ValueError(message)

def unique_prepared(rows):
    result = {}
    for r in rows:
        key = r['annotation_id']
        require(key not in result, 'duplicate annotation_id: ' + key)
        result[key] = r
    return result

def classify_candidate(r):
    """Text/morphology screening only; never a judgment of the audio."""
    left = r['factors'].get('left_covering_morphs', [])
    right = r['factors'].get('right_covering_morphs', [])
    identity = lambda m: (m.get('form'), m.get('pos'), m.get('start'), m.get('end'))
    same = len(left) == len(right) == 1 and identity(left[0]) == identity(right[0])
    structure = 'inter_eojeol' if r['scope'] == 'inter_eojeol' else ('same_morpheme' if same else 'boundary_unverified')
    flags = []
    if r['kind'] == 'l_n':
        char = r['text'][r['a']]
        coda = ' ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ'[(ord(char)-44032)%28] if '가' <= char <= '힣' else None
        if coda != 'ㄹ':
            flags.append('l_coda_absent_in_orthography_review_inflection_or_mapping')
    if r['kind'].startswith('ni_'):
        if not left or not right:
            flags.append('morph_boundary_unverified')
        if same:
            flags.append('same_morpheme_not_productive_boundary_insertion')
        if any(m.get('pos', '').startswith(('J', 'E')) or m.get('pos') == 'VCP' for m in right):
            flags.append('right_functional_morpheme_outside_primary_insertion')
    return dict(morph_relation=structure, flags=flags,
                primary_status='hold' if flags else 'pending_human_eligibility',
                evidence_type='orthography_and_automatic_morphology_not_audio', version='review_response.v1')

def support(records):
    valid = [r for r in records if r.get('combination_key') is not None]
    pairs = Counter(r['combination_key'] for r in valid)
    cells = Counter((r['speaker_key'], r['combination_key']) for r in valid if r.get('speaker_key') is not None)
    corpora = {c: {r['combination_key'] for r in valid if r['corpus'] == c} for c in ('seoul', 'modu')}
    return dict(candidate_n=len(records), pair_known_n=len(valid), pair_types=len(pairs),
                singleton_pair_types=sum(v==1 for v in pairs.values()), repeated_pair_types=sum(v>=2 for v in pairs.values()),
                speaker_pair_cells=len(cells), repeated_speaker_pair_cells=sum(v>=2 for v in cells.values()),
                tokens_in_repeated_cells=sum(v for v in cells.values() if v>=2),
                common_corpus_pair_types=len(corpora['seoul'] & corpora['modu']),
                speaker_scope='source_scoped_only', prosodic_overlap_status='unmeasured', realization_rate=None)

def load():
    bundle = read(START / 'review_manifest.json')
    with gzip.open(BASE / '준비입력.jsonl.gz', 'rt', encoding='utf8') as stream:
        prepared = unique_prepared(map(json.loads, stream))
    morphs = []
    for r in bundle['records']:
        p = prepared[r['id']]
        require((r['revision'], r['sha']) == (p['revision'], p['prepared_model_input']['sha256']), 'revision/audio SHA mismatch')
        f = p['factors']
        r['factors'] = f
        r['eligibility'] = p['eligibility']
        r['holds'] = p['holds']
        r['contact_known'] = p['body_contact'] is not None
        r['source_audio'] = p['audio']
        r['year'] = p['year']
        r['speaker_key'] = ':'.join([r['corpus'], r['source'], str(f['speaker']['speaker_id'])]) if f.get('speaker', {}).get('speaker_id') is not None else None
        r['speaker_key_scope'] = 'within_source_only_cross_recording_identity_unverified'
        r['lexical_key'] = None
        parts = []
        for side in ('left', 'right'):
            ms = f.get(side + '_covering_morphs', [])
            if len(ms) == 1:
                parts.append([ms[0]['form'], ms[0]['pos']])
            else:
                parts.append(None)
            for n, m in enumerate(ms):
                morphs.append(dict(annotation_id=r['id'], revision=r['revision'], audio_sha256=r['sha'], side=side, alternative=n,
                                   morphology_release='bareun340_20261105', relation='covers_target_character', **m))
            r[side + '_frequency'] = ms[0]['count'] if len(ms) == 1 else None
        # A morph-pair is a comparison proxy, never a lexical/compound identity.
        r['combination_key'] = json.dumps(parts, ensure_ascii=False, separators=(',', ':')) if all(parts) else None
        r['subtype'] = 'post_obstruent_candidate' if r['kind'] == 'tense' else r['kind']
        if r['kind'] == 'tense':
            r['label'] = '저해음 뒤 경음화 후보'
        r['human_subtype'] = None
        r['morph_structure'] = None
        r['frequency_definition'] = 'corpus_specific_Bareun340_form_POS_token_count_not_lexeme_or_pair_frequency'
        r['candidate_screen'] = classify_candidate(r)
    bundle['schema'] = 'variation_foundation.v1'
    bundle['morphemes'] = morphs
    bundle['outcome_status'] = 'blocked_pending_pilot_and_explicit_start'
    return bundle

def query(records, text='', **filters):
    def matches(r):
        hay = ' '.join('' if r.get(k) is None else str(r[k]) for k in ('text', 'morphLeft', 'morphRight', 'uid', 'id', 'combination_key'))
        return text.casefold() in hay.casefold() and all(r.get(k) == v for k, v in filters.items() if v is not None)
    return [r for r in records if matches(r)]

def summarize(records):
    def unique(field):
        return len({r[field] for r in records if r.get(field) is not None})
    return dict(candidate_occurrences=len(records), sources=len({(r['corpus'], r['source']) for r in records}),
                utterances=len({(r['corpus'], r['source'], r['uid']) for r in records}),
                source_scoped_speakers=unique('speaker_key'), morph_pair_types=unique('combination_key'),
                confirmed_lexical_types=unique('lexical_key'),
                missing={k: sum(r.get(k) is None for r in records) for k in ('speaker_key', 'combination_key', 'lexical_key', 'morph_structure', 'left_frequency', 'right_frequency')},
                exact_contact_unknown=sum(not r['contact_known'] for r in records),
                realization_rate=None, analysis_status='not_run_preparation_only')

def render(out):
    out = Path(out).resolve()
    b = read(out / 'exploration_bundle.json')
    template = (ROOT / 'apps/variation_review/foundation.html').read_text('utf8')
    core = (ROOT / 'apps/variation_review/foundation_core.js').read_text('utf8')
    ui = (ROOT / 'apps/variation_review/syllable_labels.js').read_text('utf8') + '\n' + (ROOT / 'apps/variation_review/foundation_ui.js').read_text('utf8')
    html = template.replace('/*CORE*/', core).replace('/*BUNDLE*/', json.dumps(b, ensure_ascii=False).replace('<', '\\u003c')).replace('/*UI*/', ui)
    (out / '탐색준비.html').write_text(html, 'utf8')

def build(out=OUT):
    global OUT
    OUT = Path(out).resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    require(not (OUT / 'exploration_bundle.json').exists(), 'Output already exists; choose a new --output directory')
    b = load()
    byid = {r['id']: r for r in b['records']}
    wanted_sources = {(r['corpus'], r['source']) for r in b['records']}
    context_linked = set()
    source_index = read(BASE / 'source_snapshot_index.json')
    for ref in source_index:
        if (ref['corpus'], ref['source']) not in wanted_sources:
            continue
        ledger = ROOT / ref['ledger']
        require(ledger.stat().st_size == ref['bytes'] and sha(ledger) == ref['sha256'], "Integrity check failed: ledger.stat().st_size == ref['bytes'] and sha(ledger) == ref['sha256']")
        with gzip.open(ledger, 'rt', encoding='utf8') as stream:
            for x in map(json.loads, stream):
                if x['annotation_id'] in byid:
                    r = byid[x['annotation_id']]
                    require(x['revision'] == r['revision'] and x['text'] == r['text'], "Integrity check failed: x['revision'] == r['revision'] and x['text'] == r['text']")
                    r['candidate_origins'] = x.get('annotation', {}).get('origins', [])
                    r['context'] = x['context']
                    r['evidence_ledger'] = dict(path=ref['ledger'], sha256=ref['sha256'], uri=ledger.as_uri())
                    r['source_audio_uri'] = Path(r['source_audio']['path']).as_uri()
                    context_linked.add(r['id'])
    require(len(context_linked) == 808, 'Integrity check failed: len(context_linked) == 808')
    for r in b['records']:
        r['candidate_origins'] = r.get('candidate_origins', [])
        r['audio_original_uri'] = r['audio']
        from urllib.parse import urlparse, unquote
        audio_path = Path(unquote(urlparse(r['audio']).path).lstrip('/')) if r['audio'].startswith('file:') else Path(r['audio'])
        r['audio'] = os.path.relpath(audio_path, OUT).replace('\\', '/')
    write(OUT / 'exploration_bundle.json', b)
    write(OUT / 'morpheme_links.json', b['morphemes'])
    inv = ROOT / 'outputs/reviews/prosody_inventory_20261110'
    with (inv / '접점미정_634건.csv').open(encoding='utf-8-sig') as stream:
        windows = list(csv.DictReader(stream))
    rs = b['records']; ids = {r['id'] for r in rs}
    follow = [i for values in b['groups'].values() for i in values]
    require(len(ids) == len(rs) == 808 and len(b['pilot']) == 8 and len(follow) == len(set(follow)) == 64, "Integrity check failed: len(ids) == len(rs) == 808 and len(b['pilot']) == 8 and len(follow) == len(set(follow)) == 64")
    require(not set(b['pilot']) & set(follow), "Integrity check failed: not set(b['pilot']) & set(follow)")
    require({r['id'] for r in rs if not r['contact_known']} == {r['ID'] for r in windows}, "Integrity check failed: {r['id'] for r in rs if not r['contact_known']} == {r['ID'] for r in windows}")
    require(Counter(r['청취범위'] for r in windows) == {'부분': 455, '발화 전체': 179}, "Integrity check failed: Counter(r['청취범위'] for r in windows) == {'부분': 455, '발화 전체': 179}")
    require(Counter(r['corpus'] for r in rs if r['id'] in b['pilot']) == {'seoul': 4, 'modu': 4}, "Integrity check failed: Counter(r['corpus'] for r in rs if r['id'] in b['pilot']) == {'seoul': 4, 'modu': 4}")
    require(all(r['partition'] == 'calibration' for r in rs if r['id'] in follow), "Integrity check failed: all(r['partition'] == 'calibration' for r in rs if r['id'] in follow)")
    audio = {r['audio_original_uri']: r['sha'] for r in rs}
    # Validate the frozen preserved ZIP, not a new full-corpus scan.
    archive = ROOT / 'outputs/reviews/prosody_review_preserved_20261111'
    manifest = read(archive / 'manifest.json')
    verified_audio = set()
    with zipfile.ZipFile(archive / '검토준비_보존본.zip') as z:
        for entry in manifest['files']:
            data = z.read(entry['path'])
            require(len(data) == entry['bytes'] and hashlib.sha256(data).hexdigest() == entry['sha256'], "Integrity check failed: len(data) == entry['bytes'] and hashlib.sha256(data).hexdigest() == entry['sha256']")
            if entry['path'].startswith('work/automatic_realization_preparation_20261110/audio/'):
                verified_audio.add((ROOT / entry['path']).resolve())
                require(sha(ROOT / entry['path']) == entry['sha256'], "Integrity check failed: sha(ROOT / entry['path']) == entry['sha256']")
    from urllib.parse import urlparse, unquote
    expected_audio = {Path(unquote(urlparse(a).path).lstrip('/')).resolve() if a.startswith('file:') else Path(a).resolve() for a in audio}
    require(verified_audio == expected_audio, 'verified audio set differs from record audio set')
    population = read(inv / 'population.json')
    require(sum(r['candidates'] for r in population) == sum(r['candidates'] for r in source_index) == 5866065, "Integrity check failed: sum(r['candidates'] for r in population) == sum(r['candidates'] for r in source_index) == 5866065")
    verification = dict(status='passed', sample=summarize(rs), pilot=8, followup=64, unique_audio_files=len(audio),
                        pilot_corpus={'seoul': 4, 'modu': 4}, followup_calibration_only=True,
                        unknown_contact_listening_windows={'partial': 455, 'whole_utterance': 179},
                        preserved_archive_files_verified=len(manifest['files']),
                        current_prepared_audio_hashes_verified=len(verified_audio), bounded_context_links_verified=len(context_linked),
                        population_candidate_occurrences=sum(r['candidates'] for r in population),
                        population_by_corpus={c: sum(r['candidates'] for r in population if r['corpus'] == c) for c in ('seoul', 'modu')},
                        population_source_counts_not_summed_across_phenomena=True,
                        frozen_source_manifest_count=len(source_index),population_matches_frozen_source_index=True,
                        input_hashes={str(p.relative_to(ROOT)): sha(p) for p in [START/'review_manifest.json', BASE/'준비입력.jsonl.gz', inv/'population.json', inv/'접점미정_634건.csv']},
                        new_inference=False, new_realization_aggregation=False)
    write(OUT / 'metadata_verification.json', verification)
    write(OUT / 'support_and_screening.json', dict(scope='approved_808_only_not_population', overall=support(rs), by_kind={k:support([r for r in rs if r['kind']==k]) for k in sorted({r['kind'] for r in rs})}, screen_counts=dict(Counter(flag for r in rs for flag in r['candidate_screen']['flags'])), flagged_pilot_ids=[r['id'] for r in rs if r['id'] in b['pilot'] and r['candidate_screen']['flags']], flagged_followup_ids=[r['id'] for r in rs if r['id'] in follow and r['candidate_screen']['flags']] ))
    template = (ROOT / 'apps/variation_review/foundation.html').read_text('utf8')
    core = (ROOT / 'apps/variation_review/foundation_core.js').read_text('utf8')
    ui = (ROOT / 'apps/variation_review/syllable_labels.js').read_text('utf8') + '\n' + (ROOT / 'apps/variation_review/foundation_ui.js').read_text('utf8')
    html = template.replace('/*CORE*/', core).replace('/*BUNDLE*/', json.dumps(b, ensure_ascii=False).replace('<', '\\u003c')).replace('/*UI*/', ui)
    (OUT / '탐색준비.html').write_text(html, 'utf8')
    write(OUT / 'analysis_output_template.json', dict(status='not_run', denominator_definition=None,
        eligible_n=None, adjudicated_n=None, unresolved_n=None, realization_distribution=None,
        factor_comparisons=None, uncertainty=None, reason='파일럿 검토와 명시 시작 이후 별도 분석 계약으로 산출'))
    print(json.dumps(verification, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['build', 'query', 'render'])
    parser.add_argument('--output', type=Path, default=OUT)
    parser.add_argument('--text', default='')
    parser.add_argument('--kind')
    parser.add_argument('--corpus')
    args = parser.parse_args()
    if args.command == 'build':
        build(args.output)
    elif args.command == 'render':
        render(args.output)
    else:
        rows = query(load()['records'], text=args.text, kind=args.kind, corpus=args.corpus)
        print(json.dumps(dict(summary=summarize(rows), ids=[r['id'] for r in rows]), ensure_ascii=False, indent=2))
