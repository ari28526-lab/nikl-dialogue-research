"""Render a local review packet without applying, changing, or accepting judgments."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from contextlib import closing
from html import escape
import json
from pathlib import Path
import re

from analysis_release import checked_dictionary, read
from build_three_corpus_frequency import open_frozen


ROOT = Path(__file__).resolve().parents[2]
CORPORA = {'seoul': '서울', 'modu': '모두', 'aihub': 'AI Hub'}
STATUSES = {'prior_confirmed': '기존 확정', 'context_supported': '문맥 지지',
            'proposed_change': '변경 제안', 'hold_form': '전사·분할·품사',
            'hold_context': '문맥 부족', 'hold_figurative': '비유 용례'}


def label_scope(row):
    place = [CORPORA[row['corpus']], row.get('region'), row.get('dataset')]
    return ' · '.join(str(part) for part in place if part)


def contexts(root, queue, pools):
    result = {}
    if root and root.is_dir():
        for path in sorted(root.glob('*local/*.json')):
            if path.stem.isalnum() and path.stem != 'PROVENANCE':
                record = read(path)
                if 'case' in record:
                    result[record['case']['id']] = record['case']
    if queue and (queue/'queue.json').exists():
        for path in (queue/'queue.json', *sorted((queue/'extensions').glob('*.json'))):
            for entry in read(path):
                result.setdefault(entry['id'], entry['case'])
    for path in pools:
        if path.exists():
            for case in read(path):
                result.setdefault(case['pool_id'], case)
    return result


def brief(context):
    if not context:
        return ''
    start, end = context['begin'], context['end']
    text = context['input']
    if not 0 <= start < end <= len(text):
        return ''
    left = text[max(0,start-105):start]
    right = text[end:end+105]
    return f'<p class="extract">{escape(left)}<mark>{escape(text[start:end])}</mark>{escape(right)}</p>'


def meaning_lookup(dictionary, group, form):
    result = dictionary.execute('SELECT definition FROM entries WHERE group_id=? AND lemma=? ORDER BY target LIMIT 1',
                                (group,form)).fetchone()
    if not result:
        return ''
    return re.sub(r'<[^>]+>', '', result[0])[:125]


def render(ledger, output, root, queue, database, pools):
    rows = read(ledger)['cases']
    snippets = contexts(root,queue,pools)
    grouped = defaultdict(list)
    by_status = defaultdict(list)
    for row in rows:
        evidence = json.loads(row['evidence'])
        row['stored_evidence'] = evidence
        by_status[row['status']].append(row)
        if row['status'] == 'proposed_change':
            grouped[row['form'],row['pos'],row['research_group']].append(row)

    catalog = read(ROOT/'config/analysis_release_bareun340_20261105.json')
    lexicon = checked_dictionary(catalog['releases']['bareun340_20261105'])

    def card(row):
        evidence = row['stored_evidence']
        case_id = evidence.get('case_id', '')
        src = evidence.get('source', {})
        locator = ' · '.join(str(src[k]) for k in ('source','utterance','request','shard','row') if k in src)
        previous = str(row.get('previous_group') or '—')
        model = str(row.get('model_group') or '—')
        group = str(row.get('research_group') or '—')
        return (f'<li><strong>{escape(label_scope(row))} · {escape(case_id)}</strong>'
                f'<p>기존 {escape(previous)} · 모델 {escape(model)} · 연구 후보 {escape(group)}</p>'
                f'<p>{escape(evidence.get("reason", ""))}</p>{brief(snippets.get(case_id))}'
                f'<p class="source">{escape(locator)}</p></li>')

    sections = []
    with closing(open_frozen(lexicon)) as dictionary:
        for (form,tag,group),cases in sorted(grouped.items(),key=lambda item:(-len(item[1]),item[0])):
            first = next((r for r in cases if r['stored_evidence'].get('case_id') in snippets),cases[0])
            origins = Counter(r['previous_group'] or r['model_group'] or '미결' for r in cases)
            summary = ' · '.join(f'{number} {count}건' for number,count in sorted(origins.items()))
            glossary = meaning_lookup(dictionary,group,form)
            sections.append(f'<details><summary>{escape(form)}/{escape(tag)} → {escape(group)} '
                            f' · {len(cases)}건</summary><p>{escape(glossary)}</p>'
                            f'<p>출발 그룹 {escape(summary)}</p><ul>{card(first)}</ul>'
                            + (f'<details><summary>관련 출현 {len(cases)-1}건 더 보기</summary><ul>'
                               + ''.join(card(r) for r in cases if r is not first) + '</ul></details>'
                               if len(cases)>1 else '') + '</details>')

    holds = ''.join(f'<details><summary>{STATUSES[status]} · {len(by_status[status])}건</summary><ul>'
                    + ''.join(card(r) for r in by_status[status]) + '</ul></details>'
                    for status in ('hold_form','hold_context','hold_figurative'))
    splits = [r for r in rows if r['split_candidate']]
    split_list = ''.join(f'<li><strong>{escape(r["form"])} · {escape(r["stored_evidence"].get("case_id", ""))}</strong>'
                         f'<pre>{escape(r["split_candidate"].strip())}</pre></li>' for r in splits)
    links = []
    for path,label in ((ledger,'전체 근거 장부'),(database,'Group ID 집계 DB')):
        if path and path.exists():
            links.append(f'<a href="{escape(path.resolve().as_uri(),quote=True)}">{label}</a>')
    summary = ' · '.join(f'{STATUSES[status]} {len(by_status[status])}건'
                         for status in ('prior_confirmed','context_supported','proposed_change'))
    page = f'''<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Group ID 검토 목록</title>
<style>
body{{margin:0;background:#f7f6f2;color:#20231f;font:16px/1.6 system-ui,sans-serif}}
main{{max-width:860px;margin:32px auto;padding:0 20px 40px}} h1{{font-size:1.8rem}}
h2{{margin-top:2rem;font-size:1.25rem}} details{{background:white;border:1px solid #d0d5c9;
border-radius:8px;padding:8px 14px;margin:8px 0}} summary{{font-weight:700;cursor:pointer}}
li{{margin-bottom:1em}} li p{{margin:.25em 0}} .extract,pre{{white-space:pre-wrap;overflow-wrap:anywhere}}
.extract{{background:#f1f4ee;padding:8px}} .source{{color:#4a584a;font-size:.86rem}} a{{color:#174a42}}
mark{{background:#ffe0a8;color:#24211a}}
</style><body><main>
<h1>Group ID 검토 목록</h1>
<p>검토 {len(rows)}건 · {summary}</p><p>{' · '.join(links)}</p>
<h2>먼저 볼 변경 제안 · {len(grouped)}묶음</h2>
<p>대표 출현의 문맥을 먼저 보고, 다른 출발 그룹이나 예외가 있으면 관련 출현을 펼쳐 확인합니다.</p>
{''.join(sections)}
<h2>형태와 문맥을 확인할 보류</h2>{holds}
<details><summary>추가 분할 후보 · {len(splits)}건</summary><ul>{split_list}</ul></details>
<p>기존 확정과 새 제안은 구별해 보관합니다. 검토표의 뜻별 건수는 선택 표본의 집계입니다.</p>
</main></body></html>'''
    temporary = output.with_suffix('.tmp')
    temporary.write_text(page,encoding='utf-8')
    temporary.replace(output)
    return len(rows), len(grouped), len(splits)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('ledger',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--evidence-root',type=Path)
    parser.add_argument('--queue',type=Path)
    parser.add_argument('--database',type=Path)
    parser.add_argument('--pool',type=Path,action='append',default=[])
    args = parser.parse_args()
    print(render(args.ledger,args.output,args.evidence_root,args.queue,args.database,args.pool))
