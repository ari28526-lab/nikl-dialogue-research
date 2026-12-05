"""Bounded Besra review on 14 existing pilot clips and generated signals."""
from pathlib import Path
import base64
import hashlib
import json
import time
import numpy as np
import parselmouth
from parselmouth.praat import call
from besra.besra import Audio, TextGrid, extract_pitch, extract_formants

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/reports/besra_extended_20261029'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    source = ROOT/'outputs/pilots/pv_seven_phenomena_reviewer_v2_1_20260822/PV_REVIEWER_V2_1.html'
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    samples,_ = json.JSONDecoder().raw_decode(source.read_text(encoding='utf-8-sig').split('const SAMPLES=',1)[1])
    results=[]
    for sample in samples:
        start=time.perf_counter()
        folder=OUT/'samples'/sample['pv_id']
        folder.mkdir(parents=True,exist_ok=True)
        wav=folder/'sample.wav'
        wav.write_bytes(base64.b64decode(sample['target_audio'].split(',',1)[1]))
        a=Audio.read(wav)
        tg=TextGrid(0,a.duration)
        tg.add_interval_tier('utterance').set_text(0,sample['active_form'])
        tg.add_interval_tier('review').set_text(0,'도구 점검용 / 음운 실현 미확정')
        tg.add_interval_tier('case_id').set_text(0,sample['pv_id'])
        tg.write(folder/'sample.TextGrid')
        b=TextGrid.read(folder/'sample.TextGrid')
        assert [(t.name,[(v.xmin,v.xmax,v.text) for v in t]) for t in tg]==[(t.name,[(v.xmin,v.xmax,v.text) for v in t]) for t in b]
        pitch=extract_pitch(a,method='pyin',smooth=False,hop_length=220)
        ac=extract_pitch(a,method='raw_autocorrelation',smooth=False,hop_length=220)
        burg=extract_formants(a,method='burg',hop_length=220,smooth=False)
        # An exact native Praat call comparison checks wrapper correctness, not acoustic truth.
        native=call(parselmouth.Sound(a.samples.astype(np.float64),sampling_frequency=a.sample_rate),
                    'To Formant (burg)...',220/a.sample_rate,4,5500.0,0.025,50.0)
        frame_time=float(burg.times[len(burg.times)//2])
        vals=np.array([call(native,'Get value at time...',j+1,frame_time,'Hertz','Linear') for j in range(4)])
        wrapper_match=bool(np.allclose(vals,burg.formants[len(burg.times)//2],equal_nan=True))
        assert wrapper_match
        results.append(dict(case=sample['pv_id'],phenomenon=sample['phenomenon_code'],duration=a.duration,
            audio_sha256=hashlib.sha256(wav.read_bytes()).hexdigest(),roundtrip=True,
            pyin_frames=len(pitch.times),pyin_voiced_frames=int(pitch.voiced.sum()),
            ac_frames=len(ac.times),ac_voiced_frames=int(ac.voiced.sum()),
            burg_frames=len(burg.times),burg_finite_fraction=float(np.isfinite(burg.formants).mean()),
            praat_wrapper_match=wrapper_match,processing_seconds=round(time.perf_counter()-start,3)))
        print(sample['pv_id'],'complete',flush=True)
    # Known periodic signal: implementation sanity check only.
    sr=22050
    t=np.arange(sr*2)/sr
    a=Audio((.2*np.sin(2*np.pi*140*t)).astype(np.float32),sr)
    synthetic=[]
    for method in ['pyin','raw_autocorrelation']:
        p=extract_pitch(a,method=method,smooth=False,hop_length=220)
        valid=p.f0[p.voiced & np.isfinite(p.f0)]
        synthetic.append(dict(method=method,known_hz=140,median_hz=float(np.median(valid)),
                              median_absolute_error_hz=float(np.median(abs(valid-140)))))
    # Nonzero source-time origin and sub-12.5ms interval must survive core I/O.
    special=TextGrid(12.123456789,14.987654321)
    for name in ['utterance','words','phones_mfa','morphemes','pron_reference','review']:
        tier=special.add_interval_tier(name,fill=False)
        tier.append(special.xmin,12.128456789,'짧은구간')
        tier.append(12.128456789,special.xmax,'한글 "인용" ã')
    special.write(OUT/'synthetic_6tier.TextGrid')
    reread=TextGrid.read(OUT/'synthetic_6tier.TextGrid')
    assert all(len(x)==2 and x[0].text=='짧은구간' for x in reread)
    # Boundary split confined to the review tier, retaining all other tiers.
    keep=[[(v.xmin,v.xmax,v.text) for v in tier] for tier in reread][:-1]
    reread['review'].split(1,13.0,left_text='분리 왼쪽',right_text='분리 오른쪽')
    reread.write(OUT/'synthetic_6tier_split.TextGrid')
    split=TextGrid.read(OUT/'synthetic_6tier_split.TextGrid')
    assert keep==[[(v.xmin,v.xmax,v.text) for v in tier] for tier in split][:-1]
    assert hashlib.sha256(source.read_bytes()).hexdigest()==source_hash
    report=dict(status='bounded_core_review_complete',samples=results,known_pitch_checks=synthetic,
        source_unchanged=True,core_short_interval_preserved=True,core_split_other_tiers_preserved=True,
        caveats=['Finite acoustic values are not verified measurements of actual speech.',
                 'Native Praat equality tests shared implementation, not accuracy against human judgments.',
                 'Core preservation does not establish GUI preservation; GUI sanitisation is tested separately.',
                 'No recognition, realignment, model training or full-corpus processing.'])
    (OUT/'CORE_RESULT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('COMPLETE',len(results),flush=True)


if __name__=='__main__':
    main()
