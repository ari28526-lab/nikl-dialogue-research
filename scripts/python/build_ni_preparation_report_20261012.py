"""Render the dated NI preparation snapshot; never write source corpora or decisions."""
from pathlib import Path
from html import escape as esc
from urllib.parse import quote
import json, csv, hashlib, re, wave, sys

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/ni_research_preparation_20261012'
def read(name): return json.loads((OUT/name).read_text(encoding='utf-8-sig'))
def write(name,obj): (OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def e(x): return esc(str(x),quote=True)
def link(path,label): return '<a href="'+quote(path,safe='/:')+'">'+e(label)+'</a>'

s=read('RESEARCH_SYNTHESIS.json'); lit=read('LITERATURE_COVERAGE.json')
review={
 'SRC-254':('본문·참고문헌 검토',list(range(1,15)),[9,11]),
 'SRC-255':('방법·결과·논의 관련 절',[5,6,7,10,11,12,13,18,19,20,21],[]),
 'SRC-257':('방법·비단어 비교 관련 절',list(range(11,17))+[30,31,32],[]),
 'SRC-258':('방법·모형·빈도 하위집단 관련 절',[1,2,3,6,7,8,18,19,20,21,22,26],[]),
 'SRC-260':('지각 실험 관련 절',[6,7,8,10,11,12],[]),
 'SRC-262':('저자 원고 본문 검토; 최종 게재판 미확인',list(range(1,20)),[]),
 'SRC-264':('정체 확인만; 글꼴 인코딩 때문에 본문 심층 검토 미완료',[],[]),
 'SRC-266':('본문·부록 검토',list(range(1,24)),[12,13]),
 'SRC-272':('방법·결론 관련 절',[3,4,5,6,20],[]),
 'SRC-279':('과거 발제 이력 확인; 독립 실험 아님',[1],[]),
 'SRC-287':('초록·분석 결론 관련 절',[1,15,16],[]),
 'SRC-293':('초록·결론 관련 절',[1,20,21],[]),
 'SRC-294':('분석 종결·결론 관련 절',[19,20,21],[]),
 'SRC-297':('텍스트 추출 불완전; 초록·결론 시각 확인',[],[1,17,19]),
 'SRC-298':('정체 확인; 이번 심층 검토 전',[],[]),
 'SRC-299':('초록 수준 확인; 이번 심층 검토 전',[1],[]),
 'SRC-361':('K-ToBI 주석 배경 자료; 추출 불가, 이번 심층 검토 전',[],[])
}
for x in lit:
 scope,pages,visual=review[x['source_id']]
 x.update(review_scope=scope,reviewed_pdf_pages=pages,visual_pdf_pages=visual,
          scope_note='페이지 번호는 인쇄면이 아닌 PDF 순서. 추출 전체 길이는 읽은 범위가 아님.')
 assert digest(ROOT/x['relative_path'])==x['sha256'],x['source_id']
s['history'][0]['sources']=[next(x['relative_path']for x in lit if x['source_id']=='SRC-279')]
s['gaps'][0]=s['gaps'][0].replace('Zuraw 슬라이드는 추출 불가','K-ToBI 주석 배경 자료는 추출 불가')
write('LITERATURE_COVERAGE.json',lit);write('RESEARCH_SYNTHESIS.json',s)
samples=read('FIRST_REVIEW_12.json'); freq=read('FREQUENCY_LOOKUP.json'); hist=read('HISTORICAL_NI_12_RECONCILIATION.json')
clip_bindings=[]
for x in samples:
 source=OUT/x['audio']; target=source.with_name('target_context.wav')
 with wave.open(str(source),'rb')as wav:
  rate=wav.getframerate(); start=max(0,int((x['target_start']-.2)*rate)); end=min(wav.getnframes(),int((x['target_end']+.2)*rate)+1)
  wav.setpos(start); pcm=wav.readframes(end-start); params=wav.getparams()
 with wave.open(str(target),'wb')as wav:
  wav.setparams(params); wav.writeframes(pcm)
 x['target_context_audio']=target.relative_to(OUT).as_posix()
 clip_bindings.append({'sample_id':x['sample_id'],'input':x['audio'],'input_sha256':digest(source),'output':x['target_context_audio'],'output_sha256':digest(target),'start_frame':start,'end_frame_exclusive':end,'sample_rate':rate,'pcm_sha256':hashlib.sha256(pcm).hexdigest(),'source_corpus_modified':False})
write('TARGET_CLIP_BINDINGS.json',clip_bindings);write('FIRST_REVIEW_12.json',samples)

# Reconcile title searches across the whole local literature tree, not only the NI folder.
terms=['ㄴ삽입','ㄴ 삽입','ㄴ첨가','ㄴ 첨가','n-insertion','n insertion','n-epenthesis','kapatsinski','morphologisation','사이시옷','sai-siot','ahn','jun','familiarity','frequency']
local=[]
for p in sorted((ROOT/'00_참고문헌').rglob('*')):
 if p.is_file() and p.suffix.lower()=='.pdf':
  hits=[t for t in terms if t.lower() in str(p.relative_to(ROOT)).lower()]
  if hits: local.append({'path':p.relative_to(ROOT).as_posix(),'bytes':p.stat().st_size,'matched_terms':hits,'relevance':'discovery_candidate_not_automatically_reviewed'})
drop=read('DROPBOX_DISCOVERY.json')['results']+read('DROPBOX_FREQUENCY_DISCOVERY.json')['results']
for x in drop:
 x['local_same_size_candidates']=[v['path']for v in local if v['bytes']==x['size']]
 x['identity_status']='size_candidate_requires_hash_and_content' if x['local_same_size_candidates'] else 'identity_and_relevance_pending'
write('SEARCH_COVERAGE.json',{'as_of':'2026-10-12','local_scope':'whole 00_참고문헌 tree including seminar folders','terms':terms,'local_results':local,'dropbox_returned_rows':len(drop),'dropbox_unique_ids':len({x['id']for x in drop}),'dropbox_results':drop,'limits':'Title/filename discovery is not exhaustive content search; size matches do not prove identity. No copies or canonical promotion.'})

CSS='''
:root{--ink:#243345;--muted:#627186;--blue:#245b81;--paper:#f4f7fa;--line:#dce4eb;--green:#23745f;--amber:#8a5b17}*{box-sizing:border-box}body{font-family:"Malgun Gothic","Apple SD Gothic Neo",sans-serif;color:var(--ink);background:var(--paper);margin:0;line-height:1.75}main{max-width:1060px;margin:auto;padding:38px 24px 90px}h1{font-size:32px;line-height:1.4;margin:8px 0 14px}h2{font-size:23px;margin:0 0 14px}h3{font-size:18px;margin:0 0 8px}p{margin:8px 0 14px}a{color:var(--blue);text-underline-offset:3px}header{margin-bottom:24px}.eyebrow{color:var(--blue);font-size:14px;letter-spacing:.06em}.sub,small{color:var(--muted)}.panel,article{background:white;border:1px solid var(--line);border-radius:15px;padding:24px;margin:18px 0}.hero{border-top:5px solid var(--blue)}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.stat{background:white;border:1px solid var(--line);border-radius:12px;padding:18px}.stat b{display:block;font-size:28px;color:var(--blue)}.tag{display:inline-block;padding:1px 9px;border-radius:15px;background:#eaf2f7;color:var(--blue);font-size:13px}.note{padding:14px 18px;background:#f6f2e9;border-left:4px solid #c19853;margin:15px 0}.good{background:#edf7f2;border-left-color:#54a489}button,.button{background:var(--blue);border:0;color:white;border-radius:8px;padding:10px 16px;font:inherit;font-size:14px;cursor:pointer;display:inline-block;text-decoration:none}button.secondary{background:#eaf1f6;color:var(--blue)}button:hover,.button:hover{filter:brightness(.94)}label{display:block;margin:8px 0}input[type=radio]{margin-right:9px}select,input[type=text],textarea{font:inherit;font-size:14px;max-width:100%;padding:9px;border:1px solid #b8c8d7;border-radius:7px;background:white}textarea{width:100%;min-height:80px}details{margin:12px 0;padding:10px 0;border-top:1px solid var(--line)}summary{cursor:pointer;font-weight:600}table{width:100%;border-collapse:collapse;font-size:14px}td,th{text-align:left;vertical-align:top;padding:12px 10px;border-bottom:1px solid var(--line)}th{color:var(--muted);font-weight:600}.scroll{overflow-x:auto}.context{font-size:17px;padding:14px;background:#f4f7fa;border-radius:8px}.actions{display:flex;gap:10px;flex-wrap:wrap;align-items:center}audio{width:100%;margin:12px 0}.fields{display:grid;grid-template-columns:1fr 1fr;gap:14px}.fields label{font-size:14px}.fields select{width:100%}.step{display:grid;grid-template-columns:38px 1fr;gap:10px;margin:20px 0}.num{background:#e8f0f5;border-radius:50%;width:32px;height:32px;text-align:center;color:var(--blue);font-weight:bold}.sticky{position:sticky;top:0;background:#f4f7faf5;z-index:2;padding:12px 0;border-bottom:1px solid var(--line)}.status{color:var(--green);font-size:14px;min-height:24px}.mono{font-family:monospace;word-break:break-all;font-size:12px}ul,ol{padding-left:24px}@media(max-width:700px){main{padding:24px 15px 60px}h1{font-size:26px}.grid,.fields{grid-template-columns:1fr}.panel,article{padding:18px}td,th{padding:9px 7px}table{min-width:570px}}@media print{button,audio,.sticky{display:none}details{display:block}body{background:white}article,.panel{break-inside:avoid}}
'''
def document(title,body,js=''):
 return '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+e(title)+'</title><style>'+CSS+'</style><main>'+body+'</main><script>'+js+'</script></html>'

body='''<header><div class="eyebrow">2026.10.12 · 연구 재개 준비</div><h1>ㄴ삽입 연구, 여기서 이어가면 됩니다</h1><p class="sub">연구 이력 → 문헌 근거 → 설계 선택 → 첫 음성 검토를 한곳에 묶었습니다.</p></header>
<section class="panel hero"><h2>실제 연구는 시작 단계로 둡니다</h2><p>선생님이 실제 작업을 거의 하지 못했다고 알려주셨습니다. 아래의 완료는 자료·도구 준비를 뜻하며, 선생님의 문헌 정독·음성 판정·본 분석 완료를 뜻하지 않습니다.</p><p>옛 작업 목록을 모두 숙제로 되살리지 않고, <b>준비된 음성 한 건에서 연구 대상인지·판정 가능한지만 확인</b>하는 데서 시작하면 됩니다.</p><p><a href="FIRST_REVIEW.html#P2H-NI-2024-02">첫 사례 열기</a> · <a href="../claude_unexecuted_checks_review_20261012/REVIEW.html">추가 Claude 기록과 실제 연구 시작점</a></p></section>
<div class="grid"><div class="stat"><b>이력 통합</b>Claude 인계와 저장소 결정 대조</div><div class="stat"><b>13개 자료</b>본문·관련 절·발제 이력 검토<br><small>전문 재독 13편이라는 뜻은 아닙니다.</small></div><div class="stat"><b>12건 준비</b>모두 6 · 서울 6 / 발음 판정 전</div></div>
<section class="panel hero"><h2>지금 결정할 것은 세 가지입니다</h2><p>추천은 표시만 해 두었습니다. 아직 어느 선택도 확정하지 않았습니다. 이 화면에서 선택한 내용은 내려받거나 대화로 알려주면 연구 결정에 반영할 수 있습니다.</p><form id="decisions">'''
for d in s['decisions']:
 body+='<fieldset style="border:0;padding:0;margin:22px 0"><legend><b>'+e(d['id']+' · '+d['question'])+'</b></legend>'
 for i,opt in enumerate(d['options']): body+='<label><input type="radio" name="'+d['id']+'" value="'+e(opt)+'">'+e(opt)+'</label>'
 body+='<p class="sub">'+e(d['recommendation'])+'</p></fieldset>'
body+='''<div class="actions"><button type="button" id="export-decisions">선택 내용 내려받기</button><a class="button" href="FIRST_REVIEW.html">첫 12건 음성 검토 열기</a></div><p id="decision-status" class="status" role="status"></p></form></section>
<section class="panel"><h2>확인된 현재 상태</h2><ul><li>외장하드의 현행 배포본과 빈도표를 읽어 연결했습니다. 원자료를 수정하거나 대량 처리를 다시 돌리지 않았습니다.</li><li>기존 ㄴ삽입 표본 12건 모두 최신 형태소 쌍과 연결됐습니다. 현행 5층 TextGrid의 정렬 내용도 과거 참조본과 일치했습니다.</li><li>첫 청취용 모두 6건·서울 6건의 음성, 전사, 형태 분석, TextGrid를 준비했습니다. 적격성·실현 여부는 연구자가 확인할 차례입니다.</li><li>표면형 빈도 조회 15건은 모두 연결됐습니다. 최종 빈도 지표나 빈도 효과를 확정한 결과는 아닙니다.</li></ul><div class="note">이미 자발화 ㄴ삽입 연구가 있습니다. 새 연구의 기여는 ‘첫 자발화 연구’보다 <b>삽입 기회 전체를 분모로 삼고, 형태·음운 조건과 빈도 단위를 분리해 비교</b>하는 데서 찾는 편이 좋습니다. 아래 문헌 근거를 함께 보세요.</div></section>
<section class="panel"><h2>재개 순서</h2>'''
for x in s['steps']:
 body+='<div class="step"><span class="num">'+str(x['order'])+'</span><div><b>'+e(x['title'])+'</b> <span class="tag">'+e(x['status'])+'</span><div>'+e(x['result'])+'</div><small>'+e(x['owner'])+'</small></div></div>'
body+='</section><section class="panel"><h2>연구 질문과 설계 후보</h2>'
for q in s['questions']:
 body+='<details'+(' open' if q['id']=='A' else '')+'><summary>'+e(q['id']+' · '+q['title'])+'</summary><p><b>'+e(q['question'])+'</b></p>'
 for key,label in [('target','대상'),('outcome','측정'),('minimum_design','최소 설계'),('risk','해석의 한계')]:
  if key in q: body+='<p><b>'+label+'</b> · '+e(q[key])+'</p>'
 if 'predictions' in q: body+='<ul>'+''.join('<li>'+e(v)+'</li>'for v in q['predictions'])+'</ul>'
 body+='</details>'
body+='</section><section class="panel"><h2>문헌에서 얻은 핵심 판단</h2><p>‘빈도가 높으면 무조건 삽입/탈락’으로 정리할 근거는 부족합니다. 단어·형태 결합·화자 친숙도는 서로 다른 경험이며, 전체 결과와 하위집단 결과도 구별해야 합니다.</p>'
sources={x['source_id']:x for x in lit}
for claim in s['literature_findings']:
 x=sources[claim['source_id']]
 body+='<details><summary>'+e(claim['id']+' · '+claim['claim'])+'</summary><p><b>설계에 반영</b> · '+e(claim['implication'])+'</p><p><b>읽기의 한계</b> · '+e(claim['limit'])+'</p><p>'+link('../../'+x['relative_path'],x['inventory_title'])+' · PDF p. '+e(', '.join(map(str,claim['pages'])))+' · '+e(claim['scope'])+'</p>'
 if claim.get('url'): body+='<p>'+link(claim['url'],'공식 서지 / 저자 원문')+'</p>'
 body+='</details>'
body+='<details><summary>이번에 읽은 범위와 남은 문헌 — 17파일 장부</summary><div class="scroll"><table><thead><tr><th>문헌</th><th>실제 확인 범위</th><th>PDF 페이지</th></tr></thead><tbody>'
for x in lit:
 body+='<tr><td>'+link('../../'+x['relative_path'],x['inventory_title'])+'<br><small>'+e(x['source_id'])+'</small></td><td>'+e(x['review_scope'])+'</td><td>'+e(', '.join(map(str,x['reviewed_pdf_pages']))or'—')+('<br>시각 '+e(', '.join(map(str,x['visual_pdf_pages'])))if x['visual_pdf_pages']else'')+'</td></tr>'
body+='</tbody></table></div><p class="sub">3개 본문 중심 검토, 8개 관련 절, 1개 시각 확인, 1개 발제 이력 확인. 나머지 4개는 심층 검토 전입니다. 서로 다른 연구 13편을 모두 전문 재독한 목록으로 인용하지 마세요.</p></details></section>'
body+='<section class="panel"><h2>빈도를 무엇으로 잴 것인가</h2><div class="scroll"><table><thead><tr><th>단위</th><th>경험·지표</th><th>준비 상태</th></tr></thead><tbody>'
for x in s['measurement_candidates']: body+='<tr><td>'+e(x['unit'])+'</td><td>'+e(x['experience'])+'<br>'+e(x['metric'])+'</td><td>'+e(x['status'])+'</td></tr>'
body+='</tbody></table></div><details><summary>분석 원칙 후보 — 승인 전</summary>'
for key,val in s['analysis_contract_candidate'].items():
 if isinstance(val,str): body+='<p>'+e(val)+'</p>'
body+='</details></section><section class="panel"><h2>연구 이력이 어떻게 이어지는가</h2>'
for x in s['history']:
 body+='<details><summary>'+e(x['date'])+' · '+e(x['event'])+'</summary><p>'+e(x['status'])+'</p><ul>'+''.join('<li>'+link('../../'+p,Path(p).name)+'</li>'for p in x['sources'])+'</ul></details>'
body+='</section><section class="panel"><h2>남은 빈칸</h2><ul>'+''.join('<li>'+e(v)+'</li>'for v in s['gaps'])+'</ul><p>Dropbox 검색은 3개 질의에서 60행을 반환했습니다. 경로가 여러 개인 같은 연구와 판본 후보는 구분했고, 크기만 같은 파일은 중복 확정하지 않았습니다. 로컬 전체 참고문헌 이름 검색 '+str(len(local))+'건과 함께 '+link('SEARCH_COVERAGE.json','검색 장부')+'에 남겼습니다.</p></section>'
body+='<footer class="sub"><p>'+e(s['authority'])+'</p><p>'+link('RESEARCH_SYNTHESIS.json','연구 내용 장부')+' · '+link('SAMPLE_VALIDATION.json','표본 연결 확인')+' · '+link('../../outputs/claude_handoff_review_20261012/REVIEW.html','이전 Claude 인계·원문 확보 보고서')+'</p></footer>'
JS='''function download(name,text,type){const u=URL.createObjectURL(new Blob([text],{type}));const a=document.createElement('a');a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)}
document.getElementById('export-decisions').onclick=()=>{const choices={};for(const k of ['D1','D2','D3'])choices[k]=document.querySelector('input[name="'+k+'"]:checked')?.value||null;if(Object.values(choices).some(v=>v===null)){document.getElementById('decision-status').textContent='세 가지 선택을 모두 표시한 뒤 내려받아 주세요.';return;}download('NI_DECISION_SELECTION.json',JSON.stringify({schema:'ni_user_selection.v1',saved_at:new Date().toISOString(),status:'exported_selection_pending_project_record',choices},null,2),'application/json');document.getElementById('decision-status').textContent='선택 파일을 내려받았습니다. 이 파일이나 선택 내용을 대화에 전달하면 프로젝트 결정에 반영합니다.';};'''
(OUT/'REVIEW.html').write_text(document('ㄴ삽입 연구 재개 준비',body,JS),encoding='utf-8')

body='''<header><div class="eyebrow">첫 검토 · 12건 · 모두 6 / 서울 6</div><h1>먼저 경계를 보고, 다음에 음성을 듣습니다</h1><p>이번 표본은 판정 절차를 점검하려고 골랐습니다. 어절 내부 9건·어절 간 3건이며, 실현율이나 빈도 효과를 추정할 표본은 아닙니다.</p><p><a href="REVIEW.html">← 연구 재개 화면</a> · <a href="FIRST_REVIEW_RECORDS.csv" download>빈 기록표 내려받기</a></p></header><section class="panel"><h2>검토 방법</h2><ol>'''
for x in s['review_protocol']: body+='<li>'+e(re.sub(r'^\d+\. ','',x))+'</li>'
body+='''</ol><div class="note">음성 구간은 청취를 돕는 위치입니다. 자동 음소 정렬이 실제 비음 경계를 확인해 주지는 않습니다. 강남역의 내부 경계, 친일의 품사 태그 등은 먼저 적격성을 검토하세요.</div><p>입력은 이 화면에 머무는 동안 유지됩니다. <b>닫기 전에 JSON 또는 CSV로 내려받으세요.</b> 브라우저 저장소나 계정 메모리에만 맡기지 않습니다.</p><label>검토자 이름 또는 구분 기호 <input id="reviewer" type="text" placeholder="선택 입력"></label><div class="actions"><button id="export-json">검토 기록 JSON</button><button id="export-csv" class="secondary">검토 기록 CSV</button><label class="button" for="import-json" style="cursor:pointer">이전 기록 불러오기</label><input id="import-json" type="file" accept=".json,application/json" hidden></div><p id="record-status" class="status" role="status">아직 검토한 항목이 없습니다.</p></section><div class="sticky"><b id="progress">0 / 12건 기록</b> · 판정 보류도 유효한 기록입니다.</div>'''
for i,x in enumerate(samples):
 sid=x['sample_id'];group='모두의 말뭉치 '+x['year']if x['corpus']=='modu'else'서울말뭉치'
 morphology=x.get('latest_morphology')
 morphtext=' + '.join(z['morph']+'/'+z['pos']for z in morphology)if morphology else ' / '.join(z['left']+'/'+z['left_pos']+' + '+z['right']+'/'+z['right_pos']for z in x['latest_morph_pairs'])
 body+='<article id="'+sid+'" data-sample="'+sid+'"><span class="tag">'+e(group)+' · '+('어절 내부'if x['population']=='intra_eojeol'else'어절 간')+'</span><h2>'+str(i+1)+'. '+e(x['target'])+'</h2><small>'+e(sid)+' · 화자 '+e(x['speaker_id'])+'</small><p class="context">'+e(x['context'])+'</p><p><b>최신 형태 분석</b> · '+e(morphtext)+'</p>'
 if '강남' in x['target']: body+='<div class="note">강남역은 최신 분석에서 단일 NNP입니다. 강남+역 내부 경계는 수동 검토가 필요합니다.</div>'
 body+='<audio id="audio-'+sid+'" controls preload="metadata" src="'+x['audio']+'"></audio><div class="actions"><button class="play-target" data-start="'+str(max(0,x['target_start']-.2))+'" data-end="'+str(min(x['duration'],x['target_end']+.2))+'">표적 주변 듣기</button><button class="play-full secondary">전체 문맥 듣기</button><label>속도 <select class="speed"><option value="1">1.0×</option><option value="0.85">0.85×</option></select></label></div><p class="sub">표적 위치 '+format(x['target_start'],'.2f')+'–'+format(x['target_end'],'.2f')+'초 / 음성 '+format(x['duration'],'.2f')+'초 · '+link(x['textgrid'],'참조 TextGrid')+'</p><div class="fields">'
 fields=[('eligibility','① 연구 대상인가',['미검토','적격','보류','제외']),('realization','② 실제 실현',['미검토','비음 실현 후보','측음 실현 후보','비삽입·연음','비삽입·경계 유지','불확실','관찰 불가']),('confidence','판정 확신',['미검토','높음','중간','낮음']),('reason','보류·제외 이유',['없음','형태 경계','분석 태그','공백·수정 발화','소음·겹침','비음 구간 모호','대상 조건 아님','기타'])]
 for name,label,options in fields: body+='<label>'+label+'<select data-field="'+name+'">'+''.join('<option>'+v+'</option>'for v in options)+'</select></label>'
 body+='</div><label>판정 근거 / 다시 확인할 위치<textarea data-field="notes" placeholder="예: 경계 앞 휴지, 수정 발화, 청취 불확실 등"></textarea></label><details class="reference"><summary>청취 후 참고: 기존 발음 주석·빈도</summary><p>기존 발음은 정답이 아닙니다. 빈도는 해당 자료 전체의 표면형 빈도로, ㄴ삽입 후보의 실현 횟수가 아닙니다.</p>'
 if x.get('historical_reference_pronunciation'): body+='<p>기존 발음 주석: '+e(x['historical_reference_pronunciation'])+'</p>'
 else: body+='<p>모두의 말뭉치 자동 정렬은 연구자 실현 판정을 대신하지 않습니다.</p>'
 for f in freq['rows']:
  if f['sample_id']==sid: body+='<p>'+e(f['surface'])+' · '+e(f['period'])+' · '+str(f['n'])+'회 / '+str(f['n_files'])+'파일</p>'
 body+='<small>빈도표: 2026-09-12 / 서울 수정본 09-13. 최신 3.2 형태 분석과 버전이 다릅니다. 파일 수는 화자 수가 아닙니다.</small></details></article>'
body+='<footer class="panel"><h2>다 들은 뒤</h2><p>기록 파일을 내려받아 대화에 전달해 주세요. 적격/보류의 분포와 부족한 조건을 정리한 뒤, 빈도 단위와 본 표본을 확정하면 됩니다.</p><div class="actions"><button id="export-json-bottom">검토 기록 JSON 내려받기</button><a href="REVIEW.html">연구 재개 화면으로</a></div></footer>'
meta=[{k:x[k]for k in ['sample_id','corpus','utt_id','speaker_id','population','target','target_start','target_end','audio','textgrid']}for x in samples]
JS='const metadata='+json.dumps(meta,ensure_ascii=False).replace('</','<\\/')+';\n'+'''
const fields=['eligibility','realization','confidence','reason','notes'];
function snapshot(){return {schema:'ni_first_review.v1',prepared_snapshot:'20261012',saved_at:new Date().toISOString(),reviewer:document.getElementById('reviewer').value,records:metadata.map(m=>{const card=document.getElementById(m.sample_id);return {...m,...Object.fromEntries(fields.map(f=>[f,card.querySelector('[data-field="'+f+'"]').value]))};})};}
function progress(){const r=snapshot().records;const n=r.filter(x=>x.eligibility!=='미검토'||x.realization!=='미검토').length;document.getElementById('progress').textContent=n+' / 12건 기록';document.getElementById('record-status').textContent=n+'건에 판정을 입력했습니다. 화면을 닫기 전에 기록을 내려받으세요.';}
function download(name,text,type){const u=URL.createObjectURL(new Blob([text],{type}));const a=document.createElement('a');a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);document.getElementById('record-status').textContent='기록 파일을 내려받았습니다. 보관한 파일이 다음 검토의 기준입니다.';}
function exportJSON(){download('NI_FIRST_REVIEW_RECORDS.json',JSON.stringify(snapshot(),null,2),'application/json');}
document.getElementById('export-json').onclick=exportJSON;document.getElementById('export-json-bottom').onclick=exportJSON;
document.getElementById('export-csv').onclick=()=>{const s=snapshot(),keys=['reviewer',...Object.keys(s.records[0])];const cell=v=>'"'+String(v??'').replaceAll('"','""')+'"';download('NI_FIRST_REVIEW_RECORDS.csv','\\uFEFF'+[keys.map(cell).join(','),...s.records.map(r=>keys.map(k=>cell(k==='reviewer'?s.reviewer:r[k])).join(','))].join('\\r\\n'),'text/csv;charset=utf-8');};
document.getElementById('import-json').onchange=async event=>{try{const file=event.target.files[0];if(!file)return;const saved=JSON.parse(await file.text());if(saved.schema!=='ni_first_review.v1'||saved.prepared_snapshot!=='20261012'||!Array.isArray(saved.records)||saved.records.length!==12)throw Error('이 12건 검토 화면에서 저장한 JSON이 필요합니다.');const byId=new Map(saved.records.map(r=>[r.sample_id,r]));if(byId.size!==12||metadata.some(m=>!byId.has(m.sample_id)))throw Error('표본 ID가 현재 12건과 다릅니다.');for(const m of metadata){const r=byId.get(m.sample_id),card=document.getElementById(m.sample_id);for(const f of fields){const input=card.querySelector('[data-field="'+f+'"]');if(typeof r[f]!=='string'||(input.tagName==='SELECT'&&![...input.options].some(o=>o.value===r[f])))throw Error('판정 값이 현재 형식과 다릅니다.');}}for(const m of metadata){const r=byId.get(m.sample_id),card=document.getElementById(m.sample_id);for(const f of fields)card.querySelector('[data-field="'+f+'"]').value=r[f];}document.getElementById('reviewer').value=saved.reviewer||'';progress();document.getElementById('record-status').textContent='저장한 기록을 불러왔습니다. 수정 후 다시 내려받으세요.';}catch(err){document.getElementById('record-status').textContent='불러오기 실패: '+err.message;}};
document.querySelectorAll('[data-field]').forEach(x=>x.addEventListener('input',progress));
let activeAudio=null;
document.querySelectorAll('article').forEach(card=>{const audio=card.querySelector('audio');let stopAt=null;audio.addEventListener('play',()=>{if(activeAudio&&activeAudio!==audio)activeAudio.pause();activeAudio=audio;});audio.addEventListener('timeupdate',()=>{if(stopAt!==null&&audio.currentTime>=stopAt){audio.pause();stopAt=null;}});card.querySelector('.play-target').onclick=event=>{audio.pause();audio.currentTime=Number(event.currentTarget.dataset.start);stopAt=Number(event.currentTarget.dataset.end);audio.play().catch(()=>{document.getElementById('record-status').textContent='음성을 재생할 수 없습니다. 파일 연결 또는 브라우저 재생 권한을 확인해 주세요.';});};card.querySelector('.play-full').onclick=()=>{stopAt=null;audio.currentTime=0;audio.play().catch(()=>{document.getElementById('record-status').textContent='음성을 재생할 수 없습니다.';});};card.querySelector('.speed').onchange=event=>audio.playbackRate=Number(event.target.value);});
window.addEventListener('beforeunload',event=>{if(snapshot().records.some(r=>r.eligibility!=='미검토'||r.realization!=='미검토'||r.notes)){event.preventDefault();event.returnValue='';}});
'''
for x in samples:
 body=body.replace('<audio id="audio-'+x['sample_id']+'"', '<audio class="target-audio" hidden preload="metadata" src="'+x['target_context_audio']+'"></audio><audio id="audio-'+x['sample_id']+'"')
body=body.replace('<p id="record-status"', '<details id="export-preview"><summary>저장할 기록 미리보기 / 복사</summary><p>내려받기가 차단되면 아래 내용을 복사하여 파일로 저장할 수 있습니다.</p><textarea id="record-preview" readonly style="min-height:200px"></textarea></details><p id="record-status"')
JS=JS.replace("function download(name,text,type){const u=", "function download(name,text,type){document.getElementById('record-preview').value=text;document.getElementById('export-preview').open=true;const u=")
JS=JS.replace('기록 파일을 내려받았습니다. 보관한 파일이 다음 검토의 기준입니다.', '기록 파일 내려받기를 요청했습니다. 아래 미리보기에서도 복사할 수 있습니다. 저장한 파일이 다음 검토의 기준입니다.')
start=JS.index("document.querySelectorAll('article').forEach")
end=JS.index("window.addEventListener('beforeunload'",start)
JS=JS[:start]+'''document.querySelectorAll('article').forEach(card=>{const audio=card.querySelector('audio[id]'),target=card.querySelector('audio.target-audio');for(const a of [audio,target])a.addEventListener('play',()=>{if(activeAudio&&activeAudio!==a)activeAudio.pause();activeAudio=a;});card.querySelector('.play-target').onclick=()=>{target.currentTime=0;target.play().catch(()=>{document.getElementById('record-status').textContent='음성 연결 또는 브라우저 재생 권한을 확인해 주세요.';});};card.querySelector('.play-full').onclick=()=>{audio.currentTime=0;audio.play().catch(()=>{document.getElementById('record-status').textContent='음성을 재생할 수 없습니다.';});};card.querySelector('.speed').onchange=event=>{audio.playbackRate=Number(event.target.value);target.playbackRate=Number(event.target.value);};});
'''+JS[end:]
(OUT/'FIRST_REVIEW.html').write_text(document('ㄴ삽입 첫 12건 청취',body,JS),encoding='utf-8')

# Independent artifact checks: local links, all real audio bounds, untouched sources.
checks=[]
for name in ['REVIEW.html','FIRST_REVIEW.html']:
 text=(OUT/name).read_text(encoding='utf-8')
 from urllib.parse import unquote
 for path in re.findall(r'(?:href|src)="([^"]+)"',text):
  if re.match(r'^(?:https?:|#|data:)',path): continue
  target=(OUT/unquote(path.split('#',1)[0])).resolve()
  checks.append({'document':name,'target':path,'exists':target.is_file()})
 assert all(x['exists']for x in checks),[x for x in checks if not x['exists']]
for x in samples:
 with wave.open(str(OUT/x['audio']),'rb')as w:
  duration=w.getnframes()/w.getframerate()
  assert abs(duration-x['duration'])<.00001
  assert 0<=x['target_start']<x['target_end']<=duration
 assert x['human_eligibility']=='unreviewed' and x['human_realization']=='unreviewed'
assert len(samples)==12 and len({x['sample_id']for x in samples})==12
assert len(freq['rows'])==15 and all(x['status']=='exact_key_hit'for x in freq['rows'])
assert all(x['current_alignment_preserved_vs_historical']for x in hist)
with (OUT/'FIRST_REVIEW_RECORDS.csv').open(encoding='utf-8-sig',newline='')as f: blank=list(csv.DictReader(f))
assert len(blank)==12
validation={'as_of':'2026-10-12','status':'passed','local_links_checked':len(checks),'all_local_links_exist':True,'source_pdf_hashes_verified':len(lit),'audio_bounds_verified':12,'historical_alignment_preserved':12,'human_labels_unreviewed':True,'frequency_exact_key_hits':15,'external_files_written':False,'canonical_decisions_changed':False,'browser_checks':'pending'}
if (OUT/'BROWSER_VALIDATION.json').exists(): validation['browser_checks']=read('BROWSER_VALIDATION.json')
write('REPORT_VALIDATION.json',validation)
bindings=[]
for x in s['history']:
 for source in x['sources']:
  p=ROOT/source
  bindings.append({'path':source,'bytes':p.stat().st_size,'sha256':digest(p)})
write('HISTORY_SOURCE_BINDINGS.json',bindings)
index={'schema':'ni_preparation_index.v1','as_of':'2026-10-12','status':'prepared_human_decisions_pending','entry':'outputs/ni_research_preparation_20261012/REVIEW.html','first_review':'outputs/ni_research_preparation_20261012/FIRST_REVIEW.html','decisions_pending':['central_question','primary_corpus','proper_name_scope'],'human_realization_labels':'none','source_corpus_writes':False,'outputs':[]}
for p in sorted(OUT.rglob('*')):
 if p.is_file(): index['outputs'].append({'path':p.relative_to(ROOT).as_posix(),'bytes':p.stat().st_size,'sha256':digest(p)})
(ROOT/'docs/reviews/NI_RESEARCH_PREPARATION_20261012.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'status':'passed','samples':12,'pdf_hashes':17,'local_discovery_candidates':len(local),'dropbox_rows':len(drop),'local_links':len(checks)},ensure_ascii=False))
