# 사용 연구사전의 명시적 표시와 구축 입력 보존

사용자 요청: 실제 세종 보강 사전 사용 여부를 명확히 설명하고, 연구사전을 뚜렷한 폴더로 표시하며 구축 자료를 F 원자료 영역에 보존한다.

확인 근거: 서울 최초 적용 INPUTS.json의 사전 DB SHA와 apply_seoul_dictionary.py의 DB 검증·Dictionary/Supplement 사용. 기본 8개와 세종 보강 3개, 총 11개 DB를 사용했다. 세종 보강은 기본 사전과 함께 쓰는 근거층이며 모든 표적의 선택 또는 사람 의미 정답을 뜻하지 않는다.

실행: F/05_RESEARCH_DICTIONARY/USED_20260911에 실제 사용 SHA와 동일한 사전 DB·영수증을 copy-first로 보존한다. 사용판은 임의의 최신 폴더 합산이 아니라 기존 INPUTS.json에 고정된 판이다. 기존 20_WSD 경로는 실행 코드·출처 연결을 위해 보존한다. 파일 삭제·폴더 이동·DB 통합·API 실행은 하지 않는다.

구축 입력은 기존 구축 영수증의 sources와 세종 REFERENCE_MANIFEST를 기준으로 검사한다. 기존 F/00_RAW/reference 자료는 SHA를 재확인하고 누락된 세종 연어 ZIP·보강 TXT/ZIP/참고 파일을 별도 04_SEJONG_COLLOCATIONS, 05_SEJONG_SUPPLEMENT에 복사한다. 사전 대응 CSV는 원본 다운로드와 다른 가공 입력이므로 upstream_input으로 보존한다. 참고 전용 PDF·과거 가공 빈도 CSV는 사전 근거로 승격하지 않는다. 기존 원자료 복사 manifest는 수정하지 않고 이번 추가 원자료 catalog를 따로 쓴다.

조회 도구는 별도 상대 경로 지정으로 새 사용판 DB를 읽기 전용으로 연다. 구축 코드와 과거 경로는 출처 기록으로 남기며 전체 재구축이 가능한 환경이라고 주장하지 않는다. 실제 완료 여부는 이번 FINAL/검증 보고서를 따른다.
