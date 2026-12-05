"""Bounded B2 projection/frequency pilot; never promotes itself to full B2."""
from collections import Counter
import json
from pathlib import Path
import time

import pyarrow.parquet as pq
import bareun33_common_source as c
import bareun33_frequency_projection as projection
import bareun33_frequency_formats as formats
from run_bareun33_common_audit_recovery import save_retry

ROOT = Path(__file__).resolve().parents[2]


def main():
    root = Path(c.read(ROOT/'config/bareun33_analysis_20261014.json')['output_root'])
    common = root/'research_common/production_01'
    contract, final, audit = [c.read(common/name) for name in ('CONTRACT.json','FINAL.json','AUDIT.json')]
    c.require(audit['status']=='passed_common_representation' and
              audit['contract_sha256']==c.digest(contract)==final['contract_sha256'] and
              audit['final_sha256']==c.sha(common/'FINAL.json') and
              audit['counts']==final['counts'] and audit['checked_receipts']==final['receipts'],
              'B2_parent_audit_binding')
    receipt_map={x['relative']:x['sha256'] for x in audit['checked_receipts']}
    selected=[]
    for corpus in ('seoul','modu'):
        cohort=[x for x in contract['sources'] if x['corpus']==corpus]
        selected.extend(cohort[i] for i in (0,len(cohort)//2,len(cohort)-1))
    out=ROOT/'work/bareun33_frequency_pilot_20261021_r03'
    c.require(not (out/'RESULT.json').exists(),'pilot_already_complete')
    out.mkdir(parents=True,exist_ok=True)
    sources=[];totals={};started=time.monotonic()
    import run_bareun33_common_source as runner
    for entry in selected:
        rel=runner.source_relative(entry)/'RECEIPT.json';rp=common/rel
        c.require(c.sha(rp)==receipt_map[rel.as_posix()],'B2_source_receipt_changed')
        rec=c.read(rp);tables={}
        for table in ('contexts','occurrences'):
            item=next(x for x in rec['outputs'] if Path(x['path']).name==table+'.parquet')
            path=c.child(rp.parent,item['path'])
            c.require(c.sha(path)==item['sha256'] and path.stat().st_size==item['bytes'],'B2_input_changed')
            tables[table]=pq.read_table(path).to_pylist()
        freq,counts=projection.summarize(tables['contexts'],tables['occurrences'])
        c.require(counts['morphemes']==rec['counts']['morphemes'] and
                  counts['contexts']==rec['counts']['contexts'],'B2_source_accounting')
        dest=out/runner.source_relative(entry);dest.mkdir(parents=True,exist_ok=True)
        rows=[dict(unit=k[0],mode=k[1],base_key=k[2],semantic_key=k[3],quality=k[4],frequency=n)
              for k,n in sorted(freq.items())]
        outputs=formats.encode_tables(dest,{'frequencies':rows})
        sources.append(dict(corpus=entry['corpus'],relative=dest.relative_to(out).as_posix(),
                            parent_receipt_sha256=receipt_map[rel.as_posix()],counts=counts,outputs=outputs))
        total=totals.setdefault(entry['corpus'],Counter());total.update(counts);total['sources']+=1
    report=dict(status='passed_six_source_B2_projection_frequency_pilot',stage_B_complete=False,
                parent_audit_sha256=c.sha(common/'AUDIT.json'),contract_sha256=c.digest(contract),
                counts=totals,sources=sources,elapsed_seconds=time.monotonic()-started,
                code_sha256={name:c.sha(Path(__file__).with_name(name)) for name in
                    ('bareun33_frequency_projection.py','pilot_bareun33_frequency.py',
                     'bareun33_frequency_formats.py','frequency_units_v1.py')},
                limits=['Six sources only; production runner and full B2 audit not yet complete.',
                        'Analysis-view eojeol denominator; original eojeol counted separately.',
                        'Word-tier overrides retain unavailable original character spans.',
                        'Machine homonym groups and unresolved groups are not human gold.'])
    save_retry(out/'RESULT.json',report)
    print(json.dumps({k:report[k] for k in ('status','counts','elapsed_seconds')},ensure_ascii=True))


if __name__=='__main__':main()
