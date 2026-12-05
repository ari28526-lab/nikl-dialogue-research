"""Full-frequency browse, immutable review pages and one release-scoped judgment ledger."""
from array import array
from collections import Counter, defaultdict
from contextlib import closing
from functools import lru_cache
import json
import sqlite3
import sys
import threading
import zlib

from frequency_index import BASE, CAT, INDEX, POS, ROOT, rel, ro
from frequency_prior import records
from build_task_workspace import bind_group, context_parts, form, limits, txt
from server import Store, Problem, digest

PAGE=32

class ScopedStore(Store):
    def __init__(self,data,service):
        self.data=data; self.cards={c['occurrence_id']:c for c in data['cards']}
        self.dataset_hash=digest(data); self.dbpath=service.database
        self.lock=service.lock; self.demo=False; self.service=service

    def legacy(self):
        rows=[r for oid in self.cards for r in self.service.legacy.get(oid,[])]
        return {oid:self.service.legacy.get(oid,[]) for oid in self.cards},digest(rows),rows

    def effective(self,card,states,legacy):
        state=super().effective(card,states,legacy)
        if state['decision'] is None:
            held=[n for n in card['prior_notes'] if n['status']=='held' and n['same_text']
                  and n['span']==[card['target_begin'],card['target_end']] and n['form']==card['lemma']]
            if held:
                state.update(origin='legacy',decision=dict(status='held',group_id=None,pos=card['provisional_pos'],
                    morphology_confirmed=False,note='기존 연구자 보류 · '+held[-1]['jid']))
        return state

    def export(self):
        value=super().export()
        value['events']=[e for e in value['events'] if e['body']['dataset_hash']==self.dataset_hash]
        value['states']={k:v for k,v in value['states'].items() if k in self.cards}
        value['model_proposals']=[x for x in value['model_proposals'] if x['record']['occurrence_id'] in self.cards]
        return value

class Service:
    def __init__(self,base=BASE):
        self.base=base; base.mkdir(exist_ok=True,parents=True)
        self.database=base/'answers.sqlite'; self.lock=threading.RLock()
        with closing(ro(INDEX)) as db:
            self.meta=json.loads(db.execute('select json from metadata').fetchone()[0])
            self.sources=dict(db.execute('select id,source from sources'))
        self.version=self.meta['version']
        if rel.sha(CAT)!=self.meta['catalog_sha256']:raise ValueError('Catalog changed')
        self.release=rel.read(CAT)['releases'][self.version]
        self.legacy=defaultdict(list);self.prior=defaultdict(list)
        with closing(sqlite3.connect(self.database)) as db:
            db.executescript('''create table if not exists current(oid text primary key,revision integer,decision text,event_id integer);
                create table if not exists events(id integer primary key,request_id text unique not null,at text not null,kind text not null,body text not null);
                create table if not exists preferences(key text primary key,value text);
                create table if not exists proposals(request_id text primary key,at text not null,oid text not null,dataset_hash text not null,body_hash text not null,record text not null);
                create table if not exists identity(oid text primary key,corpus,term integer);
                create table if not exists baseline(oid text primary key,grp);
                create table if not exists binding(hash text primary key);
                create index if not exists by_term on identity(term,corpus);''')
            expected=self.meta['catalog_sha256']
            db.execute('insert or ignore into binding values(?)',(expected,))
            if db.execute('select count(*) from binding').fetchone()[0]!=1:raise ValueError('Answer ledger belongs to another release')
            self.load_prior(db)
            db.commit()

    @lru_cache(maxsize=5)
    def source(self,corpus,source):
        return rel.selected_source(CAT,self.version,corpus,source)[1]

    @lru_cache(maxsize=64)
    def groups(self,lemma,pos):
        g=rel.dictionary_groups(self.release,lemma,pos)
        groups=[]
        for group in g['candidate_groups']:
            entries=[e for e in group['entries'] if e['pos'] in POS.get(pos,[])]
            if entries:groups.append(dict(group_id=group['group_id'],entries=entries))
        return dict(g,candidate_groups=groups)

    def oid(self,c,s,u,i):return digest([self.version,c,s,u['utterance_id'],i])

    def load_prior(self,db):
        count=Counter();evidence=defaultdict(list)
        with closing(ro(INDEX)) as idx:
            for r in sorted(records(),key=lambda r:(r['corpus'],r['source'] or '')):
                c,s=r['corpus'],r['source'];count['active']+=1
                us=[u for doc in self.source(c,s) for u in doc['utterances'] if u['utterance_id']==r['uid']]
                exact=[]
                if len(us)==1 and txt(us[0])==r['text']:
                    exact=[(i,m) for i,m in enumerate(us[0]['analysis']['morphemes']) if list(limits(m))==r['span']
                           and form(m)==r['form'] and m['pos']==r['pos']]
                note=dict(jid=r['jid'],stage=r['stage'],status=r['status'],details=r['details'],tags=r['tags'],
                          span=r['span'],form=r['form'],same_text=len(us)==1 and txt(us[0])==r['text'],exact=len(exact)==1, matched_oid=self.oid(c,s,us[0],exact[0][0]) if len(exact)==1 else None)
                self.prior[c,s,r['uid']].append(note)
                if len(exact)!=1 or r['stage']!='semantics' or r['status']!='confirmed' or not r['group']:continue
                old={(str(e.get('target_id') or e.get('target') or e.get('entry_id')),e['pos'],e['definition'])
                     for e in r['evidence'] if not r['target'] or str(e.get('target_id'))==str(r['target'])}
                new={(str(e['target_id']),e['pos'],e['definition']) for g in self.groups(r['form'],r['pos'])['candidate_groups']
                     if g['group_id']==r['group'] for e in g['entries']}
                if not old.intersection(new):continue
                oid=self.oid(c,s,us[0],exact[0][0])
                term=idx.execute('select id from terms where lemma=? and pos=?',(r['form'],r['pos'])).fetchone()[0]
                db.execute('insert or ignore into identity values(?,?,?)',(oid,c,term))
                evidence[oid].append(dict(judgment_id=r['jid'],stage='semantics',status='confirmed',
                    structured_judgment=dict(r['details'],selected_group_id=r['group'],pos=r['pos'])))
        db.execute('delete from baseline')
        for oid,rows in evidence.items():
            groups={r['structured_judgment']['selected_group_id'] for r in rows}
            if len(groups)==1:
                self.legacy[oid]=rows
                db.execute('insert into baseline values(?,?)',(oid,groups.pop()))
        self.prior_stats=dict(active=count['active'],confirmed=len(self.legacy))

    def browse(self,params):
        corpus=params.get('corpus','modu')
        if corpus not in ('modu','seoul'):raise ValueError('Unknown corpus')
        q=params.get('q','').strip();pos=params.get('pos','')
        offset=max(0,int(params.get('offset',0)))
        cond=[corpus+'>0'];args=[]
        if q:cond.append('instr(lemma,?)>0');args.append(q)
        if pos:cond.append('pos=?');args.append(pos)
        if params.get('ambiguous','1')=='1':cond.append('groups_n>=2')
        where=' and '.join(cond)
        with closing(ro(INDEX)) as db:
            total=db.execute('select count(*) from terms where '+where,args).fetchone()[0]
            db.row_factory=sqlite3.Row
            rows=[dict(r) for r in db.execute('select * from terms where '+where+' order by '+corpus+' desc,lemma,pos limit 30 offset ?',(*args,offset))]
        return dict(rows=rows,total=total,meta=self.meta,prior=self.prior_stats)

    @lru_cache(maxsize=48)
    def positions(self,term,corpus):
        with closing(ro(INDEX)) as db:
            db.row_factory=sqlite3.Row
            row=db.execute('select * from terms where id=?',(term,)).fetchone()
            blob=db.execute('select refs from postings where term=? and corpus=?',(term,corpus)).fetchone()
            if not row or not blob:raise Problem(404,'출현이 없습니다.')
            buf=array('I');buf.frombytes(zlib.decompress(blob[0]))
            if self.meta['array_byteorder']!=sys.byteorder:buf.byteswap()
            return dict(row),list(zip(buf[::2],buf[1::2]))

    @lru_cache(maxsize=12)
    def page(self,term,corpus,start):
        row,postings=self.positions(term,corpus)
        if not 0<=start<row[corpus]:raise Problem(404,'출현 범위를 벗어났습니다.')
        # Global fixed pages make packet membership stable across navigation and PCs.
        if start%PAGE:raise ValueError('잘못된 페이지 위치입니다.')
        lemma,pos=row['lemma'],row['pos'];g=self.groups(lemma,pos)
        cards=[];offset=0
        for sid,n in postings:
            low=start-offset;high=start+PAGE-offset;offset+=n
            if low>=n:continue
            if high<=0:break
            source=self.sources[sid];matched=0
            for doc in self.source(corpus,source):
                us=doc['utterances']
                for j,u in enumerate(us):
                    for i,m in enumerate(u['analysis']['morphemes']):
                        if form(m)!=lemma or m['pos']!=pos:continue
                        if low<=matched<high:
                            base=dict(release=self.version,dictionary=self.meta['dictionary'],corpus=corpus,source=source,
                                      document=doc['discourse_id'],uid=u['utterance_id'],text=txt(u),context=context_parts(us,j))
                            card=bind_group(base,u,m,g,offset-n+matched+1)
                            oid=self.oid(corpus,source,u,i)
                            card.update(occurrence_id=oid,question_group_id='selected',applicable_dictionary_pos=POS.get(pos,[]))
                            card['prior_notes']=[r for r in self.prior[corpus,source,u['utterance_id']] if r['span'] and
                                r['span'][0]<card['target_end'] and r['span'][1]>card['target_begin']]
                            card['prior_pos_confirmed']=any(r['stage']=='morphology' and r['status']=='confirmed' and r['matched_oid']==oid
                                and (r['details'].get('pos')==pos or r['details'].get('target',{}).get('pos_code')==pos)
                                for r in card['prior_notes'])
                            card['content_hash']=digest({k:v for k,v in card.items() if k!='content_hash'})
                            cards.append(card)
                        matched+=1
            if matched!=n:raise ValueError('Discourse and frequency occurrence counts differ')
        if len(cards)!=min(PAGE,row[corpus]-start):raise ValueError('Incomplete page')
        with closing(sqlite3.connect(self.database)) as db:
            db.executemany('insert or ignore into identity values(?,?,?)',((c['occurrence_id'],corpus,term) for c in cards));db.commit()
        data=dict(cards=cards,dictionary={'selected':g},dictionary_version=self.meta['dictionary'],analysis_version=self.version,
                  guideline_version='group_id_review_v1',scope=f"{lemma}/{pos} · {start+1}–{start+len(cards)} / {row[corpus]:,} · 바른 3.4.0")
        return ScopedStore(data,self)

    def tally(self,term,corpus):
        row,_=self.positions(term,corpus)
        with closing(ro(self.database)) as db:
            counts=dict(db.execute("""select case when c.decision is null or c.decision='null' then b.grp
                when json_extract(c.decision,'$.status')='confirmed' then json_extract(c.decision,'$.group_id') end as g,count(*)
                from identity i left join current c using(oid) left join baseline b using(oid)
                where i.term=? and i.corpus=? group by g having g is not null""",(term,corpus)))
        return dict(total=row[corpus],groups=counts,pending=row[corpus]-sum(counts.values()))
