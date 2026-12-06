"""Check within-POS frequency agreement and audit selected AI Hub breakdowns."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

from aihub_mal_group_pilot import frequency_manifest
from analysis_release import read, sha
from build_aihub_urimalsaem_index import FILENAME, metadata
from build_three_corpus_frequency import open_frozen
from compare_corpus_frequency_profiles import CORPORA
from three_corpus_occurrences import aihub_inputs


PROFILES = {'word': ('NNG', 'VV', 'NP', 'IC'), 'morpheme': ('NNG', 'JKS', 'EP', 'EF')}
TARGETS = (('말', 'NNG'), ('마을', 'NNG'), ('네', 'IC'), ('인제', 'IC'), ('가', 'JKS'))


def within_pos(db):
    rows = []
    for unit, tags in PROFILES.items():
        for tag in tags:
            counts = {corpus: {} for corpus in CORPORA}
            for corpus, form, frequency in db.execute(
                'SELECT corpus,form,frequency FROM entries WHERE unit=? AND pos=?', (unit, tag)
            ):
                counts[corpus][form] = frequency
            totals = {corpus: sum(counts[corpus].values()) for corpus in CORPORA}
            if not all(totals.values()):
                raise ValueError(f'Missing frequency denominator for {unit} {tag}')
            overlap = {}
            for left, right in combinations(CORPORA, 2):
                shared = counts[left].keys() & counts[right].keys()
                total = sum(min(counts[left][word]/totals[left], counts[right][word]/totals[right]) for word in shared)
                overlap[f'{left}/{right}'] = round(100 * total, 2)
            rows.append(dict(unit=unit, pos=tag, totals=totals, overlap_pct=overlap))
    return rows


def aihub_breakdown(db, release):
    checked = read(release/'VERIFIED.json')
    manifest = read(release/'BUILD_COMPLETE.json')
    binding, _ = frequency_manifest(db)
    if (checked['status'] != 'passed' or checked['contract'] != manifest['contract']
            or checked['contract']['frequency_binding_sha256'] != sha256(binding.encode()).hexdigest()):
        raise ValueError('AI Hub release and comparison database bindings differ')
    _, _, datasets = aihub_inputs(db)
    with closing(open_frozen(release/FILENAME)) as dictionary:
        ids = {f'{form}/{tag}': dictionary.execute('SELECT id FROM forms WHERE form=? AND pos=?',
                                                  (form, tag)).fetchone()[0] for form, tag in TARGETS}
    groups = defaultdict(Counter)
    for item in manifest['files']:
        path = release/item['path']
        if path.stat().st_size != item['bytes']:
            raise ValueError(f'AI Hub shard size changed: {path.name}')
        with closing(open_frozen(path)) as shard:
            info = metadata(shard)
            key = info['contract']['shard']
            dataset, region = datasets[key]
            if info['contract']['region'] != region:
                raise ValueError(f'AI Hub region differs in the catalog: {key}')
            totals = groups[('dataset', key.split('_', 1)[0], dataset)]
            regional = groups[('region', region, region or '방언권 미지정')]
            for bucket in (totals, regional):
                bucket['morphemes'] += info['counts']['morphemes']
            for name, form_id in ids.items():
                posting = shard.execute('SELECT n FROM postings WHERE form_id=?', (form_id,)).fetchone()
                if posting:
                    totals[name] += posting[0]
                    regional[name] += posting[0]
    expected = {'morphemes': db.execute("SELECT morphemes FROM totals WHERE corpus='aihub'").fetchone()[0]}
    for form, tag in TARGETS:
        expected[f'{form}/{tag}'] = db.execute("SELECT frequency FROM entries WHERE corpus='aihub' "
                                               "AND unit='morpheme' AND form=? AND pos=?", (form, tag)).fetchone()[0]
    for scope in ('dataset', 'region'):
        summed = sum((t for key, t in groups.items() if key[0] == scope), Counter())
        if summed != expected:
            raise ValueError(f'AI Hub {scope} counts do not sum to the comparison table')
    return [dict(scope=scope, key=key, label=label, morphemes=totals['morphemes'],
                 frequency={name: totals[name] for name in ids},
                 per_million={name: round(1e6*totals[name]/totals['morphemes'], 2) for name in ids})
            for (scope, key, label), totals in sorted(groups.items())]


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('frequency', type=Path)
    parser.add_argument('aihub', type=Path)
    parser.add_argument('result', type=Path)
    args = parser.parse_args()
    with closing(open_frozen(args.frequency)) as db:
        info = dict(db.execute('SELECT * FROM metadata'))
        if info.get('status') != 'verified' or 'common340_audit' not in info:
            raise ValueError('An audited common 3.4 comparison is required')
        result = dict(analysis_label=info['analysis_label'], frequency_sha256=sha(args.frequency),
                      within_pos=within_pos(db), aihub=aihub_breakdown(db, args.aihub))
    args.result.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
