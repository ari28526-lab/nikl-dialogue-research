"""Atomic unit cursor and conservative quota reservation for candidate execution.

Own the run-root lock while this store is open. Result rows may commit before
the cursor: pending units replay the same raw response and exact batch, never
regrouping around partially committed results.
"""
import json
import sqlite3
from bareun33_candidate_request import digest
from bareun33_candidate_results import Results, require


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


class Progress(Results):
    def __init__(self, path, contract):
        super().__init__(path, contract)
        try:
            self._initialize()
        except BaseException:
            self.close()
            raise

    def _initialize(self):
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS progress(id INTEGER PRIMARY KEY CHECK(id=1), data TEXT, sha TEXT);
          CREATE TABLE IF NOT EXISTS pending(id INTEGER PRIMARY KEY CHECK(id=1), data TEXT, sha TEXT);
          CREATE TABLE IF NOT EXISTS units(n INTEGER PRIMARY KEY, data TEXT, sha TEXT);
          CREATE TABLE IF NOT EXISTS ownership(parent TEXT PRIMARY KEY,n INTEGER REFERENCES units(n));
        ''')
        if not self.db.execute('SELECT 1 FROM progress').fetchone():
            require(not any(self.db.execute('SELECT 1 FROM '+t+' LIMIT 1').fetchone()
                            for t in ('units','pending','results','ownership')),'cursor_missing_with_output')
            self._write_state(dict(done=0, cursor=None, chain=None, reserved_units=0, reserved_eojeol=0))

    def _write_state(self, state):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO progress VALUES(1,?,?)', (encode(state),digest([self.binding,state])))

    def state(self):
        row=self.db.execute('SELECT data,sha FROM progress WHERE id=1').fetchone()
        require(row is not None, 'cursor_missing')
        state=json.loads(row[0]);require(row[1]==digest([self.binding,state]),'cursor_corrupt')
        return state

    def pending(self):
        row=self.db.execute('SELECT data,sha FROM pending WHERE id=1').fetchone()
        if row is None:return None
        value=json.loads(row[0]);require(row[1]==digest([self.binding,value]),'pending_corrupt')
        return value

    def reserve(self, unit, units_limit, eo_limit, hook=lambda p:None):
        old=self.pending()
        if old is not None:
            require(old==unit,'pending_unit_changed')
            return False
        state=self.state()
        require(unit['rows'] and unit['previous']==state['cursor'],'pending_cursor_changed')
        keys=[r['sort_key'] for r in unit['rows']]
        require(all(a<b for a,b in zip(keys,keys[1:])) and
                (state['cursor'] is None or state['cursor']<keys[0]),'pending_order')
        require(len({r['parent'] for r in unit['rows']})==len(unit['rows']),'pending_duplicate')
        require(type(unit['units']) is int and unit['units']>=0 and
                type(unit['eo']) is int and unit['eo']>=0,'pending_budget')
        require(state['reserved_units']+unit['units']<=units_limit,'authorized_units_exhausted')
        require(state['reserved_eojeol']+unit['eo']<=eo_limit,'authorized_eojeol_exhausted')
        for row in unit['rows']:
            require(self.db.execute('SELECT 1 FROM ownership WHERE parent=?',(row['parent'],)).fetchone() is None,
                    'completed_parent_repeated')
        state['reserved_units']+=unit['units'];state['reserved_eojeol']+=unit['eo']
        with self.db:
            self.db.execute('INSERT INTO pending VALUES(1,?,?)',(encode(unit),digest([self.binding,unit])))
            self.db.execute('UPDATE progress SET data=?,sha=? WHERE id=1',(encode(state),digest([self.binding,state])))
            hook('before_pending_commit')
        hook('after_pending_commit')
        return True

    def result_hash(self,parent):
        row=self.db.execute('SELECT binding,payload,audit FROM results WHERE parent=?',(parent,)).fetchone()
        require(row is not None,'unit_result_missing')
        return digest(list(row))

    def finish(self, unit, sources, hook=lambda p:None, response_proof=None):
        require(self.pending()==unit,'finish_pending_changed')
        state=self.state()
        require(unit['previous']==state['cursor'],'finish_cursor_changed')
        hashes={r['parent']:self.result_hash(r['parent']) for r in unit['rows']
                if r['disposition']!='uncertain_no_retry'}
        record=dict(unit=unit,sources=sources,results=hashes,previous_chain=state['chain'],response_proof=response_proof)
        sha=digest([self.binding,record]);n=state['done']+1
        state.update(done=n,cursor=unit['rows'][-1]['sort_key'],chain=sha)
        with self.db:
            self.db.execute('INSERT INTO units VALUES(?,?,?)',(n,encode(record),sha))
            self.db.executemany('INSERT INTO ownership VALUES(?,?)',[(r['parent'],n) for r in unit['rows']])
            self.db.execute('UPDATE progress SET data=?,sha=? WHERE id=1',(encode(state),digest([self.binding,state])))
            self.db.execute('DELETE FROM pending WHERE id=1')
            hook('before_cursor_commit')
        hook('after_cursor_commit')

    def verify(self, verify_rows, verify_source, verify_response=lambda unit,proof:None):
        """Stream hashes and source bindings; do not re-run completed mappings."""
        state=self.state();chain=None;cursor=None;n=0;units=0;eo=0;owned=0;outputs=0
        checked_sources=set();targets=0;all_eo=0;quarantined=0
        for number,data,sha in self.db.execute('SELECT n,data,sha FROM units ORDER BY n'):
            record=json.loads(data);unit=record['unit'];n+=1
            require(number==n and sha==digest([self.binding,record]) and record['previous_chain']==chain,'completed_chain_corrupt')
            require(unit['previous']==cursor,'completed_cursor_gap')
            verify_rows(cursor,unit['rows'])
            verify_response(unit,record['response_proof'])
            expected={r['parent'] for r in unit['rows'] if r['disposition']!='uncertain_no_retry'}
            require(set(record['results'])==expected,'completed_result_set')
            actual={r[0] for r in self.db.execute('SELECT parent FROM ownership WHERE n=?',(n,))}
            require(actual=={r['parent'] for r in unit['rows']},'completed_ownership_corrupt')
            for parent,expected_hash in record['results'].items():
                require(self.result_hash(parent)==expected_hash,'completed_result_corrupt')
            for source in record['sources']:
                key=digest(source)
                if key not in checked_sources:
                    verify_source(source);checked_sources.add(key)
            owned+=len(unit['rows']);outputs+=len(expected)
            targets+=sum(r['targets'] for r in unit['rows']);all_eo+=sum(r['eo'] for r in unit['rows'])
            quarantined+=sum(r['disposition']=='uncertain_no_retry' for r in unit['rows'])
            units+=unit['units'];eo+=unit['eo'];chain=sha;cursor=unit['rows'][-1]['sort_key']
        pending=self.pending()
        if pending:
            require(pending['previous']==cursor,'pending_cursor_gap')
            verify_rows(cursor,pending['rows'])
            units+=pending['units'];eo+=pending['eo']
        require(state==dict(done=n,cursor=cursor,chain=chain,reserved_units=units,reserved_eojeol=eo),'progress_accounting_corrupt')
        require(self.db.execute('SELECT count(*) FROM ownership').fetchone()[0]==owned,'ownership_extra')
        allowed=set(r['parent'] for r in pending['rows'] if r['disposition']!='uncertain_no_retry') if pending else set()
        # Only partially committed results for the single pending unit may be outside the completed prefix.
        for (parent,) in self.db.execute('SELECT parent FROM results WHERE parent NOT IN (SELECT parent FROM ownership)'):
            require(parent in allowed,'unowned_result')
        partial=sum(self.db.execute('SELECT 1 FROM results WHERE parent=?',(p,)).fetchone() is not None for p in allowed)
        require(self.db.execute('SELECT count(*) FROM results').fetchone()[0]==outputs+partial,'extra_result')
        return dict(completed_units=n,completed_contexts=owned,completed_results=outputs,
                    verified_sources=len(checked_sources),pending=pending is not None,
                    scope=dict(contexts=owned,targets=targets,eojeol=all_eo),quarantined=quarantined)
