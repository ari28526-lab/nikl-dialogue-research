"""Atomic separate result layer with per-context accounting checks.

This checks recorded evidence and target identity, not semantic accuracy.
It does not replace original morphology, supplement choices, or raw responses.
"""
from collections import Counter
import hashlib
import json
import sqlite3
from bareun33_candidate_request import digest


def require(ok,reason):
    if not ok:raise ValueError(reason)


def audit(job, mapped, targets, raw, binding, resolver):
    require(binding['request_sha256']==digest(job) and
            binding['response_sha256']==hashlib.sha256(raw).hexdigest(), 'result_response_binding')
    require(mapped['request_id']==job['request_id'] and mapped['binding']==binding, 'result_request_binding')
    require(mapped['request_geometry_passed'] is True and not mapped['geometry_issues'], 'result_geometry_hold')
    require(mapped['baseline_modified'] is False and mapped['human_verified'] is False, 'result_provenance')
    rows=mapped['results'];expected={t['target_id']:t for t in targets}
    ids=[r['target_id'] for r in rows]
    require(ids==job['target_ids'] and len(set(ids))==len(ids),'result_target_set')
    require(dict(Counter(r['status'] for r in rows))==mapped['counts'], 'result_status_counts')
    for r in rows:
        t=expected[r['target_id']]
        require(r['status'] in {'segmentation_pos_or_nonunique_anchor_hold','no_response_sense_hold',
            'malformed_response_sense_hold','malformed_response_entry_id_hold',
            'response_entry_to_group_machine_link','response_entry_outside_compatible_candidates_hold'},'result_unknown_status')
        require(r['current_anchor']==t['current_anchor'] and
                r['candidate_groups']==t['candidate_groups'] and r['priority']==t['priority'] and
                r['human_verified'] is False and r['meaning_scope']=='urimalsaem_homonym_group_only','result_target_identity')
        selected=r['selected_group']
        if selected is None:
            require(r['status']!='response_entry_to_group_machine_link','result_missing_machine_group')
        else:
            require(r['status']=='response_entry_to_group_machine_link' and r['target_shape_exact'] is True and
                    r['response_anchor'] is not None and selected in t['candidate_groups'],'result_machine_group')
            entries=resolver(t['lemma'],t['pos'])['entries']
            possible={e['group'] for e in entries if str(e['target'])==str(r['response_entry_id']) and e['state']=='compatible' and e['group'] in t['candidate_groups']}
            require(possible=={selected},'result_entry_group_evidence')
    return dict(targets=len(rows),counts=mapped['counts'],human_verified=False,
                semantic_accuracy_verified=False,response_sha256=binding['response_sha256'])


class Results:
    def __init__(self,path,contract):
        self.db=sqlite3.connect(path,timeout=0)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('CREATE TABLE IF NOT EXISTS meta(binding TEXT); CREATE TABLE IF NOT EXISTS results(parent TEXT PRIMARY KEY,binding TEXT,payload TEXT,audit TEXT);')
        self.binding=digest(contract)
        old=self.db.execute('SELECT binding FROM meta').fetchall()
        if old and old!=[(self.binding,)]:
            self.db.close();raise ValueError('result_contract_changed')
        if not old:
            with self.db:self.db.execute('INSERT INTO meta VALUES(?)',(self.binding,))

    def close(self):self.db.close()

    def save(self,job,mapped,check,source_binding,hook=lambda point:None):
        require(check['targets']==len(job['target_ids']) and check['counts']==mapped['counts'] and
                check['response_sha256']==mapped['binding']['response_sha256'],'result_audit_binding')
        payload=json.dumps(mapped,ensure_ascii=False,sort_keys=True,separators=(',',':'))
        audit_json=json.dumps(check,ensure_ascii=False,sort_keys=True,separators=(',',':'))
        bound=digest([self.binding,digest(job),source_binding,payload,audit_json])
        parent=job['parent_request_id']
        with self.db:
            row=self.db.execute('SELECT binding,payload,audit FROM results WHERE parent=?',(parent,)).fetchone()
            if row:
                require(row==(bound,payload,audit_json),'saved_result_changed')
                return False
            self.db.execute('INSERT INTO results VALUES(?,?,?,?)',(parent,bound,payload,audit_json))
            hook('before_result_commit')
        hook('after_result_commit')
        return True
