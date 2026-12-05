"""Copy one already embedded pilot clip into a separate local Besra demo."""
from pathlib import Path
import base64
import hashlib
import io
import json
import wave

root = Path(__file__).resolve().parents[1]
source = root/'outputs/pilots/pv_seven_phenomena_reviewer_v2_1_20260822/PV_REVIEWER_V2_1.html'
text = source.read_text(encoding='utf-8-sig')
samples, _ = json.JSONDecoder().raw_decode(text.split('const SAMPLES=',1)[1])
sample = samples[0]
dest = root/'outputs/reports/besra_demo_20261029/existing_pilot'
dest.mkdir(parents=True, exist_ok=True)
audio = base64.b64decode(sample['target_audio'].split(',',1)[1])
with wave.open(io.BytesIO(audio)) as w:
    duration = w.getnframes()/w.getframerate()
(dest/'pilot_copy.wav').write_bytes(audio)
def quote(s):
    return '"'+s.replace('"','""')+'"'
lines = ['File type = "ooTextFile"','Object class = "TextGrid"','',
         'xmin = 0',f'xmax = {duration}','tiers? <exists>','size = 4','item []:']
tiers = [('발화_전사', sample['active_form']),
         ('표적_후보', ' / '.join(sample['target_word_labels'])+' (발화 전체 표시; 표적 경계 미설정)'),
         ('검토_메모','시연 전 / 연구 판단 미확정'),
         ('예시_ID',sample['pv_id']+' / 기존 파일럿 사본')]
for i,(name,label) in enumerate(tiers,1):
    lines += [f'    item [{i}]:','        class = "IntervalTier"',f'        name = {quote(name)}',
              '        xmin = 0',f'        xmax = {duration}','        intervals: size = 1',
              '        intervals [1]:','            xmin = 0',f'            xmax = {duration}',f'            text = {quote(label)}']
tg='\n'.join(lines)+'\n'
(dest/'pilot_copy.TextGrid').write_text(tg,encoding='utf-8')
(dest/'before.TextGrid').write_text(tg,encoding='utf-8')
(dest/'MANIFEST.json').write_text(json.dumps(dict(source=source.relative_to(root).as_posix(),
    source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
    clip_sha256=hashlib.sha256(audio).hexdigest(),case=sample['pv_id'],
    duration=duration,kind='existing embedded research pilot audio copy',
    boundaries='clip-level only; no phone or target boundaries inferred',
    original_recording_time_mapping='not validated for this UI demonstration',
    annotation='new demonstration tiers, not an export of production TextGrid',
    research_judgment='unconfirmed; demonstration memo is not a research judgment'),ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(duration=duration,case=sample['pv_id'],clip_copy_created=True)))
