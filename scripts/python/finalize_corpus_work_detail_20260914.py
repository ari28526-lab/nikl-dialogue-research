"""Assemble the private research history appendix and verify bounded source evidence.

Reads existing project reports only; never runs corpus processing or external APIs.
"""
from pathlib import Path
import hashlib
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/corpus_work_detail_20260914'
DOC = OUT / '코퍼스작업_상세정리.md'
MARKER = '\n<!-- GENERATED_EVIDENCE_APPENDIX -->\n'

SOURCES = [
 'docs/environment/PROJECT_START_HERE.md',
 'docs/environment/linguistics-research-environment-master-notes.md',
 'docs/자료구축_코드해설.md',
 'docs/decisions/METHODS_bareun_dialogue_reanalysis.md',
 'docs/releases/20260818_six_year_infrastructure_closeout/README.md',
 'docs/releases/20260818_six_year_infrastructure_closeout/METHODS_RESULTS_LIMITATIONS.md',
 'docs/releases/20260818_six_year_infrastructure_closeout/LESSONS_AND_REUSE_GUIDE.md',
 'docs/releases/20260818_six_year_infrastructure_closeout/CHRONOLOGY_AND_DECISIONS.md',
 'docs/decisions/RESULT_db_v1_rc1_recovery_sidecar_20260818.md',
 'docs/decisions/RESULT_bareun_morph_csv_full_completed_20260829.md',
 'docs/decisions/RESULT_bareun_morph_textgrid_v3_1_pilot_20260829.md',
 'outputs/reports/AUDIT_bareun_morph_csv_full_20260828.json',
 'outputs/reports/AUDIT_bareun_morph_textgrid_full_20260829.json',
 'config/bareun_morph_reanalysis_v1.json',
 'outputs/reports/README_context_dictionary_full_20260906.md',
 'outputs/reports/METHOD_context_dictionary_full_20260906.md',
 'outputs/reports/VALIDATION_context_dictionary_full_20260906.json',
 'outputs/reports/RUNBOOK_homonym_context_pilot_20260906.md',
 'outputs/reports/RESULT_homonym_morphology_first_20260906.md',
 'outputs/reports/COMPLETION_context_dictionary_application_20260909.md',
 'outputs/reports/RESULT_wsd_offline_localization_20260905.md',
 'outputs/reports/RESULT_wsd_jointing_completion_20260905.md',
 'docs/decisions/RESULT_wsd_short_context_diagnostic_20260905.md',
 'outputs/reports/COMPARE_wsd_context_lengths_20260909.md',
 'outputs/reports/RESULT_wsd_list_core_probe_20260909.md',
 'outputs/reports/README_context_dictionary_sejong_20260909.md',
 'outputs/reports/RESULT_sejong_application_and_unresolved_20260909.md',
 'outputs/reports/RESULT_book_eojeol_variant_lookup_20260909.md',
 'outputs/reports/RESULT_wsd_candidate_five_20260909.md',
 'outputs/reports/RESULT_seoul_scope_completion_20260911.md',
 'outputs/reports/RESULT_seoul_dictionary_20260911.md',
 'outputs/seoul_share_20260913/ANALYSIS_ONLY/README.md',
 'outputs/reports/RESULT_seoul_koina_clock_v2_20260911.md',
 'outputs/reports/RESULT_seoul_koina_completion_and_QC_20260912.md',
 'outputs/reports/seoul_AP_IP_method_20260912/METHOD.md',
 'outputs/reports/seoul_AP_IP_method_20260912/PILOT_PARAMETERS.json',
 'outputs/reports/seoul_AP_IP_method_20260912/FULL_RESULT.md',
 'outputs/reports/native_frequency_20260912/FREQUENCY_COMPLETION_20260913.md',
 'outputs/reports/native_frequency_20260912/SEOUL_SEMANTIC_RECOUNT_V2_20260913.md',
 'outputs/reports/native_frequency_20260912/CORPUS_ADDITIONS_LIGHT_REVIEW.md',
 'docs/decisions/RESULT_stage2_G4_full_six_year_candidates_20260818.md',
 'docs/decisions/RESULT_stage2_seven_phenomena_two_hour_research_pilot_preparation_20260823.md',
 'docs/decisions/RESULT_stage2_two_hour_reviewer_v3_1_literature_refresh_20260825.md',
 'docs/decisions/PLAN_stage2_PV_B_auxiliary_scaffold_20260825.md',
 'docs/decisions/PLAN_frequency_effect_measurement_20260912.md',
 'config/phenomena_registry.v1.json',
 'outputs/reports/f_research_handoff_20260914/RESULT.md',
 'outputs/reports/f_research_handoff_20260914/FINAL.json',
 'outputs/reports/f_research_dictionary_20260914/README.md',
 'outputs/reports/personal_recovery_20260914/README.md',
 'outputs/reports/RESULT_verified_textgrid_cleanup_20260910.md',
 'outputs/reports/REVIEW_legacy_mfa_cleanup_v2_20260910.md',
 'outputs/reports/RESULT_A1_bareun_textgrid_copy_first_to_f_20260902.md',
 'outputs/reports/RESULT_A2_full_wav_copy_to_f_20260902.md',
 'scripts/python/validate_with_multilayer.py',
 'scripts/python/frequency_units_v1.py',
 'scripts/python/seoul_frequency_semantics_v2.py',
 'scripts/python/build_frequency_references_v1.py',
 'scripts/python/run_bareun_wsd_csv_full.py',
 'scripts/python/build_wsd_candidate_five.py',
]

EXCERPTS = [
 ('A. 문맥 조건 K01–K32 및 실제 연결·보류 규칙',
  'outputs/reports/METHOD_context_dictionary_full_20260906.md',
  '## 문맥 조건의 실제 범위', '## 구축 확인과 남은 범위',
  '2026-09-06 구현 규약. 이후 전수 적용 완료 여부는 본문 7절을 따른다.'),
 ('B. 원 빈도표 불일치·역사 번호·검증 범위',
  'outputs/reports/README_context_dictionary_sejong_20260909.md',
  '## 원자료 불일치와 보존', '## 사용과 연속성',
  '세종 보강 자료 자체의 감사 범위다. 최신 보강 적용 완료량은 본문 8절을 따른다.'),
 ('C. 어절 구두점·숫자 표기 변이의 실제 조회 사례',
  'outputs/reports/RESULT_book_eojeol_variant_lookup_20260909.md',
  '| 파일 |', '이 조회 개선은',
  '별도 색인 완료 기록. 보고 당시 진행 중이던 전수 후보 저장은 이후 완료됐다.'),
 ('D. KOINA 프레임 선택·시간 부착 수정의 검증',
  'outputs/reports/RESULT_seoul_koina_clock_v2_20260911.md',
  '## 수정 및 검증', '## 전수 범위와 결과 위치',
  '시간 좌표 수정의 역사 기록이다. 아래 속도 추정은 완료 후의 현재 ETA가 아니다.'),
 ('E. 서울 AP/IP 파일럿 매개변수 원형',
  'outputs/reports/seoul_AP_IP_method_20260912/PILOT_PARAMETERS.json', None, None,
  '실제 설정이며 보편적인 음운론적 임계값이나 검증된 확률 분류기가 아니다.'),
 ('F. 출처별 native 의미 주석 및 그룹 대응 범위',
  'outputs/reports/native_frequency_20260912/FREQUENCY_COMPLETION_20260913.md',
  '## 5. 품사·의미 구분판의 실제 한계', '서울·모두의 의미 구분판도',
  'native 자료의 제공 주석 계수다. 원 주석·유일 연결·그룹 후보 열은 합산 대상이 아니다.'),
 ('G. 서울 의미별 빈도 v2의 실제 10개 키',
  'outputs/reports/native_frequency_20260912/SEOUL_SEMANTIC_RECOUNT_V2_20260913.md',
  '## 4. 실제로 분리된 형태소 키 10개', '## 5. 이제 사용할 파일',
  '현행 v2의 기계 그룹 빈도다. 사람이 검증한 의미 정답이 아니다.'),
 ('H. 초기 형태소·의미 평가의 실제 코드',
  'scripts/python/validate_with_multilayer.py',
  'def prf(', '    lines = [',
  '현재 저장소 코드 발췌. 다중집합 채점과 첫 후보 사용의 한계를 본문 2절에 설명했다.'),
 ('I. 빈도 단위 구성의 실제 코드',
  'scripts/python/frequency_units_v1.py', None, None,
  '정규화·어휘 단어 초안·원어절 보존·문자 대응 로직. 새 형태 분석이나 WSD를 호출하지 않는다.'),
 ('J. 서울 기계 의미의 빈도 전달 코드',
  'scripts/python/seoul_frequency_semantics_v2.py', None, None,
  '출처 상태·충돌·source gap 보존. 인간 확정 필드를 채우는 코드가 아니다.'),
 ('K. 6개년 기반 구축의 기술적 시행착오',
  'docs/releases/20260818_six_year_infrastructure_closeout/LESSONS_AND_REUSE_GUIDE.md',
  '## 2. 실제로 겪은 오류와 바뀐 설계', '## 3. 재사용자가 먼저 준비할 것',
  '2026-08-18 closeout의 역사 기록. 이후 바른·서울·빈도 오류 수정은 본문에 추가했다.'),
]

def sha(data):
    return hashlib.sha256(data).hexdigest()

def read(path):
    return (ROOT / path).read_text(encoding='utf-8-sig')

def main():
    missing = [p for p in SOURCES if not (ROOT/p).is_file()]
    if missing:
        raise RuntimeError(f'Missing sources: {missing}')
    base = DOC.read_text(encoding='utf-8').split(MARKER)[0].rstrip()
    appendix = [MARKER]
    ranges = []
    for title, path, start, end, note in EXCERPTS:
        source = read(path)
        a = source.index(start) if start else 0
        b = source.index(end, a + len(start or '')) if end else len(source)
        excerpt = source[a:b].strip()
        first_line = source[:a].count('\n') + 1
        last_line = source[:b].count('\n') + 1
        if path.endswith('.py'):
            excerpt = '```python\n' + excerpt + '\n```'
        elif path.endswith('.json'):
            excerpt = '```json\n' + excerpt + '\n```'
        else:
            # Demote source headings; appendix retains one root heading only.
            excerpt = re.sub(r'^(#{1,4}) ', lambda m: '#'*(len(m[1])+2)+' ', excerpt, flags=re.M)
        appendix.append(f'\n## 부록 {title}\n\n{note}\n\n근거: `{path}`, {first_line}–{last_line}행.\n\n{excerpt}\n')
        ranges.append(dict(title=title, path=path, first_line=first_line, last_line=last_line))
    records=[]
    for i, path in enumerate(SOURCES,1):
        data=(ROOT/path).read_bytes()
        records.append(dict(id=f'S{i:02d}', path=path, bytes=len(data), sha256=sha(data)))
    appendix.append('\n## 부록 L. 근거 파일 색인·검증 시점의 SHA-256\n\n경로는 연구 프로젝트 루트 기준이다. SHA는 이번 문서화 시점의 근거 파일 값이며 대형 코퍼스 원자료의 재감사 결과가 아니다. 원 파일 없이도 본문과 위 발췌를 읽을 수 있다. 개인 경로를 공유 가능한 GitHub 링크로 바꾼 것은 아니다.\n\n| ID | 프로젝트 상대경로 | 바이트 | SHA-256 |\n|---|---|---:|---|\n')
    for r in records:
        appendix.append(f"| {r['id']} | `{r['path']}` | {r['bytes']:,} | `{r['sha256']}` |\n")
    appendix.append('\n외부 1차 출처 확인(2026-09-14): [국립국어원 소개](https://kli.korean.go.kr/m/introduce/corpusIntroduce.do), [국립국어원 FAQ](https://kli.korean.go.kr/boards/faqList.do), [서울코퍼스 OpenSLR](https://www.openslr.org/113/), [KoFREN ACL 서지](https://aclanthology.org/2024.lrec-main.866/). 서비스 일반 설명·배포 정체·서지 확인에 사용했으며 사용자의 실제 최초 다운로드 이력을 대체하지 않는다.\n')
    final=base+'\n'+''.join(appendix)
    DOC.write_text(final,encoding='utf-8',newline='\n')
    manifest=dict(schema='corpus_work_detail_sources.v1',as_of='2026-09-14',sources=records,excerpts=ranges,
        method='Bounded current project report and code review; no corpus reprocessing or new paid API calls',
        external_sources=['https://www.openslr.org/113/','https://aclanthology.org/2024.lrec-main.866/',
                          'https://kli.korean.go.kr/m/introduce/corpusIntroduce.do','https://kli.korean.go.kr/boards/faqList.do'])
    (OUT/'SOURCE_MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    errors=[]
    checks=[]
    def check(name,ok):
        checks.append(dict(name=name,passed=bool(ok)))
        if not ok:errors.append(name)
    check('chapters_0_through_20',all(re.search(r'^## '+str(i)+r'\. ',final,re.M) for i in range(21)))
    check('single_document_title',len(re.findall(r'^# ',final,re.M))==1)
    check('fences_balanced',len(re.findall(r'^```',final,re.M))%2==0)
    check('no_replacement_character','\ufffd' not in final)
    check('not_empty_or_outline_only',len(base)>25000)
    check('source_snapshots_stable',all(sha((ROOT/r['path']).read_bytes())==r['sha256'] for r in records))
    csv_audit=json.loads(read('outputs/reports/AUDIT_bareun_morph_csv_full_20260828.json'))
    tg=json.loads(read('outputs/reports/AUDIT_bareun_morph_textgrid_full_20260829.json'))
    handoff=json.loads(read('outputs/reports/f_research_handoff_20260914/FINAL.json'))
    check('morph_and_textgrid_audits_pass',csv_audit.get('passed') is True and tg.get('passed') is True)
    counts=handoff['active_morphology']['counts']
    check('active_morphology_matches',counts['utterances']==5103356 and counts['morphemes']==51280814 and counts['morphemes_with_sense']==0)
    check('aligned_plus_followup',tg['counts']['derived']+tg['counts']['no_mfa_alignment']==counts['utterances'])
    check('annual_source_accounting',sum([870437,1373920,866359,677262,728257,587121])==5103356)
    check('annual_alignment_accounting',sum([782432,1206862,751383,494228,593530,457611])==4286046)
    check('ni_candidate_accounting',sum([101638,206037,141966,123381,185401,183480])==941903 and 353626+588277==941903)
    check('candidate_evidence_accounting',4466844+550656==5017500)
    check('context_application_accounting',sum([19839713,6854275,1333125,325633,22928068])==51280814)
    check('seoul_semantic_accounting',sum([70257,43387,85256,33353,890,157928,9888])==400959 and 70257+43387+85256==198900)
    check('ap_ip_accounting',sum([655,1144,3912,168435,128142])==302288)
    check('native_document_accounting',11242+7429+259==18930)
    check('no_obvious_secret_values',not re.search(r'\b(?:sk-[A-Za-z0-9]{20,}|koba-[A-Za-z0-9]{15,}|ghp_[A-Za-z0-9]{20,})',final))
    payload=DOC.read_bytes()
    validation=dict(schema='corpus_work_detail_validation.v1',passed=not errors,errors=errors,checks=checks,
        document=dict(name=DOC.name,bytes=len(payload),characters=len(final),lines=len(final.splitlines()),sha256=sha(payload)),
        source_count=len(records),appendix_count=len(EXCERPTS),
        limits=['No full corpus reprocessing or full large-DB rehash in this writing task.',
                'Historical score limitations retained; no semantic or acoustic human gold claim.',
                'Not a guarantee that unrecorded personal corpus work is fully enumerated.'])
    (OUT/'VALIDATION.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:validation[k] for k in ['passed','errors','document','source_count','appendix_count']},ensure_ascii=False))
    return 1 if errors else 0

if __name__=='__main__':
    sys.exit(main())
