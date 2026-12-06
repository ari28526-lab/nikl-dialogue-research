"""Build a compressed, searchable AI Hub research database partitioned by source shard."""

from argparse import ArgumentParser
from array import array
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
from uuid import uuid4
import zlib

from aihub_mal_group_pilot import FREQUENCY, MARKUP
from analysis_release import checked_dictionary, read, sha
from build_aihub_occurrence_lexicon import (
    GIB, MIB, GROUP_STATUS, emit, limit_sqlite, load_keys, paired_evidence, remaining_budget, run_lock, transcript_rows,
)
from build_aihub_urimalsaem_index import FILENAME, binding, metadata
from build_three_corpus_frequency import open_frozen
from frequency_units_v1 import norm, pos
from three_corpus_occurrences import AIHUB_PLAN, CAT, aihub_inputs, aihub_page, dictionary_links, shard_receipts


SCHEMA = 'aihub_research_release.v1'
BLOCK_ROWS = 512
DDL = '''CREATE TABLE blocks(start INTEGER PRIMARY KEY, n INTEGER NOT NULL, data BLOB NOT NULL);
CREATE TABLE postings(form_id INTEGER PRIMARY KEY, n INTEGER NOT NULL, refs BLOB NOT NULL);
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
'''


def json_text(record):
    return json.dumps(record, ensure_ascii=False, separators=(',', ':'))


def row_record(row, original, forms, regional, counts):
    i, status, digest, blob = row
    raw = original.get('text')
    if (status == 'analyzed') != (blob is not None):
        raise ValueError(f'Inconsistent analysis status at row {i}')
    counts['rows'] += 1
    if not blob:
        return [original, status, None, [], []]
    payload = json.loads(zlib.decompress(blob))
    text = payload['input']
    if (hashlib.sha256(text.encode('utf-8')).hexdigest() != digest or not isinstance(raw, str)
            or MARKUP.sub(' ', raw).strip() != text):
        raise ValueError(f'Transcript and original analysis do not match at row {i}')
    ids, targets = [], []
    counts['analyzed_rows'] += 1
    for _, _, _, parts in payload['tokens']:
        for form, tag, begin, length in parts:
            key, groups = forms[norm(form), pos(tag)]
            counts[GROUP_STATUS[groups]] += 1
            if key in regional:
                targets.append((len(ids), begin, length, regional[key]))
            ids.append(key)
    counts['morphemes'] += len(ids)
    counts['region_candidate_morphemes'] += len(targets)
    matched = paired_evidence(text, original.get('standard'), targets)
    for _, entries in matched:
        groups = {group for _, group in entries}
        counts['paired_one_group' if len(groups) == 1 else 'paired_multiple_groups'] += 1
        if len(groups) == 1:
            counts[f'paired_group:{next(iter(groups))}'] += 1
    # Same-text utterances need only one text field. No source or analysis fields are discarded.
    payload['input'] = None if text == raw else text
    return [original, status, payload, ids, matched]


def decode_record(record):
    original, status, analysis, ids, evidence = record
    if analysis is not None and analysis['input'] is None:
        analysis = dict(analysis, input=original['text'])
    return original, status, analysis, ids, evidence


def compressed_refs(values):
    """Pack ordered row/occurrence pairs as row deltas plus in-row ordinals."""
    last = 0
    for i in range(0, len(values), 2):
        current = values[i]
        values[i] -= last
        last = current
    if sys.byteorder != 'little':
        values.byteswap()
    return zlib.compress(values.tobytes(), 1)


def decode_refs(data):
    values = array('I')
    values.frombytes(zlib.decompress(data))
    if sys.byteorder != 'little':
        values.byteswap()
    row = 0
    for i in range(0, len(values), 2):
        row += values[i]
        yield row, values[i + 1]


def stored_record(db, row):
    start, count, data = db.execute('SELECT start,n,data FROM blocks WHERE start<=? ORDER BY start DESC LIMIT 1',
                                    (row,)).fetchone()
    if row >= start + count:
        raise ValueError('Row outside the stored utterance block')
    return decode_record(json.loads(zlib.decompress(data))[row - start])


def write_once(output, path, payload):
    if path.exists():
        if read(path) != payload:
            raise ValueError('Existing manifest does not match finished data')
        return
    temporary = output / 'pending' / f'{uuid4().hex}.json'
    temporary.write_text(json_text(payload) + '\n', encoding='utf-8')
    temporary.rename(path)


def store_lexicon(output, source, digest, cap, floor):
    path = output / FILENAME
    if path.exists():
        if sha(path) != digest:
            raise ValueError('Existing local lexicon copy does not match the registered lexicon')
        return
    if source.stat().st_size + MIB > remaining_budget(output, cap, floor):
        raise OSError('Lexicon copy cannot fit within the remaining storage budget')
    pending = output / 'pending' / f'{uuid4().hex}.lexicon'
    shutil.copyfile(source, pending)
    if sha(pending) != digest:
        raise ValueError('Lexicon copy does not match the registered lexicon')
    pending.rename(path)


def build_part(output, job, core, receipt, upstream, source, forms, regional, cap, floor):
    shard, start, end, region = job
    name = f'{shard}_{start}_{end}.sqlite'
    final = output / name
    contract = dict(core, shard=shard, start=start, end=end, region=region, source_sha256=receipt[1])
    if final.exists():
        with closing(open_frozen(final)) as db:
            saved = metadata(db)
            if saved['contract'] != contract or saved['status'] != 'verified':
                raise ValueError('Cannot reuse a shard with a different source or build contract')
            return name, saved['counts'], True
    remaining = remaining_budget(output, cap, floor)
    pending = output / 'pending' / f'{name}-{uuid4().hex}.building'
    counts, references = Counter(), defaultdict(lambda: array('I'))
    with closing(sqlite3.connect(pending)) as db:
        limit_sqlite(db, remaining)
        db.executescript(DDL)
        records = upstream.execute('SELECT i,status,input_sha,result_zlib FROM morph '
                                   'WHERE shard=? AND i>=? AND i<? ORDER BY i', (shard, start, end))
        originals = transcript_rows(source, shard, receipt, start, end)
        block, block_start = [], start
        for offset, (row, original) in enumerate(zip(records, originals, strict=True), start):
            if row[0] != offset:
                raise ValueError('Missing or out-of-order source row')
            item = row_record(row, original, forms, regional.get(region, {}), counts)
            for ordinal, key in enumerate(item[3]):
                references[key].extend((offset, ordinal))
            block.append(item)
            if len(block) == BLOCK_ROWS or offset == end - 1:
                db.execute('INSERT INTO blocks VALUES(?,?,?)',
                           (block_start, len(block), zlib.compress(json_text(block).encode('utf8'), 1)))
                block, block_start = [], offset + 1
        db.executemany('INSERT INTO postings VALUES(?,?,?)',
                       ((key, len(refs) // 2, compressed_refs(refs)) for key, refs in references.items()))
        saved_rows, = db.execute('SELECT sum(n) FROM blocks').fetchone()
        saved_morphs, = db.execute('SELECT coalesce(sum(n),0) FROM postings').fetchone()
        if (saved_rows, saved_morphs) != (end - start, counts['morphemes']):
            raise ValueError('Indexed rows or positions do not match the materialized records')
        if sum(counts[label] for label in GROUP_STATUS) != saved_morphs:
            raise ValueError('Candidate accounting does not cover every morphology position')
        if db.execute('PRAGMA quick_check').fetchone() != ('ok',):
            raise ValueError('Compressed corpus shard failed its SQLite check')
        db.executemany('INSERT INTO metadata VALUES(?,?)', [(key, json_text(value)) for key, value in
                       dict(status='verified', contract=contract, counts=dict(counts)).items()])
        db.commit()
    pending.rename(final)
    return name, dict(counts), False


def selected_jobs(shards, names, pilot, source):
    jobs = []
    seen = set()
    for shard, (n, _) in shards.items():
        section = names[shard]
        if pilot and section in seen:
            continue
        seen.add(section)
        start = max(0, n // 2 - 2048) if pilot else 0
        end = min(n, start + 4096) if pilot else n
        jobs.append((shard, start, end, section[1]))
    if pilot:
        dictionary = checked_dictionary(read(CAT)['releases']['bareun340_20261105'])
        links = dictionary_links(dictionary, '마을', 'NNG', '강원')
        sample, _ = aihub_page(source, names, '강원', {'말'}, 'NNG', 3, links, True)
        if not sample:
            raise ValueError('Could not recover the known dialect context check')
        shard, center = sample[0]['source'], sample[0]['locator']
        if not any(job[0] == shard and job[1] + 2 <= center < job[2] - 2 for job in jobs):
            jobs.append((shard, max(0, center - 24), min(shards[shard][0], center + 25), '강원'))
    return jobs


def build(output, max_output_mib, pilot, gate, preflight):
    if array('I').itemsize != 4:
        raise ValueError('Posting positions require 32-bit unsigned integers')
    cap = max_output_mib * MIB
    floor = 0 if pilot else 30 * GIB
    lexicon = FREQUENCY.with_name(FILENAME)
    with closing(open_frozen(FREQUENCY)) as frequency:
        source, _, names = aihub_inputs(frequency)
        digest = binding(frequency)
        baseline = frequency.execute("SELECT source_rows,analyzed_rows,morphemes FROM totals WHERE corpus='aihub'").fetchone()
    with closing(open_frozen(source)) as db:
        shards = shard_receipts(db, names, '')
    if sum(row[0] for row in shards.values()) != baseline[0]:
        raise ValueError('Source row denominator differs from the validated frequency release')
    with closing(open_frozen(lexicon)) as db:
        info = metadata(db)
        if (info['scope'], info['status'], info['frequency_binding_sha256']) != ('full', 'verified', digest):
            raise ValueError('Candidate lexicon is not registered to the current frequency release')
    common = dict(schema=SCHEMA, frequency_binding_sha256=digest, lexicon_sha256=sha(lexicon),
                  code_sha256=sha(Path(__file__)), source_catalog_sha256=sha(AIHUB_PLAN))
    if not pilot:
        audit = read(gate) if gate else {}
        if audit.get('status') != 'passed' or audit.get('scope') != 'pilot' or audit.get('contract') != common:
            raise ValueError('A passed independent compact pilot with the same contract is required')
        if audit['projected_gib'] >= max_output_mib / 1024 * .9:
            raise ValueError('The pilot projection is too close to the approved output limit')
    free = shutil.disk_usage(output.anchor).free
    if free < cap + floor:
        raise OSError('The target could not retain its free-space reserve')
    emit(stage='preflight', source_shards=len(shards), source_rows=baseline[0], source_morphemes=baseline[2],
         max_output_mib=max_output_mib, free_gib=round(free / GIB, 2), scope='pilot' if pilot else 'full')
    if preflight:
        return
    scope = 'pilot' if pilot else 'full'
    core = dict(common, scope=scope, max_output_mib=max_output_mib)
    jobs = selected_jobs(shards, names, pilot, source)
    _, forms, regional = load_keys(lexicon)
    output.mkdir(parents=True, exist_ok=True)
    (output / 'pending').mkdir(exist_ok=True)
    cumulative, files = Counter(), []
    with run_lock(output), closing(open_frozen(source)) as db:
        store_lexicon(output, lexicon, common['lexicon_sha256'], cap, floor)
        for job in jobs:
            shard, start, end, _ = job
            emit(stage='shard_started', shard=shard, start=start, end=end)
            name, counts, reused = build_part(output, job, core, shards[shard], db, source, forms, regional, cap, floor)
            cumulative.update(counts)
            files.append(dict(path=name, bytes=(output / name).stat().st_size, rows=counts['rows']))
            emit(stage='shard_verified', shard=shard, reused=reused, completed=len(files), total=len(jobs),
                 rows=cumulative['rows'], morphemes=cumulative['morphemes'])
        if not pilot and tuple(cumulative[k] for k in ('rows', 'analyzed_rows', 'morphemes')) != baseline:
            raise ValueError('Full totals do not reconcile with the input release')
        result = dict(contract=common, scope=scope, status='built', files=files, counts=dict(cumulative),
                      baseline_rows=baseline[0], baseline_morphemes=baseline[2])
        write_once(output, output / 'BUILD_COMPLETE.json', result)
    emit(stage='build_complete', scope=scope, shards=len(files), rows=cumulative['rows'], morphemes=cumulative['morphemes'])


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--max-output-mib', type=int, required=True)
    parser.add_argument('--pilot', action='store_true')
    parser.add_argument('--pilot-gate', type=Path)
    parser.add_argument('--preflight', action='store_true')
    args = parser.parse_args()
    if args.max_output_mib < 16:
        parser.error('The output budget must be at least 16 MiB')
    build(args.output.resolve(), args.max_output_mib, args.pilot, args.pilot_gate, args.preflight)
