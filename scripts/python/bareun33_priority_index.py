"""Offline SQLite ordering index; no API calls or semantic decisions.

Accept one bounded, verified source at a time. Caller must verify parent/source
receipts before ingestion. This is a preparation component, not a production
runner. Frozen context bodies stay in their original plans.
"""
import hashlib
import json
from fractions import Fraction
from pathlib import Path
import sqlite3

from bareun33_residual_priority import CONFLICTS


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':')).encode()).hexdigest()


class PriorityIndex:
    def __init__(self, path, contract):
        self.db = sqlite3.connect(path, timeout=0)
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('PRAGMA temp_store=FILE')
        self.db.execute('PRAGMA cache_size=-8192')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,sha TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,source TEXT NOT NULL
            REFERENCES sources(id),sha TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS targets(id TEXT PRIMARY KEY,job TEXT NOT NULL
            REFERENCES jobs(id),lemma TEXT NOT NULL,pos TEXT NOT NULL,
            priority TEXT NOT NULL,conflict INTEGER NOT NULL);
          CREATE INDEX IF NOT EXISTS target_lexeme ON targets(priority,lemma,pos);
          CREATE INDEX IF NOT EXISTS target_job ON targets(job);
        ''')
        binding = digest(dict(contract=contract, schema=1,
                             code=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                             conflicts=sorted(CONFLICTS)))
        old = self.db.execute("SELECT value FROM meta WHERE key='binding'").fetchone()
        if old and old[0] != binding:
            self.db.close()
            raise ValueError('index_contract_or_code_changed')
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO meta VALUES('binding',?)", (binding,))

    def close(self):
        self.db.close()

    def ingest(self, source_id, source_sha, jobs, targets, statuses, max_records=100000):
        if len(jobs)+len(targets) > max_records:
            raise ValueError('source_bound_exceeded')
        byid = {t['target_id']: t for t in targets}
        owners = [tid for j in jobs for tid in j['target_ids']]
        if (len(byid) != len(targets) or len(set(owners)) != len(owners)
                or set(owners) != set(byid) or set(statuses) != set(byid)
                or len({j['request_id'] for j in jobs}) != len(jobs)):
            raise ValueError('source_identity_or_ownership')
        if any(not j['target_ids'] for j in jobs):
            raise ValueError('empty_job')
        if any(t['priority'] not in {'primary', 'dialect_later'} for t in targets):
            raise ValueError('unknown_target_priority')
        binding = digest([source_sha, jobs, targets, statuses])
        # Source marker and all its contributions share a transaction. Failed
        # insertions, including cross-source duplicates, leave no source marker.
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old = self.db.execute('SELECT sha FROM sources WHERE id=?', (source_id,)).fetchone()
            if old:
                if old[0] != binding:
                    raise ValueError('source_changed')
                self.db.rollback()
                return False
            if self.db.execute("SELECT 1 FROM meta WHERE key='final'").fetchone():
                raise ValueError('index_already_final')
            self.db.execute('INSERT INTO sources VALUES(?,?)', (source_id, binding))
            for job in jobs:
                self.db.execute('INSERT INTO jobs VALUES(?,?,?)',
                                (job['request_id'], source_id, digest(job)))
                for tid in job['target_ids']:
                    t = byid[tid]
                    self.db.execute('INSERT INTO targets VALUES(?,?,?,?,?,?)',
                                    (tid, job['request_id'], t['lemma'], t['pos'],
                                     t['priority'], int(statuses[tid] in CONFLICTS)))
            self.db.commit()
            return True
        except BaseException:
            self.db.rollback()
            raise

    def finalize(self, expected_sources, expected_jobs, expected_targets, coverage=Fraction(4, 5)):
        if not 0 < coverage <= 1:
            raise ValueError('coverage_out_of_range')
        counts = tuple(self.db.execute('SELECT count(*) FROM '+table).fetchone()[0]
                       for table in ('sources', 'jobs', 'targets'))
        if counts != (expected_sources, expected_jobs, expected_targets):
            raise ValueError('full_scope_count_mismatch')
        final_binding = digest([counts, str(coverage)])
        prior = self.db.execute("SELECT value FROM meta WHERE key='final'").fetchone()
        if prior:
            if prior[0] != final_binding:
                raise ValueError('final_contract_changed')
            return self.summary()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute('CREATE TABLE frequency(lemma TEXT,pos TEXT,n INTEGER,PRIMARY KEY(lemma,pos))')
            self.db.execute("INSERT INTO frequency SELECT lemma,pos,count(*) FROM targets WHERE priority='primary' GROUP BY lemma,pos")
            total = self.db.execute('SELECT coalesce(sum(n),0) FROM frequency').fetchone()[0]
            cumulative = 0
            threshold = 0
            for n, types in self.db.execute('SELECT n,count(*) FROM frequency GROUP BY n ORDER BY n DESC'):
                cumulative += n*types
                threshold = n
                if cumulative*coverage.denominator >= total*coverage.numerator:
                    break
            self.db.execute('''CREATE TABLE ranked AS
              WITH scored AS (
                SELECT t.job,coalesce(f.n,0) AS n,t.conflict,
                  CASE WHEN t.priority='dialect_later' THEN 3
                       WHEN f.n>=? THEN CASE WHEN t.conflict=1 THEN 0 ELSE 1 END
                       ELSE 2 END AS tier
                FROM targets t LEFT JOIN frequency f ON t.lemma=f.lemma AND t.pos=f.pos
              ), numbered AS (
                SELECT *,row_number() OVER(PARTITION BY job ORDER BY tier,n DESC,conflict DESC) AS rn
                FROM scored)
              SELECT job,tier,n,conflict FROM numbered WHERE rn=1''', (threshold,))
            self.db.execute('CREATE UNIQUE INDEX ranked_job ON ranked(job)')
            self.db.execute('CREATE INDEX ranked_order ON ranked(tier,n DESC,conflict DESC,job)')
            if self.db.execute('SELECT count(*) FROM ranked').fetchone()[0] != expected_jobs:
                raise ValueError('ranked_scope_mismatch')
            for key, value in [('final', final_binding), ('denominator', str(total)),
                               ('threshold', str(threshold)), ('coverage', str(coverage))]:
                self.db.execute('INSERT INTO meta VALUES(?,?)', (key, value))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        return self.summary()

    def summary(self):
        meta = dict(self.db.execute('SELECT key,value FROM meta'))
        if 'final' not in meta:
            raise ValueError('incomplete_index')
        return dict(target_count=self.db.execute('SELECT count(*) FROM targets').fetchone()[0],
                    job_count=self.db.execute('SELECT count(*) FROM jobs').fetchone()[0],
                    frequency_denominator=int(meta['denominator']),
                    high_frequency_types=self.db.execute('SELECT count(*) FROM frequency WHERE n>=?',
                                                         (int(meta['threshold']),)).fetchone()[0],
                    coverage_threshold=meta['coverage'], scope_changed=False,
                    contexts_changed=False, semantic_labels_changed=False)

    def ordered(self):
        self.summary()
        for job, tier, n, conflict in self.db.execute(
                'SELECT job,tier,n,conflict FROM ranked ORDER BY tier,n DESC,conflict DESC,job'):
            yield dict(request_id=job, sort_key=[tier, -n, 1-conflict, job], tier=tier)
