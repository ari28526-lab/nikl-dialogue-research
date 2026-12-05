"""Record offline evidence and limitations; never authorize actual inference."""
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/reviews/automatic_realization_preparation_20261110'
LOG=ROOT/'logs/automatic_realization_preparation_20261110'

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def save(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

class Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':self.links.extend(v for k,v in attrs if k=='href')

def main():
    policy=read(ROOT/'config/automatic_realization_execution_policy.json')
    assert policy['execution_allowed'] is False
    base=read(OUT/'readiness_validation.json');extra=read(OUT/'additional_preprocessing_validation.json')
    assert base['status']=='passed_preparation_only' and extra['status']=='passed_preprocessing_only'
    assert sha(OUT/'준비입력.jsonl.gz')==base['input_sha256']
    testlog=(LOG/'all_preparation_tests.log').read_text(encoding='utf-8-sig')
    assert 'Ran 29 tests' in testlog and 'OK' in testlog
    dom=(LOG/'review_dom_smoke.log').read_text(encoding='utf-8-sig')
    assert 'PASS:' in dom
    files=[ROOT/'config/automatic_realization_offline_contract.v1.json',
           ROOT/'scripts/python/automatic_realization_offline.py',
           ROOT/'scripts/python/automatic_realization_model_adapter.py',
           ROOT/'scripts/python/prepare_automatic_realization_additional.py',
           ROOT/'tests/test_automatic_realization_offline.py',
           ROOT/'tests/test_automatic_preparation_package.py',
           ROOT/'tests/test_automatic_blind_review.cjs',
           LOG/'all_preparation_tests.log',LOG/'review_dom_smoke.log']
    files+=list(OUT.glob('*.json'))
    files=[p for p in files if p.name!='additional_readiness_signoff.json']
    partition=read(OUT/'validation_partition_audit.json')
    result=dict(status='additional_preparation_complete_offline_validation_passed',
        recorded_at=datetime.now(timezone.utc).isoformat(),execution_allowed=False,
        tests=dict(python_tests=29,passed=True,ctc_exhaustive_path_comparison=True,
                   transaction_rollback_reopen_resume=True,duplicate_claim_and_foreign_completion_blocked=True,
                   failed_case_isolation=True,human_event_immutable=True,cache_identity_invalidation=True,
                   disk_floor_guard=True,actual_adapter_blocked_before_import_or_file_read=True,
                   review_js_syntax=True,review_dom_synthetic_export=True),
        input_cases=808,contact_missing_routes=634,
        partition_counts=partition['counts'],partition_overlap=partition['primary_overlap_counts'],
        original_inputs_unchanged=True,new_real_data_inferences=0,new_contact_times=0,
        new_realization_labels=0,new_realization_rate_aggregations=0,
        after_start_required=['실제 모델 로딩과 frame 시각 변환의 실자료 검증',
            '음향 예외 측정과 접점 영역의 실제 대응',
            '기준 조정용 표본에서 임계값·범주 대응·속도 검증',
            '평가용 표본은 기준 고정 뒤 평가하고 부족한 현상은 별도 검증 표본 확보',
            '파일럿 통과 후 실제 실행 범위 manifest를 확정'],
        limitations=['점수는 보정된 정답 확률이 아님',
            '형태 표면형+품사 117종 중복으로 완전 어휘 독립 평가 아님',
            '모두 화자 ID는 source 범위로 자료 간 동일 인물 미확인',
            '현재 808건은 검증용 표본이며 전수 모집단이나 충분한 현상별 평가 크기를 뜻하지 않음',
            '가상 DOM 시험은 native 브라우저 음성 재생 검증이 아님',
            '실제 모델 adapter는 정책 차단과 구문 검증만 통과했으며 모델 로딩·실자료 추론은 실행하지 않음'],
        artifacts=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in files])
    signoff=OUT/'additional_readiness_signoff.json';save(signoff,result)
    page=OUT/'준비완료_검토안내.html';parser=Links();parser.feed(page.read_text('utf-8'))
    assert all((page.parent/link).resolve().is_file() for link in parser.links)
    dpath=ROOT/'docs/decisions/PREPARE_automatic_realization_additional_gaps_20261110.json'
    decision=read(dpath);decision['status']=result['status']
    decision['completion_evidence']=signoff.relative_to(ROOT).as_posix()
    decision['implementation_scope']='추가 준비 6항목의 코드·명세·입력·양식을 마련하고 오프라인 검증을 마쳤다. 실제 모델 실행·음향 측정·성능 검증·전수 범위 확정은 명시 시작 후 단계다.'
    for item in decision['prepare_before_start']:item['status']='prepared_and_offline_validated'
    save(dpath,decision)
    print(json.dumps(dict(status=result['status'],python_tests=29,html_links_verified=len(parser.links))))

if __name__=='__main__':main()
