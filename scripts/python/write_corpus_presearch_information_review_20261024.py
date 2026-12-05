"""Save the information map for corpus preprocessing and phonological searches."""
import json,html,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/literature_seoul_modu_20261024'
E=lambda x:html.escape(str(x),quote=True)
items=[
 ('자료 정체성','하위 코퍼스·연도·배포 버전·Core 여부·파생 자료를 특정한다.','서울 자발화와 낭독체, 모두 음성과 대화 전사, CSJ 전체와 Core를 분리.','정확한 자료명과 버전, 설명서, 자료 선택 목록'),
 ('수집과 표집','녹음·텍스트 생산 시점과 배포·출판 연도를 구분하고 면담·일상대화·발표·낭독을 확인한다.','화자의 지역·연령·성별 및 상대방, 주제, 대화 유형의 범위를 정함.','화자·녹음·장르별 표집표; 비교 대상 모집단'),
 ('원문과 정규화','철자·원전사·발음 전사·G2P·자동 분석을 구분한다.','공백·문장부호·머뭇거림·미완성어·영문·한자·방언을 어떻게 처리했는지 확인. 원형과 정규화형 병렬 보존.','변환 규칙과 제외 범위, 원문 위치 대응'),
 ('단위와 식별자','문서·대화·화자·발화·어절·단어·형태소·음절·분절의 정의와 계층을 확인한다.','CSJ SUW는 형태소와 항상 같지 않음. 동일 철자형이라도 서로 다른 실제 출현은 유지.','안정적인 출현 ID, 상하위 ID, 반복·중복 판정 기준'),
 ('음성 가공','채널·샘플률·PCM 형식·변환 설정·절단 기준·시간 원점을 확인한다.','분리 음성 파일 시간과 원녹음 시간을 연결. 양 채널·겹침·재표집 후 대응 확인.','음성 변환 정보와 원본 대응; 원음 재생 가능성'),
 ('주석의 범위와 생성','형태·분절·운율·방언·의미 주석이 어떤 부분에 있으며 자동인지 수동 교정인지 확인한다.','라벨 부재는 해당 현상 부재와 다를 수 있음. 정렬 경계가 실현 판정을 보증하지 않음.','주석 정의·도구·판본·검수 범위와 결측 상태'),
 ('연구 대상과 기회 집합','현상이 일어날 수 있는 환경과 분석 단위를 실현 결과보다 먼저 정의한다.','실현·비실현을 함께 찾고 기저 자음·형태·어휘·경계의 허용 범위를 명시.','포함 조건, 비대상 조건, 판단 보류의 구분'),
 ('검색 경로','철자형·활용형·형태 분석형·분절·자질 검색이 각각 무엇을 잡는지 확인한다.','활용 축약·이형태는 철자 검색만으로 누락될 수 있음. 한글 완성형의 초·종성은 문자 ㄴㄹ 검색과 다름.','검색형·자질 집합·활용형 목록과 그 버전'),
 ('경계와 이웃','단어 내부·형태소 경계·단어 사이·발화·운율 경계를 구분한다.','표지나 휴지를 제거한 뒤 원래 떨어진 항목을 이웃으로 만들지 않음. 양쪽 ID·시간 간격 보존.','경계 판정 근거와 원래 순서·간격'),
 ('어휘와 형태 검수','동음이의어·동품사 동형어·고유명·외래어·방언·접사·불규칙 활용을 확인한다.','형태 분석기는 후보를 돕는 근거이며 사람 확정과 별도. 어휘 포함 여부는 연구 질문에 따라 정함.','사전 근거·형태/의미 판정 및 미확정 상태'),
 ('제외 기준과 결측','오추출·비대상·음질·겹침·중단·불명확·주석 누락의 제외 이유를 나눈다.','불명확·미검색·미측정·실현 안 됨을 같은 0으로 합치지 않음.','단계별 사유와 제외 전후 표본; 보류 큐'),
 ('실현 판정과 측정','범주 정의·음향 단서·분절 경계·측정 창·정규화·임계값을 확인한다.','동화·탈락·첨가·유지·중간형을 구분. VOT·F0·포먼트·길이 등은 현상에 맞춰 선택.','판정 예시, 검수자·일치도·불일치 해결, 측정 규약'),
 ('설명 변수','인접 분절·형태·어휘·길이·속도·위치·운율·성별·연령·지역을 검토한다.','형태 경계와 운율 경계의 공변을 점검. 속도는 화자 평균과 화자 내 변화의 차이를 고려.','각 변수 정의·추출 근거·필수/선택·결측 처리'),
 ('빈도와 분모','어휘 type·단어 token·환경 출현 수·화자·문서 수를 구분한다.','한 단어에 목표 환경이 두 번이면 무엇을 세는지 결정. 빈도의 참조 자료·연도·장르·분산도 확인.','실현율 분모와 빈도 계산표; 독립 표본 단위'),
 ('단계별 표본 수','최초 후보·검수 대상·최종 분석 수를 구분한다.','제외 건수들이 순차적인지 중복 가능한지 확인. 논문별 토큰·어휘·화자 수와 같은 자료 재사용도 기록.','표본 흐름표와 최종 분석 대상 목록'),
 ('검색의 누락 확인','검색된 후보의 오탐과 검색 밖 실제 대상의 누락을 각각 점검한다.','이미 아는 용례 재검색과 검색 밖 표본 점검을 분리. 현재 동결 계약의 통과한 게이트는 반복하지 않음.','확인용 사례와 관찰된 오탐·누락 유형'),
 ('분석과 일반화','화자·어휘 반복, 집단 불균형, 희귀 범주 및 자료별 주석 차이를 반영한다.','필터로 제한한 조건 밖으로 결과를 확대하지 않음. 예측 성능을 볼 때는 화자·어휘 간 누출 점검.','모형의 반복 단위와 적용 가능한 범위'),
 ('재현 가능한 검색 기록','코드가 없어도 입력·검색식·도구 설정·수동 판단 규칙·산출 목록을 남긴다.','Python·R·Praat 사용 명시와 소스 공개는 별개. 공개 도구도 버전·실행 검증 여부를 따로 기록.','검색 명세, 자료/주석 버전, 출현별 출력과 변경 이력'),
]
sources=[
 {'name':'서울 자발화 전사 대조 연구','finding':'철자형과 발음형의 대응에서 후보를 만들고 전사·정렬의 판정 단위를 구분한다.','consequence':'표기에서 추정한 환경, 전사상 변이, 실제 음향 실현을 분리.','url':'https://doi.org/10.13064/KSSS.2020.12.2.001','status':'소장 원문 개요·관련 절 재사용'},
 {'name':'모두 일상 대화의 모음조화와 ㄴㄹ 연구','finding':'어간×어미의 검색형 또는 화자 조건×철자 연쇄로 후보를 뽑고 문맥·음성을 검수한다.','consequence':'활용형·동음이의어·지역 조건·단어 경계·음질 제외를 명세.','url':'https://www.eksss.org/archive/view_article?pid=pss-15-2-21','status':'방법 절 확인; 저자 검색 소스 확보는 미확정'},
 {'name':'Buckeye와 공개 Python 인터페이스','finding':'단어·분절·로그 주석을 타임스탬프로 연결하고 음성을 추출하는 인터페이스가 공개되어 있다.','consequence':'검색 결과를 원음과 다시 연결할 식별자·시간 정보를 보존.','url':'https://github.com/scjs/buckeye','status':'공개 저장소·문서 확인; 현 환경 실행은 미검증'},
 {'name':'Hirayama 2024 일본어 무성화','finding':'CSJ Core의 RDB를 사용하며 SUW와 LUW를 구분한다. SUW는 항상 형태소와 같지 않다.','consequence':'단위 이름만 보고 형태 경계를 동일하게 해석하지 않고 라벨 정의와 실제 구성을 대조.','url':'https://www.jstage.jst.go.jp/article/onseikenkyu/28/2/28_17/_pdf/-char/ja','status':'자료·추출 절 확인'},
 {'name':'Tanner 외 2019 일본어 무성화','finding':'317,707개 최초 CV 후보에서 조건을 제한해 최종 80,189개를 분석했다. 운율 조건을 제한하고 속도를 화자 평균·국소 편차로 나눴다.','consequence':'최초 후보와 최종 표본을 분리. 운율 제외와 속도 변수의 정의를 확인.','url':'https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2019.00821/full','status':'Methods 확인; 연결된 저자 실행 코드 미확인'},
 {'name':'Côté 2019 PFC 연음 코딩 방법 자료','finding':'잠재 연음 환경을 정의하는 기준과 고정 자음·연음 자음·불명확 사례의 구분을 논의한다.','consequence':'규범적 의무/수의 분류와 관찰 실현을 분리하고 기회 집합 선택을 기록.','url':'https://www.projet-pfc.net/wp-content/uploads/2019/12/2019_Cote_Floral2019.pdf','status':'연구 방법 발표 자료 확인; 학술지 논문과 구분'},
 {'name':'Phonological CorpusTools 1.5.1 검색 문서','finding':'결과 요약의 단어 빈도와 단어 안 목표 환경의 출현 수가 다를 수 있다. 검색 뒤 필터와 부정 검색의 순서도 명시되어 있다.','consequence':'도구의 기본 집계와 필터 동작이 연구 분모에 맞는지 확인.','url':'https://corpustools.readthedocs.io/en/latest/phonological_search.html','status':'도구 문서 확인; 설치·실행은 하지 않음'},
]
local={
 'scope':'서울 검색 R 파일 1개의 후보 생성 경로를 읽기 전용 확인. 전체 가공 코드·원자료 전수 감사는 수행하지 않음.',
 'confirmed':['단어 내부 철자 환경, 같은 발화의 이웃 단어 환경, 분석기 어간·어미 환경을 구분함.','원 단어 구간 순서를 유지하고 같은 발화·연속 구간 조건을 확인함.','형태 경계 미확정과 분절 수준이 아닌 시간 범위를 표시함.'],
 'to_confirm':['한글 완성형만 통과시키는 범위가 혼합문자·외래어·표지 포함 용례의 연구 범위와 맞는가.','운율·휴지·형태 및 고유명·동형어 조건을 연구별로 어디까지 적용할 것인가.','중복 경로 후보와 같은 단어 안 복수 환경을 어떤 출현 단위로 집계할 것인가.'],
 'changed':'기존 검색 코드·생산 계약·코퍼스 파일 수정 및 대량 실행 없음'
}
payload={'date':'2026-10-24','scope':'음운 연구 착수 전 코퍼스 가공·자료 선별·검색 정보 확인','items':[{'구분':x[0],'찾을정보':x[1],'고려사항':x[2],'남길기록':x[3],'상태':'연구별 대조·설정 필요'} for x in items],'source_examples':sources,'local_review':local,'gaps':['여러 논문의 정규화·제외 기준 세부와 저자 코드 공개 여부는 미확정. 미기재와 미확인을 구분해야 함.','Buckeye 공식 구형 소프트웨어·매뉴얼 주소는 이번 직접 열기에서 404. 저장소의 현재 README를 확인 근거로 사용.','Dropbox 추가 검색에서 구판 PCT 자료를 확인했으나 설치·실행·정본 편입은 하지 않음.'],'priority_before_analysis':['어떤 자료·판본·주석을 사용하는가','어떤 기회 환경과 경계를 포함하는가','어떤 검색 경로로 누락을 점검하는가','실현·비실현·불명확·미측정을 어떻게 구분하는가','최종 토큰·어휘·화자 수와 분모는 무엇인가']}
(OUT/'연구착수전_가공검색_정보점검.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
trs=''.join(f'<tr><td>{E(a)}</td><td>{E(b)}</td><td>{E(c)}</td><td>{E(d)}</td></tr>' for a,b,c,d in items)
src=''.join(f'<tr><td><a href="{E(r["url"])}">{E(r["name"])}</a></td><td>{E(r["finding"])}</td><td>{E(r["consequence"])}</td><td>{E(r["status"])}</td></tr>' for r in sources)
confirmed=''.join('<li>'+E(x)+'</li>' for x in local['confirmed']);pending=''.join('<li>'+E(x)+'</li>' for x in local['to_confirm'])
gaps=''.join('<li>'+E(x)+'</li>' for x in payload['gaps'])
page=f'''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>음운 연구 착수 전 코퍼스 가공과 검색 정보 점검</title><style>body{{font-family:"Malgun Gothic",sans-serif;line-height:1.8;background:#f2f6f6;color:#243843}}main{{max-width:1350px;margin:auto;padding:24px}}header{{background:#183d50;color:white;padding:24px;border-radius:10px}}section{{background:white;padding:22px;margin:22px 0}}table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;vertical-align:top;padding:13px;border-bottom:1px solid #d9e4e4}}th{{background:#12756f;color:white}}td:first-child{{width:15%}}tr:nth-child(even){{background:#f1f7f7}}a{{color:#1462a1}}.table{{overflow:auto}}@media print{{body{{background:white}}tr{{break-inside:avoid}}}}</style><main><header><h1>음운 연구 착수 전 코퍼스 가공과 검색 정보 점검</h1><p>서울 자발화 모두 일상대화 영어 일본어 프랑스어 연구 · 2026년 10월 24일</p></header><section><p>검색 코드를 찾는 데 그치지 않고 연구 전에 확인할 자료·검색·판정 정보를 정리한다. 아래 18개 항목은 문헌에서 추출할 정보와 현재 연구에서 정할 조건을 함께 제시한다. 목록의 존재가 각 항목의 확인 완료를 뜻하지 않는다.</p><p>자료와 판본, 기회 환경과 경계, 검색 누락, 실현 판정, 최종 표본과 분모를 우선 확정한다. 기존 동결 규약을 적용하는 범위는 해당 기록을 재사용하고 변경할 부분을 별도로 명시한다.</p><p><a href="모두_일상대화_활용연구_정리.html">모두 일상대화 연구 정리</a> · <a href="연구목록_읽기안내.html">전체 문헌 안내</a></p></section><section><h2>연구별로 찾아 기록할 정보</h2><div class="table"><table><tr><th>구분</th><th>찾을 정보</th><th>고려할 점</th><th>남길 기록</th></tr>{trs}</table></div></section><section><h2>문헌과 자료에서 확인한 사례</h2><div class="table"><table><tr><th>사례와 출처</th><th>확인한 내용</th><th>연구 설계에 적용할 점</th><th>확인 수준</th></tr>{src}</table></div><p>발표 자료·도구 문서·개별 실증 논문은 역할을 구분한다. 한 연구의 선별 기준을 다른 언어·현상에 그대로 적용하지 않는다.</p></section><section><h2>현재 서울 검색 경로와 대조</h2><p>{E(local['scope'])}</p><ul>{confirmed}</ul><p>다음 사항은 연구별 대조가 필요하다.</p><ul>{pending}</ul><p>{E(local['changed'])}</p></section><section><h2>미확인 정보와 추가 대조 범위</h2><ul>{gaps}</ul><p>코드가 없으면 입력 자료, 검색식, 포함·제외 기준, 수동 판정 규칙, 출현별 산출 목록을 확보한다. ‘보고되지 않음’, ‘이번 확인 범위에서 미확인’, ‘적용하지 않음’을 구분한다.</p></section></main></html>'''
(OUT/'연구착수전_가공검색_정보점검.html').write_text(page,encoding='utf-8')
missing=[html.unescape(t) for t in re.findall(r'href="([^"]+)"',page) if not re.match('https?://',t) and not (OUT/html.unescape(t)).is_file()]
assert len(items)==18 and len(sources)==7 and not missing
print(json.dumps({'status':'saved','information_categories':len(items),'source_examples':len(sources),'missing_local_links':missing},ensure_ascii=False))
