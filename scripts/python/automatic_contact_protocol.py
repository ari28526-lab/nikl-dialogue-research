"""Preparation primitives: context locators, coordinate transforms and quality gates."""
import bisect
import re
import math

def normalized(text):return ''.join(c for c in text if '가'<=c<='힣')

def locate_context(text,a,b,words,duration,pad=.15):
    """Return only a bounded context. Never manufacture an exact contact point."""
    if not (0<=a<=b<len(text)) or not math.isfinite(duration) or duration<=0:
        return dict(status='invalid_input',exact_contact=None)
    if not words:return dict(status='utterance_context',window=[0,duration],reason='no_verified_word_intervals',exact_contact=None)
    source=''.join(w[0] for w in words);nsource=normalized(source);ntext=normalized(text)
    chars=[i for i,c in enumerate(text) if '가'<=c<='힣'];ordinal={pos:i for i,pos in enumerate(chars)}
    if a not in ordinal or b not in ordinal:return dict(status='utterance_context',window=[0,duration],reason='contact_not_Hangul',exact_contact=None)
    offset=0;method='full_normalized_transcription'
    if ntext!=nsource:
        tokens=list(re.finditer(r'\S+',text))
        li=next((i for i,m in enumerate(tokens) if m.start()<=a<m.end()),None)
        ri=next((i for i,m in enumerate(tokens) if m.start()<=b<m.end()),None)
        if li is None or ri is None:return dict(status='utterance_context',window=[0,duration],reason='token_mapping_unknown',exact_contact=None)
        lo=tokens[max(0,li-1)].start();hi=tokens[min(len(tokens)-1,ri+1)].end()
        anchor=normalized(text[lo:hi]);hits=[];start=0
        while anchor:
            at=nsource.find(anchor,start)
            if at<0:break
            hits.append(at);start=at+1
        if len(hits)!=1:return dict(status='utterance_context',window=[0,duration],reason='context_anchor_not_unique',exact_contact=None)
        offset=hits[0]-len(normalized(text[:lo]));method='unique_neighboring_text_anchor'
    ends=[];n=0
    for label,lo,hi in words:n+=len(normalized(label));ends.append(n)
    ai=bisect.bisect_right(ends,ordinal[a]+offset);bi=bisect.bisect_right(ends,ordinal[b]+offset)
    if not (0<=ai<=bi<len(words)):return dict(status='utterance_context',window=[0,duration],reason='word_mapping_outside',exact_contact=None)
    lo,hi=words[ai][1],words[bi][2]
    if not all(math.isfinite(v) for v in (lo,hi)) or lo<-.003 or hi>duration+.006 or not lo<hi:
        return dict(status='utterance_context',window=[0,duration],reason='word_time_outside_body',exact_contact=None)
    return dict(status='word_context',window=[max(0,lo-pad),min(duration,hi+pad)],word_window=[lo,hi],
        method=method,left_word_index=ai,right_word_index=bi,exact_contact=None,
        contact_still_requires_independent_localization=True)

def recording_time(crop_time,crop_start,utterance_start):
    return crop_time+crop_start+utterance_start

def quality_gate(evidence,threshold=.6,margin=.1):
    """Declared operational rules, not empirically calibrated accuracy claims."""
    reasons=[]
    if evidence.get('eligibility')!='clear':reasons.append('eligibility_unresolved')
    if evidence.get('audio_verified') is not True:reasons.append('audio_identity_or_clock_unverified')
    if evidence.get('localization_unique') is not True:reasons.append('contact_localization_ambiguous')
    if evidence.get('region_in_bounds') is not True:reasons.append('region_outside_valid_audio')
    if evidence.get('localization_basis') not in ('source_phonetic_anchor','independent_phone_aligned_region'):
        reasons.append('context_is_not_contact_localization')
    method=evidence.get('method')
    if method=='independent_phone_model':
        score=evidence.get('support_score');difference=evidence.get('location_margin')
        if score is None or not math.isfinite(score) or not 0<=score<=1 or score<threshold:reasons.append('model_support_insufficient')
        if difference is None or not math.isfinite(difference) or not 0<=difference<=1 or difference<margin:reasons.append('alternative_locations_not_separated')
    elif method=='existing_phonetic_transcription':
        if evidence.get('reference_mapping_verified') is not True:reasons.append('reference_mapping_unverified')
    else:reasons.append('method_not_supported')
    quality_reasons=[r for r in reasons if r!='eligibility_unresolved']
    return dict(primary_usable=not reasons,expanded_usable=not quality_reasons and evidence.get('eligibility') in ('clear','unknown'),
        reasons=reasons,threshold=threshold,
        score_is_calibrated_probability=False,method=method)

def cell_warnings(assessed,speakers,lexemes):
    warnings=[]
    if assessed<20:warnings.append('small_cell_n')
    if speakers<5:warnings.append('few_speakers')
    if lexemes<5:warnings.append('few_lexemes')
    return warnings

def synthetic_denominator_ladder(records):
    """Synthetic-test helper; actual data aggregation remains execution-gated."""
    counts=dict(candidate=len(records),eligible=0,eligibility_unknown=0,excluded=0,assessed=0,unresolved=0,target=0)
    for row in records:
        if row['eligibility']=='excluded':counts['excluded']+=1;continue
        if row['eligibility']!='clear':counts['eligibility_unknown']+=1;continue
        counts['eligible']+=1
        if not row.get('usable') or row.get('outcome') in (None,'unresolved'):counts['unresolved']+=1;continue
        counts['assessed']+=1;counts['target']+=int(row.get('is_target',False))
    assert counts['candidate']==counts['eligible']+counts['eligibility_unknown']+counts['excluded']
    assert counts['eligible']==counts['assessed']+counts['unresolved']
    return counts
