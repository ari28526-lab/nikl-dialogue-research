"""Open the local three-corpus frequency dictionary in a browser."""
from argparse import ArgumentParser
from contextlib import closing
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import webbrowser

from build_three_corpus_frequency import open_frozen
from frequency_units_v1 import norm


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / 'outputs' / 'three_corpus_frequency_20261202' / 'frequency.sqlite'
CORPORA = {'seoul': '서울', 'modu': '모두', 'aihub': 'AI Hub'}
UNITS = {'morpheme': '형태소', 'word': '어휘 단어', 'surface_eojeol': '표면 어절'}


def group_details(db, unit, form, tag):
    if not db.execute("SELECT 1 FROM metadata WHERE key='group_counts'").fetchone():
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
    return f'''<details><summary>서울·모두의 기존 동형이의어 연결 보기</summary>
<p class="note">바른 3.3 B2의 기계 연결과 미연결 건수입니다. 연구자 판정은 별도 장부에 있습니다.</p>
<div class="wrap"><table><thead><tr><th scope="col">말뭉치</th><th scope="col">품사</th>
<th scope="col">기존 연결</th><th scope="col">횟수</th></tr></thead><tbody>{rows}</tbody></table></div></details>'''


def present(db, params):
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
    if not candidates and form:
        fallback = '<p>세 말뭉치에서 일치하는 항목이 없습니다.</p>'
    detail = group_details(db, unit, norm(form), tag) if (
        form and not prefix and not compounds and unit in {'word', 'morpheme'}) else ''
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
<p class="note">행마다 원빈도와 백만 단위당 빈도를 표시합니다. 동형이의어는 합산합니다.</p>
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
            if location.path != '/':
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            try:
                with closing(open_frozen(path)) as db:
                    page = present(db, parse_qs(location.query, keep_blank_values=True, max_num_fields=12))
            except ValueError:
                self.send_error(HTTPStatus.BAD_REQUEST)
                return
            body = page.encode('utf-8')
            self.send_response(HTTPStatus.OK)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return DictionaryHandler


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=OUTPUT)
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
