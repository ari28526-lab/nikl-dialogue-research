"""Literal concordance of the frozen transcription columns, no audio or API."""
import csv,gzip,hashlib,json,re,time
from collections import Counter
from pathlib import Path
import argparse

PAT=re.compile(r'([가-힣])(\s*)(이었|이어|이였|였|여가지고|여갖고|여서|여도|여야|여요)')
SPECIAL=re.compile(r'때무[녀녔]|때문[여였]')
def coda(c):return 0xac00<=ord(c)<=0xd7a3 and (ord(c)-0xac00)%28!=0
def extract(text):
    hits=[]
    for x in PAT.finditer(text):
        if not coda(x[1]):continue
        a=x.start()
        while a>0 and 0xac00<=ord(text[a-1])<=0xd7a3:a-=1
        b=x.end()
        while b<len(text) and 0xac00<=ord(text[b])<=0xd7a3:b+=1
        noun=text[a:x.start()+1]
        kind=('완전형_이었' if x[3]=='이었' else '완전형_이어' if x[3]=='이어' else '이였_비교형' if x[3]=='이였' else '였_축약표기후보' if x[3]=='였' else '여_축약표기후보')
        flags=[]
        if x[2]:flags.append('띄어쓰기_검토')
        if kind=='여_축약표기후보' and noun.endswith('들'):flags.append('들이다계열_동사가능')
        hits.append(dict(noun_text=noun,surface=text[a:b],category=kind,begin_utf32=a,end_utf32=b,
            matched_sequence=x.group(),focus_ttaemun=noun.endswith('때문'),review_flags=flags,
            nominal_status='전사문맥에서_확인필요',glide_status='표기검색_음성판정아님',human_review='미검토'))
    for x in SPECIAL.finditer(text):
        if any(h['begin_utf32']<=x.start()<h['end_utf32'] for h in hits):continue
        a=x.start();b=x.end()
        while b<len(text) and 0xac00<=ord(text[b])<=0xd7a3:b+=1
        hits.append(dict(noun_text='때문',surface=text[a:b],category='때무녀_특별검색후보',begin_utf32=a,end_utf32=b,
            matched_sequence=x.group(),focus_ttaemun=True,review_flags=[],nominal_status='전사문맥에서_확인필요',
            glide_status='표기검색_음성판정아님',human_review='미검토'))
    return hits

def main(a):
    a.output.mkdir(parents=True,exist_ok=True)
    counts=Counter();types=Counter();start=time.monotonic()
    out=(a.output/'transcription_occurrences.jsonl').open('w',encoding='utf8')
    def add(corpus,source,uid,text):
        counts[corpus+'_utterances']+=1
        for hit in extract(text):
            hit.update(corpus=corpus,source=source,utt_id=uid,utterance=text)
            hit['occurrence_id']=hashlib.sha256((corpus+'|'+source+'|'+uid+'|'+str(hit['begin_utf32'])).encode()).hexdigest()[:20]
            out.write(json.dumps(hit,ensure_ascii=False)+'\n')
            counts[corpus+':'+hit['category']]+=1;counts['all:'+hit['category']]+=1
            if hit['focus_ttaemun']:counts['focus:'+hit['category']]+=1
            types[(corpus,hit['noun_text'],hit['surface'],hit['category'])]+=1
    # Retain source originals. Seoul text overrides never replace transcript text.
    for p in sorted((a.input/'seoul').glob('*/discourse.json.gz')):
        with gzip.open(p,'rt',encoding='utf8') as f:d=json.load(f)
        counts['seoul_sources']+=1
        for u in d['utterances']:
            text=u['original'].get('text','')
            if text.strip():add('seoul',p.parent.name,u['utterance_id'],text)
    inputs=[json.loads(x) for x in a.inventory.read_text('utf-8-sig').splitlines() if x.strip()]
    for j,item in enumerate(inputs):
        p=a.input/'modu'/Path(item['receipt_relative']).parent/'utterances.csv.gz'
        nu=0
        with gzip.open(p,'rt',encoding='utf-8-sig',newline='') as f:
            rd=csv.reader(f);header=next(rd);uidx=header.index('utt_id');txtidx=header.index('form')
            for row in rd:
                nu+=1;add('modu',item['source_file'],row[uidx],row[txtidx])
        if nu!=item['utterances']:raise ValueError('source_utterance_count_mismatch')
        counts['modu_sources']+=1
        if (j+1)%1000==0:print(json.dumps({'sources':j+1,'elapsed_seconds':round(time.monotonic()-start,1)}),flush=True)
    out.close()
    rows=[dict(corpus=k[0],noun_text=k[1],surface=k[2],category=k[3],count=n) for k,n in types.most_common()]
    (a.output/'transcription_types.json').write_text(json.dumps(rows,ensure_ascii=False),encoding='utf8')
    summary=dict(status='complete_transcription_string_scan',counts=dict(counts),elapsed_seconds=time.monotonic()-start,
        units='Literal text hits; not automatic nominal confirmation or acoustic realization counts.',
        scope='Seoul original utterance-tier text; Modu frozen 3.3 utterance CSV form. No audio read. Modu edge whitespace follows baseline strip.',
        patterns={'general':'coda-final syllable + optional whitespace + ieot/ieo/iyeot/yeot/yeoseo/yeodo/yeoya/yeoyo/yeogajigo/yeogatgo',
            'special':'ttaemunyeo/ttaemunyeot and ttaemun+yeo/yeot'},
        limitations=['Some consonant+yeo strings are verbs, names or word boundaries; review flags and concordance preserve these.',
            'Full spelling does not establish non-gliding pronunciation. Zero spelling hits do not establish absence in speech.',
            'Counts reflect these literal patterns only, not every possible ending or spelling variant.'],audio_files_read=0,new_api_calls=0)
    (a.output/'TRANSCRIPTION_SUMMARY.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(summary,ensure_ascii=True),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--inventory',type=Path,required=True);p.add_argument('--output',type=Path,required=True);main(p.parse_args())
