"""Count existing source-ledger records without decoding audio or assigning outcomes."""
import gzip
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from io import BytesIO

ROOT = Path(__file__).resolve().parents[2]
LEDGERS = ROOT / 'outputs/reviews/prosody_corpus_20261107'
OUT = ROOT / 'outputs/reviews/prosody_inventory_20261110'
OUT.mkdir(exist_ok=True)
index = json.loads((LEDGERS / '소스장부_목록.json').read_text('utf8'))
counts = Counter()
sources = Counter()
times = Counter()
linked_audio = Counter()
kind_pattern = re.compile(rb'"annotation"\s*:\s*\{\s*"kind"\s*:\s*"([a-z_]+)"')
time_pattern = re.compile(rb'"junction_times"\s*:\s*\{')
for source in index:
    local = Counter()
    data = (ROOT / source['ledger']).read_bytes()
    if hashlib.sha256(data).hexdigest() != source['sha256']:
        raise ValueError(source['ledger'])
    with gzip.GzipFile(fileobj=BytesIO(data)) as records:
        for line in records:
            match = kind_pattern.search(line)
            if match is None:
                kind = json.loads(line)['annotation']['kind']
            else:
                kind = match[1].decode()
            key = (source['corpus'], kind)
            local[key] += 1
            if b'"listening_scope":"word_window"' in line or b'"listening_scope":"utterance"' in line:
                linked_audio[key] += 1
            if time_pattern.search(line):
                times[key] += 1
    if sum(local.values()) != source['candidates']:
        raise ValueError(source['source'])
    counts.update(local)
    sources.update(local.keys())
audit = json.loads((LEDGERS / '최종감사.json').read_text('utf8'))
assert counts == {(r['corpus'],r['kind']):r['count'] for r in audit['candidates']}
for corpus, total in audit['junction_timing'].items():
    assert sum(v for (c,k),v in times.items() if c==corpus) == total
result = [dict(corpus=c,kind=k,candidates=n,sources=sources[c,k],timed=times[c,k],audio_linked=linked_audio[c,k]) for (c,k),n in sorted(counts.items())]
(OUT/'population.json').write_text(json.dumps(result,indent=2),'utf8')
