"""Create an explicitly synthetic, non-corpus Besra UI demonstration."""
from pathlib import Path
import json
import wave
import numpy as np
from besra.besra import TextGrid

root = Path(__file__).resolve().parents[1]
dest = root / 'outputs/reports/besra_demo_20261029'
dest.mkdir(parents=True, exist_ok=True)
sr = 22050
duration = 4.3
signal = np.zeros(round(sr * duration))
regions = [(0.4, 1.2, [750, 1200, 2500], '아'),
           (1.7, 2.5, [300, 2200, 3000], '이'),
           (3.0, 3.8, [350, 800, 2400], '우')]
for start, end, formants, label in regions:
    t = np.arange(round((end-start)*sr))/sr
    y = np.zeros_like(t)
    for h in range(1, 70):
        freq = h*140
        amplitude = sum(np.exp(-0.5*((freq-f)/90)**2) for f in formants)/h
        y += amplitude*np.sin(2*np.pi*freq*t)
    y *= np.minimum(1, t/0.03)*np.minimum(1, ((end-start)-t)/0.03)
    y *= 0.45 / max(abs(y))
    lo = round(start*sr)
    signal[lo:lo+len(y)] = y
wav = dest/'synthetic_vowels.wav'
with wave.open(str(wav), 'wb') as f:
    f.setnchannels(1); f.setsampwidth(2); f.setframerate(sr)
    f.writeframes((signal*32767).astype('<i2').tobytes())
tg = TextGrid(0, duration)
tg.add_interval_tier('설명').set_text(0, '합성 모음 시연 / 실제 한국어 발화 아님')
for name in ['모음_구간', '검토_메모', '예시_ID']:
    tier = tg.add_interval_tier(name, fill=False)
    cursor = 0
    for i,(start,end,_,label) in enumerate(regions,1):
        tier.append(cursor,start,'')
        value = label if name=='모음_구간' else ('경계 확인 전' if name=='검토_메모' else f'DEMO-{i:02}')
        tier.append(start,end,value)
        cursor=end
    tier.append(cursor,duration,'')
tg.write(dest/'synthetic_vowels.TextGrid')
tg.write(dest/'before.TextGrid')
(dest/'MANIFEST.json').write_text(json.dumps(dict(kind='synthetic vowel-like harmonic signals, not natural Korean speech',
    sample_rate=sr, duration=duration, audio='synthetic_vowels.wav', annotation='synthetic_vowels.TextGrid',
    purpose='Show selection, playback, annotation editing and save preservation in Besra',
    formant_values_are_generation_parameters_not_measurement_validation=True), ensure_ascii=False,indent=2),encoding='utf-8')
print(str(dest))
