"""Count all lemma/POS tokens on the registered release, with source checkpoints."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts/python'))
import analysis_release as releases


def count_source(job):
    corpus, source, receipt_path, checksum = job
    if releases.sha(receipt_path) != checksum:
        raise ValueError('Source receipt changed')
    receipt = releases.read(receipt_path)
    name = 'morphemes.csv.gz'
    raw = (receipt_path.parent / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt['outputs'][name]['sha256']:
        raise ValueError('Morphology checksum mismatch')
    rows = csv.reader(io.StringIO(gzip.decompress(raw).decode('utf-8-sig'), newline=''))
    header = next(rows)
    form = header.index('morph' if corpus == 'seoul' else 'morph_surface')
    pos = header.index('pos')
    counts = Counter()
    total = 0
    for row in rows:
        total += 1
        counts[(row[form], row[pos])] += 1
    if total != receipt['counts'][corpus + '_morphemes']:
        raise ValueError('Source morphology count mismatch')
    return corpus, source, total, json.dumps([[*k, n] for k, n in counts.items()])


def build(args):
    data = releases.read(args.dataset)
    version = data['analysis_version']
    release = releases.read(args.catalog)['releases'][version]
    if releases.sha(args.catalog) != data['analysis_catalog_sha256']:
        raise ValueError('Review dataset points to a different catalog')
    root = Path(release['root'])
    if releases.sha(root / 'FULL_FINAL.json') != release['final_sha256']:
        raise ValueError('Release final changed')
    final = releases.read(root / 'FULL_FINAL.json')['counts']
    binding = 'all_v1:' + releases.sha(args.catalog)
    args.cache.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(args.cache) as db:
        db.execute('CREATE TABLE IF NOT EXISTS counts(binding,corpus,source,total,items,PRIMARY KEY(binding,corpus,source))')
        done = set(db.execute('SELECT corpus,source FROM counts WHERE binding=?', (binding,)))
        jobs = [(c, s, root / ref['receipt'], ref['sha256'])
                for c, sources in release['sources'].items() for s, ref in sources.items()
                if (c, s) not in done]
        with ProcessPoolExecutor(max_workers=4) as pool:
            for i, result in enumerate(pool.map(count_source, jobs, chunksize=8), 1):
                db.execute('INSERT INTO counts VALUES(?,?,?,?,?)', (binding, *result))
                if i % 96 == 0:
                    db.commit()
            db.commit()
        totals = {}
        counts = Counter()
        samples = {}
        for corpus in release['sources']:
            sources, morphs = db.execute('SELECT count(*),sum(total) FROM counts WHERE binding=? AND corpus=?',
                                         (binding, corpus)).fetchone()
            if sources != final[corpus+'_sources'] or morphs != final[corpus+'_morphemes']:
                raise ValueError('Incomplete corpus')
            totals[corpus] = dict(sources=sources, morphemes=morphs)
            for source,items in db.execute('SELECT source,items FROM counts WHERE binding=? AND corpus=? ORDER BY source', (binding, corpus)):
                for form, pos, n in json.loads(items):
                    counts[(form, pos, corpus)] += n
                    samples.setdefault((form,pos,corpus),source)
    rows = [dict(lemma=k,pos=p,**{c:counts[k,p,c] for c in totals},
                 sources={c:samples[k,p,c] for c in totals if (k,p,c) in samples})
            for k,p in sorted({(k,p) for k,p,_ in counts})]
    for c,scope in totals.items():
        if sum(r[c] for r in rows)!=scope['morphemes']:
            raise ValueError('Frequency totals do not cover all morphology')
    report = dict(version=version,binding=binding,scope='all_lemma_pos_full_corpora',totals=totals,rows=rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp = args.output.with_suffix('.tmp')
    temp.write_text(json.dumps(report,ensure_ascii=False), encoding='utf-8')
    temp.replace(args.output)
    print(totals, len(rows))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('dataset','catalog','cache','output'):
        parser.add_argument('--'+key, type=Path, required=True)
    build(parser.parse_args())
