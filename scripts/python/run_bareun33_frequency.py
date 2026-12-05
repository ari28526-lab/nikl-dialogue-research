"""B2 source partitions, transactional aggregation and resumable independent audit.

Original B1 files are read-only. Each source publishes its receipt last. Both
aggregate databases commit the source marker and its contribution together.
"""
import argparse
from collections import Counter
import csv
import gzip
import itertools
import json
from pathlib import Path
import shutil
import sqlite3
import time
import uuid

import pyarrow as pa
import pyarrow.parquet as pq
import bareun33_common_source as c
import bareun33_frequency_projection as projection
import bareun33_frequency_formats as formats
import run_bareun33_common_source as b1
from bareun33_resumable_audit import Progress
from run_bareun33_common_audit_recovery import save_retry

ROOT = Path(__file__).resolve().parents[2]
FIELDS = ['unit','mode','base_key','semantic_key','quality','frequency']
KEYS = FIELDS[:-1]
DEPENDENCIES = ['run_bareun33_frequency.py','bareun33_frequency_projection.py',
                'bareun33_frequency_formats.py','frequency_units_v1.py',
                'bareun33_common_source.py','run_bareun33_common_source.py',
                'bareun33_resumable_audit.py','run_bareun33_common_audit_recovery.py']
SELECT = 'SELECT corpus,unit,mode,base_key,semantic_key,quality,frequency FROM frequencies ORDER BY corpus,unit,mode,base_key,semantic_key,quality'
UPSERT = '''INSERT INTO frequencies VALUES(?,?,?,?,?,?,?)
ON CONFLICT(corpus,unit,mode,base_key,semantic_key,quality)
DO UPDATE SET frequency=frequency+excluded.frequency'''


def code_hashes():
    return {n:c.sha(Path(__file__).with_name(n)) for n in DEPENDENCIES}


def parent(common):
    contract, final, audit = [c.read(common/n) for n in ('CONTRACT.json','FINAL.json','AUDIT.json')]
    c.require(audit['status']=='passed_common_representation' and
              audit['contract_sha256']==final['contract_sha256']==c.digest(contract) and
              audit['final_sha256']==c.sha(common/'FINAL.json') and
              audit['counts']==final['counts'] and audit['checked_receipts']==final['receipts'],
              'B2_parent_binding')
    entries=contract['sources']; receipts=final['receipts']
    identities={(x['corpus'],x['source_file']) for x in entries}
    expected={(b1.source_relative(x)/'RECEIPT.json').as_posix() for x in entries}
    c.require(len(identities)==len(entries)==len(receipts)==len(expected) and
              {x['relative'] for x in receipts}==expected,'B2_parent_cohort')
    return contract, final, audit


def build_contract(common):
    pc, final, audit=parent(common)
    return dict(schema='bareun33_frequency_run.v1',parent_contract_sha256=c.digest(pc),
                parent_final_sha256=c.sha(common/'FINAL.json'),parent_audit_sha256=c.sha(common/'AUDIT.json'),
                sources=pc['sources'],source_receipts=final['receipts'],expected=final['counts'],
                code_sha256=code_hashes(),minimum_free_gib=35,
                policy='Three units; analysis-view eojeol, original eojeol separately counted; machine/unknown split preserved.',
                original_override_spans='Unavailable unless established; no inferred character mapping.',api_calls=0)


def check_parent(common, contract):
    c.require(c.sha(common/'AUDIT.json')==contract['parent_audit_sha256'] and
              c.sha(common/'FINAL.json')==contract['parent_final_sha256'] and
              c.digest(c.read(common/'CONTRACT.json'))==contract['parent_contract_sha256'],
              'B2_parent_changed')


def input_source(common, entry, expected_receipt):
    rp=common/b1.source_relative(entry)/'RECEIPT.json'
    c.require(c.sha(rp)==expected_receipt,'B2_input_receipt_changed')
    rec=c.read(rp)
    c.require(rec['entry']==entry,'B2_source_identity')
    inputs=[]
    for name in ('contexts','occurrences'):
        item=next(x for x in rec['outputs'] if Path(x['path']).name==name+'.parquet')
        path=c.child(rp.parent,item['path'])
        c.require(path.stat().st_size==item['bytes'] and c.sha(path)==item['sha256'],'B2_input_changed')
        inputs.append(dict(table=name,path=path.relative_to(common).as_posix(),sha256=item['sha256'],bytes=item['bytes']))
    return rec, inputs


def compute(common, inputs):
    tables={x['table']:pq.read_table(c.child(common,x['path'])).to_pylist() for x in inputs}
    return projection.summarize(tables['contexts'],tables['occurrences'])


def check_outputs(folder, rec):
    for item in rec['outputs']:
        path=c.child(folder,item['path'])
        c.require(path.stat().st_size==item['bytes'] and c.sha(path)==item['sha256'],'B2_output_changed')


def partition(common, output, entry, receipt_sha, contract_sha):
    rec, inputs=input_source(common,entry,receipt_sha)
    folder=output/'sources'/b1.source_relative(entry);rp=folder/'RECEIPT.json'
    binding=dict(entry=entry,parent_receipt_sha256=receipt_sha,inputs=inputs,contract_sha256=contract_sha)
    if rp.exists():
        prior=c.read(rp)
        c.require(prior['status']=='frequency_source_complete' and prior['binding']==binding,'B2_resume_binding')
        check_outputs(folder,prior)
        return prior,True
    freq,counts=compute(common,inputs)
    c.require(counts['morphemes']==rec['counts']['morphemes'] and
              counts['contexts']==rec['counts']['contexts'],'B2_source_accounting')
    attempt=folder/('attempt_'+uuid.uuid4().hex);attempt.mkdir(parents=True)
    rows=[dict(zip(FIELDS,(*k,n))) for k,n in sorted(freq.items())]
    outputs=formats.encode_tables(attempt,{'frequencies':rows})
    # Refuse input changes during the source calculation.
    c.require(input_source(common,entry,receipt_sha)[1]==inputs,'B2_input_changed_during_source')
    for item in outputs:item['path']=(Path(attempt.name)/item['path']).as_posix()
    result=dict(status='frequency_source_complete',binding=binding,counts=counts,outputs=outputs,
                completed_at=b1.now(),human_verified=False)
    save_retry(rp,result)
    return result,False


def database(path, binding):
    db=sqlite3.connect(path)
    db.execute('PRAGMA synchronous=FULL')
    db.execute('PRAGMA journal_mode=DELETE')
    db.execute('PRAGMA temp_store=FILE')
    db.execute('PRAGMA cache_size=-32768')
    db.executescript('''CREATE TABLE IF NOT EXISTS binding(value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources(identity TEXT PRIMARY KEY,receipt_sha TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS frequencies(corpus TEXT,unit TEXT,mode TEXT,base_key TEXT,
semantic_key TEXT,quality TEXT,frequency INTEGER NOT NULL CHECK(frequency>0),
PRIMARY KEY(corpus,unit,mode,base_key,semantic_key,quality)) WITHOUT ROWID;''')
    prior=db.execute('SELECT value FROM binding').fetchall()
    if prior:c.require(prior==[(binding,)],'B2_database_binding')
    else:
        c.require(db.execute('SELECT COUNT(*) FROM sources').fetchone()[0]==0 and
                  db.execute('SELECT COUNT(*) FROM frequencies').fetchone()[0]==0,'B2_unbound_database')
        db.execute('INSERT INTO binding VALUES(?)',(binding,));db.commit()
    return db


def parquet_rows(folder, rec):
    item=next(x for x in rec['outputs'] if x['path'].endswith('.parquet'))
    for batch in pq.ParquetFile(c.child(folder,item['path'])).iter_batches(batch_size=5000):
        yield from batch.to_pylist()


def ingest(db, identity, receipt_sha, corpus, rows, after_insert=None):
    prior=db.execute('SELECT receipt_sha FROM sources WHERE identity=?',(identity,)).fetchone()
    if prior:
        c.require(prior==(receipt_sha,),'B2_aggregate_source_changed')
        return False
    with db:
        db.executemany(UPSERT,((corpus,*(row[k] for k in FIELDS)) for row in rows))
        if after_insert:after_insert()  # Fault injection used only by tests.
        db.execute('INSERT INTO sources VALUES(?,?)',(identity,receipt_sha))
    return True


def add(totals,corpus,counts):
    dest=totals.setdefault(corpus,{})
    for k,n in dict(counts,sources=1).items():dest[k]=dest.get(k,0)+n


def storage(common,output,contract,max_new_sources=0):
    digest=c.digest(contract);final_path=output/'FINAL.json'
    if final_path.exists():
        f=c.read(final_path)
        c.require(f['contract_sha256']==digest and c.sha(output/'frequencies.sqlite')==f['database_sha256'],
                  'B2_stored_final_changed')
        return f
    lookup={x['relative']:x['sha256'] for x in contract['source_receipts']}
    totals={};receipts=[];new=reused=0;progress=Progress(output)
    db=database(output/'frequencies.sqlite',digest)
    try:
        for entry in contract['sources']:
            if (output/'STOP').exists():
                progress.write('paused_by_stop_marker',totals,len(receipts),reused,True);return None
            c.require(shutil.disk_usage(output).free>=contract['minimum_free_gib']*2**30,'B2_space_floor')
            c.require(code_hashes()==contract['code_sha256'],'B2_active_code_changed')
            rel=b1.source_relative(entry)/'RECEIPT.json'
            rec,was_reused=partition(common,output,entry,lookup[rel.as_posix()],digest)
            rp=Path('sources')/rel;receipt_sha=c.sha(output/rp)
            ingest(db,rel.as_posix(),receipt_sha,entry['corpus'],parquet_rows((output/rp).parent,rec))
            add(totals,entry['corpus'],rec['counts']);receipts.append(dict(relative=rp.as_posix(),sha256=receipt_sha))
            reused+=was_reused;new+=not was_reused
            progress.write('running_B2_storage',totals,len(receipts),reused)
            if max_new_sources and new>=max_new_sources:
                progress.write('paused_at_source_limit',totals,len(receipts),reused,True);return None
        c.require(db.execute('SELECT COUNT(*) FROM sources').fetchone()[0]==len(contract['sources']),'B2_database_cohort')
        for corpus,expected in contract['expected'].items():
            for key in ('sources','morphemes','contexts'):
                c.require(totals[corpus][key]==expected[key],'B2_full_cohort')
        check_parent(common,contract)
    finally:db.close()
    result=dict(status='B2_stored_audit_pending',contract_sha256=digest,counts=totals,receipts=receipts,
                database_sha256=c.sha(output/'frequencies.sqlite'),completed_at=b1.now(),stage_B_complete=False)
    save_retry(final_path,result)
    progress.write(result['status'],totals,len(receipts),reused,True)
    return result


def verify_partition_values(folder,rec,expected):
    paths={Path(x['path']).suffixes[-2] if x['path'].endswith('.gz') else '.parquet':c.child(folder,x['path'])
           for x in rec['outputs']}
    csv.field_size_limit(32*1024*1024)
    with gzip.open(paths['.jsonl'],'rt',encoding='utf-8') as js, gzip.open(paths['.csv'],'rt',encoding='utf-8-sig',newline='') as cs:
        streams=((json.loads(line) for line in js),
                 ({k:json.loads(v) for k,v in row.items()} for row in csv.DictReader(cs)),parquet_rows(folder,rec))
        expected_rows=(dict(zip(FIELDS,(*k,n))) for k,n in sorted(expected.items()))
        for reference,jrow,crow,prow in itertools.zip_longest(expected_rows,*streams):
            c.require(reference is not None and reference==jrow==crow==prow,'B2_independent_frequency_value')


def export_all(db,output):
    """Bounded global exports per corpus/unit/mode; completed shards reusable."""
    result=[]
    for corpus,unit,mode in db.execute('SELECT DISTINCT corpus,unit,mode FROM frequencies ORDER BY corpus,unit,mode'):
        folder=output/'exports'/corpus/unit/mode;folder.mkdir(parents=True,exist_ok=True)
        rp=folder/'RECEIPT.json'
        if rp.exists():
            rec=c.read(rp);check_outputs(folder,rec);result.append(dict(relative=rp.relative_to(output).as_posix(),sha256=c.sha(rp)));continue
        attempt=folder/('attempt_'+uuid.uuid4().hex);attempt.mkdir()
        jp,cp,pp=[attempt/('frequencies'+ext) for ext in ('.jsonl.gz','.csv.gz','.parquet')]
        schema=pa.schema([(k,pa.int64() if k=='frequency' else pa.large_string()) for k in FIELDS])
        rows=0;total=0;batch=[]
        with gzip.open(jp,'wt',encoding='utf-8',newline='\n') as js,gzip.open(cp,'wt',encoding='utf-8-sig',newline='') as cs,pq.ParquetWriter(pp,schema,compression='zstd') as writer:
            cw=csv.DictWriter(cs,FIELDS);cw.writeheader()
            for values in db.execute('SELECT unit,mode,base_key,semantic_key,quality,frequency FROM frequencies WHERE corpus=? AND unit=? AND mode=? ORDER BY base_key,semantic_key,quality',(corpus,unit,mode)):
                row=dict(zip(FIELDS,values));js.write(c.canonical(row)+'\n');cw.writerow({k:c.canonical(v) for k,v in row.items()});batch.append(row);rows+=1;total+=row['frequency']
                if len(batch)>=5000:writer.write_table(pa.Table.from_pylist(batch,schema=schema));batch=[]
            if batch:writer.write_table(pa.Table.from_pylist(batch,schema=schema))
        outputs=[dict(path=p.relative_to(folder).as_posix(),bytes=p.stat().st_size,sha256=c.sha(p)) for p in (jp,cp,pp)]
        save_retry(rp,dict(outputs=outputs,rows=rows,total=total,corpus=corpus,unit=unit,mode=mode))
        result.append(dict(relative=rp.relative_to(output).as_posix(),sha256=c.sha(rp)))
    return result


def verify_exports(db,output,exports):
    for item in exports:
        rp=c.child(output,item['relative']);c.require(c.sha(rp)==item['sha256'],'B2_export_receipt_changed')
        rec=c.read(rp);check_outputs(rp.parent,rec)
        paths={Path(x['path']).suffixes[-2] if x['path'].endswith('.gz') else '.parquet':c.child(rp.parent,x['path']) for x in rec['outputs']}
        with gzip.open(paths['.jsonl'],'rt',encoding='utf-8') as js,gzip.open(paths['.csv'],'rt',encoding='utf-8-sig',newline='') as cs:
            expected=(dict(zip(FIELDS,row)) for row in db.execute('SELECT unit,mode,base_key,semantic_key,quality,frequency FROM frequencies WHERE corpus=? AND unit=? AND mode=? ORDER BY base_key,semantic_key,quality',(rec['corpus'],rec['unit'],rec['mode'])))
            checked=total=0
            for exp,jrow,crow,prow in itertools.zip_longest(expected,(json.loads(line) for line in js),({k:json.loads(v) for k,v in row.items()} for row in csv.DictReader(cs)),parquet_rows(rp.parent,rec)):
                c.require(exp is not None and exp==jrow==crow==prow,'B2_global_export_value')
                checked+=1;total+=exp['frequency']
            c.require(checked==rec['rows'] and total==rec['total'],'B2_global_export_count')


def independent_audit(common,output,contract,max_new_sources=0):
    final=c.read(output/'FINAL.json');final_sha=c.sha(output/'FINAL.json');digest=c.digest(contract)
    c.require(final['contract_sha256']==digest and c.sha(output/'frequencies.sqlite')==final['database_sha256'],'B2_audit_final_binding')
    cache=output/'audit_v1';cache.mkdir(exist_ok=True)
    binding=c.digest(dict(contract=digest,final=final_sha,code=code_hashes()))
    db=database(cache/'expected.sqlite',binding)
    new=reused=0;counts={};progress=Progress(output)
    try:
        lookup={x['relative']:x['sha256'] for x in final['receipts']}
        expected_paths={(Path('sources')/b1.source_relative(e)/'RECEIPT.json').as_posix() for e in contract['sources']}
        c.require(len(lookup)==len(final['receipts'])==len(contract['sources']) and set(lookup)==expected_paths,'B2_audit_source_cohort')
        for entry in contract['sources']:
            if (output/'STOP').exists():
                progress.write('paused_B2_audit_by_stop',counts,new+reused,reused,True);return None
            c.require(code_hashes()==contract['code_sha256'],'B2_active_code_changed')
            c.require(shutil.disk_usage(output).free>=contract['minimum_free_gib']*2**30,'B2_space_floor')
            rel=Path('sources')/b1.source_relative(entry)/'RECEIPT.json';rp=output/rel
            c.require(c.sha(rp)==lookup[rel.as_posix()],'B2_audit_receipt_changed');rec=c.read(rp)
            c.require(rec['binding']['contract_sha256']==digest and rec['binding']['entry']==entry,'B2_audit_source_binding')
            parent_rec,inputs=input_source(common,entry,rec['binding']['parent_receipt_sha256'])
            c.require(inputs==rec['binding']['inputs'],'B2_audit_input_binding');check_outputs(rp.parent,rec)
            identity=rel.as_posix();marker=c.digest(dict(receipt=lookup[identity],inputs=inputs,binding=binding))
            old=db.execute('SELECT receipt_sha FROM sources WHERE identity=?',(identity,)).fetchone()
            if old:
                c.require(old==(marker,),'B2_audit_checkpoint_changed');reused+=1
            else:
                expected,actual_counts=compute(common,inputs)
                c.require(actual_counts==rec['counts'] and actual_counts['morphemes']==parent_rec['counts']['morphemes'],'B2_audit_source_counts')
                verify_partition_values(rp.parent,rec,expected)
                c.require(input_source(common,entry,rec['binding']['parent_receipt_sha256'])[1]==inputs,'B2_audit_input_changed_during_check')
                ingest(db,identity,marker,entry['corpus'],(dict(zip(FIELDS,(*k,n))) for k,n in expected.items()));new+=1
            add(counts,entry['corpus'],rec['counts']);progress.write('running_B2_independent_audit',counts,new+reused,reused)
            if max_new_sources and new>=max_new_sources:return None
        c.require(counts==final['counts'] and db.execute('SELECT COUNT(*) FROM sources').fetchone()[0]==len(contract['sources']),'B2_audit_full_count')
        prod=sqlite3.connect((output/'frequencies.sqlite').resolve().as_uri()+'?mode=ro',uri=True)
        try:
            for actual,expected in itertools.zip_longest(prod.execute(SELECT),db.execute(SELECT)):
                c.require(actual is not None and actual==expected,'B2_global_aggregation')
            for corpus in counts:
                for unit in ('morpheme','word','eojeol'):
                    pairs=list(prod.execute('SELECT mode,SUM(frequency) FROM frequencies WHERE corpus=? AND unit=? GROUP BY mode',(corpus,unit)))
                    c.require(dict(pairs)=={'collapsed':counts[corpus][unit+':events'],'split':counts[corpus][unit+':events']},'B2_global_split_sum')
            exports=export_all(prod,output)
            verify_exports(db,output,exports)
        finally:prod.close()
        check_parent(common,contract)
        c.require(c.sha(output/'FINAL.json')==final_sha and c.sha(output/'frequencies.sqlite')==final['database_sha256'],'B2_changed_during_audit')
        result=dict(status='passed_B2_frequency',counts=counts,contract_sha256=digest,final_sha256=final_sha,
                    audited_at=b1.now(),auditor_sha256=c.sha(Path(__file__)),exports=exports,
                    audit_sources_reused=reused,audit_sources_new=new,stage_B_complete=True,
                    semantic_accuracy_verified=False,api_calls=0)
        save_retry(output/'AUDIT.json',result);progress.write('B2_complete',counts,new+reused,reused,True)
        return result
    finally:db.close()


def execute(common,output,contract,max_new_sources=0):
    with b1.exclusive(output):
        cp=output/'CONTRACT.json'
        if cp.exists():c.require(c.read(cp)==contract,'B2_contract_changed')
        else:save_retry(cp,contract)
        check_parent(common,contract)
        if (output/'AUDIT.json').exists():
            old=c.read(output/'AUDIT.json')
            c.require(old['status']=='passed_B2_frequency' and old['contract_sha256']==c.digest(contract) and
                      old['final_sha256']==c.sha(output/'FINAL.json'),'B2_prior_audit_binding')
            return old
        final=storage(common,output,contract,max_new_sources)
        if final is not None and not (output/'STOP').exists():return independent_audit(common,output,contract)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');args=parser.parse_args()
    root=Path(c.read(ROOT/'config/bareun33_analysis_20261014.json')['output_root'])
    common=root/'research_common/production_01';output=root/'research_frequency/production_01'
    contract=build_contract(common)
    # Parent chain is checked at entry without re-running the completed B1 audit.
    parents,entries=c.gate(root,ROOT/'outputs/reports')
    pc=c.read(common/'CONTRACT.json')
    c.require(parents==pc['parents'] and entries==pc['sources'],'B2_parent_chain')
    pilot=c.read(ROOT/'outputs/reports/VALIDATION_bareun33_B2_projection_pilot_20261021.json')
    c.require(pilot['status']=='passed_bounded_projection_format_and_R_accounting' and
              all(c.sha(Path(__file__).with_name(n))==h for n,h in pilot['code_sha256'].items()),'B2_pilot_required')
    if not args.execute:
        print(json.dumps(dict(status='B2_preflight_passed',sources=len(entries),contract_sha256=c.digest(contract))));return
    valid=c.read(ROOT/'outputs/reports/VALIDATION_bareun33_B2_runner_20261021.json')
    c.require(valid['status']=='passed' and valid['code_sha256']==code_hashes() and
              valid['contract_sha256']==c.digest(contract),'B2_runner_validation_required')
    execute(common,output,contract)


if __name__=='__main__':main()
