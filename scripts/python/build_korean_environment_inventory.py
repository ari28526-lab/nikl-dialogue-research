"""Build a REVIEW inventory, not a corpus extractor or phonological classifier.

Only reads a tag dictionary and approved morpheme-link metadata. Writes a new
output directory; does not change candidates, judgments, audio, or production rules.
"""
import argparse
import hashlib
import itertools
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Columns: id / family / retrieval signature / tag templates / scope / caveat.
# These are human-readable queries, deliberately NOT executable regexes.
ROWS = '''
T01|저해음 뒤 경음화|저해음 받침 또는 겹받침 구성원 + ㄱㄷㅂㅅㅈ|ALL|core|종성 중화·자음군 단순화 이전형과 이후형을 함께 보존
T02|용언 어간 뒤 경음화|ㄴㅁ 및 ㄵㄻ 등 어간말 + 평음|INFLECT|core|어미와 접미사를 구별; 어휘 예외·ㄹ 탈락 경로 확인
T03|ㄼㄾ 어간 뒤 경음화|ㄼㄾ + ㄱㄷㅅㅈ 등 평음|INFLECT|core|자음군 결과와 경음화 결과를 별도 관찰
T04|합성어 경음화|V 또는 모든 C + ㄱㄷㅂㅅㅈ|COMPOUND|core|음운 환경만으로 합성·사이시옷 기제 확정 불가
T05|파생어 경음화|V 또는 모든 C + ㄱㄷㅂㅅㅈ|PREFIX,SUFFIX|core|접사별로 분리; 합성어 규칙을 일괄 적용하지 않음
T06|한자어 ㄹ 뒤 경음화|ㄹ + ㄷㅅㅈ 및 비교용 다른 평음|COMPOUND,INTERNAL|core|한자어 여부·어휘화·음절 위치 별도; NNG만으로 한자어 판정 불가
T07|관형형 뒤 경음화|-(으)ㄹ + ㄱㄷㅂㅅㅈ|ADNOMINAL|core|ETM 표면 ㄴ과 ㄹ 구별; 의존명사·일반명사 분리
T08|어미 내부·어미 연쇄 경음화|ㄹ + 평음 및 관련 어미 전체|INTERNAL,ENDING|core|단일 어미와 복합 어미 분석을 병렬 보존
T09|어두·표현적 경음화|단어 첫 평음 ㄱㄷㅂㅅㅈ|ALL|extension|앞 자음 없는 후보도 필요; 어휘·강조·방언 연구 별도
N01|저해음+ㄴ 비음화|저해음/겹받침 + ㄴ|ALL|core|비음성 관찰과 완전 범주 동화를 구별
N02|저해음+ㅁ 비음화|저해음/겹받침 + ㅁ|ALL|core|N01과 결합하더라도 오른쪽 자음 보존
N03|저해음+ㄹ 복합 변화|저해음/겹받침 + ㄹ|ALL|core|[비음+ㄴ]만 정답으로 강제하지 말고 두 분절 각각 기록
N04|ㅁㅇ+ㄹ|ㅁㅇ + ㄹ|ALL|core|ㄹ 비음화와 왼쪽 자음 변화 분리
L01|ㄴ+ㄹ|ㄴ 및 ㄵㄶ 구성원 + ㄹ|ALL|core|LL NN NL LN 기타·불명; 내부/경계 분석 중립 유지
L02|ㄹ+ㄴ|ㄹ 및 ㄹ계 겹받침 + ㄴ|ALL|core|활용의 ㄹ 탈락과 유음화를 구별; 철자에 ㄹ 없어도 복원 후보
L03|유음의 위치별 실현|ㄹ: V_V, C_V, V_C, 말음, ㄹㄹ|ALL|extension|탄설·설측·약화·탈락을 단일 범주로 합치지 않음
I01|ㄴ첨가 기본 탐색|모든 C + 이 또는 j계 모음 시작|ALL|core|조사 J·어미 E·VCP도 보존; 표준 적용 범위와 검색 범위 분리
I02|사이시옷 관련 복합 경로|합성 경계 ㅅ 표기 유무 × 평음/ㄴㅁ/i,j|COMPOUND|core|경음화·ㄴ첨가·비음화 복수 라벨; 음성 ㅅ 존재를 표기에서 추론 금지
I03|활음 삽입|V + V, 특히 i계 + V|ALL|extension|기저 활음·모음 전이·삽입을 구별; 어휘별 확인
I04|활용의 선택적 ㄹ 삽입|르말음 어간 + 비아어 어미; V/C말음 어간 + (으)려 계열 및 비교용 (으)러|INFLECT|extension|자르면/잘르면·자려고/잘려고·먹으려/먹을려·먹으러/먹을러; ㄹ말음은 별도 대조·해석보류; M05와 분리
I05|파찰음 앞 ㄴ 삽입|V + ㅈ/ㅊ|ALL|dialect|고치/곤치·까치/깐치 등 방언·역사 확장; C+i/j의 I01과 별개
C01|종성 중화|모든 저해음 + C/V/단위끝|ALL|core|모음 앞 내용형태소 경계의 중화+연음도 포함; 단어끝과 운율끝 구별; C03과 복수 라벨
C02|자음군 단순화|ㄳㄵㄶㄺㄻㄼㄽㄾㄿㅀㅄ + C/V/끝|ALL|seminar|C1 C2 양쪽 보존·동시조음·불명 포함; ㄺㄼ에만 한정하지 않음
C03|연음·재음절화|단순/복합 받침 + 모음 시작|ALL|core|기능/내용 형태소·ㅇ 받침·ㅎ 별도; 초성 ㅇ은 /ŋ/이 아님
C04|ㅎ 관련 격음화|ㅎ/ㄶ/ㅀ + 평장애음; 장애음 + ㅎ|ALL|core|양방향·중간 삭제·격음성 연속값을 구분
C05|ㅎ 약화·탈락|V/공명음 + ㅎ + V; 받침ㅎ + V|ALL|core|ㅎ 불규칙 활용과 음성적 약화 별개 라벨
C06|구개음화 ㄷㅌ|ㄷㅌㄾ + i,j 시작 또는 ㄷ + ㅎ + i,j 경로|ALL|core|굳-+히- 등 격음화와 구개음화 연쇄도 보존; C04와 복수 라벨; 경계별 적격성 별도
C07|마찰음의 구개적 실현|ㅅㅆ + i,j|ALL|extension|범주적 교체와 조음 변이 구별
C08|방언·어휘적 구개음화|ㄱㅋㅎ 등 + i,j|ALL|dialect|현대 서울말 일반 규칙으로 취급하지 않음; 방언·어휘별 원문 확인
C09|조음 위치 동화|치경음 + 양순/연구개음; 양순음 + 연구개음|ALL|extension|역방향 대조도 ALL 후보층에 유지; 부분 동화·조음 중첩 포함
C10|폐쇄음 유성화·약화|V/공명음 + 평폐쇄음/파찰음 + V/공명음|ALL|extension|성대 진동·폐쇄/마찰·VOT 각각 관찰; 철자만으로 판정 불가
C11|자음 탈락·융합|V_C_V, C1_C2, C1_C2_C3|ALL|extension|음향 미검출과 실제 조음 탈락 구별; 과도하게 넓은 음성 검토 후보
C12|동일 자음 연쇄|C+C, 동일 장소/방법 자음 연쇄|ALL|extension|한 폐쇄의 지속으로 두 기저 자음 보존 여부 확정 불가
C13|비음 약화·탈비음성|ㅁㄴㅇ, 특히 단위초·모음 사이|ALL|extension|전문 음향 기준 필요; 기저 평음으로 재분석 금지
V01|활용 모음조화|어간 마지막 V + C* + 아/어 계열 어미|INFLECT|seminar|인접 쌍만으로 못 찾음; 어간 모음·개재 C·어미 기능 보존
V02|의성의태·어휘 모음 대응|어휘 전체 모음열·중첩형의 모음 대응|INTERNAL,COMPOUND|extension|활용 모음조화와 별개; 어휘쌍·의미 차이 확인
V03|동일 모음 축약|V1+V2; V1=V2|ALL|seminar|1모음/2모음/경계표지·길이 구별; 길이만으로 도출 확정 불가
V04|활음화·모음 융합|i/o/u/기타 V + V|ALL|seminar|j/w 형성·V1탈락·V2탈락·융합·유지를 별도 후보 경로로
V05|으 탈락|으말음 어간 + 아/어|INFLECT|core|받침 아닌 모음 말음 확인; 불규칙/규칙 구분 보존
V06|모음 일반 약화·탈락|V, VCV, VV 및 기능어 연쇄|ALL|extension|중앙화·무성화·미검출·삭제 별도; 철자 축약과 구분
V07|j/w 탈락·이중모음 단순화|jV/wV, 자음 뒤 및 무자음 초성|ALL|extension|ㅚㅟ의 단모음/이중모음 실현과 별도 표기
V08|ㅢ 변이|ㅢ: 어두/비어두/자음 뒤/의-JKG|ALL,PARTICLE|core|관형격 조사 여부와 위치 분리; 발음 규범 범주로 음향 강제 금지
V09|모음 대립 약화·합류|ㅐ/ㅔ, ㅚ/ㅙ/ㅞ 등 대비 모음|ALL|extension|단일 토큰의 변경이 아닌 화자별 분포와 대조 어휘 필요
V10|모음 상승·전후설·원순 변화|ㅗ/ㅜ, ㅓ/ㅡ 및 모음별 전체 환경|ALL|extension|음향 이동·어휘적 교체·방언 차이 분리; -고/-구 등 형태 기능 보존
V11|움라우트·비인접 모음 동화|V + C* + i/j|ALL|dialect|개재 자음·형태 경계·방언별 제약 미확정; 넓게 검색
V12|모음 비음화·무성화|N_V/V_N, 무성C_V_무성C 및 말음|ALL|extension|공조음·음질 변화; 범주적 비음화와 혼동 금지
V13|모음 장단·길이|모든 V × 어휘·음절위치·운율위치|ALL|extension|어휘적 장단과 경계 장음화·발화속도 구분
M01|ㄷ 불규칙 및 규칙 대조|ㄷ말음 용언 + V/C 시작 어미|INFLECT|core|걷-/받- 등 어휘별 패러다임 필요; ㄷ이면 모두 불규칙 아님
M02|ㅂ 불규칙 및 규칙 대조|ㅂ말음 용언 + V/C 시작 어미|INFLECT|core|어간·이형태 우/오·활음화 연쇄 추적
M03|ㅅ 불규칙 및 규칙 대조|ㅅ말음 용언 + V/C 시작 어미|INFLECT|core|탈락과 규칙 활용 모두 후보; 어휘 목록 별도
M04|ㅎ 불규칙 및 규칙 대조|ㅎ말음 용언 + 모음/으계/자음 어미|INFLECT|core|ㅎ 탈락과 모음 교체 별도; 음성적ㅎ탈락과 중복 가능
M05|르·러 활용|르말음 용언 + 아/어 계열 및 대조 어미|INFLECT|core|르/러/규칙 어휘 구분; 추가 ㄹ의 위치 추적
M06|ㄹ 탈락|ㄹ말음 어간 + ㄴㅂㅅ 등 시작 어미|INFLECT|core|태그만으로 탈락 확정 금지; 해당 어미 형태·표면 ㄹ 확인
M07|하·여/해 및 하 축약|하- + 어미; 하 포함 다형태소 연쇄|INFLECT,SUFFIX|core|격음화·ㅎ삭제·모음융합과 여러 해석 공존
M08|우 탈락 등 어휘 특수 활용|푸- 및 특수 어간의 활용 패러다임|INFLECT|extension|어휘 제한 규칙을 모든 우말음 어간에 일반화 금지
M09|으·자음 조건 이형태|체언/어간 말음 × 조사/어미 전체 형태|PARTICLE,INFLECT|core|으로/로, 이/가, 은/는 등은 형태 선택; 자동 음운삽입 처리 금지
M10|계사·기능어 축약|체언+이/VCP+어미; 대명사+조사; 어미+어미|COPULA,PARTICLE,ENDING|extension|이다/아니다·생략·통사적 부재·축약을 구분
M11|보조용언·다어절 축약|본용언+EC+VX 또는 반복 기능어|AUXILIARY,WORD|extension|2태그 창으로 누락됨; 활용 연쇄·전체 구 복원 병행
M12|두음·어휘적 교체|한자계 ㄴ/ㄹ + V: 어두/비어두/접두사 뒤|ALL|extension|표기형·어휘 선택과 실제 발음 변화 분리; 방언·이름·외래어 포함
M13|어미 ㄹ 탈락|V/C말음 어간 + (으)ㄹ게/(으)ㄹ까 및 관련 ㄹ계 어미|INFLECT,ENDING,INTERNAL|extension|할께/하께·할까/하까 등; C말음은 추가 대조 후보; 어간말 ㄹ 탈락 M06과 분리; 어미 내부 위치 필요
X01|차용어 적응·삽입모음|SL/SH/SN 및 외래어 음절·자음군 대응|ALL|extension|한국어 표기만으로 원어 자음군 복원 불가; 독음 연결 필요
X02|전도·중첩·어휘화된 축약|전체 형태소열·음절열 정렬|ALL|extension|인접 연쇄로 포착 불가; 역사적 결과를 생산적 규칙으로 단정 금지
X03|운율적 강화·약화·발성|모든 분절 × AP/IP 위치·초점·경계|ALL|extension|분절 변이에서 경계 역추론 금지; F0·길이·발성 연속값 별도
'''

TEMPLATES = {
    'ALL': ('*', '*', 'any', '검색 보존용; 모든 태그 포함, 적격성 판정 아님'),
    'INTERNAL': ('*', '*', 'same_morph', '두 위치가 동일 형태소 ID 안; 두 태그가 같다는 뜻 아님'),
    'COMPOUND': ('NNG NNP NNB NP NR XR VV VA MAG', 'NNG NNP NNB XR VV VA MAG', 'any', '합성 후보 단서일 뿐; 단일 NNG 내부와 어절 밖도 별도 검색'),
    'PREFIX': ('XPN', '*', 'morph', '접두 분석이 없는 단일 형태소 분석 대안도 보존'),
    'SUFFIX': ('*', 'XSN XSV XSA', 'morph', '접사 분할 유무·사전 파생 관계 확인'),
    'INFLECT': ('VV VA VX VCP VCN XSV XSA', 'EP EF EC ETN ETM', 'morph', '어간 뒤 EP 연쇄 전체를 추적; 즉시 이웃 2태그만 사용하지 않음'),
    'PARTICLE': ('NNG NNP NNB NP NR ETN EC EF MAG JKS JKC JKG JKO JKB JKV JKQ JX JC', 'JKS JKC JKG JKO JKB JKV JKQ JX JC', 'morph', '가서도 EC+JX·빨리도 MAG+JX·EC/EF+요/JX 분석 대안 및 조사 연쇄 포함; 나머지도 ALL층 보존'),
    'COPULA': ('NNG NNP NNB NP NR ETN JX', 'VCP VCN', 'any', 'VCN은 구문이 다르므로 비교층; 이/NNG와 이/VCP 구별'),
    'ENDING': ('EP EC EF ETN ETM', 'EP EC EF ETN ETM', 'morph', '어미 통합·분리 분석 병렬 보존'),
    'ADNOMINAL': ('ETM', 'NNG NNP NNB NP NR', 'any', 'ETM의 형태 ㄹ/을 확인; ㄴ/은·는 대조'),
    'AUXILIARY': ('EC', 'VX', 'any', '선행 VV/VA와 중간 EP를 포함한 3개 이상 형태소 경로 필요'),
    'WORD': ('*', '*', 'different_eojeol', '띄어쓰기는 운율경계 아님; 원문/분석기 어절경계 병렬'),
}


def tag_coverage(links, tags):
    """Retain missing, unseen and malformed raw POS without linguistic pruning."""
    observed = set()
    holds = []
    for index, row in enumerate(links):
        raw = row.get('pos')
        if isinstance(raw, str) and raw:
            observed.add(raw)
            reason = 'unregistered_tag' if raw not in tags else None
        else:
            reason = 'missing_tag' if raw is None else 'malformed_tag'
        if reason:
            holds.append(dict(link_index=index, pos_key_present='pos' in row,
                              raw_pos=raw, reason=reason, retain=True))
    return sorted(observed), holds


def build(output, links_path=None):
    snapshot = ROOT / 'config/korean_candidate_pos_tags.snapshot.json'
    tag_data = json.loads(snapshot.read_text(encoding='utf-8'))
    tags = [x['tag'] for x in tag_data['tags']]
    if len(tags) != len(set(tags)):
        raise ValueError('Duplicate tag')
    patterns = []
    for k, (left, right, boundary, note) in TEMPLATES.items():
        for side in (left, right):
            if side != '*' and not set(side.split()) <= set(tags):
                raise ValueError('Unknown tag in template ' + k)
        patterns.append(dict(id=k, left_tags=left.split(), right_tags=right.split(), boundary=boundary, note=note, role='retrieval_hint_not_exclusion'))
    phenomena = []
    for line in ROWS.strip().splitlines():
        code, name, sequence, templates, scope, caveat = line.split('|')
        refs = templates.split(',')
        if not set(refs) <= set(TEMPLATES):
            raise ValueError(code)
        phenomena.append(dict(id=code, name=name, sequence_query=sequence,
            preferred_tag_templates=refs, fallback_tag_template='ALL', scope=scope,
            caution=caveat, evidence_status='design_seed_not_rule_validation',
            eligibility='unreviewed', automatic_exclusion=False))
    links_path = links_path or ROOT / 'outputs/reviews/variation_foundation_preservation_fix_20261111/morpheme_links.json'
    links_bytes = links_path.read_bytes()
    links = json.loads(links_bytes)
    observed, tag_holds = tag_coverage(links, tags)
    unknown = sorted(set(observed) - set(tags))
    universe_tags = tags + unknown
    # Null is a sentinel for missing tags, never an analyzer tag or absence of a morpheme.
    pairs = [dict(left_tag=a, right_tag=b, status='unreviewed', retain=True,
                  boundary_contexts=['same_morph', 'different_morph_same_eojeol',
                     'different_eojeol', 'unknown'])
             for a, b in itertools.product(universe_tags + [None], repeat=2)]
    if len({(x['left_tag'], x['right_tag']) for x in pairs}) != (len(universe_tags)+1)**2:
        raise ValueError('Pair coverage failure')
    payload = dict(schema_version='korean_environment_inventory.draft.v2',
        status='review_design_only', scope='modern_Korean_plus_explicit_extensions_not_exhaustive',
        candidate_retrieval='union(orthography,morphological_reconstruction,surface_transcript); no_POS_pruning',
        join_keys=['annotation_id', 'revision', 'audio_sha256'],
        extra_keys=['inventory_version','morphology_release','analysis_alternative_id','morph_id_left','morph_id_right','surface_span','alignment_status'],
        tag_templates=patterns, phenomena=phenomena,
        anchors=dict(types=['segment', 'contact', 'sequence', 'utterance_start', 'utterance_end', 'word_start', 'word_end'],
            tag_null_meaning='missing POS, never boundary or absent morpheme',
            boundary_anchor_rule='represent a start/end anchor explicitly; do not invent a second morpheme'),
        context_dimensions=dict(morph_relation=['same_morph','different_morph','unknown'],
            eojeol_relation=['same_eojeol','different_eojeol','unknown'],
            alignment=['one_to_one','one_to_many','many_to_one','overlapping','unknown'],
            speaker_relation=['same_speaker','different_speaker','unknown'],
            adjacency=['immediate','intervening_morphemes','intervening_symbols','unknown']),
        tag_policy=dict(unknown='retain raw tag and expand design pair universe',
            missing='retain raw value and key-presence flag; use null pair cell',
            malformed='retain raw value in tag_holds; do not assert linguistic impossibility'),
        assessment_policy=dict(unit=['phenomenon_id','representation_layer','analysis_alternative_id','scope_definition_version'],
            axes=['subtype_match','standard_rule_scope','lexical_condition','analysis_quality','review_status'],
            aggregate='retain if any alternative matches or is unreviewed/uncertain; conflicts remain on hold; never delete a candidate',
            prohibition='one alternative logical_nonmatch must not overwrite another alternative or become acoustic impossibility'),
        exclusion_states=['unreviewed','candidate','outside_subtype_definition','standard_rule_excluded','lexically_conditioned','analysis_uncertain','logical_nonmatch'],
        exclusions=[])
    output.mkdir(parents=True, exist_ok=False)
    def dump(name, data):
        (output/name).write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n',encoding='utf-8')
    dump('inventory.json', payload)
    dump('tag_pair_universe.json', pairs)
    dump('tag_holds.json', tag_holds)
    dump('validation.json', dict(phenomenon_design_rows=len(phenomena), tag_templates=len(patterns),
        analyzer_tags=len(tags), ordered_tag_pairs=len(tags)**2,
        pairs_including_missing=len(pairs), approved_metadata_link_rows=len(links),
        observed_tags=observed, unregistered_tags=unknown, tag_hold_rows=len(tag_holds), input_sha256=hashlib.sha256(links_bytes).hexdigest(),
        input_unchanged=links_bytes == links_path.read_bytes(),
        corpus_extraction_run=False, audio_inference_run=False,
        realization_rates_computed=False, note='Counts are design cells / approved metadata links, NOT speech candidates'))
    lines=['# 한국어 후보 연쇄·태그 환경 목록', '',
        '초안: 검색 누락 방지를 위한 설계 행이다. 검증된 규칙 목록이나 출현/실현 결과가 아니다.', '',
        'C=자음, V=모음, N=비음, j/w=활음, C*=0개 이상 자음. +는 검색 접점이며 형태·운율 경계를 확정하지 않는다.', '',
        '|ID|현상|우선 검색 연쇄|태그 틀|범위|주의|','|---|---|---|---|---|---|']
    for r in phenomena:
        lines.append('|'+ '|'.join([r['id'],r['name'],r['sequence_query'],','.join(r['preferred_tag_templates']),r['scope'],r['caution']])+'|')
    lines += ['', '## 형태소 태그 틀', '', '모든 틀은 우선 점검 단서이다. 미일치 조합도 ALL 층에 남긴다.', '', '|틀|왼쪽|오른쪽|경계|주의|','|---|---|---|---|---|']
    for r in patterns:
        lines.append('|'+ '|'.join([r['id'],' '.join(r['left_tags']),' '.join(r['right_tags']),r['boundary'],r['note']])+'|')
    (output/'후보연쇄_태그조합표.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    print(json.dumps({'output':str(output),'phenomena':len(phenomena),'tag_pairs_with_missing':len(pairs)},ensure_ascii=False))


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    build(parser.parse_args().output)
