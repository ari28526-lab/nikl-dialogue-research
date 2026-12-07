"""Materialize reviewed sense candidates and denominators without changing corpus frequencies."""

from argparse import ArgumentParser
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from build_three_corpus_frequency import open_frozen


SCHEMA = '''
CREATE TABLE reviews (
    corpus TEXT NOT NULL, form TEXT NOT NULL, pos TEXT NOT NULL,
    occurrence_id TEXT PRIMARY KEY, region TEXT, dataset TEXT,
    status TEXT NOT NULL, research_group TEXT, model_group TEXT,
    previous_group TEXT, evidence TEXT NOT NULL, split_candidate TEXT,
    CHECK(status IN ('prior_confirmed','context_supported','proposed_change','hold_context','hold_form','hold_figurative')),
    CHECK((research_group IS NOT NULL) = (status IN ('prior_confirmed','context_supported','proposed_change')))
);
CREATE TABLE form_totals (
    corpus TEXT NOT NULL, form TEXT NOT NULL, pos TEXT NOT NULL,
    baseline_occurrences INTEGER NOT NULL,
    PRIMARY KEY (corpus,form,pos)
) WITHOUT ROWID;
CREATE VIEW sample_coverage AS
    SELECT r.corpus,r.form,r.pos,t.baseline_occurrences,COUNT(*) AS reviewed_occurrences,
        SUM(r.status='prior_confirmed') AS prior_confirmed,
        SUM(r.status='context_supported') AS context_supported,
        SUM(r.status='proposed_change') AS proposed_changes,
        SUM(r.research_group IS NULL) AS held
    FROM reviews r JOIN form_totals t USING(corpus,form,pos) GROUP BY r.corpus,r.form,r.pos;
CREATE VIEW group_review_counts AS
    SELECT corpus,form,pos,research_group AS group_id,
        SUM(status='prior_confirmed') AS prior_confirmed,
        SUM(status='context_supported') AS context_supported,
        SUM(status='proposed_change') AS proposed_changes
    FROM reviews WHERE research_group IS NOT NULL GROUP BY corpus,form,pos,research_group;
CREATE VIEW aihub_group_review_counts AS
    SELECT dataset,region,form,pos,research_group AS group_id,
        SUM(status='prior_confirmed') AS prior_confirmed,
        SUM(status='context_supported') AS context_supported,
        SUM(status='proposed_change') AS proposed_changes
    FROM reviews WHERE corpus='aihub' AND research_group IS NOT NULL
    GROUP BY dataset,region,form,pos,research_group;
CREATE TABLE metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL);
'''


def build(ledger, baseline, output):
    rows = json.loads(ledger.read_text(encoding='utf-8'))['cases']
    if not rows or output.exists():
        raise ValueError('A nonempty ledger and a new output are required')
    fields = ('corpus', 'form', 'pos', 'occurrence_id', 'region', 'dataset', 'status', 'research_group',
              'model_group', 'previous_group', 'evidence', 'split_candidate')
    stage = output.with_suffix('.building.sqlite')
    if stage.exists():
        raise FileExistsError(stage)
    with closing(sqlite3.connect(stage)) as out, closing(open_frozen(baseline)) as frequency:
        if frequency.execute("SELECT value FROM metadata WHERE key='status'").fetchone() != ('verified',):
            raise ValueError('A verified baseline frequency database is required')
        out.executescript(SCHEMA)
        with out:
            out.executemany('INSERT INTO reviews VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                            (tuple(row[key] for key in fields) for row in rows))
            for corpus, form, pos in out.execute('SELECT DISTINCT corpus,form,pos FROM reviews'):
                total = frequency.execute('''SELECT frequency FROM entries WHERE corpus=? AND unit='morpheme'
                                             AND form=? AND pos=?''', (corpus,form,pos)).fetchone()
                if total is None:
                    raise ValueError(f'Missing baseline denominator: {corpus}/{form}/{pos}')
                out.execute('INSERT INTO form_totals VALUES (?,?,?,?)', (corpus,form,pos,total[0]))
            out.executemany('INSERT INTO metadata VALUES (?,?)', [
                ('scope','purposive_occurrence_review_only'), ('dictionary_release','2026-11-03'),
                ('authority','context_evidence_and_proposals_non_gold'),
                ('counting','one row per original occurrence; split candidates do not add occurrences'),
            ])
            if out.execute('SELECT 1 FROM sample_coverage WHERE reviewed_occurrences>baseline_occurrences').fetchone():
                raise ValueError('Reviewed occurrences exceed the baseline')
        if out.execute('PRAGMA integrity_check').fetchone() != ('ok',):
            raise ValueError('SQLite integrity check failed')
    stage.rename(output)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('ledger', type=Path)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    build(args.ledger, args.baseline, args.output)
