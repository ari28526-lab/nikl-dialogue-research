"""Verify saved UI demonstration artifacts without changing corpus data."""
from pathlib import Path
import hashlib
import json
import parselmouth
from parselmouth.praat import call
from besra.besra import TextGrid

root = Path(__file__).resolve().parents[1]
folder = root/'outputs/reports/besra_demo_20261029'
case = folder/'existing_pilot'
before = TextGrid.read(case/'before.TextGrid')
after = TextGrid.read(case/'after_gui.TextGrid')
changes=[]
for a,b in zip(before,after):
    if [(v.xmin,v.xmax,v.text) for v in a] != [(v.xmin,v.xmax,v.text) for v in b]:
        changes.append(a.name)
checks = dict(tier_names_preserved=before.tier_names()==after.tier_names(),
    boundaries_preserved=all([(v.xmin,v.xmax) for v in a]==[(v.xmin,v.xmax) for v in b] for a,b in zip(before,after)),
    only_demo_memo_changed=changes==['검토_메모'],
    original_demo_input_unchanged=(case/'before.TextGrid').read_bytes()==(case/'pilot_copy.TextGrid').read_bytes())
native = parselmouth.Data.read(str(case/'after_gui.TextGrid'))
checks['praat_can_read_export'] = call(native,'Get number of tiers')==4
manifest=json.loads((case/'MANIFEST.json').read_text(encoding='utf-8'))
checks['source_pilot_unchanged'] = hashlib.sha256((root/manifest['source']).read_bytes()).hexdigest()==manifest['source_sha256']
checks['audio_copy_hash_matches'] = hashlib.sha256((case/'pilot_copy.wav').read_bytes()).hexdigest()==manifest['clip_sha256']
assert all(checks.values()), checks
report=dict(status='basic_sample_UI_workflow_verified',checks=checks,
    changed_tiers=changes,saved_memo=after['검토_메모'][0].text,
    playback='Selection loop invoked in UI; moving playback cursor observed; acoustic output was not independently recorded.',
    limitations=['One short pilot clip and one synthetic demonstration only.',
                 'Demonstration tiers are new; no full production tier roundtrip or boundary correction was tested.',
                 'F0/formant accuracy, time savings, recognition, forced alignment and model training were not evaluated.'],
    conclusion='Suitable to continue selected-case review trial; no evidence for whole-corpus adoption or automatic realization judgment.')
(folder/'RESULT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
status=json.loads((folder/'STATUS.json').read_text(encoding='utf-8'))
status.update(status='basic_sample_UI_workflow_verified',gui='Synthetic and existing pilot clip opened and visualized; Hangul memo edits saved.',
    playback_test=report['playback'],gui_edit_save_test='passed; exported TextGrid independently parsed by Praat',
    next_step='Use the open sample to assess whether selected-case review is useful before deciding a larger trial.')
(folder/'STATUS.json').write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(checks))
