"""Preserve the existing B2 machine-linked Group ID counts in the frequency dictionary."""
from argparse import ArgumentParser
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from build_three_corpus_frequency import frozen_uri


def add_groups(path, b2):
    with closing(sqlite3.connect(path, uri=True)) as db:
        binding = db.execute("SELECT value FROM metadata WHERE key='build_binding'").fetchone()
        source = [str(b2.resolve()), b2.stat().st_size, b2.stat().st_mtime_ns]
        if not binding or json.loads(binding[0])['files'][0] != source:
            raise ValueError('B2 source differs from the source used for the dictionary')
        if db.execute("SELECT value FROM metadata WHERE key='status'").fetchone() not in {
                ('verified',), ('pilot_verified',)}:
            raise ValueError('Finish verifying the dictionary before importing Group ID counts')
        db.execute('ATTACH DATABASE ? AS b2', (frozen_uri(b2),))
        with db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('''CREATE TABLE IF NOT EXISTS group_counts (
                corpus TEXT, unit TEXT, form TEXT, pos TEXT, group_id TEXT,
                frequency INTEGER NOT NULL CHECK(frequency>0),
                PRIMARY KEY(form,unit,pos,corpus,group_id)
            ) WITHOUT ROWID''')
            db.execute('DELETE FROM group_counts')
            for corpus in ('seoul', 'modu'):
                for unit in ('morpheme', 'word'):
                    args = (corpus, unit)
                    db.execute('''INSERT INTO group_counts
                        SELECT corpus,unit,json_extract(base_key,'$[0]'),json_extract(base_key,'$[1]'),
                               substr(semantic_key,8),SUM(frequency)
                        FROM b2.frequencies WHERE corpus=? AND unit=? AND mode='split'
                            AND quality='machine_link' AND semantic_key LIKE 'urimal:%'
                        GROUP BY 1,2,3,4,5''', args)
                    source_total = db.execute('''SELECT SUM(frequency) FROM b2.frequencies
                        WHERE corpus=? AND unit=? AND mode='split' AND quality='machine_link' ''', args).fetchone()
                    target_total = db.execute('''SELECT SUM(frequency) FROM group_counts
                        WHERE corpus=? AND unit=?''', args).fetchone()
                    if source_total != target_total:
                        raise ValueError('Existing B2 group count totals disagree')
            excess = db.execute('''WITH sums AS (
                SELECT corpus,unit,form,pos,SUM(frequency) AS n
                FROM group_counts GROUP BY form,unit,pos,corpus)
                SELECT 1 FROM sums s LEFT JOIN entries e USING(corpus,unit,form,pos)
                WHERE e.frequency IS NULL OR s.n>e.frequency LIMIT 1''').fetchone()
            if excess:
                raise ValueError('Group counts exceed the corresponding total')
            db.execute("INSERT OR REPLACE INTO metadata VALUES ('group_counts','bareun33_b2_machine_links')")
        print(db.execute('SELECT corpus,unit,COUNT(*),SUM(frequency) FROM group_counts GROUP BY corpus,unit').fetchall())


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--b2', type=Path, required=True)
    args = parser.parse_args()
    if not args.database.is_file() or args.database.resolve() == args.b2.resolve():
        parser.error('Expected an existing derived frequency database')
    add_groups(args.database, args.b2)


if __name__ == '__main__':
    main()
