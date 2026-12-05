"""B2 analysis-view projection; keep original text and explicit join holds."""
from collections import Counter
import json
import re

import bareun33_common_source as c
from frequency_units_v1 import events

PURE = {'IVER', 'VOCNOISE', 'SIL', 'LAUGH', 'NOISE', 'UNKNOWN', 'PRIVATE.INFO'}


def seoul_view(text):
    chars = list(text)
    for match in re.finditer(r'<[^<>]*>', text):
        inner = match.group()[1:-1]
        if inner.startswith('LAUGH-'):
            spans = [(match.start(), match.start()+7), (match.end()-1, match.end())]
        elif inner in PURE:
            spans = [(match.start(), match.end())]
        else:
            continue
        for begin, end in spans:
            chars[begin:end] = ' ' * (end-begin)
    view = ''.join(chars)
    return view, any(ch in view for ch in '<>\ufffd')


def project(context, rows):
    corpus = context['corpus']
    raw = context['raw_text'] or ''
    metadata = json.loads(context['analysis_metadata_json'])
    if corpus == 'modu':
        response = metadata.get('input_and_response')
        form = raw.strip()
        if response is not None:
            c.require(response['form'] == form, 'B2_analysis_text_changed')
            # The baseline parser has already subtracted response_begin_utf32
            # from each token. Subtracting it again breaks all later utterances.
            c.require(isinstance(response['response_begin_utf32'], int), 'B2_response_offset_type')
        else:
            c.require(not rows and not form, 'B2_missing_analysis_text')
        origin_begin = len(raw)-len(raw.lstrip())
        projection = 'edge_stripped'
        review_hold = False
    elif corpus == 'seoul':
        override = metadata.get('text_override')
        if override:
            c.require(override['original_label'] == raw, 'B2_override_original_changed')
            form = override['text']
            origin_begin = None
            projection = 'word_tier_override_original_span_unavailable'
            review_hold = False
        else:
            form, review_hold = seoul_view(raw)
            origin_begin = 0
            projection = 'character_preserving_annotation_mask'
    else:
        raise ValueError('B2_unknown_corpus')
    by_token = {}
    for row in rows:
        c.require(row['corpus'] == corpus and row['utterance_id'] == context['utterance_id']
                  and row['source_file'] == context['source_file'], 'B2_context_identity')
        native = json.loads(row['native_morphology_json'])
        key = row['token_key_json']
        surface = native['token_text' if corpus == 'seoul' else 'token_surface']
        begin, end = row['token_begin_native'], row['token_end_native']
        if begin is not None and end is not None:
            aligned = 0 <= begin < end <= len(form) and form[begin:end] == surface
        else:
            aligned = False
        if review_hold:
            aligned = False
        token = by_token.get(key)
        if token is None:
            token = dict(surface=surface, start=begin if aligned else None,
                         end=end if aligned else None, morphs=[], native_span=[begin, end],
                         original_start=(begin+origin_begin if aligned and origin_begin is not None else None),
                         original_end=(end+origin_begin if aligned and origin_begin is not None else None))
            by_token[key] = token
        else:
            c.require(token['surface'] == surface and token['native_span'] == [begin, end],
                      'B2_token_span_changed')
        c.require(all(m['morph_index'] != row['morph_index'] for m in token['morphs']),
                  'B2_duplicate_morph_index')
        token['morphs'].append(dict(lemma=row['lemma'], pos=row['pos_raw'],
                                   group=row['machine_group'], morph_index=row['morph_index']))
    tokens = list(by_token.values())
    for token in tokens:
        token['morphs'].sort(key=lambda x: x['morph_index'])
    return dict(form=form, original=raw, projection=projection, tokens=tokens,
                coordinate_holds=sum(t['start'] is None for t in tokens),
                original_span_holds=sum(t['original_start'] is None for t in tokens),
                annotation_review_hold=review_hold)


def summarize(contexts, occurrences):
    by = {}
    for row in occurrences:
        by.setdefault(row['utterance_id'], []).append(row)
    frequencies = Counter()
    counts = Counter()
    seen = set()
    for ctx in contexts:
        uid = ctx['utterance_id']
        c.require(uid not in seen, 'B2_duplicate_context')
        seen.add(uid)
        rows = by.pop(uid, [])
        view = project(ctx, rows)
        counts.update(contexts=1, morphemes=len(rows), tokens=len(view['tokens']),
                      coordinate_holds=view['coordinate_holds'], original_span_holds=view['original_span_holds'],
                      original_eojeol=len(view['original'].split()),
                      analysis_eojeol=len(view['form'].split()))
        counts['projection:'+view['projection']] += 1
        for event in events(view['form'], view['tokens']):
            frequencies[event] += 1
    c.require(not by, 'B2_orphan_occurrence')
    for unit in ('morpheme','word','eojeol'):
        collapsed, split = Counter(), Counter()
        for (u, mode, base, semantic, quality), n in frequencies.items():
            if u == unit:
                (collapsed if mode == 'collapsed' else split)[base] += n
        c.require(collapsed == split, 'B2_collapsed_split_accounting')
        counts[unit+':events'] = sum(collapsed.values())
    c.require(counts['morpheme:events'] == counts['morphemes'] and
              counts['eojeol:events'] == counts['analysis_eojeol'], 'B2_unit_accounting')
    return frequencies, dict(counts)
