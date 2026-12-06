"""Materialize per-morpheme Urimalsaem links and local dialect evidence for AI Hub."""

from argparse import ArgumentParser
from array import array
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from difflib import SequenceMatcher
import gzip
from itertools import islice
import json
import msvcrt
from pathlib import Path
import shutil
import sqlite3
import sys
from uuid import uuid4
import zlib

from aihub_mal_group_pilot import FREQUENCY, MARKUP
from analysis_release import read, sha
from build_aihub_urimalsaem_index import FILENAME, binding, metadata
from build_three_corpus_frequency import open_frozen
from frequency_units_v1 import norm, pos
from three_corpus_occurrences import aihub_inputs, aihub_page, CAT, dictionary_links, region_matches, shard_receipts
from analysis_release import checked_dictionary


SCHEMA = 'aihub_occurrence_lexicon.v1'
PILOT_ROWS = 256
MIB = 1 << 20
GIB = 1 << 30
GROUP_STATUS = ('unlinked', 'one_group', 'multiple_groups')
DDL = '''CREATE TABLE rows(
    i INTEGER PRIMARY KEY, input_sha BLOB NOT NULL, morphs INTEGER NOT NULL,
    form_ids BLOB NOT NULL, paired_evidence TEXT, status TEXT NOT NULL
);
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
'''


def emit(**event):
    print(json.dumps(event, ensure_ascii=False, sort_keys=True), flush=True)


@contextmanager
def run_lock(output):
    with (output / 'RUN.lock').open('a+b') as stream:
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError('An occurrence build already holds the output lock') from error
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def load_keys(database):
    with closing(open_frozen(database)) as db:
        manifest = metadata(db)
        if (manifest['status'], manifest['scope']) != ('verified', 'full'):
            raise ValueError('Expected the verified full Urimalsaem candidate index')
        forms = {(form, tag): (key, min(n, 2)) for key, form, tag, n in db.execute('''
            SELECT f.id,f.form,f.pos,count(DISTINCT l.group_id)
            FROM forms f LEFT JOIN candidates c ON c.form_id=f.id LEFT JOIN lexicon l USING(target)
            GROUP BY f.id''')}
        regional = defaultdict(lambda: defaultdict(list))
        for key, group, target, locations, standard in db.execute('''
            SELECT c.form_id,l.group_id,l.target,l.regions,l.counterpart
            FROM lexicon l JOIN candidates c USING(target) WHERE l.counterpart!='' '''):
            location = json.loads(locations)
            for name in ('강원', '경상', '전라', '제주', '충청'):
                if not location or any(region_matches(item, name) for item in location):
                    regional[name][key].append((target, group, standard))
    return manifest, forms, regional


def paired_evidence(text, standard, targets):
    if not standard or text == standard or not targets or max(len(text), len(standard)) > 1500:
        return []
    changes = {(a, b): norm(standard[c:d]) for label, a, b, c, d in
               SequenceMatcher(None, text, standard, autojunk=False).get_opcodes() if label == 'replace'}
    evidence = []
    for flat, begin, length, options in targets:
        alternate = changes.get((begin, begin + length))
        matches = sorted({(target, group) for target, group, word in options if word == alternate})
        if matches:
            evidence.append([flat, matches])
    return evidence


def annotation(row, transcript, forms, regional, counts):
    i, status, input_sha, blob = row
    if (status == 'analyzed') != (blob is not None):
        raise ValueError('AI Hub analysis status and stored payload disagree')
    sha_bytes = bytes.fromhex(input_sha)
    if len(sha_bytes) != 32:
        raise ValueError('Unexpected upstream input digest')
    ids = array('I')
    targets = []
    counts['rows'] += 1
    if blob is not None:
        payload = json.loads(zlib.decompress(blob))
        text = payload['input']
        if transcript is not None and MARKUP.sub(' ', transcript['text']).strip() != text:
            raise ValueError(f'Dialect transcript and analyzed input disagree at row {i}')
        counts['analyzed_rows'] += 1
        for _, _, _, parts in payload['tokens']:
            for form, tag, begin, length in parts:
                key, group_count = forms[norm(form), pos(tag)]
                counts[GROUP_STATUS[group_count]] += 1
                if key in regional:
                    targets.append((len(ids), begin, length, regional[key]))
                ids.append(key)
    counts['morphemes'] += len(ids)
    counts['regional_candidate_morphemes'] += len(targets)
    matches = paired_evidence(text, transcript.get('standard'), targets) if targets and transcript else []
    for _, alternatives in matches:
        groups = {group for _, group in alternatives}
        counts['paired_one_group' if len(groups) == 1 else 'paired_multiple_groups'] += 1
        if len(groups) == 1:
            counts[f'paired_group:{next(iter(groups))}'] += 1
    return i, sha_bytes, len(ids), ids.tobytes(), json.dumps(matches) if matches else None, status


def transcript_rows(source, shard, receipt, start, end):
    evidence = source.parent.parent / '분석준비_20261115' / shard
    recorded = read(evidence.with_suffix('.json'))
    if (recorded['rows'], recorded['source_sha256']) != receipt:
        raise ValueError('The dialect transcript manifest does not match the analyzed shard')
    with gzip.open(evidence.with_suffix('.jsonl.gz'), 'rt', encoding='utf-8') as stream:
        for line in islice(stream, start, end):
            yield json.loads(line)


def remaining_budget(output, cap, free_floor):
    used = sum(file.stat().st_size for file in output.rglob('*') if file.is_file())
    usable = min(cap - used, shutil.disk_usage(output).free - free_floor)
    if usable < 16 * MIB:
        raise OSError('Occurrence write budget exhausted before the next shard')
    return usable


def limit_sqlite(db, remaining):
    # Reserve space for a rollback journal at least as large as the main file.
    # The additional margin covers journal headers, receipts and file allocation rounding.
    page_size, = db.execute('PRAGMA page_size').fetchone()
    pages = (remaining - 8 * MIB) // (2 * page_size)
    if pages < 16:
        raise OSError('Insufficient room to open a bounded occurrence shard')
    actual, = db.execute(f'PRAGMA max_page_count={pages}').fetchone()
    if actual != pages:
        raise OSError('Could not set the SQLite write cap')
    db.execute('PRAGMA temp_store=MEMORY')


def build_shard(source, reader, output, job, receipt, forms, regional, identity, cap, free_floor):
    shard, start, end, region = job
    final = output / f'{shard}_{start}_{end}.sqlite'
    expected = dict(identity, shard=shard, start=start, end=end, region=region, source_sha256=receipt[1])
    if final.exists():
        with closing(open_frozen(final)) as db:
            info = metadata(db)
            if info['binding'] != expected or info['status'] != 'verified':
                raise ValueError('Existing occurrence shard has a different binding')
            return info['counts'], True

    budget = remaining_budget(output, cap, free_floor)
    temp = output / 'pending' / f'{shard}_{start}_{end}-{uuid4().hex}.sqlite'
    counts = Counter()
    rows = reader.execute('SELECT i,status,input_sha,result_zlib FROM morph '
                          'WHERE shard=? AND i>=? AND i<? ORDER BY i', (shard, start, end))
    originals = (transcript_rows(source, shard, receipt, start, end) if region
                 else (None for _ in range(start, end)))

    def records():
        for i, (row, transcript) in enumerate(zip(rows, originals, strict=True), start):
            if row[0] != i:
                raise ValueError('Upstream analysis rows are missing or out of order')
            yield annotation(row, transcript, forms, regional.get(region, {}), counts)

    with closing(sqlite3.connect(temp)) as db:
        limit_sqlite(db, budget)
        db.executescript(DDL)
        db.executemany('INSERT INTO rows VALUES(?,?,?,?,?,?)', records())
        n, morphs, verified_width = db.execute('SELECT count(*),sum(morphs),sum(length(form_ids)) FROM rows').fetchone()
        if (n, morphs, verified_width) != (end - start, counts['morphemes'], counts['morphemes'] * 4):
            raise ValueError('Occurrence shard does not account for every indexed position')
        if sum(counts[label] for label in GROUP_STATUS) != morphs or db.execute('PRAGMA quick_check').fetchone() != ('ok',):
            raise ValueError('Invalid occurrence candidate accounting or SQLite integrity')
        db.executemany('INSERT INTO metadata VALUES(?,?)', [
            ('binding', json.dumps(expected, ensure_ascii=False)), ('status', '"verified"'),
            ('counts', json.dumps(dict(counts), ensure_ascii=False)),
        ])
        db.commit()
    temp.rename(final)
    return counts, False


def build(frequency_path, output, pilot, preflight, max_output_mib):
    if array('I').itemsize != 4:
        raise ValueError('Expected four-byte form identifiers')
    index = frequency_path.with_name(FILENAME)
    with closing(open_frozen(frequency_path)) as frequency:
        source, _, regions = aihub_inputs(frequency)
        base_binding = binding(frequency)
        baseline = frequency.execute("SELECT source_rows,analyzed_rows,morphemes FROM totals WHERE corpus='aihub'").fetchone()
    with closing(open_frozen(index)) as db:
        inventory = metadata(db)
        if (inventory['frequency_binding_sha256'], inventory['scope'], inventory['status']) != (base_binding, 'full', 'verified'):
            raise ValueError('The source analysis and full candidate index use different frequency releases')
    with closing(open_frozen(source)) as db:
        shards = shard_receipts(db, regions, '')
        if sum(receipt[0] for receipt in shards.values()) != baseline[0]:
            raise ValueError('Completed analysis rows and frequency baseline disagree')
    disk = shutil.disk_usage(output.anchor)
    free_floor = 0 if pilot else 30 * GIB
    cap = max_output_mib * MIB
    if disk.free < cap + free_floor:
        raise OSError('The output cap and required free-space reserve exceed available space')
    emit(stage='preflight', mode='pilot' if pilot else 'full', source_shards=len(shards),
         source_rows=baseline[0], expected_morphemes=baseline[2], free_gib=round(disk.free / GIB, 2),
         max_output_mib=max_output_mib, minimum_free_gib=free_floor // GIB)
    if preflight:
        return

    jobs = []
    seen_sections = set()
    for shard, (n, _) in shards.items():
        section = regions[shard]
        if not pilot or section not in seen_sections:
            jobs.append((shard, 0, min(n, PILOT_ROWS) if pilot else n, section[1]))
            seen_sections.add(section)
    if pilot:
        dictionary = checked_dictionary(read(CAT)['releases']['bareun340_20261105'])
        links = dictionary_links(dictionary, '마을', 'NNG', '강원')
        paired, _ = aihub_page(source, regions, '강원', {'말'}, 'NNG', 3, links, True)
        if not paired:
            raise ValueError('Known regional dialect evidence sample could not be loaded')
        sample = paired[0]
        shard, i = sample['source'], sample['locator']
        jobs.append((shard, max(0, i - 12), min(shards[shard][0], i + 13), '강원'))

    _, forms, regional = load_keys(index)
    identity = dict(schema=SCHEMA, lexicon_sha256=sha(index), frequency_binding_sha256=base_binding,
                    program_sha256=sha(Path(__file__)), byteorder=sys.byteorder,
                    scope='pilot' if pilot else 'full', max_output_mib=max_output_mib)
    output.mkdir(parents=True, exist_ok=True)
    (output / 'pending').mkdir(exist_ok=True)
    cumulative = Counter()
    with run_lock(output), closing(open_frozen(source)) as db:
        for job in jobs:
            emit(stage='shard_started', shard=job[0], start=job[1], end=job[2])
            counts, reused = build_shard(source, db, output, job, shards[job[0]], forms, regional, identity,
                                         cap, free_floor)
            cumulative.update(counts)
            emit(stage='shard_verified', shard=job[0], end=job[2], reused=reused,
                 rows=cumulative['rows'], morphemes=cumulative['morphemes'])
        if not pilot and tuple(cumulative[k] for k in ('rows', 'analyzed_rows', 'morphemes')) != baseline:
            raise ValueError('Full occurrence totals do not match the frequency baseline')
        final = dict(binding=identity, status='verified', shards=len(jobs), counts=dict(cumulative))
        receipt = output / 'VERIFIED.json'
        if receipt.exists():
            if read(receipt) != final:
                raise ValueError('Existing final verification differs')
        else:
            temp = output / 'pending' / f'final-{uuid4().hex}.json'
            temp.write_text(json.dumps(final, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
            temp.rename(receipt)
    emit(stage='verified', **final)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--frequency', type=Path, default=FREQUENCY)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--pilot', action='store_true')
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--max-output-mib', type=int, required=True)
    args = parser.parse_args()
    if args.max_output_mib < 16:
        parser.error('--max-output-mib must be at least 16')
    build(args.frequency, args.output.resolve(), args.pilot, args.preflight, args.max_output_mib)
