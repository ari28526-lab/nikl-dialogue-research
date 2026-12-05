"""Offline, resumable candidate-only context order. No API transport."""
import hashlib
import json
import sqlite3
from pathlib import Path
from bareun33_candidate_request import digest


class Queue:
    def __init__(self, path, contract):
        self.db = sqlite3.connect(path, timeout=0)
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('PRAGMA cache_size=-8192')
        self.db.execute('PRAGMA temp_store=FILE')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);
          CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,sha TEXT);
          CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,source TEXT REFERENCES sources(id),
            parent_sha TEXT,eo INTEGER,chars INTEGER,targets INTEGER,primary_n INTEGER,
            high_n INTEGER,tier INTEGER,freq INTEGER,disposition TEXT);
          CREATE INDEX IF NOT EXISTS job_order ON jobs(tier,freq DESC,id);
        ''')
        binding=digest([contract,hashlib.sha256(Path(__file__).read_bytes()).hexdigest()])
        old=self.db.execute("SELECT v FROM meta WHERE k='binding'").fetchone()
        if old and old[0]!=binding:
            self.db.close();raise ValueError('queue_contract_changed')
        with self.db:self.db.execute("INSERT OR IGNORE INTO meta VALUES('binding',?)",(binding,))

    def close(self):self.db.close()

    def ingest(self,source,source_sha,jobs,targets,frequency,threshold,history):
        byid={t['target_id']:t for t in targets}
        if len(byid)!=len(targets):raise ValueError('duplicate_source_targets')
        rows=[];seen=set()
        for j in jobs:
            ids=j['target_ids']
            if not ids or len(set(ids))!=len(ids) or seen.intersection(ids):
                raise ValueError('duplicate_or_empty_candidate_ownership')
            seen.update(ids);scores=[]
            for tid in ids:
                t=byid[tid]
                if t['priority']=='primary':
                    n=frequency(t['lemma'],t['pos'])
                    if type(n)is not int or n<=0:raise ValueError('candidate_frequency_missing')
                    scores.append(n)
                elif t['priority']!='dialect_later':raise ValueError('unknown_priority')
            if len(scores)!=j['primary_targets']:raise ValueError('primary_count_mismatch')
            state=history.get(j['id'],'new')
            if state not in {'new','response_verified','uncertain_no_retry'}:
                raise ValueError('history_state_unknown')
            rows.append((j['id'],source,j['sha'],j['eo'],j['chars'],len(ids),len(scores),
                         sum(n>=threshold for n in scores),0 if scores else 1,max(scores,default=0),state))
        binding=digest([source_sha,jobs,rows])
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old=self.db.execute('SELECT sha FROM sources WHERE id=?',(source,)).fetchone()
            if old:
                if old[0]!=binding:raise ValueError('resumed_source_changed')
                self.db.rollback();return False
            if self.db.execute("SELECT 1 FROM meta WHERE k='final'").fetchone():
                raise ValueError('queue_already_final')
            self.db.execute('INSERT INTO sources VALUES(?,?)',(source,binding))
            self.db.executemany('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?)',rows)
            self.db.commit();return True
        except BaseException:self.db.rollback();raise

    def finalize(self,expected):
        actual=dict(sources=self.db.execute('SELECT count(*) FROM sources').fetchone()[0])
        row=self.db.execute('SELECT count(*),coalesce(sum(eo),0),coalesce(sum(targets),0),coalesce(sum(primary_n),0),coalesce(sum(high_n),0) FROM jobs').fetchone()
        actual.update(zip(['jobs','eo','targets','primary','high'],row))
        if actual!=expected:raise ValueError('queue_full_accounting_mismatch')
        binding=digest(expected)
        old=self.db.execute("SELECT v FROM meta WHERE k='final'").fetchone()
        if old and old[0]!=binding:raise ValueError('queue_final_changed')
        with self.db:self.db.execute("INSERT OR IGNORE INTO meta VALUES('final',?)",(binding,))
        return actual

    def ordered(self):
        if not self.db.execute("SELECT 1 FROM meta WHERE k='final'").fetchone():
            raise ValueError('incomplete_queue')
        for row in self.db.execute('SELECT id,eo,targets,primary_n,high_n,tier,freq,disposition FROM jobs ORDER BY tier,freq DESC,id'):
            yield dict(zip(['id','eo','targets','primary','high','tier','freq','disposition'],row))

    def prefix(self,eo_limit):
        counts=dict(contexts=0,eo=0,targets=0,primary=0,high=0,dialect=0)
        for j in self.ordered():
            if j['disposition']!='new':continue
            if counts['eo']+j['eo']>eo_limit:break
            counts['contexts']+=1;counts['eo']+=j['eo'];counts['targets']+=j['targets']
            counts['primary']+=j['primary'];counts['high']+=j['high']
            counts['dialect']+=j['targets']-j['primary']
        return counts
