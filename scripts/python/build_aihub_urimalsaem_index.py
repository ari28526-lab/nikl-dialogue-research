"""Publish a read-only AI Hub form/POS to Urimalsaem candidate index."""

from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import zlib

from aihub_mal_group_pilot import FREQUENCY, frequency_manifest
from analysis_release import checked_dictionary, read
from build_three_corpus_frequency import frozen_uri, open_frozen
from three_corpus_occurrences import CAT, DA_POS, POS, dialect_reference


FILENAME = 'aihub_urimalsaem.sqlite'
SCHEMA = 'aihub_urimalsaem_candidates.v1'
PILOT_FORMS = ('말', '마을', '마늘', '말씀', '눈', '배', '가', '있', '먹', '그', '빨리', 'ㅏ')

DDL = '''
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE forms (
    id INTEGER PRIMARY KEY, form TEXT NOT NULL, pos TEXT NOT NULL, frequency INTEGER NOT NULL,
    UNIQUE(form, pos)
);
CREATE TABLE candidates (form_id INTEGER NOT NULL, target TEXT NOT NULL, PRIMARY KEY(form_id,target)) WITHOUT ROWID;
CREATE TABLE lexicon (
    target TEXT PRIMARY KEY, group_id TEXT NOT NULL, lemma TEXT NOT NULL, word TEXT NOT NULL,
    pos TEXT NOT NULL, definition TEXT NOT NULL, sense_type TEXT NOT NULL,
    regions TEXT NOT NULL, counterpart TEXT NOT NULL
) WITHOUT ROWID;
'''


def binding(frequency):
    stamp, _ = frequency_manifest(frequency)
    return sha256(stamp.encode('utf-8')).hexdigest()


def metadata(db):
    return {key: json.loads(value) for key, value in db.execute('SELECT key,value FROM metadata')}


def coverage(db):
    total_forms, total_tokens = db.execute(
        'SELECT count(*),coalesce(sum(frequency),0) FROM forms'
    ).fetchone()
    covered_forms, covered_tokens = db.execute('''SELECT count(*),coalesce(sum(frequency),0) FROM forms f
        WHERE EXISTS (SELECT 1 FROM candidates c WHERE c.form_id=f.id)''').fetchone()
    return dict(forms=total_forms, occurrences=total_tokens, linked_forms=covered_forms,
                linked_occurrences=covered_tokens, unlinked_forms=total_forms-covered_forms,
                unlinked_occurrences=total_tokens-covered_tokens,
                candidate_links=db.execute('SELECT count(*) FROM candidates').fetchone()[0],
                dictionary_entries=db.execute('SELECT count(*) FROM lexicon').fetchone()[0],
                dialect_entries=db.execute("SELECT count(*) FROM lexicon WHERE sense_type='방언'").fetchone()[0])


def validate(db, frequency, scope, coverage_data):
    clause, args = scope
    expected = db.execute('SELECT count(*),sum(frequency) FROM freq.entries '
                          "WHERE corpus='aihub' AND unit='morpheme'" + clause, args).fetchone()
    if expected != (coverage_data['forms'], coverage_data['occurrences']):
        raise ValueError('AI Hub candidate keys do not match the frequency table')
    if not clause and expected[1] != frequency.execute(
        "SELECT morphemes FROM totals WHERE corpus='aihub'"
    ).fetchone()[0]:
        raise ValueError('AI Hub total morphemes do not reconcile')
    different = db.execute('''SELECT 1 FROM forms f LEFT JOIN freq.entries e
        ON e.corpus='aihub' AND e.unit='morpheme' AND e.form=f.form AND e.pos=f.pos
        WHERE e.form IS NULL OR f.frequency != e.frequency LIMIT 1''').fetchone()
    invalid_link = db.execute('''SELECT 1 FROM candidates c LEFT JOIN forms f ON f.id=c.form_id
        LEFT JOIN lexicon l USING(target) LEFT JOIN mapping m ON m.pos=f.pos AND m.lex_pos=l.pos
        WHERE f.id IS NULL OR l.target IS NULL OR m.pos IS NULL
           OR (l.lemma!=f.form AND NOT (m.allow_da AND l.lemma=f.form||'다')) LIMIT 1''').fetchone()
    if different or invalid_link or db.execute('PRAGMA main.integrity_check').fetchone() != ('ok',):
        raise ValueError('Invalid candidate link, frequency, or database integrity')
    for group, region, standard in (('305077', '강원', '마을'), ('305079', '경남', '마늘')):
        result = db.execute('''SELECT l.sense_type,l.regions,l.counterpart FROM forms f
            JOIN candidates c ON c.form_id=f.id JOIN lexicon l USING(target)
            WHERE f.form='말' AND f.pos='NNG' AND l.group_id=?''', (group,)).fetchone()
        if not result or result[0] != '방언' or region not in json.loads(result[1]) or result[2] != standard:
            raise ValueError('Expected known dialect links to survive the index build')


def build(frequency_path, output, pilot):
    if output.exists():
        raise FileExistsError(f'Candidate index already exists: {output.name}')
    release = read(CAT)['releases']['bareun340_20261105']
    dictionary = checked_dictionary(release)
    output.parent.mkdir(parents=True, exist_ok=True)
    with closing(open_frozen(frequency_path)) as frequency, TemporaryDirectory(dir=output.parent) as staging:
        info = dict(schema=SCHEMA, frequency_binding_sha256=binding(frequency),
                    dictionary=release['dictionary_release'], dictionary_sha256=release['dictionary_sha256'],
                    scope='pilot' if pilot else 'full', authority='dictionary_candidates')
        building = Path(staging) / FILENAME
        with closing(sqlite3.connect(building.as_uri() + '?mode=rwc', uri=True)) as db:
            db.executescript(DDL)
            db.execute('ATTACH DATABASE ? AS freq', (frozen_uri(frequency_path),))
            db.execute('ATTACH DATABASE ? AS dictionary', (frozen_uri(dictionary),))
            db.execute('''CREATE TEMP TABLE mapping(pos TEXT,lex_pos TEXT,allow_da INTEGER,
                          PRIMARY KEY(pos,lex_pos)) WITHOUT ROWID''')
            db.executemany('INSERT INTO mapping VALUES(?,?,?)',
                           ((tag, label, tag in DA_POS) for tag, labels in POS.items() for label in labels))
            args = PILOT_FORMS if pilot else ()
            clause = ' AND form IN (' + ','.join('?' for _ in args) + ')' if pilot else ''
            db.execute('INSERT INTO forms(form,pos,frequency) SELECT form,pos,frequency FROM freq.entries '
                       "WHERE corpus='aihub' AND unit='morpheme'" + clause, args)
            print('Loaded AI Hub frequency keys.', flush=True)
            db.execute('''INSERT OR IGNORE INTO candidates
                SELECT f.id,d.target FROM forms f JOIN mapping m ON m.pos=f.pos
                CROSS JOIN dictionary.entries d ON d.lemma=f.form AND d.pos=m.lex_pos''')
            db.execute('''INSERT OR IGNORE INTO candidates
                SELECT f.id,d.target FROM forms f JOIN mapping m ON m.pos=f.pos
                CROSS JOIN dictionary.entries d ON d.lemma=f.form||'다' AND d.pos=m.lex_pos
                WHERE m.allow_da=1 AND substr(f.form,-1)!='다' ''')
            print('Matched spellings and parts of speech.', flush=True)

            def entries():
                for target, group, lemma, word, pos, definition, raw in db.execute('''
                    SELECT d.target,d.group_id,d.lemma,d.word,d.pos,d.definition,d.raw
                    FROM (SELECT DISTINCT target FROM candidates) c
                    JOIN dictionary.entries d USING(target)'''):
                    sense = json.loads(zlib.decompress(raw))['senseinfo']
                    sense_type = sense.get('type', '')
                    locations = [row['region'] for row in sense.get('region_info', []) if row.get('region')]
                    counterpart = dialect_reference(definition) if sense_type == '방언' else ''
                    yield target, group, lemma, word, pos, definition, sense_type, json.dumps(locations, ensure_ascii=False), counterpart

            db.executemany('INSERT INTO lexicon VALUES(?,?,?,?,?,?,?,?,?)', entries())
            db.execute("CREATE INDEX dialect_counterpart ON lexicon(counterpart,lemma) WHERE counterpart!=''")
            status = coverage(db)
            validate(db, frequency, (clause, args), status)
            info.update(status='verified', **status)
            db.executemany('INSERT INTO metadata VALUES(?,?)',
                           ((key, json.dumps(value, ensure_ascii=False)) for key, value in info.items()))
            db.commit()
        building.rename(output)
    print(json.dumps(info, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--frequency', type=Path, default=FREQUENCY)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--pilot', action='store_true')
    args = parser.parse_args()
    build(args.frequency, args.output.resolve(), args.pilot)
