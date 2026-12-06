"""Read the stored 3.4 common analysis by corpus, source and utterance."""

from argparse import ArgumentParser
from contextlib import closing
import json
from pathlib import Path
import sys
import zlib

from analysis_release import read
from build_common_bareun340 import CORPORA, OUTPUT
from build_three_corpus_frequency import open_frozen
from query_aihub_research_release import candidate_rows


def contextual_record(output, corpus, source=None, utterance=None, radius=2):
    """Return one actual stored utterance and neighbors from the same document."""
    audit = read(output/'AUDITED.json')
    with closing(open_frozen(output/'common.sqlite')) as db:
        contract, = db.execute("SELECT value FROM metadata WHERE key='contract'").fetchone()
        if audit['status']!='passed' or audit['contract']!=json.loads(contract):
            raise ValueError('The common DB does not have a matching independent audit')
        candidates = db.execute('''SELECT s.source,d.id,d.discourse_id,d.n FROM sources s
            JOIN documents d ON d.source_id=s.id WHERE s.corpus=? AND (? IS NULL OR s.source=?)
            ORDER BY s.source,d.id''',(corpus,source,source))
        for name,did,document,size in candidates:
            match = None
            for start,blob in db.execute('SELECT start,data FROM blocks WHERE document_id=? ORDER BY start',(did,)):
                block=json.loads(zlib.decompress(blob))
                for offset,record in enumerate(block):
                    if (utterance is None and record['tokens']) or record['utterance_id']==utterance:
                        match=(start+offset,record)
                        break
                if match:
                    break
            if match is None:
                continue
            ordinal,target=match
            near=[]
            left,right=max(0,ordinal-radius),min(size,ordinal+radius+1)
            for start,blob in db.execute('SELECT start,data FROM blocks WHERE document_id=? AND start<? AND start+n>? ORDER BY start',
                                         (did,right,left)):
                near.extend((start+i,v) for i,v in enumerate(json.loads(zlib.decompress(blob))) if left<=start+i<right and start+i!=ordinal)
            return dict(corpus=corpus,version=audit['contract']['version'],source=name,document=document,
                        utterance=target,adjacent=[dict(relative=i-ordinal,original=rec['original']) for i,rec in near],
                        form_candidates={key:candidate_rows(db,key) for key in {m[5] for t in target['tokens'] for m in t[4]}})
    raise ValueError('No matching utterance in the common analysis database')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=OUTPUT)
    parser.add_argument('--corpus',choices=CORPORA,required=True)
    parser.add_argument('--source')
    parser.add_argument('--utterance')
    parser.add_argument('--radius',type=int,default=2,choices=range(11))
    args=parser.parse_args()
    if args.utterance and not args.source:
        parser.error('--utterance also requires --source')
    print(json.dumps(contextual_record(args.output,args.corpus,args.source,args.utterance,args.radius),ensure_ascii=False,indent=2))
