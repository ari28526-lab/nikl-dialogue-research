"""Build an internal pre-review map from bounded cases and existing full-run counts."""
import html
import json
import hashlib
from pathlib import Path

BASE = Path('outputs/reports/bareun32_reanalysis_plan_20260926')
SHARE = BASE / 'provider_comparison_20260928/share'
OUT = Path('outputs/bareun_version_review_20261007')

def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))

def build():
    OUT.mkdir(parents=True, exist_ok=True)
    ui = {c['id']: c for c in read(SHARE/'REVIEW_DATA.json')['cases']}
    seoul = {c['id']: c for c in read(SHARE/'SEOUL_CASES.json')}
    counts = read(BASE/'MILESTONE_MODU_COMPARISON_20260928.json')['receipt']['counts']
    mapping = read(SHARE/'GROUP_MAPPING_VALIDATION.json')
    both = counts['lexical_sequence_changed'] + counts['coordinate_sequence_changed'] - counts['review_utterances']
    only_coord = counts['review_utterances'] - counts['lexical_sequence_changed']
    only_lex = counts['lexical_sequence_changed'] - both
    assert (only_lex, only_coord, both) == (884176, 7799, 279470)
    esc = html.escape
    def table(headers, rows):
        return '<table><tr>'+''.join('<th>'+esc(str(h))+'</th>' for h in headers)+'</tr>'+''.join('<tr>'+''.join('<td>'+esc(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</table>'
    parts = ['<!doctype html><html lang="ko"><meta charset="utf-8"><title>검토 전 차이 패턴 안내</title><style>body{font:16px/1.75 system-ui;max-width:1100px;margin:30px auto;padding:24px;color:#203044;background:#f5f7fa}section{background:white;padding:24px;margin:20px 0;border-radius:12px}table{border-collapse:collapse;width:100%;margin:15px 0}td,th{border:1px solid #d4dce5;padding:10px;text-align:left;vertical-align:top}pre{white-space:pre-wrap;font:inherit;background:#f0f3f7;padding:12px}a{color:#135da8}.note{border-left:4px solid #b08a25;padding-left:15px}@media print{body{background:white;font-size:11pt}section{padding:0}}</style>',
      '<h1>본격 검토 전에 보는 차이 패턴</h1><p>내부 검토용 · 2026-10-07 · 바른 3.1 계열/3.2 계열과 서울 의미·보강 대조</p>',
      '<p>먼저 어떤 종류의 차이가 있는지 감을 잡고, 연구 질문에 영향을 주는 사례부터 검토하기 위한 안내입니다. 외부 공유용 설명이나 문의서는 아닙니다. <a href="index.html">모두 중심 검토 화면</a> · <a href="seoul/index.html">서울 전용 검토 화면</a></p>',
      '<section><h2>먼저 볼 큰 그림</h2><p>형태소를 나누는 방법이나 품사가 바뀐 경우, 분석은 같고 문자 좌표만 바뀐 경우, 확률 같은 부가 값만 바뀐 경우를 나눠 보면 됩니다. 서울의 의미는 여기에 <b>같은 분석에 서로 다른 그룹이 붙은 경우</b>와 <b>한쪽만 그룹을 제안한 경우</b>가 더해집니다.</p><p>모두의 5,103,356분석발화 중 형태소·품사열 변화는 1,163,646개(22.80%), 좌표까지 포함한 합집합은 1,171,445개(22.95%)입니다. 아래 세 범주는 전수 집계의 교집합·차집합으로 계산했으며 서로 겹치지 않습니다.</p>']
    parts.append(table(['모두의 변화 범주', '발화 수', '처음 볼 때의 의미'], [
      ('형태소·품사열만 변화', only_lex, '품사·분절 검토가 필요; 좌표 변화는 없음'),
      ('형태소·품사열과 좌표 모두 변화', both, '형태소 판정과 원문 위치를 함께 확인'),
      ('형태소·품사열 동일, 좌표만 변화', only_coord, '품사·분절 재판정보다 위치 연결을 먼저 확인')]))
    parts.append('<p class="note">여기서 ‘형태소·품사열 변화’는 두 종류를 묶은 전수 집계입니다. 품사 변경·분절 변경 각각의 전수 수량이나 어떤 유형이 가장 흔한지는 아직 산출하지 않았습니다. 아래는 대표 12사례에서 확인한 검토 패턴이며 전체 분포나 정확도 평가가 아닙니다.</p><p>서울은 이전 59,491→현재 59,504분석발화, 형태소·품사열 변화 11,723개, 좌표 변화 3,481개, 검토 합집합 11,876개입니다. 합집합에는 현재에만 있는 13분석도 포함되므로 모두와 같은 방식으로 변화 교집합을 추정하지 않았습니다. 서울 이전판의 정확한 서버 버전은 미확정입니다.</p></section><section><h2>형태소·품사: 무엇이 달라졌나</h2>')
    parts.append(table(['패턴', '저장된 예', '검토 시 살펴볼 점', '연구 영향'], [
      ('같은 형태의 품사 선택', '저: MMD→NP / 짜: VA→VV', '관형 기능인지 대명사인지, 동사인지 형용사인지 앞뒤 문맥으로 확인', '품사별 빈도·표적 추출'),
      ('발화 끝 어미의 처리', '는데: EF→EC', '연결·종결 기능, 다음 발화와 음성 억양을 함께 확인', '종결/연결 어미 연구'),
      ('붙여 분석하던 요소를 분리', '관광지별/NNG→관광지/NNG+별/XSN', '접미사 분절을 채택할 연구 기준을 정함', '접미사 빈도·생산성과 형태소 수'),
      ('조사로 보던 요소의 분절·품사가 변화', '그중/NNG+에서/JKB→그/NNG+중에서/NNG', '원문/저장 응답을 확인; 현재 분절 및 probability=0의 원인은 미확정', '명사·조사 집계와 의미 연결'),
      ('발화 기능과 수량 표현의 경계', '서울 네: IC→MMN / 화: XSN→NNG', '「네 이 학년…」의 네가 응답인지 수량 관형 표현인지 문맥 확인; 화의 품사와 의미를 나눠 봄', '구어 전사·품사·의미 대조'),
      ('같은 분석, 위치만 변화', '그래서: 토큰 길이 2→3', '문자 좌표와 원문 연결 확인; 축약 복원 범위가 겹친다는 이유만으로 오류 확정하지 않음', '원문 위치 조회·하이라이트'),
      ('같은 구조, 확률만 변화', 'C07: 형태소·품사·좌표 동일', '확률값을 버전 간 정확도나 개선량으로 읽지 않음', '언어학적 구조 검토와 별도로 취급')]))
    parts.append('<p>위 변화로 품사·분절의 어떤 방향이 더 낫다고 결론 내린 것은 아닙니다. 연구 표적에 영향을 주는지를 보고 검토 순서를 정하면 됩니다.</p><details><summary>모두 대표 7사례의 원문과 양쪽 분석 보기</summary>')
    for cid in ('C01','C02','C03','C04','C05','C06','C07'):
        c = ui[cid]
        parts.append('<h3>'+esc(cid+' · '+c['title'].replace('우선 확인 요청:', '분절 관찰:'))+'</h3><pre>원문: '+esc(c['text'])+'\n이전: '+esc(c['before'])+'\n현재: '+esc(c['after'])+'</pre>')
    parts.append('</details></section><section><h2>서울 의미: 무엇부터 구별해야 하나</h2><p>두 비교축을 분리합니다. 첫째는 <b>이전→3.2의 형태소·의미 변화</b>이고, 둘째는 <b>현재 바른 그룹↔사용자 보강 그룹의 차이</b>입니다. 현재 바른과 보강이 충돌해도 이전 버전과 달라졌다고 볼 수는 없습니다.</p>')
    parts.append(table(['의미 패턴', '대표 관찰', '대략적인 검토 방향'], [
      ('형태소는 그대로인데 그룹이 충돌', '지/VX: 버전 전후 구조·비교 가능 의미 동일; 현재 바른 868094 / 보강 868092', '형태소 재분석 문제와 분리해 그룹·문맥 연결을 검토'),
      ('품사 변화와 그룹 충돌이 같은 발화에 존재', '화: XSN→NNG; 현재 바른 1061413 / 보강 1061412', '먼저 원문/품사를 확인하고 의미 그룹 검토; 순번으로 이전 의미 이식 금지'),
      ('보강만 그룹을 제안', '저/NP: 바른 미연결 / 보강 796829', '의미 필드 미제공과 로컬 사전 연결 실패를 구별; 보강도 자동 정답 아님'),
      ('바른만 그룹이 있고 보강은 보류', '이름/NNG: 바른 741032 / 보강 보류', '보강이 언제나 더 나은 답을 준다는 가정 없이 미결정으로 검토'),
      ('의미 그룹은 같은데 다른 형태소가 변화', '학년: 양쪽 1025778; 같은 발화의 네는 IC→MMN', '그룹 일치와 발화 전체 형태소 안정성을 따로 기록'),
      ('같은 그룹 안의 세부 뜻이 다름', '이름의 개별 사전 항목 19438·51487·71473은 모두 그룹 741032', '그룹 기준 연구에서는 그룹 충돌로 세지 않음; 세부 뜻 문제는 별도 주석')]))
    parts.append('<p>서울은 동일 형태소·품사·좌표에서 의미 필드 변화 0개였지만, 구조 변화/이전 분석 부재 때문에 11,876발화의 의미는 직접 비교하지 않았습니다. 전체 의미가 동일하다는 결론은 아닙니다.</p>')
    parts.append(table(['현재 바른↔보강 대조 상태', '형태소 행 수'], [
      ('그룹 충돌',905),('그룹 일치',72685),('바른 그룹 있음·보강 보류',44311),('보강 제안 있음·바른 미연결',87842),('양쪽 미결정/미연결',33849),('대조 대상 밖',161137)]))
    parts.append('<p>이 숫자는 발화 수가 아니라 형태소 행 수입니다. 905충돌을 오류 수로 세지 않습니다. 별도 집계인 의미 필드 있음 128,286행/없음 272,443행과 중복해 합산하지 않습니다.</p><details><summary>서울 대표 5표적: 버전 차이와 그룹 차이를 같이 보기</summary>')
    for cid,c in seoul.items():
        v = c['bareun_version_comparison']
        parts.append('<h3>'+esc(cid+' · '+c['morph']+'/'+c['pos'])+'</h3><pre>원문: '+esc(c['source_utterance_text'])+'\n이전 형태소: '+esc(v['old_sequence'])+'\n현재 형태소: '+esc(v['new_sequence'])+'\n현재 바른 그룹: '+esc(str(c['bareun_group']))+' / 보강 그룹: '+esc(str(c['dictionary_group']))+'</pre>')
    parts.append('</details></section><section><h2>グループ番号'.replace('グループ番号','우리말샘 그룹번호')+'를 기준으로 읽는 법</h2><p>중요한 연구 기준은 원본 우리말샘 group_code입니다. 사용한 저장 JSON의 channel.item[] 항목에 group_code와 개별 항목 target_code가 있고, group_order는 그룹 내 순서, senseinfo.sense_no는 의미번호입니다. 파싱 때 원 group_code의 번호 값을 entries.group_id에 그대로 보존했습니다. target_code나 의미번호로 새 그룹번호를 만든 것이 아닙니다.</p>')
    names = [next(e for e in mapping['name_group_example'] if e['target_code']==t) for t in ('19438','51487','71473')]
    parts.append(table(['표제어', '개별 항목 target_code', '그룹 group_code', '뜻풀이'], [(e['headword'],e['target_code'],e['group_code'],e['definition']) for e in names]))
    parts.append('<p>예를 들어 「이름」의 ‘사람의 이름’과 ‘평판/명성’ 뜻은 서로 다른 항목이지만 같은 그룹입니다. 그룹 수준의 선택은 같아도 문맥에 맞는 세부 항목인지는 달라질 수 있습니다. 본 검토에서는 <b>그룹이 다른가?</b>를 먼저 보고 <b>같은 그룹 안의 뜻풀이가 맞는가?</b>는 별도 주석으로 남기면 됩니다. 이 설명은 사용한 사전 스냅샷 기준입니다.</p></section><section><h2>본격 검토의 추천 순서</h2><ol><li><b>연구 표적에 영향을 주는 품사·분절</b>부터 확인합니다. 접미사 연구면 「별」, 어미 연구면 「는데」처럼 질문에 맞춰 고릅니다.</li><li><b>서울 그룹 충돌</b>은 원문·앞뒤 문맥·사전 항목·보강 근거를 나란히 봅니다. 「화」처럼 품사도 달라졌으면 품사 검토를 선행합니다.</li><li><b>한쪽 미연결/보류</b>는 없는 뜻으로 판단하지 말고, 실제 의미 미제공인지 매핑·근거 부족인지 확인합니다.</li><li><b>그룹 일치·세부 뜻 차이</b>는 그룹 기준 연구 목적에 맞춰 우선순위를 정합니다.</li><li><b>좌표·확률 차이</b>는 원문 연결에 문제가 있는 경우 별도 기술 검토로 기록합니다.</li></ol><p>이 순서는 연구 영향에 따른 제안이며 빈도순이나 오류 가능성 순위가 아닙니다. 판정이 불확실하면 보류하고, 확정 수정만 기존 검토 화면에 근거와 함께 남깁니다. 현재 적용 수정은 0개이고 원분석은 보존돼 있습니다.</p><p><a href="index.html">모두 중심 검토 시작</a> · <a href="seoul/index.html">서울 검토 시작</a></p></section><p>근거: 기존 전수 비교 영수증, 모두 7사례·서울 5표적, 그룹 연결 검증 기록. 새 API 호출·전수 재분석·유형별 전체 재집계는 하지 않았습니다.</p></html>')
    page = ''.join(parts)
    (OUT/'PATTERN_OVERVIEW.html').write_text(page,encoding='utf-8')
    paths = [SHARE/'REVIEW_DATA.json',SHARE/'SEOUL_CASES.json',SHARE/'GROUP_MAPPING_VALIDATION.json',BASE/'MILESTONE_MODU_COMPARISON_20260928.json',BASE/'MILESTONE_SEOUL_COMPARISON_20260928.json']
    result = {'status':'passed','purpose':'internal_pre_review_pattern_map','full_counts_reused':True,'pattern_specific_full_frequency_available':False,'new_api_calls':0,'source_modified':False,
      'derived_modu_counts':{'lexical_only':only_lex,'coordinate_only':only_coord,'both':both},
      'sources':[{'path':p.as_posix(),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in paths],
      'output_sha256':hashlib.sha256((OUT/'PATTERN_OVERVIEW.html').read_bytes()).hexdigest()}
    (OUT/'PATTERN_OVERVIEW_VALIDATION.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('sources',)},ensure_ascii=False))

if __name__=='__main__':
    build()
