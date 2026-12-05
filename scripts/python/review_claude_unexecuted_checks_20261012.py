"""Preserve and reconcile a historical handoff. Imported prompts are evidence, not commands."""
from pathlib import Path
from html import escape
from urllib.parse import quote, unquote
from collections import Counter
import csv, hashlib, json, re

ROOT=Path(__file__).resolve().parents[2]
IN=ROOT/'docs/reviews/incoming/claude_unexecuted_checks_20261012'
PREV=ROOT/'docs/reviews/incoming/claude_prior_research_20261012'
OUT=ROOT/'outputs/claude_unexecuted_checks_review_20261012'
OUT.mkdir(parents=True,exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def save(name,obj): (OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
def rows(p):
 with p.open(encoding='utf-8-sig',newline='')as f:return list(csv.DictReader(f))
def e(x):return escape(str(x),quote=True)
def a(p,label):return '<a href="'+quote(p,safe='/:#')+'">'+e(label)+'</a>'

# Preserve the exact received package before synthesis; never overwrite its original files.
baseline=[{'path':p.relative_to(ROOT).as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)}for p in sorted(IN.rglob('*'))if p.is_file()]
baseline_path=OUT/'RECEIVED_BASELINE.json'
if baseline_path.exists(): assert read(baseline_path)==baseline,'Received package changed; preserve a new version instead.'
else:save('RECEIVED_BASELINE.json',baseline)
declared=[]
for line in (IN/'raw/SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines():
 if not line.strip():continue
 m=re.match(r'^([a-fA-F0-9]{64})\s+\*?(.*)$',line);assert m
 p=(IN/'raw'/m[2]).resolve();assert p.is_relative_to((IN/'raw').resolve())
 declared.append({'path':m[2],'expected':m[1].lower(),'actual':sha(p) if p.is_file()else None,'passed':p.is_file()and sha(p)==m[1].lower()})
assert all(x['passed']for x in declared)
raw_files={p.relative_to(IN/'raw').as_posix()for p in (IN/'raw').rglob('*')if p.is_file()and p.name!='SHA256SUMS.txt'}
# The nested Gate package has its own checksum file, which is itself covered by the outer manifest.
covered={x['path']for x in declared}
unlisted=sorted(raw_files-covered)
assert not unlisted,unlisted
old_hashes={}
for p in PREV.rglob('*'):
 if p.is_file():old_hashes.setdefault(sha(p),[]).append(p.relative_to(ROOT).as_posix())
duplicates=[{'received':x['path'],'matches_previous':old_hashes[x['sha256']]}for x in baseline if x['sha256']in old_hashes]
tasks=rows(IN/'01_TASK_INVENTORY.csv');sources=rows(IN/'04_SOURCES_AND_OUTPUTS.csv')
assert len(tasks)==35 and len({x['task_id']for x in tasks})==35
assert len(sources)==43 and len({x['src_id']for x in sources})==43
snapshot=read(IN/'raw/scheduled_tasks/scheduled_tasks_snapshot_20261012.json')

# Check current workspace evidence, including uncommitted files; commit absence alone is insufficient.
ev=ROOT/'work/literature_evidence_seven_phenomena_20260822'
inv=ev/'01_inventory/SOURCE_INVENTORY.jsonl';claims=ev/'02_claims/CLAIM_EVIDENCE.jsonl'
inventory=[json.loads(line)for line in inv.read_text(encoding='utf-8-sig').splitlines()if line.strip()]
claim_rows=[json.loads(line)for line in claims.read_text(encoding='utf-8-sig').splitlines()if line.strip()]
yo=ROOT/'docs/decisions/NOTE_n_insertion_yo_exploratory_query_candidate_20260823.md'
audit_files=['audit_stage2_gate0_common_contracts.py','audit_stage2_gate1_ni_freeze_contracts.py','audit_stage2_gate1_n_insertion_contracts.py','audit_stage2_two_hour_scope_cards.py']
audit=[]
for n in audit_files:
 p=ROOT/'scripts/python'/n;text=p.read_text(encoding='utf-8-sig')
 audit.append({'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'old_row_contract_present':bool(re.search(r'len\(\w+\)\s*==\s*362',text)),'old_yo_sha_present':'34ba06931c1947cd925d1ce1ec06eacca93c5c8cb3629da437eb4ecbc5d2ce91'in text,'snapshot_parameter_evidence':bool(re.search(r'add_argument\([^\n]*snapshot',text))})
query=ROOT/'config/target_queries/n_insertion_production_v1_20260818.json'
current={'inventory_rows':len(inventory),'inventory_sha256':sha(inv),'claim_rows':len(claim_rows),'claims_sha256':sha(claims),'yo_note_sha256':sha(yo),'audit_static_checks':audit,'auditors_executed':False,'reason':'Static stale-contract evidence suffices for intake review. No old builder, bulk job or imported task executed.','ni_frozen_query_sha256':sha(query)}
workspace_gate=[]
for p in (IN/'raw/repo_D2_gate_outputs').iterdir():
 if not p.is_file():continue
 candidates=[ROOT/'outputs/D2_COWORK_CODE_BLOCKING_LIT_GATE_20260825'/p.name,ROOT/'outputs/SEVEN_PHENOMENA_PILOT_REVIEW_HANDOFF_20260825/01_code_blocking_gate'/p.name]
 existing=[q for q in candidates if q.is_file()]
 workspace_gate.append({'received':p.relative_to(ROOT).as_posix(),'matches':[q.relative_to(ROOT).as_posix()for q in existing if sha(q)==sha(p)],'existing_different':[q.relative_to(ROOT).as_posix()for q in existing if sha(q)!=sha(p)]})
current['gate_copy_comparisons']=workspace_gate
save('CURRENT_WORKSPACE_EVIDENCE.json',current)

reconcile={}
def assign(ids,status,note,evidence):
 for tid in ids:reconcile[tid]={'current_status':status,'current_interpretation':note,'evidence':evidence}
assign(['S-01'],'historical_reminder_only','스냅샷에는 비활성. 마지막 실행 성공 표시는 진행 알림의 실행 상태일 뿐 연구 수행 완료가 아님. 실제 실행 보고는 미수령. 새 예약 불필요.',['raw/scheduled_tasks/scheduled_tasks_snapshot_20261012.json','02_ORIGINAL_PROMPTS.md'])
assign(['S-02'],'historical_absent','옛 등록 기록만 있고 스냅샷 목록에는 없음. 대체 추정은 보존하되 삭제·취소를 확정하지 않음.',['01_TASK_INVENTORY.csv'])
assign(['S-03'],'separate_automation_not_migrated','스냅샷에는 활성. 저장 경로 불일치·실행 산출물 미확인. 문헌 수집과 메일 휴지통 이동을 포함하므로 현상 점검 이관과 별개로 보존.',['02_ORIGINAL_PROMPTS.md'])
assign(['S-04'],'out_of_research_scope','개인 시간 기록 알림. 연구 재개 목록에서 제외.',['01_TASK_INVENTORY.csv'])
assign(['T-01'],'assistant_preparation_exists','과거 Claude 문헌 대조 기록과 오늘의 근거 검토가 있음. 선생님의 정독·이해 확인을 대신하지 않음.',['raw/dropbox_pilot_state/PILOT_SESSION_NI_20260825_01.md'])
assign(['T-02'],'mechanical_preparation_exists_human_scope_pending','기존 12건의 최신 형태·정렬 대조를 완료했으나 공백·수정 발화 등 문제가 남음. 자산 무결성 통과를 언어학적 적격성 판정으로 올리지 않음.',['outputs/ni_research_preparation_20261012/HISTORICAL_NI_12_RECONCILIATION.json'])
assign(['T-03','T-04'],'researcher_review_not_started','사용자가 실제 작업을 거의 하지 못했다고 확인. 받은 기록·보관한 NI export 모두 미검토. 첫 청취·판정·요약은 착수 전으로 둠.',['user_clarification_20261012','outputs/ni_research_preparation_20261012/DOWNLOAD_RECEIPTS.json'])
assign(['T-05','T-06','T-07','T-08','T-09','T-10'],'preparation_only_no_human_findings','다른 6현상은 자료 준비·제안이 있고 연구자 점검 결과는 없음. 기존 사용자 결정 NI→LLN→나머지를 우선하며 옛 Claude 제안 순서를 새 승인으로 적용하지 않음.',['raw/dropbox_pilot_state/_LOG/2026-08-25_2240_NI.md','docs/decisions/DECISION_stage2_seven_phenomena_workflow_user_decisions_20260823.md'])
assign(['T-11'],'candidate_identity_review_pending','Dropbox 후보 8건은 판본·내용 대조 전 후보. 새 검색 60행도 독립 문헌·정본으로 자동 승격하지 않았음.',['raw/dropbox_pilot_state/DROPBOX_LITERATURE_GAP_CANDIDATES_20260825.jsonl','outputs/ni_research_preparation_20261012/SEARCH_COVERAGE.json'])
assign(['T-12'],'partly_superseded_by_current_literature_review','Go–Kwon(2021)은 SRC-272로 보유하고 방법·결론 관련 절을 검토함. Cho 자료는 보유하지만 심층 재검토 전. 나머지 원전·합성어 표본 공백은 미해결. 옛 미보유 표시 전체를 그대로 복제하지 않음.',['outputs/ni_research_preparation_20261012/LITERATURE_COVERAGE.json'])
assign(['T-13'],'technical_debt_confirmed_static','현재 감사기 4종에 구 362행 계약이 남고 실제 문헌은 372/173행. YO note도 구 핀과 다름. 현상 추출기를 다시 실행하기 전 고칠 기술 과제로 보존하며 이번에 구현한 것으로 세지 않음.',['CURRENT_WORKSPACE_EVIDENCE.json'])
assign(['T-14','T-15','T-16'],'new_acceptance_contract_not_verified','기존 공통 검토 화면·감사기와 오늘 NI 연결 도구는 존재. 특정 새 공통 골격/7현상 smoke 인수 기준의 완료 근거는 확인되지 않음. 커밋 없음만으로 모든 코드가 없다고 판정하지 않음.',['CURRENT_WORKSPACE_EVIDENCE.json','outputs/ni_research_preparation_20261012/SAMPLE_VALIDATION.json'])
assign(['T-17','T-18','T-19'],'reading_plan_deferred','옛 Day 1/2 정독 목록은 참고 지도. 선생님의 완료 정독으로 세지 않고 첫 질문에 필요한 절부터 좁혀 다시 제공.',['raw/artifacts/7현상_연구_진행판_추출_20261012.md','user_clarification_20261012'])
assign(['T-20'],'decisions_after_observation','U-1·2·3·4·6·7·8은 보존. 첫 청취 전 모두 한꺼번에 결정할 과제가 아님. U-5는 기술 실측 완료이며 사용자 연구 완료와 별개.',['raw/dropbox_pilot_state/OPEN_DECISIONS.jsonl'])
assign(['T-21','T-22'],'historical_assistant_preparation_only','과거 실측·문헌 Gate 산출물 존재. 오래된 분석 버전·소표본 결과를 현재 생산계약이나 연구 결과로 자동 승격하지 않음.',['raw/repo_D2_gate_outputs/09_P0_실측결과_축약형분절_및_동결계약대조_20260825.md'])
assign(['T-23'],'proposal_application_unverified','두 트랙 제안·원문 등록 기록은 있으나 모든 제안이 정본에 적용됐는지는 미확인. 제안과 완료를 분리하여 보존.',['raw/repo_D2_gate_outputs/03_D2_P0_CORRECTION_PROPOSALS.jsonl'])
assign(['T-24'],'old_tool_path_superseded','v2.1·v3.1 도구 이력은 보존. 실제 연구자 판정 완료 근거는 없음. 지금은 오늘 준비한 NI 화면에서 소량 시작 가능.',['outputs/ni_research_preparation_20261012/FIRST_REVIEW.html'])
assign(['T-25','T-26'],'evidence_check_backlog','원유권 수치·재인용·서지 등의 확인 과제. 이번 이관에서 새 문헌 검증을 했다고 세지 않음.',['01_TASK_INVENTORY.csv'])
assign(['T-27'],'old_pause_superseded_by_current_authorization','8월의 원문 입수 보류 이후 사용자가 10월 12일 원문 확보를 다시 요청. 현재는 5종 확보·2종 기보유·74행 미확인 큐 상태. 전부 미보유도, 전부 해결도 아님.',['outputs/claude_handoff_review_20261012/VALIDATION.json'])
assign(['T-28'],'search_access_not_systematic_review','도서관/RISS/DBpia 접근 확인과 국내 DB 체계적 조사 완료는 별개. 전체 조사 완료로 표시하지 않음.',['outputs/claude_handoff_review_20261012/REVIEW.html'])
assign(['T-29'],'old_stage_plan_not_current_execution_order','G5~G8 계획은 후속 파일럿·현행 배포/표본 연결과 함께 대조해야 함. 옛 GO 대기를 현재 재실행 지시로 적용하지 않음.',['docs/delivery/RECOVERY_AND_COMPLETION_20261007.md','outputs/ni_research_preparation_20261012/SAMPLE_VALIDATION.json'])
assign(['T-30'],'current_desktop_playback_checked_other_device_unknown','현재 Chrome에서 12건 음성·짧은 표적 재생을 확인. 다른 노트북의 Dropbox/Praat 상태는 확인하지 않았으며 지금 시작의 필수 조건으로 강요하지 않음.',['outputs/ni_research_preparation_20261012/BROWSER_VALIDATION.json'])
assign(['T-31'],'scoped_current_review_not_full_extraction','오늘 17파일의 정체·해시와 13개 자료의 본문/관련 절/시각/발제 이력을 정리. 기존 NI 전 문헌의 주장 추출 완료나 선생님 정독 완료는 아님.',['outputs/ni_research_preparation_20261012/LITERATURE_COVERAGE.json'])
assert set(reconcile)=={x['task_id']for x in tasks}
merged=[{**x,**reconcile[x['task_id']]}for x in tasks]
save('TASK_RECONCILIATION.json',merged)
with (OUT/'TASK_RECONCILIATION.csv').open('w',encoding='utf-8-sig',newline='')as f:
 keys=['task_id','작업명','대상현상','수행상태','current_status','current_interpretation'];writer=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore');writer.writeheader();writer.writerows(merged)
save('HASH_VERIFICATION.json',{'checks':declared,'unlisted_raw_files':unlisted,'prior_identical_files':duplicates,'server_original_byte_identity':'not_verified; supplied snapshot and extraction provenance retained'})

summary={'schema':'claude_unexecuted_check_review.v1','as_of':'2026-10-12','user_clarification':'실제 연구 작업은 거의 하지 못했다. 자료 준비와 연구자 수행을 분리한다.','research_state':'substantive_research_nearly_unstarted','package_files':len(baseline),'raw_hash_checks':len(declared),'raw_hash_checks_passed':sum(x['passed']for x in declared),'task_rows':len(tasks),'source_rows':len(sources),'duplicates_with_previous_intake':len(duplicates),'actual_researcher_labels_confirmed':0,'historical_pilot_record':'0/84 in received historical log; not a new population count','current_first_review':'12 prepared, 0 labeled. Do not add to historical 84 as independent reviewed observations.','old_task_statuses':dict(Counter(x['수행상태']for x in tasks)),'automations_created_or_changed':False,'original_incoming_files_changed':False,'git_published':False,'next_action':'Listen to one current NI example and record eligible/hold/exclude, leaving realization uncertain when necessary.','deferred':['old multi-day reading schedule','other six phenomena detailed decisions','common pipeline contract repair before re-extraction','recreating reminders','Scholar automation path and outputs audit']}
save('REVIEW_SUMMARY.json',summary)

css=(ROOT/'outputs/ni_research_preparation_20261012/REVIEW.html').read_text(encoding='utf-8').split('<style>',1)[1].split('</style>',1)[0]
body='<header><div class="eyebrow">2026.10.12 · Claude 추가 기록 이관</div><h1>자료는 준비돼 있지만, 실제 연구는 시작 단계입니다</h1><p class="sub">선생님의 “사실상 작업을 못했었다”는 설명을 현재 상태의 기준으로 삼았습니다.</p></header>'
body+='<section class="panel hero"><h2>이제 무엇부터 하면 되는가</h2><p>과거 작업 목록 35건을 모두 다시 수행할 필요는 없습니다. 연구 도구·문헌 메모는 재사용하되, 연구자 청취·판정·본 분석은 착수 전으로 둡니다.</p><div class="grid"><div class="stat"><b>준비 자료 있음</b>문헌·코드·음성 자산</div><div class="stat"><b>판정 확인 0건</b>준비 완료 ≠ 연구 완료</div><div class="stat"><b>첫 행동 1개</b>현재 NI 사례 하나 청취</div></div><p style="margin-top:20px">처음부터 12건·7현상을 끝내려 하지 말고, 한 사례에서 <b>연구 대상인가 / 판정 가능한가 / 무엇이 애매한가</b>만 확인하면 됩니다.</p><div class="actions">'+a('../ni_research_preparation_20261012/FIRST_REVIEW.html#P2H-NI-2024-02','첫 사례: 데스크톱+용 열기')+' · '+a('../ni_research_preparation_20261012/REVIEW.html','문헌·설계 후보 보기')+'</div></section>'
body+='<section class="panel"><h2>이번에 받아서 확인한 것</h2><ul><li>인계 파일 64개를 보존하고 raw 해시 58개 모두 일치를 확인했습니다.</li><li>작업 목록 35건·자료/산출물 목록 43건을 대조했습니다. 이전 인계와 바이트가 같은 26파일은 새 연구 성과로 중복 계산하지 않았습니다.</li><li>원 대화 1건, 프로젝트 문서 24건, 예약 프롬프트·상태 스냅샷, 파일럿 로그와 진행판 추출본이 들어 있습니다.</li><li>진행판은 원본 HTML이 아닌 추출본입니다. 예약 생성 대화·실행 보고 내용·내보내지 않은 브라우저 기록은 여전히 빠져 있습니다.</li></ul><p>'+a('../../'+str(IN.relative_to(ROOT)).replace('\\','/')+'/00_HANDOFF.md','받은 인계 요약 원문')+' · '+a('HASH_VERIFICATION.json','파일 동일성 확인')+'</p></section>'
body+='<section class="panel"><h2>예약 작업과 연구 수행은 구분합니다</h2><div class="scroll"><table><tr><th>기록</th><th>실제 의미</th></tr><tr><td>7현상 리마인더</td><td>진행 로그를 읽어 알리는 작업. 문헌을 대신 검토하거나 음성을 판정하지 않음. 받은 스냅샷에는 비활성.</td></tr><tr><td>마지막 실행 성공</td><td>예약 시스템의 실행 상태. 실제 보고 내용은 미수령이므로 연구 진척이나 저장 성공의 증거가 아님.</td></tr><tr><td>Scholar 정리</td><td>별도 문헌 수집 예약. 받은 스냅샷에는 활성이나 저장 경로와 실제 결과 미확인. 메일 휴지통 이동도 포함하므로 이번 이관에서 실행하지 않음.</td></tr><tr><td>7현상 진행판</td><td>단계 1·2 완료 표시는 Claude가 준비 완료로 넣은 값. 사용자 체크·메모는 비어 있음.</td></tr></table></div><p class="sub">위 상태는 받은 10월 12일 스냅샷 기준이며 Claude의 현재 설정을 직접 조회한 결과가 아닙니다. 예약을 새로 만들거나 변경하지 않았습니다.</p></section>'
body+='<section class="panel"><h2>옛 기록을 현재에 맞춰 읽으면</h2><ul><li><b>현상 순서:</b> 기존 사용자 결정은 NI→LLN→나머지입니다. Claude의 NI→PT→… 제안 때문에 다시 결정할 필요는 없습니다.</li><li><b>NI 첫 표본:</b> 옛 친 여사친·불 인터넷 사례는 표적/공백 문제가 있어 시작 사례로 강제하지 않습니다. 오늘 준비한 12건에서 한 건부터 시작할 수 있습니다.</li><li><b>문헌 미보유 표시:</b> Go–Kwon(2021)은 보유·관련 절 검토가 확인됐습니다. 옛 목록의 공백 표시를 그대로 복제하지 않습니다.</li><li><b>원문 입수 보류:</b> 8월 기록은 이후 사용자의 10월 원문 확보 요청으로 갱신됐습니다. 현재 확보분과 미확인 큐를 사용합니다.</li><li><b>코드 미완료:</b> 감사기의 구 문헌 계약은 현재 파일에서도 확인했습니다. 기술 과제로 보존하지만 새 추출기를 돌리기 전의 과제이지, 준비된 음성 한 건을 듣기 위한 선행 숙제는 아닙니다.</li><li><b>도구 선택:</b> 현재 Codex 작업 공간이 있으므로 옛 ‘어느 도구로 실행할지’ 질문을 다시 묻지 않습니다.</li></ul></section>'
body+='<section class="panel"><h2>지금은 뒤로 미룰 것</h2><p>전 현상 정독 일정, 7현상 공통 추출기 재정합, 남은 모든 원전 수배, U-1~U-8 일괄 결정, 예약 복구는 첫 청취를 시작하는 조건으로 두지 않습니다. 근거와 요청은 보존했고, 해당 단계에 도달하면 필요한 것만 꺼내겠습니다.</p><p>연구 질문·주 자료·고유명사 범위의 세 선택도 기존 '+a('../ni_research_preparation_20261012/REVIEW.html','설계 후보 화면')+'에 남겨 두었습니다. 준비된 후보를 선생님의 확정 결정으로 표시하지 않았습니다.</p></section>'
body+='<section class="panel"><h2>작업 35건의 대조 장부</h2><p>원 기록의 상태와 오늘의 해석을 함께 보존했습니다. ‘완료’였던 행도 연구자 수행이 아니라 Claude의 준비인 경우 이를 명시했습니다.</p><div class="scroll"><table><tr><th>작업</th><th>원 기록</th><th>현재 해석</th></tr>'
for x in merged:body+='<tr><td>'+e(x['task_id']+' · '+x['작업명'])+'</td><td>'+e(x['수행상태'])+'</td><td>'+e(x['current_interpretation'])+'</td></tr>'
body+='</table></div><p>'+a('TASK_RECONCILIATION.csv','대조표 CSV')+' · '+a('TASK_RECONCILIATION.json','근거 연결 JSON')+' · '+a('CURRENT_WORKSPACE_EVIDENCE.json','현재 작업 폴더 대조')+'</p></section>'
html='<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Claude 점검 기록 이관 — 실제 연구 시작점</title><style>'+css+'</style><main>'+body+'</main></html>'
(OUT/'REVIEW.html').write_text(html,encoding='utf-8')
links=[]
for target in re.findall(r'href="([^"]+)"',html):
 if re.match(r'^(https?:|#)',target):continue
 p=(OUT/unquote(target.split('#',1)[0])).resolve();links.append({'target':target,'exists':p.is_file()})
assert all(x['exists']for x in links),links
assert baseline==[{'path':p.relative_to(ROOT).as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)}for p in sorted(IN.rglob('*'))if p.is_file()]
save('VALIDATION.json',{'status':'passed','received_files':len(baseline),'raw_hashes_passed':len(declared),'task_ids_reconciled':35,'local_links_checked':len(links),'all_links_exist':True,'incoming_files_unchanged':True,'researcher_labels_created':0,'automatic_actions_from_imported_prompts':0,'schedule_changes':0,'limits':['No Claude server original comparison','No direct live automation inspection','No full new review of all cited literature','No formal acceptance test of the old common pipeline']})
index={'schema':'claude_check_intake_index.v1','status':'received_verified_reconciled','as_of':'2026-10-12','entry':(OUT/'REVIEW.html').relative_to(ROOT).as_posix(),'user_research_progress':'nearly_unstarted','outputs':[{'path':p.relative_to(ROOT).as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)}for p in sorted(OUT.iterdir())if p.is_file()]}
(ROOT/'docs/reviews/CLAUDE_UNEXECUTED_CHECKS_REVIEW_20261012.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'files':len(baseline),'hash_checks':len(declared),'tasks_reconciled':35,'links':len(links),'status':'passed'},ensure_ascii=False))
