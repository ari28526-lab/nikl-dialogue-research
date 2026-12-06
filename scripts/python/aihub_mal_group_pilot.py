"""Prepare and validate one local AI Hub 말/NNG Group ID review batch."""

import argparse
from collections import Counter
from contextlib import closing
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import zlib

from analysis_release import dictionary_groups
from build_three_corpus_frequency import open_frozen


ROOT = Path(__file__).resolve().parents[2]
FREQUENCY = ROOT / 'outputs/three_corpus_frequency_20261202/frequency.sqlite'
CATALOG = ROOT / 'config/analysis_release_bareun340_20261105.json'
OVERLAY_NAME = 'aihub_mal_group_pilot.json'
SCHEMA = 'aihub_mal_group_pilot.v1'
BATCH_SIZE = 32
TARGET = ('말', 'NNG')
MARKUP = re.compile(r'\((?:NO|SN):\)|#(?:주소|이름|전화번호)#|\(\(\)\)')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save_json(path, value):
    text = json.dumps(value, ensure_ascii=False, indent=2) + '\n'
    if path.exists():
        if read_json(path) != value:
            raise ValueError(f'Existing pilot result differs: {path.name}')
        return
    temporary = path.with_suffix('.pending')
    with temporary.open('x', encoding='utf-8') as stream:
        stream.write(text)
    temporary.rename(path)


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def frequency_manifest(db):
    if db.execute("SELECT value FROM metadata WHERE key='status'").fetchone() != ('verified',):
        raise ValueError('Frequency database must pass its existing verification')
    binding, = db.execute("SELECT value FROM metadata WHERE key IN ('aihub_source_binding','build_binding') "
                          "ORDER BY key LIMIT 1").fetchone()
    manifest = json.loads(binding)
    if manifest['pilot'] or len(manifest['files']) != 4:
        raise ValueError('Expected the full three-corpus frequency build')
    return binding, manifest


def frequency_baseline(db):
    binding, manifest = frequency_manifest(db)
    total, = db.execute("SELECT frequency FROM entries WHERE corpus='aihub' AND unit='morpheme' "
                        'AND form=? AND pos=?', TARGET).fetchone()
    return sha(binding), total, manifest['files'][1]


def first_batch(db, shard):
    cases = []
    for row, input_sha, blob in db.execute(
        "SELECT i,input_sha,result_zlib FROM morph WHERE shard=? AND status='analyzed' ORDER BY i", (shard,)
    ):
        payload = json.loads(zlib.decompress(blob))
        for token_index, (token, start, length, morphs) in enumerate(payload['tokens']):
            for morph_index, (lemma, pos, begin, size) in enumerate(morphs):
                if (lemma, pos) != TARGET:
                    continue
                text = payload['input']
                if (sha(text) != input_sha or text[start:start + length] != token
                        or not start <= begin < begin + size <= start + length
                        or text[begin:begin + size] != lemma):
                    raise ValueError('Pilot occurrence does not match its analysis input')
                occurrence = sha(json.dumps(['aihub', shard, row, token_index, morph_index, input_sha]))
                cases.append(dict(number=len(cases) + 1, occurrence_id=occurrence, row=row,
                                  input_sha256=input_sha, text=text, token=token,
                                  begin=begin, end=begin + size, token_analysis=morphs))
                if len(cases) == BATCH_SIZE:
                    return cases
    raise ValueError('First conversation shard did not contain a full pilot batch')


def add_context(cases, evidence):
    def window(target):
        return range(max(0, target - 2), target + 3)

    wanted = {i for case in cases for i in window(case['row'])}
    last = max(wanted)
    with gzip.open(evidence, 'rt', encoding='utf-8') as stream:
        rows = {}
        for i, line in enumerate(stream):
            if i > last:
                break
            if i in wanted:
                rows[i] = json.loads(line)
    for case in cases:
        target = rows[case['row']]
        if MARKUP.sub(' ', target['text']).strip() != case['text']:
            raise ValueError('Transcript and stored analysis input disagree')
        case['context'] = [dict(relative=i - case['row'], text=MARKUP.sub(' ', rows[i]['text']).strip())
                           for i in window(case['row']) if i in rows and rows[i].get('text')
                           and rows[i]['member'] == target['member']]


def prepare(frequency, work):
    with closing(open_frozen(frequency)) as db:
        binding, total, (name, size, mtime) = frequency_baseline(db)
    source = Path(name)
    info = source.stat()
    if (info.st_size, info.st_mtime_ns) != (size, mtime):
        raise ValueError('Analysis database differs from the input registered for the frequency table')
    with closing(open_frozen(source)) as db:
        shard, source_sha, rows = db.execute(
            "SELECT shard,source_sha,n FROM done WHERE substr(shard,1,6)='71631_' ORDER BY shard LIMIT 1"
        ).fetchone()
        cases = first_batch(db, shard)
    evidence = source.parent.parent / '분석준비_20261115' / shard
    evidence_record = read_json(evidence.with_suffix('.json'))
    if (evidence_record['source_sha256'], evidence_record['rows']) != (source_sha, rows):
        raise ValueError('Transcript shard record does not match the completed analysis')
    add_context(cases, evidence.with_suffix('.jsonl.gz'))
    release = read_json(CATALOG)['releases']['bareun340_20261105']
    groups = dictionary_groups(release, *TARGET)['candidate_groups']
    groups = [dict(group_id=str(group['group_id']), entries=entries) for group in groups
              if (entries := [entry for entry in group['entries'] if entry['pos'] == '명사'])]
    if len(groups) < 2:
        raise ValueError('Expected multiple noun Group IDs')
    work.mkdir(parents=True, exist_ok=True)
    save_json(work / 'batch.json', dict(frequency_binding_sha256=binding, total=total, shard=shard,
                                       dictionary=release['dictionary_release'], groups=groups, cases=cases))
    print(f'Prepared {len(cases)} occurrences and {len(groups)} noun Group IDs. Base frequency: {total:,}.')


def publish(frequency, work):
    sys.path.insert(0, str(ROOT / 'apps/variation_review'))
    from annotation_protocol import proposal_record, request

    batch_path = work / 'batch.json'
    batch = read_json(batch_path)
    with closing(open_frozen(frequency)) as db:
        binding, total, _ = frequency_baseline(db)
    if (binding, total) != (batch['frequency_binding_sha256'], batch['total']):
        raise ValueError('Pilot and current frequency data differ')
    answers = read_json(work / 'decisions.json')
    case_ids = {case['number'] for case in batch['cases']}
    if case_ids != set(range(1, BATCH_SIZE + 1)) or {row['number'] for row in answers} != case_ids:
        raise ValueError('Decision numbers must account for the complete batch')
    if len(answers) != BATCH_SIZE or len({row['occurrence_id'] for row in batch['cases']}) != BATCH_SIZE:
        raise ValueError('Duplicate occurrence or decision')
    by_number = {row['number']: row for row in answers}
    batch_hash = hashlib.sha256(batch_path.read_bytes()).hexdigest()
    records, counts = [], Counter()
    held = 0
    for case in batch['cases']:
        answer = by_number[case['number']]
        if answer['action'] not in {'select_group', 'hold'}:
            raise ValueError('Pilot decisions must either select one Group or hold')
        card = dict(occurrence_id=case['occurrence_id'], content_hash=case['input_sha256'],
                    text=case['text'], target_begin=case['begin'], target_end=case['end'],
                    source=batch['shard'], document=None, alternatives={'after': case['token_analysis']})
        annotation = request(card, batch['groups'], batch_hash, 'group_id_review_v1', batch['dictionary'])
        annotation['input']['context'] = case['context']
        record = proposal_record(json.dumps(answer, ensure_ascii=False), annotation)
        if record['parse_status'] != 'valid':
            raise ValueError(f"Invalid decision {case['number']}: {record['error']}")
        records.append(dict(number=case['number'], request=annotation, proposal=record))
        if answer['action'] == 'select_group':
            counts[answer['group_id']] += 1
        else:
            held += 1
    selected = sum(counts.values())
    if selected + held != BATCH_SIZE or total < BATCH_SIZE:
        raise ValueError('Pilot frequencies do not reconcile')
    summary = dict(schema=SCHEMA, authority='model_proposal', frequency_binding_sha256=binding,
                   unit='morpheme', corpus='aihub', form=TARGET[0], pos=TARGET[1], total=total,
                   dictionary=batch['dictionary'], sample=BATCH_SIZE, selected=selected, hold=held,
                   outside_sample=total - BATCH_SIZE, human_confirmed_by_pilot=0,
                   groups={g['group_id']: counts[g['group_id']] for g in batch['groups']},
                   ledger_sha256=sha(json.dumps(records, ensure_ascii=False, sort_keys=True)))
    save_json(work / 'review_ledger.json', records)
    save_json(frequency.with_name(OVERLAY_NAME), summary)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'publish'))
    parser.add_argument('--work-dir', type=Path, required=True)
    parser.add_argument('--frequency', type=Path, default=FREQUENCY)
    args = parser.parse_args()
    {'prepare': prepare, 'publish': publish}[args.action](args.frequency, args.work_dir)
