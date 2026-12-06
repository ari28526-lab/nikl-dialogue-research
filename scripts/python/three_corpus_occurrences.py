"""Local concordance with corpus filters and attested dictionary dialect variants."""

from array import array
from collections import Counter, defaultdict
from contextlib import closing
from difflib import SequenceMatcher
from functools import lru_cache
import gzip
from html import escape
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode
import zlib

from aihub_mal_group_pilot import MARKUP, frequency_manifest
from analysis_release import checked_dictionary, read, selected_source, sha
from build_three_corpus_frequency import open_frozen
from frequency_units_v1 import norm, pos as frequency_pos


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'apps/variation_review'))
from frequency_index import CAT, INDEX, POS, lemma_forms


CORPORA = {'seoul': '서울', 'modu': '모두', 'aihub': 'AI Hub'}
REGIONS = {'강원': ('강원',), '경상': ('경상', '경남', '경북'), '전라': ('전라', '전남', '전북'),
           '제주': ('제주',), '충청': ('충청', '충남', '충북')}
AIHUB_PLAN = ROOT / 'config/aihub_text_download_20261113.json'
DA_POS = {'VV', 'VA', 'VX', 'VCP', 'VCN', 'XSV', 'XSA'}
QUOTES = (('‘', '’'), ('“', '”'), ("'", "'"), ('"', '"'))
REFERENCE = re.compile(r'''^\s*[‘“'\"]([^’”'\"]+)[’”'\"](?:\([^)]*\))?의\s*방언''')
BLOCK_ROWS = 4096
PAGE_SIZE = 12


def dialect_reference(definition):
    match = REFERENCE.match(definition)
    return norm(match[1]) if match else ''


def region_matches(location, region):
    return not region or any(location.startswith(alias) for alias in REGIONS[region])


def dictionary_links(dictionary, form, pos, region):
    anchors = set(lemma_forms(form, pos))
    quoted = [f'{left}{word}{right}' for word in sorted(anchors) for left, right in QUOTES]
    where = ' OR '.join('instr(definition,?)>0' for _ in quoted)
    marks = ','.join('?' for _ in anchors)
    with closing(open_frozen(dictionary)) as db:
        rows = db.execute(f'''SELECT lemma,pos,target,group_id,definition,raw FROM entries
            WHERE lemma IN ({marks}) OR (instr(definition,'방언')>0 AND ({where}))
            ORDER BY lemma,group_id,target''', (*sorted(anchors), *quoted)).fetchall()
    links = []
    for lemma, dictionary_pos, target, group, definition, raw in rows:
        if pos and dictionary_pos not in POS.get(pos, ()):
            continue
        sense = json.loads(zlib.decompress(raw))['senseinfo']
        if sense.get('type') != '방언':
            continue
        counterpart = dialect_reference(definition)
        if lemma not in anchors and counterpart not in anchors:
            continue
        regions = tuple(item['region'] for item in sense.get('region_info', []) if item.get('region'))
        if regions and not any(region_matches(location, region) for location in regions):
            continue
        # Keep the dictionary spelling visible when the corpus's verb lemma omits 다.
        lookup = lemma.removesuffix('다') if pos in DA_POS else lemma
        links.append(dict(form=lemma, lookup=lookup, target=target, group=group, regions=regions,
                          counterpart=counterpart, definition=definition, expands=counterpart in anchors))
    return links


def indexed_pages(form_set, pos, corpora, page):
    with closing(open_frozen(INDEX)) as db:
        meta = json.loads(db.execute('SELECT json FROM metadata').fetchone()[0])
        if meta['catalog_sha256'] != sha(CAT):
            raise ValueError('서울·모두 출현 색인과 분석판이 일치하지 않습니다.')
        sources = dict(db.execute('SELECT id,source FROM sources'))
        by_corpus = {corpus: Counter() for corpus in corpora}
        tags = tuple(tag for tag in POS if pos and frequency_pos(tag) == pos)
        condition = ' AND t.pos IN (' + ','.join('?' for _ in tags) + ')' if tags else ''
        for form in sorted(form_set):
            rows = db.execute('SELECT p.corpus,p.refs FROM terms t JOIN postings p ON p.term=t.id '
                              'WHERE t.lemma=?' + condition, (form, *tags))
            for corpus, packed in rows:
                if corpus in by_corpus:
                    refs = array('I')
                    refs.frombytes(zlib.decompress(packed))
                    if meta['array_byteorder'] != sys.byteorder:
                        refs.byteswap()
                    by_corpus[corpus].update(dict(zip(refs[::2], refs[1::2], strict=True)))
    for corpus, references in by_corpus.items():
        skip = page * PAGE_SIZE
        hits = []
        for sid, count in sorted(references.items()):
            if skip >= count:
                skip -= count
                continue
            _, docs = selected_source(CAT, meta['version'], corpus, sources[sid])
            source_hits = []
            for doc in docs:
                for utterance in doc['utterances']:
                    analysis = utterance['analysis']
                    original = utterance['original']
                    text = original.get('form', original.get('text', ''))
                    for m in analysis['morphemes']:
                        form = m.get('morph_surface', m.get('morph'))
                        if form not in form_set or (pos and frequency_pos(m['pos']) != pos):
                            continue
                        begin = m['morph_begin_utf32']
                        source_hits.append(dict(form=form, pos=m['pos'], text=text, begin=begin,
                                                end=begin + m['morph_length_utf32'], source=sources[sid],
                                                locator=utterance['utterance_id']))
            if len(source_hits) != count:
                raise ValueError('서울·모두 출현 색인과 표적 수가 일치하지 않습니다.')
            hits.extend(source_hits[skip:skip + PAGE_SIZE - len(hits)])
            skip = 0
            if len(hits) == PAGE_SIZE:
                break
        yield corpus, hits, sum(references.values()) > (page + 1) * PAGE_SIZE


def aihub_inputs(frequency):
    binding, manifest = frequency_manifest(frequency)
    name, size, mtime = manifest['files'][1]
    source = Path(name)
    info = source.stat()
    if (info.st_size, info.st_mtime_ns) != (size, mtime):
        raise ValueError('AI Hub 분석 DB가 빈도표의 등록 입력과 일치하지 않습니다.')
    plan = read(AIHUB_PLAN)
    metadata = {}
    for dataset in plan['datasets']:
        ds = dataset['datasetkey']
        for file in dataset['files']:
            label = file['filename'] if ds in (71517, 71558) else dataset['name']
            region = next((value for value in REGIONS if value in label), '')
            metadata[f"{ds}_{file['filekey']}"] = (dataset['name'], region)
    return source, binding, metadata


def aihub_morphs(db, shard, start, end, forms, pos):
    for i, blob in db.execute('''SELECT i,result_zlib FROM morph WHERE shard=? AND i>=? AND i<?
                                 AND status='analyzed' ORDER BY i''', (shard, start, end)):
        payload = json.loads(zlib.decompress(blob))
        for _, _, _, parts in payload['tokens']:
            for form, tag, begin, size in parts:
                if (key := norm(form)) in forms:
                    normalized = frequency_pos(tag)
                    if not pos or normalized == pos:
                        yield i, key, normalized, begin, begin + size, payload['input']


def shard_receipts(db, metadata, region):
    done = {shard: (size, source_sha) for shard, size, source_sha in
            db.execute('SELECT shard,n,source_sha FROM done ORDER BY shard')}
    if set(done) != set(metadata):
        raise ValueError('AI Hub 완료 장부와 자료집 목록이 다릅니다.')
    return {key: receipt for key, receipt in done.items() if not region or metadata[key][1] == region}


def add_transcripts(source, shard, receipt, hits):
    path = source.parent.parent / '분석준비_20261115' / shard
    manifest = read(path.with_suffix('.json'))
    if (manifest['rows'], manifest['source_sha256']) != receipt:
        raise ValueError('AI Hub 전사와 샤드 완료 장부가 다릅니다.')
    by_row = defaultdict(list)
    for hit in hits:
        by_row[hit['locator']].append(hit)
    with gzip.open(path.with_suffix('.jsonl.gz'), 'rt', encoding='utf-8') as stream:
        for i, line in enumerate(stream):
            if i in by_row:
                record = json.loads(line)
                if any(MARKUP.sub(' ', record['text']).strip() != h['text'] for h in by_row[i]):
                    raise ValueError('AI Hub 전사와 분석 좌표를 대조하지 못했습니다.')
                for hit in by_row.pop(i):
                    hit['standard'] = record.get('standard') or ''
            if not by_row:
                return
    raise ValueError('AI Hub 대응 전사 행을 읽지 못했습니다.')


def paired_links(hit, links):
    original = hit['text']
    standard = hit.get('standard', '')
    compatible = [link for link in links if link['lookup'] == hit['form'] and link['counterpart']
                  and (not link['regions'] or not hit.get('region')
                       or any(region_matches(label, hit['region']) for label in link['regions']))]
    if not compatible or not standard or len(original) > 1500 or len(standard) > 1500:
        return []
    # Only report a direct replacement with the same offsets as the analyzed occurrence.
    for operation, begin, end, left, right in SequenceMatcher(None, original, standard, autojunk=False).get_opcodes():
        if operation == 'replace' and (begin, end) == (hit['begin'], hit['end']):
            return [link for link in compatible if link['counterpart'] == norm(standard[left:right])]
    return []


def aihub_page(source, metadata, region, forms, pos, page, links=(), paired_only=False):
    start, end = page * BLOCK_ROWS, (page + 1) * BLOCK_ROWS
    hits = []
    quota = Counter()
    with closing(open_frozen(source)) as db:
        shards = shard_receipts(db, metadata, region)
        for shard, receipt in shards.items():
            dataset, local_region = metadata[shard]
            key = (dataset, local_region)
            remaining = 3 - quota[key]
            if remaining <= 0 or start >= receipt[0] or (paired_only and not local_region):
                continue
            found = []
            for i, form, tag, begin, stop, text in aihub_morphs(db, shard, start, end, forms, pos):
                found.append(dict(form=form, pos=tag, text=text, begin=begin, end=stop, source=shard,
                                  locator=i, dataset=dataset, region=local_region))
                if not paired_only and len(found) == remaining:
                    break
            if found:
                add_transcripts(source, shard, receipt, found)
                for hit in found:
                    hit['paired'] = paired_links(hit, links)
                if paired_only:
                    found = [hit for hit in found if hit['paired']][:remaining]
                hits.extend(found)
                quota[key] += len(found)
    return hits, any(n > end for n, _ in shards.values())


@lru_cache(maxsize=12)
def regional_counts(source, binding, metadata_items, region, forms, pos):
    # The binding isolates counts across database versions, even when paths are reused.
    with closing(open_frozen(source)) as db:
        shards = shard_receipts(db, dict(metadata_items), region)
        return Counter((form, tag) for shard, (n, _) in shards.items()
                       for _, form, tag, _, _, _ in aihub_morphs(db, shard, 0, n, forms, pos))


def frequency_rows(db, forms, pos, corpora, regional):
    counts = defaultdict(Counter)
    for form in sorted(forms):
        for corpus, tag, n in db.execute("SELECT corpus,pos,frequency FROM entries WHERE unit='morpheme' "
                                         "AND form=? AND (?='' OR pos=?)", (form, pos, pos)):
            if corpus in corpora:
                counts[form, tag][corpus] = n
        if not any(key[0] == form for key in counts):
            counts[form, pos] = Counter()
    if regional is not None:
        for key, n in regional.items():
            counts[key]['regional'] = n
    return counts


def frequency_link(form, pos):
    query = urlencode(dict(unit='morpheme', corpus='aihub', form=form, pos=pos))
    return f'<a href="/?{escape(query, quote=True)}">{escape(form)}</a>'


def highlighted(hit):
    text, begin, end = hit['text'], hit['begin'], hit['end']
    if 0 <= begin < end <= len(text) and norm(text[begin:end]) == hit['form']:
        return escape(text[:begin]) + '<mark>' + escape(text[begin:end]) + '</mark>' + escape(text[end:])
    return escape(text)


def render_occurrences(frequency, params):
    def value(name, default=''):
        return params.get(name, [default])[0].strip()

    corpus, region, form, variant = value('corpus', 'all'), value('region'), norm(value('form')[:80]), norm(value('variant')[:80])
    pos = frequency_pos(value('pos', 'NNG').upper())
    page = int(value('page', '0'))
    if corpus not in {'all', *CORPORA} or (region and region not in REGIONS) or (pos and pos not in POS) or not 0 <= page <= 100000:
        raise ValueError('코퍼스, 방언권, 품사 또는 페이지를 확인하세요.')
    paired_only = 'paired' in params
    expand = 'expand' in params or 'only' in params or paired_only or bool(variant)
    only = 'only' in params or paired_only
    corpora = tuple(CORPORA) if corpus == 'all' else (corpus,)

    def options(labels, selected):
        return ''.join(f'<option value="{escape(k)}"{" selected" if k == selected else ""}>{escape(v)}</option>'
                       for k, v in labels.items())

    body = ''
    if form:
        release = read(CAT)['releases']['bareun340_20261105']
        dictionary = checked_dictionary(release)
        links = dictionary_links(dictionary, form, pos, region)
        if variant:
            links = [link for link in links if variant in (link['form'], link['lookup'])]
        forms = {variant} if variant else {link['lookup'] for link in links if link['expands'] and expand}
        if not only and not variant:
            forms.add(form)
        if only and not variant:
            forms.update(link['lookup'] for link in links if link['lookup'] == form)
        lists = []
        regional = None
        if forms:
            local_corpora = [key for key in corpora if key != 'aihub']
            if (region or paired_only) and local_corpora:
                for key in local_corpora:
                    lists.append((key, [], False, '이 조회판에서는 AI Hub 방언권·제공 표준 전사 조건을 적용할 수 없습니다.'))
            elif local_corpora:
                lists.extend((*entry, '') for entry in indexed_pages(forms, pos, local_corpora, page))
            if 'aihub' in corpora:
                source, binding, metadata = aihub_inputs(frequency)
                hits, more = aihub_page(source, metadata, region, forms, pos, page, links, paired_only)
                lists.append(('aihub', hits, more,
                              f'샤드별 {page * BLOCK_ROWS + 1:,}–{(page + 1) * BLOCK_ROWS:,}행을 조회합니다. 자료집·방언권별 최대 3건을 표시합니다.'))
                if region and 'regional_count' in params:
                    regional = regional_counts(source, binding, tuple(metadata.items()), region, frozenset(forms), pos)
        counts = frequency_rows(frequency, forms, pos, corpora, regional)
        freq_columns = (*corpora, 'regional') if regional is not None else corpora
        headings = dict(CORPORA, regional=f'AI Hub {region} 전수')
        frequency_html = ''.join(f'<tr><th>{frequency_link(*key)}</th><td>{escape(key[1])}</td>' +
                                 ''.join(f'<td>{number[column]:,}</td>' for column in freq_columns) + '</tr>'
                                 for key, number in sorted(counts.items()))
        link_html = ''.join(f'<li><strong>{escape(link["form"])}</strong> · Group {escape(link["group"])} '
                            f'· {escape(", ".join(link["regions"]) or "지역 미기재")} · {escape(link["definition"])}</li>'
                            for link in links)
        version = frequency.execute("SELECT value FROM metadata WHERE key='analysis_label'").fetchone()
        basis = version[0] if version else '서울·모두 바른 3.3 B2 · AI Hub 로컬 바른판'
        body = f'''<section><h2>형태·품사별 원빈도</h2>
<p>코퍼스 열은 전체 범위의 형태소 빈도입니다. 방언권 전수 열은 해당 AI Hub 방언 자료의 형태소 빈도입니다. 표기가 같은 여러 뜻은 합산됩니다. 집계판은 {escape(basis)}입니다.</p>
<div class="scroll"><table><thead><tr><th>형태</th><th>품사</th>{''.join(f'<th>{escape(headings[key])}</th>' for key in freq_columns)}</tr></thead>
<tbody>{frequency_html}</tbody></table></div></section>
<section><h2>우리말샘 방언 후보</h2><p>아래 항목은 사전 근거입니다. 실제 발화의 뜻은 표적 문맥에서 확인합니다.</p>
{('<ul>' + link_html + '</ul>') if link_html else '<p>이 조건에 맞는 사전 방언 항목이 없습니다.</p>'}</section>'''
        for key, hits, _, note in lists:
            items = []
            for hit in hits:
                meta = ' · '.join(str(part) for part in (hit.get('dataset'), hit.get('region'), hit['source'], hit['locator']) if part not in (None, ''))
                standard = f'<small>제공 표준 전사 · {escape(hit["standard"])}</small>' if hit.get('standard') else ''
                paired = ''.join(f'<small>표준 전사 대응 후보 · {escape(link["counterpart"])} · Group {escape(link["group"])}</small>'
                                 for link in hit.get('paired', []))
                items.append(f'<li><strong>{escape(hit["form"])}/{escape(hit["pos"])}</strong><small>{escape(meta)}</small>'
                             f'<p>{highlighted(hit)}</p>{standard}{paired}</li>')
            help_text = '이 구간에서 일치하는 출현을 찾지 못했습니다.' if not note or hits else '이 조건으로 표시할 출현이 없습니다.'
            body += f'<section><h2>{CORPORA[key]} 출현</h2><p>{escape(note)}</p>' + (
                '<ol>' + ''.join(items) + '</ol>' if items else f'<p>{help_text}</p>') + '</section>'
        navigation = []
        for target, title, show in ((page - 1, '이전 구간', page > 0), (page + 1, '다음 구간', any(row[2] for row in lists))):
            if show:
                query = urlencode(dict({key: val for key, val in params.items() if key != 'regional_count'}, page=[target]), doseq=True)
                navigation.append(f'<a href="?{escape(query, quote=True)}">{title}</a>')
        body += '<nav>' + ' · '.join(navigation) + '</nav>'

    return f'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>코퍼스·방언형 출현 검색</title><style>
*{{box-sizing:border-box}}body{{font:16px/1.55 system-ui,'Malgun Gothic',sans-serif;margin:0;background:#f4f6f2;color:#19332b}}
main{{max-width:68rem;margin:auto;padding:1.5rem;overflow-wrap:anywhere}}a{{color:#0b6151}}
form{{display:flex;gap:.8rem;flex-wrap:wrap;align-items:end}}label{{display:grid;gap:.2rem}}
.check{{display:flex;align-items:center;min-height:2.3rem}}input,button,select{{font:inherit;padding:.4rem;border:1px solid #728c80;border-radius:.25rem;background:white}}
button{{background:#175644;color:white;cursor:pointer}}section,form{{background:white;padding:1rem;margin:1rem 0;border:1px solid #cddcd3;border-radius:.5rem}}
h2{{margin-top:0}}small{{display:block;color:#4c6258}}li{{margin-bottom:.65rem}}li p{{margin:.25rem 0}}mark{{background:#ffe891}}
.scroll{{overflow-x:auto}}table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;border-bottom:1px solid #d5e4d9;padding:.5rem}}
</style></head><body><main><a href="/">세 말뭉치 빈도 사전</a><h1>코퍼스·방언형 출현 검색</h1>
<form action="/occurrences" method="get">
<label>검색어<input name="form" value="{escape(form, quote=True)}" placeholder="예: 마을" minlength="1" maxlength="80" required></label>
<label>방언형 지정<input name="variant" value="{escape(variant, quote=True)}" placeholder="예: 말" maxlength="80"></label>
<label>품사<select name="pos">{options({'':'전체', **{key:key for key in POS if frequency_pos(key) == key}}, pos)}</select></label>
<label>코퍼스<select name="corpus">{options({'all':'전체', **CORPORA}, corpus)}</select></label>
<label>AI Hub 방언권<select name="region">{options({'':'전체', **{key:key for key in REGIONS}}, region)}</select></label>
<label class="check"><input type="checkbox" name="expand" {'checked' if expand else ''}> 사전에 연결된 방언형 포함</label>
<label class="check"><input type="checkbox" name="only" {'checked' if only else ''}> 방언형만</label>
<label class="check"><input type="checkbox" name="paired" {'checked' if paired_only else ''}> AI Hub 표준 전사 대응 후보만</label>
<button type="submit">조회</button>
<button type="submit" name="regional_count" value="1">선택 방언권 전수 집계</button>
</form><p><small>전수 집계는 AI Hub 방언권을 선택한 뒤 실행합니다. 선택 자료의 전체 분석 행을 읽으므로 조회보다 오래 걸립니다.</small></p>{body}</main></body></html>'''
