"""Compare normalized word and morpheme frequencies in a verified corpus database."""

import argparse
from contextlib import closing
from itertools import combinations
import json
from pathlib import Path
import sqlite3


CORPORA = ('seoul', 'modu', 'aihub')
UNITS = ('word', 'morpheme')
RANK_CUTOFFS = (100, 1000)


def profile(rows, totals):
    counts = {corpus: {} for corpus in CORPORA}
    for corpus, form, tag, frequency in rows:
        counts[corpus][form, tag] = frequency
    for corpus in CORPORA:
        if not totals[corpus] or sum(counts[corpus].values()) != totals[corpus]:
            raise ValueError(f'{corpus}: entry frequencies do not match the token total')
    rankings = {
        corpus: sorted(counts[corpus], key=lambda key: (-counts[corpus][key], key))
        for corpus in CORPORA
    }
    tops = {n: {corpus: set(rankings[corpus][:n]) for corpus in CORPORA} for n in RANK_CUTOFFS}

    pairs = {}
    for left, right in combinations(CORPORA, 2):
        shared = counts[left].keys() & counts[right].keys()
        overlap = sum(min(counts[left][key]/totals[left], counts[right][key]/totals[right]) for key in shared)
        pairs[f'{left}/{right}'] = {
            'distribution_overlap_pct': round(100 * overlap, 2),
            'shared_top': {n: len(tops[n][left] & tops[n][right]) for n in RANK_CUTOFFS},
        }

    common = set.intersection(*(tops[100][corpus] for corpus in CORPORA))
    all_top = set.union(*(tops[100][corpus] for corpus in CORPORA))
    examples = []
    for form, tag in all_top:
        key = (form, tag)
        raw = {corpus: counts[corpus].get(key, 0) for corpus in CORPORA}
        if min(raw.values()) < 100:
            continue
        rates = {corpus: 1_000_000 * raw[corpus]/totals[corpus] for corpus in CORPORA}
        examples.append(dict(form=form, pos=tag, raw=raw,
                             per_million={corpus: round(rate, 1) for corpus, rate in rates.items()},
                             ratio=round(max(rates.values())/min(rates.values()), 2),
                             shared_top100=key in common))
    similar = sorted((item for item in examples if item['shared_top100']),
                     key=lambda item: (item['ratio'], item['form'], item['pos']))[:8]
    different = sorted(examples, key=lambda item: (-item['ratio'], item['form'], item['pos']))[:12]
    return dict(totals=totals, distinct={corpus: len(rankings[corpus]) for corpus in CORPORA},
                all_three_shared_top={n: len(set.intersection(*tops[n].values())) for n in RANK_CUTOFFS},
                pairs=pairs, similar_examples=similar, different_examples=different)


def compare(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        metadata = dict(db.execute('SELECT * FROM metadata'))
        if metadata.get('status') != 'verified':
            raise ValueError('The frequency database has not been verified')
        totals = {corpus: {'word': words, 'morpheme': morphs} for corpus, words, morphs in
                  db.execute('SELECT corpus,words,morphemes FROM totals')}
        if set(totals) != set(CORPORA):
            raise ValueError('The comparison requires all three corpora')
        profiles = {}
        for unit in UNITS:
            rows = db.execute('SELECT corpus,form,pos,frequency FROM entries WHERE unit=? AND frequency>0', (unit,))
            profiles[unit] = profile(rows, {corpus: totals[corpus][unit] for corpus in CORPORA})
        return dict(analysis_label=metadata.get('analysis_label', '서울·모두 바른 3.3 B2 · AI Hub 로컬 바른판'),
                    profile=profiles)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = json.dumps(compare(args.database), ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(result, encoding='utf-8')
    else:
        print(result)
