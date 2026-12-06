"""Audit the registered 3.4 common DB and publish the refreshed comparison frequency DB."""

from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import zlib

from aihub_mal_group_pilot import frequency_manifest
from analysis_release import checked_dictionary, read, selected_source, sha
from build_aihub_occurrence_lexicon import emit, limit_sqlite, remaining_budget, run_lock
from build_aihub_research_release import write_once
from build_common_bareun340 import CAP, CORPORA, FLOOR, OLD_FREQ, OUTPUT, VERSION, CAT, scope_names
from build_three_corpus_frequency import SCHEMA, frozen_uri, open_frozen, verify
from frequency_units_v1 import norm, pos


def coverage_counts(db, corpus):
    counts = Counter()
    blocks = db.execute('''SELECT b.n,b.data FROM blocks b JOIN documents d ON d.id=b.document_id
                          JOIN sources s ON s.id=d.source_id WHERE s.corpus=?''', (corpus,))
    for size, payload in blocks:
        records = json.loads(zlib.decompress(payload))
        if len(records) != size:
            raise ValueError('A block length differs from its stored turns')
        counts.update(record['status'] for record in records)
    return dict(counts)


def audit(output):
    release = read(CAT)['releases'][VERSION]
    native_counts = read(Path(release['root'])/'FULL_FINAL.json')['counts']
    # The registered analysis counts submitted turns. The research DB also
    # stores original turns without an analysis, using the delivery inventory.
    original_turns = {'seoul': 128313, 'modu': 5157997}
    receipt = read(output/'VERIFIED.json')
    if receipt['status']!='passed' or receipt['contract']['catalog']!=sha(CAT):
        raise ValueError('The common DB belongs to a different registered analysis')
    coverage = {}
    with closing(open_frozen(output/'common.sqlite')) as db, closing(open_frozen(checked_dictionary(release))) as dictionary:
        for corpus in CORPORA:
            saved = dict(db.execute('SELECT source,digest FROM sources WHERE corpus=?',(corpus,)))
            native = release['sources'][corpus]
            expected = scope_names(release,corpus,receipt['scope']=='pilot')
            if saved != {source:native[source]['sha256'] for source in expected}:
                raise ValueError('Audit found a missing, extra or changed source')
            rows = db.execute('SELECT sum(n) FROM documents d JOIN sources s ON d.source_id=s.id WHERE s.corpus=?',(corpus,)).fetchone()[0]
            total, analyzed = db.execute('SELECT source_rows,analyzed_rows FROM totals WHERE corpus=?',(corpus,)).fetchone()
            if rows != total or not 0 <= analyzed <= total:
                raise ValueError('Saved original turns and aggregate total differ')
            if receipt['scope']=='full':
                counts = coverage[corpus] = coverage_counts(db, corpus)
                saved = counts.get('response_saved', 0) + counts.get('response_saved_with_coverage_review', 0)
                if (sum(counts.values()) != rows or rows != original_turns[corpus]
                        or counts.get('response_saved', 0) != analyzed or saved != native_counts[corpus+'_utterances']):
                    raise ValueError(f'{corpus}: original/analysis turns differ from the delivery or native audit: {rows}/{saved}')
                emit(stage='turn_coverage_audited', corpus=corpus, counts=counts)
        verify(db)
        mismatch = db.execute('''SELECT 1 FROM (SELECT corpus,unit,form,pos,sum(frequency) n FROM group_counts GROUP BY 1,2,3,4) g
            LEFT JOIN entries e USING(corpus,unit,form,pos) WHERE e.frequency IS NULL OR g.n>e.frequency LIMIT 1''').fetchone()
        if mismatch:
            raise ValueError('A machine Group count exceeds the total form frequency')
        checked_rows = checked_morphs = 0
        for corpus in CORPORA:
            names=sorted(release['sources'][corpus])
            sample=scope_names(release,corpus,True) if receipt['scope']=='pilot' else [names[int(i*(len(names)-1)/11)] for i in range(12)]
            for source in sample:
                _, documents=selected_source(CAT,VERSION,corpus,source)
                for d in documents:
                    turns=d['utterances']
                    if not turns:
                        continue
                    did,=db.execute('SELECT d.id FROM documents d JOIN sources s ON d.source_id=s.id '
                                    'WHERE s.corpus=? AND s.source=? AND d.discourse_id=?',(corpus,source,d['discourse_id'])).fetchone()
                    for i in sorted({0,len(turns)//2,len(turns)-1}):
                        start, blob=db.execute('SELECT start,data FROM blocks WHERE document_id=? AND start<=? ORDER BY start DESC LIMIT 1',(did,i)).fetchone()
                        record=json.loads(zlib.decompress(blob))[i-start]
                        u=turns[i]
                        if (record['original'],record['utterance_id'],record['turn_order'])!=(u['original'],u['utterance_id'],u['turn_order']):
                            raise ValueError('Original transcription, turn or context differs')
                        a, original = u['analysis'], u['original']
                        if corpus=='seoul':
                            override = a.get('text_override')
                            supplied = override['text'] if isinstance(override,dict) else override
                            raw = original.get('text')
                        else:
                            supplied = (a.get('input_and_response') or {}).get('form')
                            raw = original.get('form')
                        if (record['input'],record['status']) != (raw if supplied is None else supplied,a['status']):
                            raise ValueError('Analysis input or saved source status differs')
                        after=[part for token in record['tokens'] for part in token[4]]
                        before=u['analysis'].get('morphemes',[])
                        old = [(m.get('morph',m.get('morph_surface')),m['pos'],m['morph_begin_utf32'],m['morph_length_utf32'],m['morph_index']) for m in before]
                        if [tuple(part[:5]) for part in after]!=old:
                            raise ValueError('Ordered native morphology or coordinates differ')
                        for part, native_morph in zip(after,before,strict=True):
                            if db.execute('SELECT form,pos FROM forms WHERE id=?',(part[5],)).fetchone()!=(norm(part[0]),pos(part[1])):
                                raise ValueError('Morphology and lexicon form key differ')
                            target = str(native_morph['urimal_target_id']) if native_morph.get('urimal_target_id') else None
                            match = dictionary.execute('SELECT group_id FROM entries WHERE target=?',(target,)).fetchone() if target else None
                            if part[6:9] != [target,match[0] if match else None,native_morph.get('sense_no')]:
                                raise ValueError('Stored native sense or dictionary Group key differs')
                        checked_rows += 1
                        checked_morphs += len(after)
    report=dict(status='passed',scope=receipt['scope'],contract=receipt['contract'],checked_rows=checked_rows,
                checked_morphemes=checked_morphs,bytes=(output/'common.sqlite').stat().st_size)
    if coverage:
        report['coverage'] = coverage
    (output/'pending').mkdir(exist_ok=True)
    write_once(output,output/'AUDITED.json',report)
    emit(stage='independent_audit',**report)
    return report


def publish(output, audit_report):
    if audit_report['scope']!='full':
        raise ValueError('Only an independently audited full common DB can update frequencies')
    final=output/'frequency.sqlite'
    if final.exists():
        raise FileExistsError('This comparison frequency version already exists')
    temporary=output/'pending'/'frequency.building.sqlite'
    if temporary.exists():
        raise FileExistsError('An earlier comparison build needs inspection')
    available=remaining_budget(output,CAP,FLOOR)
    with closing(open_frozen(OLD_FREQ)) as source:
        ai_source,_=frequency_manifest(source)
    with closing(sqlite3.connect(temporary.as_uri()+'?mode=rwc',uri=True)) as db:
        limit_sqlite(db,available)
        db.executescript(SCHEMA+'''CREATE TABLE group_counts(corpus TEXT,unit TEXT,form TEXT,pos TEXT,group_id TEXT,frequency INTEGER,
            PRIMARY KEY(corpus,unit,form,pos,group_id)) WITHOUT ROWID;''')
        db.execute('ATTACH DATABASE ? AS old',(frozen_uri(OLD_FREQ),))
        db.execute('ATTACH DATABASE ? AS common',(frozen_uri(output/'common.sqlite'),))
        with db:
            for table in ('entries','completed'):
                db.execute(f"INSERT INTO {table} SELECT * FROM old.{table} WHERE corpus='aihub'")
                db.execute(f'INSERT INTO {table} SELECT * FROM common.{table}')
            db.execute('INSERT INTO group_counts SELECT * FROM common.group_counts')
            verify(db)
            for parent, predicate in (('old',"corpus='aihub'"),('common',"corpus IN ('seoul','modu')")):
                for table in ('entries','completed'):
                    diff=db.execute(f'SELECT 1 FROM (SELECT * FROM {table} WHERE {predicate} EXCEPT '
                                    f'SELECT * FROM {parent}.{table} WHERE {predicate}) LIMIT 1').fetchone()
                    sizes=tuple(db.execute(f'SELECT count(*) FROM {prefix}{table} WHERE {predicate}').fetchone()[0]
                                for prefix in ('',parent+'.'))
                    if diff or sizes[0]!=sizes[1]:
                        raise ValueError('Comparison rows do not agree with their verified input database')
            db.executemany('INSERT INTO metadata VALUES(?,?)',[
                ('status','verified'),('aihub_source_binding',ai_source),('group_counts','seoul_bareun340_machine'),
                ('analysis_label','서울·모두 바른 3.4 공통 분석판 · AI Hub 기존 로컬 바른판'),
                ('common340_audit',json.dumps(audit_report['contract']))])
        totals=list(db.execute('SELECT * FROM totals ORDER BY corpus'))
    temporary.rename(final)
    emit(stage='frequency_published',totals=totals,bytes=final.stat().st_size)


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=OUTPUT)
    parser.add_argument('--publish',action='store_true')
    args=parser.parse_args()
    root=args.output.resolve()
    report=audit(root)
    if args.publish:
        with run_lock(root):
            publish(root,report)
