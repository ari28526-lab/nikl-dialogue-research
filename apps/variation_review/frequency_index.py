"""Index the verified per-source frequency counts for interactive corpus navigation."""
from array import array
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import zlib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts/python'))
import analysis_release as rel

CAT = ROOT/'config/analysis_release_bareun340_20261105.json'
FREQ = ROOT/'outputs/reports/FREQUENCY_bareun340_all_forms.json'
CACHE = ROOT/'work/review_target_counts_340/full.sqlite'
BASE = ROOT/'outputs/reviews/frequency_review_bareun340'
INDEX = BASE/'frequency.sqlite'
POS = {'NNG':['명사'],'NNP':['명사'],'NNB':['명사','의존 명사'],'NR':['수사'],'NP':['대명사'],
       'VV':['동사'],'VA':['형용사'],'VX':['보조 동사','보조 형용사'],'MM':['관형사'],
       'MMD':['관형사'],'MMA':['관형사'],'MMN':['관형사'],'MAG':['부사'],'MAJ':['부사'],'IC':['감탄사'],
       'VCP':['서술격 조사'],'VCN':['형용사'],'XR':['어근'],'XPN':['접사'],'XSN':['접사'],'XSV':['접사'],'XSA':['접사']}
for tag in ('JKS','JKC','JKG','JKO','JKB','JKV','JKQ','JX','JC'):
    POS[tag]=['조사']
for tag in ('EP','EF','EC','ETN','ETM'):
    POS[tag]=['어미']

def ro(path):
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)

def lemma_forms(form,pos):
    return [form,form+'다'] if pos in ('VV','VA','VX','VCP','VCN','XSV','XSA') and not form.endswith('다') else [form]

def build():
    frequency=rel.read(FREQ)
    catalog_sha=rel.sha(CAT)
    binding='all_v1:'+catalog_sha
    assert frequency['binding']==binding and frequency['scope']=='all_lemma_pos_full_corpora'
    release=rel.read(CAT)['releases'][frequency['version']]
    dictionary=Path(release['dictionary'])
    if rel.sha(dictionary)!=release['dictionary_sha256']:
        raise ValueError('Dictionary checksum mismatch')
    entries=frequency['rows']
    index={(r['lemma'],r['pos']):i for i,r in enumerate(entries)}
    forms=defaultdict(set)
    for key,i in index.items():
        for form in lemma_forms(*key):
            for pos in POS.get(key[1],[]):
                forms[form,pos].add(i)
    groups=defaultdict(set)
    with closing(ro(dictionary)) as db:
        for word,pos,g in db.execute('select distinct lemma,pos,group_id from entries'):
            for i in forms.get((word,pos),()):
                groups[i].add(g)
    BASE.mkdir(exist_ok=True,parents=True)
    tmp=INDEX.with_suffix('.building.sqlite')
    if INDEX.exists() or tmp.exists():raise FileExistsError('Frequency index already exists')
    with closing(sqlite3.connect(tmp)) as db, closing(ro(CACHE)) as src:
        db.executescript('''create table terms(id integer primary key,lemma,pos,seoul integer,modu integer,groups_n integer);
            create index forms on terms(lemma,pos);
            create table sources(id integer primary key,corpus,source);
            create table postings(term integer,corpus,refs blob, primary key(term,corpus));
            create table metadata(json);''')
        db.executemany('insert into terms values(?,?,?,?,?,?)',
            ((i,r['lemma'],r['pos'],r['seoul'],r['modu'],len(groups.get(i,()))) for i,r in enumerate(entries)))
        for corpus in ('seoul','modu'):
            postings=defaultdict(lambda:array('I'))
            totals=defaultdict(int)
            covered=set()
            for source,items in src.execute('select source,items from counts where binding=? and corpus=? order by source',(binding,corpus)):
                if source not in release['sources'][corpus]:raise ValueError('Unexpected source')
                sid=db.execute('insert into sources(corpus,source) values(?,?)',(corpus,source)).lastrowid
                covered.add(source)
                for form,pos,n in json.loads(items):
                    i=index[form,pos]
                    postings[i].extend((sid,n))
                    totals[i]+=n
            if covered!=set(release['sources'][corpus]) or any(totals[i]!=r[corpus] for i,r in enumerate(entries)):
                raise ValueError('Source index does not reproduce the full frequency table')
            db.executemany('insert into postings values(?,?,?)',((i,corpus,zlib.compress(buf.tobytes())) for i,buf in postings.items()))
        meta=dict(version=frequency['version'],dictionary=release['dictionary_release'],catalog_sha256=catalog_sha,
                  frequency_sha256=rel.sha(FREQ),totals=frequency['totals'],forms=len(entries),array_byteorder=sys.byteorder)
        db.execute('insert into metadata values(?)',(json.dumps(meta),))
        db.commit()
        assert db.execute('pragma quick_check').fetchone()==('ok',)
    tmp.rename(INDEX)
    print(json.dumps(meta))

if __name__=='__main__':build()
