"""Render labels from frozen review metadata only; no inference or DB writes."""
from pathlib import Path
import hashlib
import json
import re

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/reviews/syllable_labels_20261114'

def sha(data):
    return hashlib.sha256(data).hexdigest()

def run():
    OUT.mkdir(parents=True, exist_ok=True)
    helper = (ROOT / 'apps/variation_review/syllable_labels.js').read_text('utf8')
    timing_path = ROOT / 'outputs/reviews/syllable_timing_all_20261114/timings.json'
    if not timing_path.is_file():
        timing_path = ROOT / 'outputs/reviews/syllable_timing_pilot_20261114/timings.json'
    timings = json.loads(timing_path.read_text('utf8'))['records'] if timing_path.is_file() else []
    start = ROOT / 'outputs/reviews/prosody_review_start_20261111'
    foundation = ROOT / 'outputs/reviews/variation_foundation_preservation_fix_20261111'
    paths = [start / 'review_manifest.json', foundation / 'exploration_bundle.json']
    inputs = {str(p.relative_to(ROOT)):sha(p.read_bytes()) for p in paths}
    records = []
    template = (ROOT / 'scripts/templates/prosody_review_start.html').read_text('utf8')
    bundle = json.loads(paths[0].read_text('utf8'))
    current = {r['id']:r for r in bundle['records']}
    for r in timings:
        assert r['revision']==current[r['id']]['revision'] and r['audio_sha256']==current[r['id']]['sha'], 'stale_syllable_timing_binding'
        grid=r.get('enriched_textgrid') or r.get('textgrid')
        if grid:
            assert (ROOT/grid).is_file(),'missing_syllable_textgrid'
            r['textgrid_href']='../'+Path(grid).relative_to('outputs/reviews').as_posix()
    helper += '\nglobalThis.SyllableTimingRecords='+json.dumps({r['id']:r for r in timings},ensure_ascii=False).replace('<','\\u003c')+';\n'
    assert len(bundle['records']) == 808
    html = template.replace('/*SYLLABLE_LABELS*/', helper).replace(
        '/*BUNDLE*/', json.dumps(bundle, ensure_ascii=False).replace('<', '\\u003c'))
    targets = [(start / '검토시작.html', html)]
    data = json.loads(paths[1].read_text('utf8'))
    assert len(data['records']) == 808
    foundation_template = (ROOT / 'apps/variation_review/foundation.html').read_text('utf8')
    core = (ROOT / 'apps/variation_review/foundation_core.js').read_text('utf8')
    ui = (ROOT / 'apps/variation_review/foundation_ui.js').read_text('utf8')
    html = foundation_template.replace('/*CORE*/', core).replace(
        '/*BUNDLE*/', json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')).replace('/*UI*/', helper + '\n' + ui)
    targets.append((foundation / '탐색준비.html', html))
    for target, html in targets:
        before = target.read_bytes()
        # Preserve the exact prior viewer; inputs, IDs, storage keys and answers are unchanged.
        backup = OUT / (target.parent.name + '_before.html')
        if not backup.exists():
            backup.write_bytes(before)
        target.write_text(html, encoding='utf8')
        saved = target.read_text('utf8')
        assert 'SyllableLabels.html' in saved
        assert '/*SYLLABLE_LABELS*/' not in saved
        records.append(dict(path=target.relative_to(ROOT).as_posix(), before_sha256=sha(before), after_sha256=sha(target.read_bytes())))
        # Syntax-checkable copies, without depending on a browser or changing user state.
        for i, script in enumerate(re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>', saved, flags=re.S)):
            (OUT / (target.parent.name + f'_script_{i}.js')).write_text(script, 'utf8')
    assert inputs == {str(p.relative_to(ROOT)):sha(p.read_bytes()) for p in paths}
    report = dict(status='rendered', label_source='orthographic_reference',
        records_per_view=808, metadata_sha256=inputs, outputs=records,
        inferred_timing=False, new_audio_analysis=False, researcher_judgments_modified=False)
    (OUT / 'verification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), 'utf8')
    print('Rendered syllable labels in two review viewers; both 808-record input hashes unchanged.')

if __name__ == '__main__':
    run()
