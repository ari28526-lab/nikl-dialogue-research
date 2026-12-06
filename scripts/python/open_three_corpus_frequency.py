"""Open the local three-corpus frequency dictionary in a browser."""
from argparse import ArgumentParser
from contextlib import closing
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

from aihub_mal_group_pilot import OVERLAY_NAME, SCHEMA, TARGET, frequency_baseline
from build_aihub_urimalsaem_index import FILENAME as AIHUB_LEXICON, binding as lexicon_binding, metadata as lexicon_metadata
from build_three_corpus_frequency import open_frozen
from frequency_units_v1 import norm
from three_corpus_occurrences import render_occurrences


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / 'outputs' / 'three_corpus_frequency_20261202' / 'frequency.sqlite'
COMMON340 = ROOT / 'outputs' / 'common_bareun340_20261206' / 'frequency.sqlite'
CORPORA = {'seoul': '서울', 'modu': '모두', 'aihub': 'AI Hub'}
UNITS = {'morpheme': '형태소', 'word': '어휘 단어', 'surface_eojeol': '표면 어절'}


def group_details(db, unit, form, tag):
    basis = db.execute("SELECT value FROM metadata WHERE key='group_counts'").fetchone()
    if not basis:
        return ''
    args = (unit, form)
    pos_filter = ' AND pos=?' if tag else ''
    if tag:
        args += (tag,)
    groups = list(db.execute('SELECT corpus,pos,group_id,frequency FROM group_counts '
                             'WHERE unit=? AND form=?' + pos_filter +
                             ' ORDER BY corpus,pos,frequency DESC,group_id', args))
    totals = db.execute("SELECT corpus,pos,frequency FROM entries WHERE corpus IN ('seoul','modu') "
                        'AND unit=? AND form=?' + pos_filter + ' ORDER BY corpus,pos', args)
    known = {}
    payload = []
    for corpus, tag, group, frequency in groups:
        known[corpus, tag] = known.get((corpus, tag), 0) + frequency
        payload.append((corpus, tag, f'Group {group}', frequency))
    for corpus, tag, total in totals:
        if total > known.get((corpus, tag), 0):
            payload.append((corpus, tag, '미연결', total - known.get((corpus, tag), 0)))
    if not payload:
        return ''
    rows = ''.join(f'<tr><th scope="row">{CORPORA[corpus]}</th><td>{escape(pos)}</td>'
                   f'<td>{escape(group)}</td><td>{frequency:,}</td></tr>'
                   for corpus, pos, group, frequency in payload)
    explanation = ('서울의 바른 3.4 기계 의미 연결과 미연결 건수입니다. 모두의 3.4 기본 분석은 형태소 기준이며 연구자 판단은 별도 장부에 있습니다.'
                   if basis[0]=='seoul_bareun340_machine' else '바른 3.3 B2의 기계 연결과 미연결 건수입니다. 연구자 판정은 별도 장부에 있습니다.')
    return f'''<details><summary>서울·모두 동형이의어 연결 보기</summary>
<p class="note">{escape(explanation)}</p>
<div class="wrap"><table><thead><tr><th scope="col">말뭉치</th><th scope="col">품사</th>
<th scope="col">기존 연결</th><th scope="col">횟수</th></tr></thead><tbody>{rows}</tbody></table></div></details>'''


def aihub_pilot_details(db, path):
    if path is None or not path.is_file():
        return ''
    try:
        result = json.loads(path.read_text(encoding='utf-8'))
        binding, total, _ = frequency_baseline(db)
        groups = result['groups']
        counts = [*groups.values(), result['hold'], result['outside_sample']]
        if (result['schema'] != SCHEMA or result['authority'] != 'model_proposal'
                or result['frequency_binding_sha256'] != binding or result['total'] != total
                or (result['form'], result['pos']) != TARGET
                or (result['corpus'], result['unit']) != ('aihub', 'morpheme')
                or any(type(count) is not int or count < 0 for count in counts)
                or sum(counts) != total or sum(groups.values()) != result['selected']
                or result['selected'] + result['hold'] != result['sample']
                or result['human_confirmed_by_pilot'] != 0):
            raise ValueError('Pilot summary does not reconcile')
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        return '<p class="note">AI Hub 파일럿 장부와 빈도 원본을 대조하지 못했습니다.</p>'
    rows = ''.join(f'<tr><th scope="row">Group {escape(group)}</th><td>{count:,}</td></tr>'
                   for group, count in sorted(groups.items()) if count)
    return f'''<details open><summary>AI Hub 말/NNG 문맥 파일럿</summary>
<p class="note">AI 초벌 판정 {result['sample']:,}건을 별도 집계합니다. 이 파일럿의 연구자 확정은 0건입니다.</p>
<div class="wrap"><table><thead><tr><th scope="col">파일럿 상태</th><th scope="col">출현 수</th></tr></thead><tbody>
{rows}<tr><th scope="row">보류</th><td>{result['hold']:,}</td></tr>
<tr><th scope="row">표본 밖</th><td>{result['outside_sample']:,}</td></tr>
<tr><th scope="row">AI Hub 전체 원빈도</th><td>{total:,}</td></tr>
</tbody></table></div></details>'''


def aihub_lexicon_details(frequency, path, form, tag):
    if path is None or not path.is_file():
        return ''
    with closing(open_frozen(path)) as db:
        manifest = lexicon_metadata(db)
        if (manifest['status'], manifest['scope'], manifest['frequency_binding_sha256']) != (
            'verified', 'full', lexicon_binding(frequency)
        ):
            return '<p class="note">AI Hub의 현재 빈도판과 일치하는 우리말샘 연결 자료가 필요합니다.</p>'
        counts = list(db.execute('''SELECT f.pos,f.frequency,count(c.target) FROM forms f
            LEFT JOIN candidates c ON c.form_id=f.id WHERE f.form=? AND (?='' OR f.pos=?)
            GROUP BY f.id ORDER BY f.pos''', (form, tag, tag)))
        if not counts:
            return ''
        matches = list(db.execute('''SELECT f.pos,l.word,l.group_id,l.target,l.sense_type,l.regions,l.counterpart,l.definition
            FROM forms f JOIN candidates c ON c.form_id=f.id JOIN lexicon l USING(target)
            WHERE f.form=? AND (?='' OR f.pos=?) ORDER BY f.pos,l.group_id,l.target LIMIT 161''', (form, tag, tag)))
    labels = ' · '.join(f'{escape(pos)} {frequency:,}회 / 사전 항목 {n:,}개' for pos, frequency, n in counts)
    rows = ''.join('<tr>' + ''.join(f'<td>{escape(str(value))}</td>' for value in
                   (pos, word, group, target, sense, ', '.join(json.loads(regions)), counterpart, definition)) + '</tr>'
                   for pos, word, group, target, sense, regions, counterpart, definition in matches[:160])
    limit = '<p>처음 160개 사전 항목을 표시합니다. 품사를 선택하면 범위를 좁힐 수 있습니다.</p>' if len(matches) > 160 else ''
    table = (f'<div class="wrap"><table><thead><tr><th>분석 품사</th><th>표제</th><th>Group ID</th><th>항목 ID</th>'
             f'<th>유형</th><th>사전 지역</th><th>표준 대응</th><th>뜻풀이</th></tr></thead><tbody>{rows}</tbody></table></div>'
             if rows else '<p>이 형태·품사에 직접 연결된 사전 후보가 없습니다.</p>')
    return f'''<details id="aihub-lexicon" open><summary>AI Hub 우리말샘 후보</summary>
<p class="note">{labels} · 우리말샘 {escape(manifest['dictionary'])}판. 사전 후보 연결이며 뜻별 빈도는 문맥 판정 뒤 확정합니다.</p>
{table}{limit}</details>'''


def present(db, params, pilot_path=None, lexical_path=None):
    unit = params.get('unit', ['word'])[0]
    corpus = params.get('corpus', ['modu'])[0]
    form = params.get('form', [''])[0].strip()[:120]
    tag = params.get('pos', [''])[0].strip().upper()[:28]
    prefix = 'prefix' in params
    compounds = 'compound' in params and unit == 'word'
    if unit not in UNITS or corpus not in CORPORA:
        raise ValueError('집계 단위 또는 말뭉치를 다시 선택해 주세요.')
    filters = ['unit=?']
    values = [corpus, unit]
    if form:
        key = form if unit == 'surface_eojeol' else norm(form)
        if prefix:
            filters.append('form>=? AND form<?')
            values.extend((key, key + '\U0010ffff'))
        else:
            filters.append('form=?')
            values.append(key)
    if tag and unit != 'surface_eojeol':
        filters.append('pos=?')
        values.append(tag)
    if compounds:
        filters.append('composed_frequency>0')
    metric = 'composed_frequency' if compounds else 'frequency'
    where = ' AND '.join(filters)
    if form:
        query = (f'SELECT form,pos FROM entries WHERE {where} GROUP BY form,pos '
                 f'ORDER BY MAX(CASE WHEN corpus=? THEN {metric} ELSE 0 END) DESC,form,pos LIMIT 101')
        values = values[1:] + [corpus]
    else:
        query = (f'SELECT form,pos FROM entries WHERE corpus=? AND {where} '
                 f'ORDER BY {metric} DESC,form,pos LIMIT 101')
    candidates = list(db.execute(query, values))
    denominator_column = {'morpheme': 'morphemes', 'word': 'words', 'surface_eojeol': 'eojeols'}[unit]
    if compounds:
        denominator_column = 'composed_words'
    denominators = dict(db.execute(f'SELECT corpus,{denominator_column} FROM totals'))
    total_info = ' · '.join(f'{name} {denominators[key]:,}' for key, name in CORPORA.items())
    fallback = ''
    version = db.execute("SELECT value FROM metadata WHERE key='analysis_label'").fetchone()
    label = version[0] if version else '서울·모두 바른 3.3 B2 · AI Hub 로컬 바른판'
    if not candidates and form:
        fallback = '<p>세 말뭉치에서 일치하는 항목이 없습니다.</p>'
    detail = group_details(db, unit, norm(form), tag) if (
        form and not prefix and not compounds and unit in {'word', 'morpheme'}) else ''
    if unit == 'morpheme' and norm(form) == TARGET[0] and tag in ('', TARGET[1]) and not prefix:
        detail += aihub_pilot_details(db, pilot_path)
    if unit == 'morpheme' and form and not prefix:
        detail += aihub_lexicon_details(db, lexical_path, norm(form), tag)
    body = []
    for candidate, candidate_pos in candidates[:100]:
        frequencies = dict(db.execute(f'SELECT corpus,{metric} FROM entries WHERE form=? AND unit=? AND pos=?',
                                      (candidate, unit, candidate_pos)))
        counts = []
        for key in CORPORA:
            count = frequencies.get(key, 0)
            per_million = count * 1e6 / denominators[key] if denominators[key] else 0
            counts.append(f'<td>{count:,}<small>{per_million:,.2f}</small></td>')
        body.append(f'<tr><th scope="row">{escape(candidate)}</th><td>{escape(candidate_pos)}</td>'
                    + ''.join(counts) + '</tr>')

    def options(choices, active):
        return ''.join(f'<option value="{key}" {"selected" if key == active else ""}>{name}</option>'
                       for key, name in choices.items())

    occurrence_query = '?' + urlencode({'form': form, 'pos': tag or 'NNG', 'corpus': corpus}) if form else ''
    return f'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>서울·모두·AI Hub 빈도 사전</title><style>
*{{box-sizing:border-box}} body{{margin:0;background:#f4f4ed;color:#172b25;font:16px/1.55 'Malgun Gothic',sans-serif}}
main{{max-width:1080px;margin:auto;padding:2.6rem 1.25rem}} h1{{margin:0;font-size:clamp(1.7rem,4vw,2.5rem);letter-spacing:-.045em}}
p{{margin:.5rem 0 1rem}} form{{background:#fff;padding:1rem;border:1px solid #d2ddd4;border-radius:.6rem;
display:flex;flex-wrap:wrap;gap:.65rem 1rem;align-items:end}} label{{display:grid;gap:.2rem}}
input,select,button{{font:inherit;border:1px solid #869b90;border-radius:.3rem;padding:.4rem .55rem;background:#fff;color:inherit}}
button{{background:#174737;color:#fff;cursor:pointer;padding-inline:1rem}} .check{{display:flex;align-items:center;min-height:2.35rem}}
details{{margin-top:1rem}} summary{{cursor:pointer;font-weight:bold}}
.wrap{{overflow-x:auto;background:#fff;border-radius:.5rem}} table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
th,td{{text-align:right;padding:.6rem .8rem;border-bottom:1px solid #e2ebe4}} th:first-child,td:nth-child(2){{text-align:left}}
thead{{background:#dceae0}} small{{display:block;color:#455f53}} .note{{color:#36574b;font-size:.93rem}}
</style></head><body><main>
<h1>서울·모두·AI Hub 빈도 사전</h1>
<p class="note">{escape(label)}</p>
<p class="note">행마다 원빈도와 백만 단위당 빈도를 표시합니다. 동형이의어는 합산합니다.</p>
<p><a href="/occurrences{escape(occurrence_query, quote=True)}">코퍼스·방언형 출현 검색</a></p>
<form method="get">
<label>집계 단위<select name="unit">{options(UNITS, unit)}</select></label>
<label>정렬 기준<select name="corpus">{options(CORPORA, corpus)}</select></label>
<label>검색어<input name="form" value="{escape(form, quote=True)}" placeholder="예: 늦여름" size="15"></label>
<label>품사<input name="pos" value="{escape(tag, quote=True)}" placeholder="예: NNG" size="8"></label>
<label class="check"><input type="checkbox" name="prefix" {"checked" if prefix else ""}> 앞부분 일치</label>
<label class="check"><input type="checkbox" name="compound" {"checked" if compounds else ""}> 단어 중 복합 구성 후보</label>
<button type="submit">조회</button>
</form>
<p class="note">분모 {total_info} {" · 후보 분모 사용" if compounds else ""}</p>
{fallback}
<div class="wrap"><table><thead><tr><th scope="col">표제</th><th scope="col">품사</th>
{''.join(f'<th scope="col">{name}</th>' for name in CORPORA.values())}</tr></thead><tbody>{''.join(body)}</tbody></table></div>
<p class="note">{"상위 100개를 표시합니다. 검색어나 품사로 범위를 좁힐 수 있습니다." if len(candidates) > 100 else f"{len(candidates)}개 결과"}
 복합 구성 후보에는 품사 규칙으로 결합한 합성·파생 형태가 들어갑니다. 단어 표에는 분석기가 통째로 잡은 단어도 포함됩니다.</p>
{detail}
</main></body></html>'''


def handler_for(path):
    class DictionaryHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            location = urlsplit(self.path)
            if location.path not in ('/', '/occurrences'):
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            try:
                params = parse_qs(location.query, keep_blank_values=True, max_num_fields=12)
                with closing(open_frozen(path)) as db:
                    ai_companions = OUTPUT if db.execute("SELECT 1 FROM metadata WHERE key='aihub_source_binding'").fetchone() else path
                    page = (render_occurrences(db, params) if location.path == '/occurrences'
                            else present(db, params, ai_companions.with_name(OVERLAY_NAME), ai_companions.with_name(AIHUB_LEXICON)))
            except (OSError, ValueError) as error:
                self.send_error(HTTPStatus.BAD_REQUEST, 'Cannot open the requested local data', str(error))
                return
            body = page.encode('utf-8')
            self.send_response(HTTPStatus.OK)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

    return DictionaryHandler


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=COMMON340 if COMMON340.is_file() else OUTPUT)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    with closing(open_frozen(args.database)) as db:
        if db.execute("SELECT value FROM metadata WHERE key='status'").fetchone() != ('verified',):
            parser.error('The full dictionary has not passed verification.')
    with ThreadingHTTPServer(('127.0.0.1', 0), handler_for(args.database)) as server:
        address = f'http://127.0.0.1:{server.server_port}/'
        print(address, flush=True)
        if not args.no_browser:
            webbrowser.open(address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
