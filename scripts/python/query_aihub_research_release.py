"""Search a verified local AI Hub release and retrieve original text, analyses and context."""

from argparse import ArgumentParser
from contextlib import closing
from functools import lru_cache
import json
from pathlib import Path
import sys
import zlib

from analysis_release import read
from build_aihub_research_release import BLOCK_ROWS, decode_record, decode_refs
from build_aihub_urimalsaem_index import FILENAME, metadata
from build_three_corpus_frequency import open_frozen
from frequency_units_v1 import norm, pos


def candidate_rows(db, key):
    return [dict(target_id=target, group_id=group, word=word, pos=tag, sense_type=sense, regions=json.loads(regions),
                 counterpart=counterpart) for target, group, word, tag, sense, regions, counterpart in db.execute('''
        SELECT l.target,l.group_id,l.word,l.pos,l.sense_type,l.regions,l.counterpart FROM candidates c
        JOIN lexicon l USING(target) WHERE c.form_id=? ORDER BY l.group_id,l.target''', (key,))]


def key_rows(dictionary, form, tag, group):
    if group:
        query = '''SELECT DISTINCT f.id FROM forms f JOIN candidates c ON c.form_id=f.id
                  JOIN lexicon l USING(target) WHERE l.group_id=? AND (?='' OR f.form=?) AND (?='' OR f.pos=?)'''
        args = (group, form, form, tag, tag)
    else:
        query = "SELECT id FROM forms WHERE form=? AND (?='' OR pos=?)"
        args = (form, tag, tag)
    return sorted(i for i, in dictionary.execute(query, args))


def record_reader(db, contract):
    @lru_cache(maxsize=4)
    def block(start):
        data, = db.execute('SELECT data FROM blocks WHERE start=?', (start,)).fetchone()
        return json.loads(zlib.decompress(data))

    def get(row):
        start = contract['start'] + (row - contract['start']) // BLOCK_ROWS * BLOCK_ROWS
        return decode_record(block(start)[row - start])

    return get


def same_conversation(get, contract, row, original):
    if contract['shard'].split('_', 1)[0] in {'109', '130'} or not isinstance(original.get('row'), int):
        return []
    result = []
    for other in range(max(contract['start'], row - 2), min(contract['end'], row + 3)):
        if other == row:
            continue
        record = get(other)[0]
        if (record.get('member') == original.get('member')
                and record.get('row') == original['row'] + other - row):
            result.append(dict(relative=other - row, text=record.get('text')))
    return result


def describe(get, candidates_for, contract, row, ordinal=None):
    original, status, analysis, ids, evidence = get(row)
    marks = dict(evidence)
    return dict(shard=contract['shard'], row=row, region=contract['region'], raw_text=original.get('text'),
                original_source=original.get('member'), standard_text=original.get('standard'),
                status=status, analysis=analysis, selected_position=ordinal,
                adjacent=same_conversation(get, contract, row, original),
                entries=[dict(ordinal=i, form_id=key, candidates=candidates_for(key),
                              paired_standard_candidates=marks.get(i, []))
                         for i, key in enumerate(ids) if ordinal is None or ordinal == i])


def search(output, form, tag, group, paired, region, dataset, shard, row, limit):
    audit = read(output / 'VERIFIED.json')
    manifest = read(output / 'BUILD_COMPLETE.json')
    if audit['status'] != 'passed' or audit['contract'] != manifest['contract']:
        raise ValueError('The research database has not passed its independent audit')
    results, form_count = [], 0
    with closing(open_frozen(output / FILENAME)) as dictionary:
        @lru_cache(maxsize=512)
        def candidates_for(key):
            return candidate_rows(dictionary, key)

        keys = key_rows(dictionary, form, tag, group) if form or group else []
        for item in manifest['files']:
            if shard and not item['path'].startswith(shard + '_'):
                continue
            if dataset and item['path'].split('_', 1)[0] != dataset:
                continue
            with closing(open_frozen(output / item['path'])) as db:
                contract = metadata(db)['contract']
                if region and contract['region'] != region:
                    continue
                get = record_reader(db, contract)
                if row is not None:
                    if contract['start'] <= row < contract['end']:
                        return dict(scope=manifest['scope'], sentence=describe(get, candidates_for, contract, row))
                    continue
                for key in keys:
                    posting = db.execute('SELECT n,refs FROM postings WHERE form_id=?', (key,)).fetchone()
                    if posting is None:
                        continue
                    form_count += posting[0]
                    if len(results) >= limit:
                        continue
                    for i, ordinal in decode_refs(posting[1]):
                        if paired:
                            database_evidence = dict(get(i)[4]).get(ordinal, [])
                            if not any(not group or selected_group == group for _, selected_group in database_evidence):
                                continue
                        results.append(describe(get, candidates_for, contract, i, ordinal))
                        if len(results) >= limit:
                            break
    if row is not None:
        raise ValueError('The requested sentence is outside the audited release')
    return dict(scope=manifest['scope'], form_occurrences=form_count, selected_group_is_candidate=bool(group),
                paired_evidence_filter=paired, returned=len(results), results=results)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--form', default='')
    parser.add_argument('--pos', default='')
    parser.add_argument('--group', default='')
    parser.add_argument('--paired-only', action='store_true')
    parser.add_argument('--region', default='')
    parser.add_argument('--dataset', default='')
    parser.add_argument('--shard', default='')
    parser.add_argument('--row', type=int)
    parser.add_argument('--limit', type=int, default=10)
    args = parser.parse_args()
    if (args.row is None and not (args.form or args.group)) or (args.row is not None and not args.shard) or not 1 <= args.limit <= 100:
        parser.error('Choose form or Group ID, or give both source shard and row. Limit must be 1–100.')
    result = search(args.output.resolve(), norm(args.form), pos(args.pos.upper()), args.group, args.paired_only,
                    args.region, args.dataset, args.shard, args.row, args.limit)
    print(json.dumps(result, ensure_ascii=False, indent=2))
