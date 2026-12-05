"""Build comparable, sense-collapsed frequency tables from saved Bareun analyses."""
import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import closing
from functools import lru_cache
import json
from pathlib import Path
import sqlite3
import zlib

from frequency_units_v1 import lexical_words, norm, pos


UNITS = ('morpheme', 'word', 'surface_eojeol')
B2_TOTALS = {'seoul': 406349, 'modu': 52086207}
AIHUB_TOTAL = (70, 20651809)
CHUNK_ROWS = 120000
SCHEMA = '''
CREATE TABLE IF NOT EXISTS entries (
    corpus TEXT, unit TEXT, form TEXT, pos TEXT, frequency INTEGER NOT NULL,
    composed_frequency INTEGER NOT NULL CHECK(composed_frequency BETWEEN 0 AND frequency),
    PRIMARY KEY(corpus, unit, form, pos)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS completed (
    corpus TEXT, part TEXT, source_rows INTEGER, analyzed_rows INTEGER,
    morphemes INTEGER, words INTEGER, composed_words INTEGER, eojeols INTEGER,
    PRIMARY KEY(corpus, part)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE VIEW IF NOT EXISTS totals AS
SELECT corpus, SUM(source_rows) AS source_rows, SUM(analyzed_rows) AS analyzed_rows,
       SUM(morphemes) AS morphemes, SUM(words) AS words,
       SUM(composed_words) AS composed_words, SUM(eojeols) AS eojeols
FROM completed GROUP BY corpus;
CREATE VIEW IF NOT EXISTS dictionary AS
SELECT e.*, CASE e.unit WHEN 'morpheme' THEN t.morphemes WHEN 'word' THEN t.words
           WHEN 'surface_eojeol' THEN t.eojeols END AS denominator,
       1000000.0 * e.frequency / CASE e.unit WHEN 'morpheme' THEN t.morphemes
           WHEN 'word' THEN t.words WHEN 'surface_eojeol' THEN t.eojeols END AS per_million
FROM entries e JOIN totals t USING(corpus);
'''
UPSERT = '''INSERT INTO entries VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT(corpus, unit, form, pos) DO UPDATE SET
frequency=frequency+excluded.frequency,
composed_frequency=composed_frequency+excluded.composed_frequency'''


def open_frozen(path):
    return sqlite3.connect(frozen_uri(path), uri=True)


def frozen_uri(path):
    wal = path.with_name(path.name + '-wal')
    if not path.is_file() or (wal.exists() and wal.stat().st_size):
        raise ValueError(f'Expected a frozen SQLite database with no pending WAL: {path.name}')
    return path.resolve().as_uri() + '?mode=ro&immutable=1'


@lru_cache(maxsize=131072)
def project_token(parts):
    morphs = tuple((norm(form), pos(tag)) for form, tag in parts)
    words = tuple((word, tag, quality == 'tag_based_lexical_composition')
                  for word, tag, _, quality, _ in lexical_words(
                      [{'lemma': form, 'pos': tag} for form, tag in parts]))
    return morphs, words


@lru_cache(maxsize=32768)
def decode_small(blob):
    return decode(blob)


def decode(blob):
    payload = json.loads(zlib.decompress(blob))
    eojeols = tuple(payload['input'].split())
    tokens = tuple(project_token(tuple((part[0], part[1]) for part in parts))
                   for _, _, _, parts in payload['tokens'])
    return eojeols, tokens


def aihub_part(source, shard, start, length):
    morphs, words, composed, eojeols = Counter(), Counter(), Counter(), Counter()
    rows = analyzed = 0
    query = 'SELECT i,status,result_zlib FROM morph WHERE shard=? AND i>=? AND i<? ORDER BY i'
    for index, status, blob in source.execute(query, (shard, start, start + length)):
        if index != start + rows or (status == 'analyzed') != (blob is not None):
            raise ValueError('AI Hub row continuity or payload status mismatch')
        rows += 1
        if blob is None:
            continue
        analyzed += 1
        surface, tokens = decode_small(blob) if len(blob) <= 384 else decode(blob)
        eojeols.update(surface)
        for observed, lexical in tokens:
            morphs.update(observed)
            for form, tag, combined in lexical:
                words[form, tag] += 1
                if combined:
                    composed[form, tag] += 1
    counts = (rows, analyzed, sum(morphs.values()), sum(words.values()),
              sum(composed.values()), sum(eojeols.values()))

    def records():
        for (form, tag), count in morphs.items():
            yield 'aihub', 'morpheme', form, tag, count, 0
        for (form, tag), count in words.items():
            yield 'aihub', 'word', form, tag, count, composed[form, tag]
        for form, count in eojeols.items():
            yield 'aihub', 'surface_eojeol', form, '', count, 0

    return counts, records()


def import_b2(target, corpus):
    with target:
        for unit in UNITS:
            mode = 'surface' if unit == 'surface_eojeol' else 'collapsed'
            target.execute('''INSERT INTO entries
                SELECT corpus,unit,json_extract(base_key,'$[0]'),COALESCE(json_extract(base_key,'$[1]'),''),
                       SUM(frequency),SUM(CASE WHEN unit='word' AND quality='tag_based_lexical_composition'
                                              THEN frequency ELSE 0 END)
                FROM b2.frequencies WHERE corpus=? AND unit=? AND mode=?
                GROUP BY 1,2,3,4''', (corpus, unit, mode))
        summaries = list(target.execute('SELECT unit,SUM(frequency),SUM(composed_frequency) '
                                        'FROM entries WHERE corpus=? GROUP BY unit', (corpus,)))
        counts = {unit: count for unit, count, _ in summaries}
        if counts.get('morpheme') != B2_TOTALS[corpus] or not all(counts.get(u) for u in UNITS):
            raise ValueError(f'{corpus} B2 source totals disagree with the audited release')
        target.execute('INSERT INTO completed VALUES (?,?,?,?,?,?,?,?)',
                       (corpus, 'bareun33_b2', None, None, counts['morpheme'], counts['word'],
                        sum(composed for _, _, composed in summaries), counts['surface_eojeol']))


def count_chunk(path, shard, start, length):
    with closing(open_frozen(path)) as db:
        counts, records = aihub_part(db, shard, start, length)
        if counts[0] != length:
            raise ValueError(f'Incomplete AI Hub row range: {shard}:{start}')
        return counts, list(records)


def count_aihub(target, args, shards, completed):
    all_chunks = [(shard, start, min(CHUNK_ROWS, length - start))
                  for shard, count in shards
                  for length in [min(count, args.pilot) if args.pilot else count]
                  for start in range(0, length, CHUNK_ROWS)]
    pending_chunks = [(shard, start, length) for shard, start, length in all_chunks
                      if ('aihub', f'{shard}:{start}') not in completed]
    done = len(all_chunks) - len(pending_chunks)
    jobs = iter(pending_chunks)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        pending = {pool.submit(count_chunk, args.aihub, *job): job
                   for job in (next(jobs, None) for _ in range(args.workers)) if job is not None}
        while pending:
            ready, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in ready:
                shard, start, _ = pending.pop(future)
                counts, records = future.result()
                with target:
                    target.executemany(UPSERT, records)
                    target.execute('INSERT INTO completed VALUES (?,?,?,?,?,?,?,?)',
                                   ('aihub', f'{shard}:{start}', *counts))
                done += 1
                print(f'AI Hub {done}/{len(all_chunks)} {shard}:{start}: {counts}', flush=True)
                job = next(jobs, None)
                if job is not None:
                    pending[pool.submit(count_chunk, args.aihub, *job)] = job
    expected_rows = sum(length for _, _, length in all_chunks)
    observed_rows = target.execute("SELECT source_rows FROM totals WHERE corpus='aihub'").fetchone()
    if observed_rows != (expected_rows,):
        raise ValueError('AI Hub completed chunks do not sum to the expected range')


def bind(target, inputs, pilot):
    fingerprint = {'schema': 1, 'pilot': pilot, 'files': [
        [str(path.resolve()), path.stat().st_size, path.stat().st_mtime_ns] for path in inputs]}
    stamp = json.dumps(fingerprint, ensure_ascii=False)
    existing = target.execute("SELECT value FROM metadata WHERE key='build_binding'").fetchone()
    if existing and existing[0] != stamp:
        raise ValueError('Output is bound to different inputs or pilot settings')
    with target:
        target.execute("INSERT OR IGNORE INTO metadata VALUES ('build_binding',?)", (stamp,))
    return stamp


def verify(target):
    for corpus, _, _, morphs, words, composed, eojeols in target.execute('SELECT * FROM totals'):
        expected = dict(zip(UNITS, (morphs, words, eojeols)))
        rows = target.execute('''SELECT unit,SUM(frequency),SUM(composed_frequency)
                                 FROM entries WHERE corpus=? GROUP BY unit''', (corpus,))
        actual = {unit: count for unit, count, _ in rows}
        actual_composed = target.execute('SELECT SUM(composed_frequency) FROM entries WHERE corpus=?',
                                         (corpus,)).fetchone()[0]
        if actual != expected or actual_composed != composed:
            raise ValueError(f'Entry totals do not match completed parts: {corpus}')
    if target.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise ValueError('SQLite integrity check failed')


def build(args):
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with closing(open_frozen(args.b2)) as b2, closing(open_frozen(args.aihub)) as aihub, \
            closing(sqlite3.connect(args.output, timeout=1, uri=True)) as target:
        target.execute('PRAGMA locking_mode=EXCLUSIVE')
        target.executescript(SCHEMA)
        if target.execute('SELECT COUNT(*) FROM completed').fetchone()[0]:
            print('resuming existing output', flush=True)
        inputs = (args.b2, args.aihub, Path(__file__), Path(__file__).with_name('frequency_units_v1.py'))
        stamp = bind(target, inputs, args.pilot)
        shards = aihub.execute('SELECT shard,n FROM done ORDER BY shard').fetchall()
        if (len(shards), sum(count for _, count in shards)) != AIHUB_TOTAL:
            raise ValueError('AI Hub completion receipt totals differ from the verified backup')
        if b2.execute('SELECT COUNT(*) FROM sources').fetchone()[0] != 17396:
            raise ValueError('B2 source count differs from the independent audit')
        completed = set(target.execute('SELECT corpus,part FROM completed'))
        target.execute('ATTACH DATABASE ? AS b2', (frozen_uri(args.b2),))
        for corpus in B2_TOTALS:
            if (corpus, 'bareun33_b2') not in completed:
                import_b2(target, corpus)
                print(corpus, 'B2 import complete', flush=True)
        target.execute('DETACH DATABASE b2')
        if args.pilot:
            shards = shards[::max(1, len(shards)//3)][:3]
        count_aihub(target, args, shards, completed)
        if bind(target, inputs, args.pilot) != stamp:
            raise ValueError('Inputs changed during the build')
        verify(target)
        with target:
            target.execute('''CREATE INDEX IF NOT EXISTS entry_rank
                              ON entries(corpus,unit,frequency DESC,form,pos)''')
            target.execute('''CREATE INDEX IF NOT EXISTS entry_form ON entries(form,unit,pos,corpus)''')
            target.execute("INSERT OR REPLACE INTO metadata VALUES ('status',?)",
                           ('pilot_verified' if args.pilot else 'verified',))
        print(json.dumps(list(target.execute('SELECT * FROM totals')), ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--b2', type=Path, required=True)
    parser.add_argument('--aihub', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--pilot', type=int, default=0, help='Limit AI Hub to this many rows from each of three shards')
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=3)
    args = parser.parse_args()
    if args.pilot < 0:
        parser.error('--pilot cannot be negative')
    if args.output.resolve() in {args.b2.resolve(), args.aihub.resolve()}:
        parser.error('output must be different from the input databases')
    build(args)


if __name__ == '__main__':
    main()
