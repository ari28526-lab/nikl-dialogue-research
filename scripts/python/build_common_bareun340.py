"""Build a versioned common Seoul/Modu research DB and refresh the three-corpus frequencies."""

from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
import hashlib
from itertools import islice
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import zlib

from aihub_mal_group_pilot import FREQUENCY as OLD_FREQ, frequency_manifest
from analysis_release import checked_dictionary, checked_release, read, sha, source_from_release
from build_aihub_occurrence_lexicon import GIB, emit, limit_sqlite, run_lock
from build_aihub_urimalsaem_index import DDL as LEXICON_DDL
from build_three_corpus_frequency import SCHEMA, UPSERT, frozen_uri, open_frozen, project_token, verify
from frequency_units_v1 import lexical_words, norm, pos
from three_corpus_occurrences import CAT, DA_POS, POS, ROOT, dialect_reference


VERSION = 'bareun340_20261105'
FORM_TOTALS = ROOT / 'outputs/reports/FREQUENCY_bareun340_all_forms.json'
AIHUB_VERIFIED = Path('E:/AIHUB_TEXT/우리말샘_출현별_20261205/VERIFIED.json')
OUTPUT = ROOT / 'outputs/common_bareun340_20261206'
CORPORA = ('seoul', 'modu')
BLOCK_ROWS = 256
COMMIT_SOURCES = 12
CAP = 6 * GIB
FLOOR = 7 * GIB
DDL = '''
CREATE TABLE sources(id INTEGER PRIMARY KEY, corpus TEXT, source TEXT, digest TEXT, UNIQUE(corpus,source));
CREATE TABLE documents(id INTEGER PRIMARY KEY, source_id INTEGER, discourse_id TEXT, n INTEGER, data BLOB,
 UNIQUE(source_id,discourse_id));
CREATE TABLE blocks(document_id INTEGER, start INTEGER, n INTEGER, data BLOB,
 PRIMARY KEY(document_id,start)) WITHOUT ROWID;
CREATE TABLE group_counts(corpus TEXT, unit TEXT, form TEXT, pos TEXT, group_id TEXT, frequency INTEGER,
 PRIMARY KEY(corpus,unit,form,pos,group_id)) WITHOUT ROWID;
'''


def encode(value):
    return zlib.compress(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 1)


def normalized_keys(reference):
    totals = {corpus: Counter() for corpus in CORPORA}
    for row in reference['rows']:
        key = norm(row['lemma']), pos(row['pos'])
        for corpus in CORPORA:
            if row[corpus]:
                totals[corpus][key] += row[corpus]
    return totals


def scope_names(release, corpus, pilot):
    names = sorted(release['sources'][corpus])
    if not pilot:
        return names
    if corpus == 'seoul':
        return names[:16]
    return sorted({names[0],names[1],names[2],names[len(names)//2],names[-1]})


def create_lexicon(db, dictionary, expected):
    pairs = (expected['seoul'] + expected['modu']).items()
    db.executemany('INSERT INTO forms(form,pos,frequency) VALUES(?,?,?)', ((f,p,n) for (f,p),n in sorted(pairs)))
    db.execute('ATTACH DATABASE ? AS dictionary', (frozen_uri(dictionary),))
    db.execute('CREATE TEMP TABLE mapping(pos,lexpos,allow_da,PRIMARY KEY(pos,lexpos)) WITHOUT ROWID')
    db.executemany('INSERT INTO mapping VALUES(?,?,?)', ((tag,label,tag in DA_POS) for tag,ls in POS.items() for label in ls))
    db.execute('''INSERT OR IGNORE INTO candidates SELECT f.id,d.target FROM forms f JOIN mapping m ON f.pos=m.pos
                  CROSS JOIN dictionary.entries d ON d.lemma=f.form AND d.pos=m.lexpos''')
    db.execute('''INSERT OR IGNORE INTO candidates SELECT f.id,d.target FROM forms f JOIN mapping m ON f.pos=m.pos
                  CROSS JOIN dictionary.entries d ON d.lemma=f.form||'다' AND d.pos=m.lexpos
                  WHERE m.allow_da=1 AND substr(f.form,-1)!='다' ''')

    def records():
        for target, group, lemma, word, tag, definition, raw in db.execute('''
            SELECT d.target,d.group_id,d.lemma,d.word,d.pos,d.definition,d.raw
            FROM (SELECT DISTINCT target FROM candidates) c JOIN dictionary.entries d USING(target)'''):
            sense = json.loads(zlib.decompress(raw))['senseinfo']
            kind = sense.get('type', '')
            regions = [record['region'] for record in sense.get('region_info', []) if record.get('region')]
            yield (target, group, lemma, word, tag, definition, kind, json.dumps(regions, ensure_ascii=False),
                   dialect_reference(definition) if kind == '방언' else '')

    db.executemany('INSERT INTO lexicon VALUES(?,?,?,?,?,?,?,?,?)', records())
    db.execute('CREATE INDEX lexicon_group ON lexicon(group_id,target)')


def project(corpus, utterance, keys, machine_groups):
    original, analysis = utterance['original'], utterance['analysis']
    raw = original.get('text') if corpus == 'seoul' else original.get('form')
    override = analysis.get('text_override')
    if isinstance(override, dict):
        before = override['text']
    elif corpus == 'seoul':
        before = override
    else:
        before = (analysis.get('input_and_response') or {}).get('form')
    if before is not None and not isinstance(before, str):
        raise ValueError('Unrecognized saved analysis input format')
    analyzed = before if before is not None else raw
    result = []
    tokens = {}
    for m in analysis.get('morphemes', []):
        if corpus == 'seoul':
            lemma = m['morph']
            token = m['request_id'], m['sentence_index'], m['token_index']
            display = m['token_text'], m['token_begin_in_utterance'], m['token_end_in_utterance']
        else:
            lemma = m['morph_surface']
            token = (m['token_index'],)
            begin = m['token_begin_utf32']
            length = m['token_length_utf32']
            display = m['token_surface'], begin, None if begin is None or length is None else begin + length
        tag = m['pos']
        form_id = keys[norm(lemma), pos(tag)]
        target = str(m['urimal_target_id']) if m.get('urimal_target_id') else None
        group = machine_groups.get(target)
        record = [lemma, tag, m['morph_begin_utf32'], m['morph_length_utf32'], m['morph_index'],
                  form_id, target, group, m.get('sense_no'), m.get('mapping_status')]
        if token not in tokens:
            tokens[token] = [*display, []]
        elif tokens[token][:3] != list(display):
            raise ValueError('Token coordinates conflict within the same native occurrence')
        tokens[token][3].append(record)
    for key, token in tokens.items():
        result.append([list(key), *token])
    return dict(utterance_id=utterance['utterance_id'], turn_order=utterance['turn_order'], original=original,
                input=analyzed, status=analysis['status'], source_gaps=analysis.get('source_gaps'), text_override=override,
                tokens=result)


def count(record, main, sem):
    tokens = record['tokens']
    if record['status'] == 'response_saved' and record['input'] is not None:
        for unit in record['input'].split():
            main['surface_eojeol', unit, '', False] += 1
    for _, _, _, _, parts in tokens:
        morphs, words = project_token(tuple((p[0], p[1]) for p in parts))
        for form, tag in morphs:
            main['morpheme',form,tag,False] += 1
        for form, tag, composed in words:
            main['word',form,tag,composed] += 1
        if any(p[7] for p in parts):
            for (form, tag), p in zip(morphs, parts, strict=True):
                if p[7]:
                    sem['morpheme',form,tag,p[7]] += 1
            items = [dict(lemma=p[0],pos=p[1],group=p[7]) for p in parts]
            for word,tag,group,_,_ in lexical_words(items):
                if group.startswith('urimal:'):
                    sem['word',word,tag,group.split(':',1)[1]] += 1


def source_part(db, corpus, source, docs, receipt, keys, groups):
    main, sem = Counter(),Counter()
    rows = analyzed = 0
    sid = db.execute('INSERT INTO sources(corpus,source,digest) VALUES(?,?,?)',(corpus,source,receipt)).lastrowid
    for d in docs:
        turns = d['utterances']
        did = db.execute('INSERT INTO documents(source_id,discourse_id,n,data) VALUES(?,?,?,?)',
                         (sid,d['discourse_id'],len(turns),encode({k:v for k,v in d.items() if k!='utterances'}))).lastrowid
        iterator = iter(turns)
        for start in range(0, len(turns), BLOCK_ROWS):
            block = [project(corpus,u,keys,groups) for u in islice(iterator, BLOCK_ROWS)]
            for record in block:
                count(record,main,sem)
                rows += 1
                analyzed += record['status'] == 'response_saved'
            db.execute('INSERT INTO blocks VALUES(?,?,?,?)',(did,start,len(block),encode(block)))
    packed = Counter()
    units = Counter()
    composed = 0
    for (unit, form, tag, is_composed), n in main.items():
        packed[unit,form,tag] += n
        units[unit] += n
        composed += n if is_composed else 0
    db.executemany(UPSERT, ((corpus,unit,form,tag,n,main[unit,form,tag,True]) for (unit,form,tag),n in packed.items()))
    db.executemany('''INSERT INTO group_counts VALUES(?,?,?,?,?,?) ON CONFLICT DO UPDATE
                       SET frequency=frequency+excluded.frequency''', ((corpus,*key,n) for key,n in sem.items()))
    db.execute('INSERT INTO completed VALUES(?,?,?,?,?,?,?,?)',
               (corpus,source,rows,analyzed,units['morpheme'],units['word'],composed,units['surface_eojeol']))
    return rows, units['morpheme']


def build(output, pilot, gate, preflight, resume_gate=None):
    catalog = read(CAT)
    release = catalog['releases'][VERSION]
    release_root = checked_release(release)
    dictionary = checked_dictionary(release)
    expected = normalized_keys(read(FORM_TOTALS))
    lex_receipt = read(AIHUB_VERIFIED)
    with closing(open_frozen(OLD_FREQ)) as base:
        old_binding,_ = frequency_manifest(base)
        if lex_receipt['status']!='passed' or lex_receipt['contract']['frequency_binding_sha256']!=hashlib.sha256(old_binding.encode()).hexdigest():
            raise ValueError('AI Hub analyzed research release does not match the audited frequency input')
    contract = dict(version=VERSION,catalog=sha(CAT),forms=sha(FORM_TOTALS),builder=sha(Path(__file__)),
                    frequency_rules=sha(Path(__file__).with_name('frequency_units_v1.py')),dictionary=release['dictionary_sha256'],
                    aihub_binding=lex_receipt['contract']['frequency_binding_sha256'])
    if not pilot:
        approved = read(gate) if gate else {}
        if approved.get('status')!='passed' or approved.get('contract')!=contract:
            raise ValueError('The matching common-data pilot must pass first')
    emit(stage='preflight',scope='pilot' if pilot else 'full',free_gib=round(shutil.disk_usage(output.anchor).free/GIB,2),
         sources={c:len(release['sources'][c]) for c in CORPORA},morphemes={c:sum(expected[c].values()) for c in CORPORA})
    if preflight:
        return
    if shutil.disk_usage(output.anchor).free < (1*GIB if pilot else CAP+FLOOR):
        raise OSError('Insufficient free disk space for the bounded versioned DB')
    final = output/'common.sqlite'
    if final.exists():
        raise FileExistsError('The versioned common DB already exists')
    output.mkdir(parents=True,exist_ok=True)
    building=output/'common.building.sqlite'
    with run_lock(output), closing(sqlite3.connect(building.as_uri()+'?mode=rwc',uri=True)) as db:
        limit_sqlite(db, (1*GIB if pilot else CAP))
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='sources'").fetchone():
            db.executescript(LEXICON_DDL+DDL+SCHEMA)
            with db:
                db.execute('INSERT INTO metadata VALUES(?,?)',('contract',json.dumps(contract)))
        else:
            existing = json.loads(db.execute("SELECT value FROM metadata WHERE key='contract'").fetchone()[0])
            if existing != contract:
                prior = read(resume_gate) if resume_gate and not pilot else {}
                if (prior.get('status') != 'passed' or prior.get('contract') != existing
                        or dict(existing, builder=contract['builder']) != contract):
                    raise ValueError('Existing staging DB belongs to another contract')
                with db:
                    db.execute('INSERT INTO metadata VALUES(?,?)', ('resumed_builder', existing['builder']))
                    db.execute("UPDATE metadata SET value=? WHERE key='contract'", (json.dumps(contract),))
        if not db.execute("SELECT 1 FROM metadata WHERE key='lexicon_ready'").fetchone():
            with db:
                create_lexicon(db,dictionary,expected)
                db.execute("INSERT INTO metadata VALUES('lexicon_ready','yes')")
        else:
            db.execute('ATTACH DATABASE ? AS dictionary',(frozen_uri(dictionary),))
        keys={(f,p):i for i,f,p in db.execute('SELECT id,form,pos FROM forms')}
        groups=dict(db.execute('SELECT target,group_id FROM dictionary.entries'))
        db.execute('DETACH DATABASE dictionary')
        completed=set(db.execute('SELECT corpus,part FROM completed'))
        for corpus in CORPORA:
            names=scope_names(release,corpus,pilot)
            pending = ((i, source) for i, source in enumerate(names,1) if (corpus, source) not in completed)
            while batch := list(islice(pending, COMMIT_SOURCES)):
                if shutil.disk_usage(output).free < FLOOR:
                    raise OSError('Workspace free-space floor reached')
                with db:
                    for i, source in batch:
                        docs = source_from_release(release, release_root, corpus, source)
                        source_part(db,corpus,source,docs,release['sources'][corpus][source]['sha256'],keys,groups)
                if batch[0][0] // 250 != (i + 1) // 250 or i == len(names):
                    emit(stage='sources_saved',corpus=corpus,complete=i,total=len(names))
        checked_release(release)
        if sha(CAT) != contract['catalog']:
            raise ValueError('The registered release catalog changed during the build')
        verify(db)
        if not pilot:
            for corpus in CORPORA:
                actual = {(f,p):n for f,p,n in db.execute("SELECT form,pos,frequency FROM entries WHERE corpus=? AND unit='morpheme'",(corpus,))}
                if actual!=expected[corpus]:
                    raise ValueError(f'{corpus} saved morphology frequencies do not match the registered 3.4 index')
        with db:
            db.executemany('INSERT INTO metadata VALUES(?,?)', [('status','verified'),('scope','pilot' if pilot else 'full')])
        totals = list(db.execute('SELECT * FROM totals ORDER BY corpus'))
    building.rename(final)
    report=dict(status='passed',scope='pilot' if pilot else 'full',contract=contract,totals=totals)
    (output/'VERIFIED.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    emit(stage='verified',**report)


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=OUTPUT)
    parser.add_argument('--pilot',action='store_true')
    parser.add_argument('--pilot-gate',type=Path)
    parser.add_argument('--resume-gate',type=Path)
    parser.add_argument('--preflight',action='store_true')
    args=parser.parse_args()
    build(args.output.resolve(),args.pilot,args.pilot_gate,args.preflight,args.resume_gate)
